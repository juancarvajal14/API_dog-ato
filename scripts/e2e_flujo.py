"""Prueba de punta a punta contra las instancias en ejecución (API, PostgreSQL, Redis y MongoDB).

Crea un veterinario, un propietario, mascotas y citas a través del API, completa y cancela citas y comprueba que
los KPIs se recalculan solos en MongoDB (KPIs en vivo) y en el dashboard. Al terminar borra todo lo que creó y verifica
que la base de datos, Redis y MongoDB queden exactamente como estaban.

Uso: .\\venv\\Scripts\\python -m scripts.e2e_flujo
"""
import hashlib
import json
import sys
import time
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import text

from core import redis_client as rc
from core.database import engine
from core.mongo_client import db as mongo
from core.redis_client import cliente as redis
from etl import redis_a_mongo

API = "http://localhost:8000"
FRONTEND = "http://localhost:5173"
ADMIN = ("admin@veterinaria.com", "Admin12345*")
CLAVE_VET = "ClaveE2E2026!"
TABLAS = ["usuario", "usuario_estado", "usuario_perfil", "veterinario", "propietario", "mascota", "cita", "historial_clinico"]

fallos: list[str] = []
creados = {"admin": None, "usuario": None, "veterinario": None, "propietario": None, "mascotas": [], "citas": []}
tokens: list[str] = []


def verificar(descripcion: str, condicion: bool, detalle="") -> bool:
    print(f"  {'ok ' if condicion else 'FALLA'} {descripcion}" + (f"  ({detalle})" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(descripcion)
    return condicion


def esperar_recalculo(desde: datetime) -> float | None:
    """Espera a que terminen los recálculos en vivo que empezaron después de 'desde'. Devuelve los segundos que tardó."""
    limite = time.time() + 30
    while time.time() < limite:
        corridas = list(mongo.etl_ejecuciones.find({"origen": "en_vivo", "inicio": {"$gte": desde}}))
        if corridas and all(c["estado"] != "en_curso" for c in corridas):
            fin = max(c["fin"] for c in corridas)
            if (datetime.now() - fin).total_seconds() > 1:
                return (fin - desde).total_seconds()
        time.sleep(0.2)
    return None


def esperar_quietud() -> None:
    limite = time.time() + 30
    while time.time() < limite:
        ultimo = mongo.etl_ejecuciones.find_one({}, sort=[("inicio", -1)])
        if not ultimo or (ultimo.get("fin") and (datetime.now() - ultimo["fin"]).total_seconds() > 1.5):
            return
        time.sleep(0.2)


def conteos() -> dict:
    with engine.connect() as c:
        return {t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in TABLAS}


def huella_resultados() -> str:
    docs = sorted(mongo.kpi_resultados.find({}, {"_id": 0}), key=lambda d: json.dumps(d, default=str, sort_keys=True))
    return hashlib.sha256(json.dumps(docs, default=str, sort_keys=True).encode()).hexdigest()


def kpi(codigo: str, vet: int | None = None) -> dict:
    return mongo.kpi_resultados.find_one(
        {"codigo": codigo, "ambito.id_veterinario": vet},
        sort=[("periodo.inicio", -1)],
    ) or {}


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def login(api: httpx.Client, email: str, clave: str) -> httpx.Response:
    r = api.post("/auth/login", json={"email": email, "password": clave})
    if r.status_code == 200:
        tokens.append(r.json()["access_token"])
    return r


def flujo(api: httpx.Client, marca: str, ahora: datetime) -> None:
    print("\n1. Servicios")
    salud = api.get("/health").json()
    verificar("API, PostgreSQL, Redis y MongoDB responden", salud == {"status": "ok", "postgres": "ok", "redis": "ok", "mongo": "ok"}, salud)
    try:
        verificar("el frontend responde", httpx.get(FRONTEND, timeout=5).status_code == 200)
    except httpx.HTTPError as e:
        verificar("el frontend responde", False, e)

    print("\n2. El administrador crea un veterinario")
    r = login(api, *ADMIN).json()
    admin, creados["admin"] = r["access_token"], r["usuario"]["id_usuario"]
    esperar_quietud()
    antes = {c: kpi(c) for c in ("ADM-01", "ADM-03", "ADM-08", "ADM-10")}
    momento = datetime.now()
    cc = next(t["id"] for t in api.get("/catalogos/tipos-documento", headers=auth(admin)).json() if t["abreviacion"] == "CC")
    perfil = api.get("/catalogos/perfiles-veterinario", headers=auth(admin)).json()[0]["id"]
    email_vet = f"{marca.lower()}@dogato.com"
    datos_vet = {"id_tipo_documento": cc, "documento": f"{marca}V", "nombre": "Prueba", "apellido": "Punta A Punta",
                 "email": email_vet, "password": CLAVE_VET, "especialidad": "Medicina general",
                 "registro_profesional": f"{marca}R", "id_perfil": perfil}
    r = api.post("/veterinarios", json=datos_vet, headers=auth(admin))
    if not verificar("alta del veterinario (201)", r.status_code == 201, r.text):
        return
    vet = r.json()
    creados["veterinario"], creados["usuario"] = vet["id"], vet["id_usuario"]
    verificar("aparece en la lista de veterinarios", any(v["id"] == vet["id"] for v in api.get("/veterinarios", headers=auth(admin)).json()))
    verificar("un documento repetido se rechaza (409)", api.post("/veterinarios", json=datos_vet, headers=auth(admin)).status_code == 409)
    segundos = esperar_recalculo(momento)
    verificar(f"el alta se refleja sola en los KPIs ({segundos or 0:.1f} s, sin correr el ETL)", segundos is not None)
    verificar("ADM-01 suma al usuario nuevo en el total de usuarios",
              kpi("ADM-01").get("denominador") == antes["ADM-01"]["denominador"] + 1, kpi("ADM-01"))

    print("\n3. El veterinario inicia sesión")
    verificar("clave incorrecta (401)", login(api, email_vet, "mala-clave").status_code == 401)
    r = login(api, email_vet, CLAVE_VET)
    verificar("login correcto", r.status_code == 200, r.text)
    sesion = r.json()
    token = sesion["access_token"]
    verificar("su menú tiene Gestión clínica y Analítica, sin Seguridad",
              [m["codigo"] for m in sesion["menu"]] == ["GESTION_CLINICA", "ANALITICA"])
    verificar("no puede crear veterinarios (403)", api.post("/veterinarios", json=datos_vet, headers=auth(token)).status_code == 403)

    print("\n4. Registra propietario, mascotas y citas")
    r = api.post("/propietarios", headers=auth(token), json={
        "id_tipo_documento": cc, "documento": f"{marca}P", "nombre": "Cliente", "apellido": "De Prueba",
        "telefono": "3000000000", "email": f"cliente.{marca.lower()}@correo.com"})
    verificar("alta del propietario", r.status_code == 201, r.text)
    creados["propietario"] = propietario = r.json()["id"]
    for datos in ({"nombre": "Firulais", "especie": "Perro", "raza": "Criollo", "sexo": "macho",
                   "fecha_nacimiento": "2022-03-10"},
                  {"nombre": "Misu", "especie": "Gato", "sexo": "hembra"}):
        r = api.post("/mascotas", headers=auth(token), json={**datos, "propietario_id": propietario})
        verificar(f"alta de la mascota {datos['nombre']}", r.status_code == 201, r.text)
        creados["mascotas"].append(r.json()["id"])
    catalogo = api.get("/catalogos/propietarios", headers=auth(token)).json()
    verificar("el propietario aparece con sus 2 mascotas",
              len(next(p for p in catalogo if p["id"] == propietario)["mascotas"]) == 2)

    con_ficha, sin_ficha = creados["mascotas"]
    citas = {"a_tiempo": (con_ficha, -60), "tarde": (sin_ficha, -180), "cancelada": (con_ficha, -120),
             "vencida": (sin_ficha, -30), "futura": (con_ficha, 24 * 60)}
    ids = {}
    for nombre, (mascota, minutos) in citas.items():
        r = api.post("/citas", headers=auth(token), json={
            "mascota_id": mascota, "veterinario_id": vet["id"], "motivo_consulta": f"Prueba {nombre}",
            "fecha": (ahora + timedelta(minutes=minutos)).isoformat(timespec="minutes")})
        verificar(f"cita {nombre} agendada como pendiente", r.status_code == 201 and r.json()["estado"] == "pendiente", r.text)
        ids[nombre] = r.json()["id"]
        creados["citas"].append(ids[nombre])

    print("\n5. Atiende y cancela")
    r = api.post(f"/citas/{ids['a_tiempo']}/completar", headers=auth(token),
                 json={"diagnostico": "Paciente sano", "tratamiento": "Refuerzo de vacuna"})
    verificar("completa una cita con tratamiento (201, crea el historial)",
              r.status_code == 201 and r.json()["tratamiento"] == "Refuerzo de vacuna", r.text)
    r = api.post(f"/citas/{ids['tarde']}/completar", headers=auth(token), json={"diagnostico": "Otitis leve"})
    verificar("completa una cita sin tratamiento", r.status_code == 201 and r.json()["tratamiento"] is None, r.text)
    verificar("cancela una cita", api.post(f"/citas/{ids['cancelada']}/cancelar", headers=auth(token)).status_code == 200)
    verificar("una cita cancelada no se puede completar (409)", api.post(
        f"/citas/{ids['cancelada']}/completar", headers=auth(token), json={"diagnostico": "x"}).status_code == 409)
    verificar("una cita completada no se puede cancelar (409)",
              api.post(f"/citas/{ids['a_tiempo']}/cancelar", headers=auth(token)).status_code == 409)
    historial = api.get(f"/historial?veterinario_id={vet['id']}", headers=auth(admin)).json()
    verificar("el administrador ve los 2 registros en el historial", len(historial) == 2)
    estados = sorted(c["estado"] for c in api.get(f"/citas?veterinario_id={vet['id']}", headers=auth(token)).json())
    verificar("estados de las 5 citas", estados == ["cancelada", "completada", "completada", "pendiente", "pendiente"], estados)

    print("\n6. KPIs en vivo en MongoDB")
    segundos = esperar_recalculo(momento)
    verificar("los cambios se recalcularon solos y sin errores", segundos is not None
              and not mongo.etl_ejecuciones.find_one({"origen": "en_vivo", "inicio": {"$gte": momento}, "estado": "con_errores"}))
    verificar("la bitácora del veterinario llegó a MongoDB",
              {"login_ok", "login_fallido"} <= set(mongo.eventos_login.distinct("tipo", {"email": email_vet})))
    hoy = mongo.actividad_diaria.find_one({"_id": ahora.date().isoformat()}) or {"usuarios": []}
    verificar("el veterinario figura como conectado hoy", vet["id_usuario"] in hoy["usuarios"])

    v = vet["id"]
    futura_mismo_mes = (ahora + timedelta(days=1)).month == ahora.month
    esperado = {
        "VET-01": (50.0, 2, 4),
        "VET-02": (2.0, 2, 1),
        "VET-03": (1, None, None),
        "VET-04": (20.0 if futura_mismo_mes else 25.0, 1, 5 if futura_mismo_mes else 4),
        "VET-05": (50.0, 1, 2),
        "VET-06": (50.0, 1, 2),
        "VET-07": (50.0, 1, 2),
        "VET-08": (None, 0, 0),
    }
    for codigo, (valor, num, den) in esperado.items():
        d = kpi(codigo, v)
        verificar(f"{codigo} del veterinario = {valor}", (d.get("valor"), d.get("numerador"), d.get("denominador")) == (valor, num, den),
                  (d.get("valor"), d.get("numerador"), d.get("denominador")))
    despues = {c: kpi(c) for c in antes}
    verificar("ADM-10 suma el propietario nuevo", despues["ADM-10"]["valor"] == antes["ADM-10"]["valor"] + 1)
    verificar("ADM-03 suma el usuario nuevo", despues["ADM-03"]["denominador"] == antes["ADM-03"]["denominador"] + 1)
    verificar("ADM-08 suma las citas del mes y la cancelada",
              despues["ADM-08"]["denominador"] == antes["ADM-08"]["denominador"] + esperado["VET-04"][2]
              and despues["ADM-08"]["numerador"] == antes["ADM-08"]["numerador"] + 1)
    verificar("ADM-01 cuenta al veterinario conectado", despues["ADM-01"]["denominador"] == antes["ADM-01"]["denominador"] + 1)

    print("\n7. Dashboard")
    r = api.get("/dashboard/resumen", headers=auth(token))
    propio = r.json() if r.status_code == 200 else {}
    verificar("el veterinario ve su dashboard", r.status_code == 200 and propio["veterinario"]["id"] == v, r.text)
    valores = {k["codigo"]: (k["actual"] or {}).get("valor") for k in propio.get("kpis", [])}
    verificar("con sus 8 KPIs y los mismos valores de MongoDB",
              valores == {c: e[0] for c, e in esperado.items()}, valores)
    verificar("no ve los KPIs de la clínica (404)", api.get("/dashboard/kpis/ADM-07/serie", headers=auth(token)).status_code == 404)
    otro = next(x["id"] for x in api.get("/veterinarios", headers=auth(admin)).json() if x["id"] != v)
    verificar("no ve los de otro veterinario (403)",
              api.get(f"/dashboard/resumen?veterinario_id={otro}", headers=auth(token)).status_code == 403)
    verificar("no puede recalcular los KPIs (403)", api.post("/dashboard/actualizar", headers=auth(token)).status_code == 403)
    clinica = api.get("/dashboard/resumen", headers=auth(admin)).json()
    adm10 = next(k for k in clinica["kpis"] if k["codigo"] == "ADM-10")
    verificar("el administrador ve los 11 KPIs de la clínica actualizados",
              len(clinica["kpis"]) == 11 and adm10["actual"]["valor"] == despues["ADM-10"]["valor"])
    detalle = api.get(f"/dashboard/resumen?veterinario_id={v}", headers=auth(admin)).json()
    verificar("y el detalle del veterinario nuevo", detalle["veterinario"]["id"] == v and len(detalle["kpis"]) == 19)
    fila = next((x for x in api.get("/dashboard/kpis/VET-01/comparativo", headers=auth(admin)).json()["veterinarios"]
                 if x["id"] == v), {})
    verificar("aparece en el comparativo de VET-01 con 50 %", fila.get("valor") == 50.0, fila)
    r = api.post("/dashboard/actualizar", headers=auth(admin))
    verificar("el administrador recalcula los KPIs desde la plataforma",
              r.status_code == 200 and r.json()["estado"] == "ok" and r.json()["origen"] == "plataforma", r.text)

    print("\n8. Desactivación")
    r = api.patch(f"/veterinarios/{v}/estado", headers=auth(admin), json={"activo": False})
    verificar("el administrador lo desactiva", r.status_code == 200 and r.json()["activo"] is False, r.text)
    verificar("su sesión abierta se cierra (401)", api.get("/auth/me", headers=auth(token)).status_code == 401)
    verificar("y pierde el acceso al dashboard (401)", api.get("/dashboard/resumen", headers=auth(token)).status_code == 401)
    verificar("ya no puede iniciar sesión (403)", login(api, email_vet, CLAVE_VET).status_code == 403)
    verificar("no se le pueden asignar citas nuevas", api.post("/citas", headers=auth(admin), json={
        "mascota_id": con_ficha, "veterinario_id": v, "motivo_consulta": "x",
        "fecha": (ahora + timedelta(days=2)).isoformat(timespec="minutes")}).status_code in (400, 409, 422))
    api.post("/auth/logout", headers=auth(admin))


def limpiar(marca: str, inicio_bitacora: str, admin_ya_activo: bool, cache_admin: bool, respaldo: list, dia: date,
            inicio: datetime) -> None:
    print("\n9. Limpieza")
    borrado = datetime.now()
    with engine.begin() as c:
        c.execute(text("ALTER TABLE historial_clinico DISABLE TRIGGER trg_historial_valida"))
        c.execute(text("DELETE FROM historial_clinico WHERE id_cita = ANY(:ids)"), {"ids": creados["citas"]})
        c.execute(text("ALTER TABLE historial_clinico ENABLE TRIGGER trg_historial_valida"))
        c.execute(text("DELETE FROM cita WHERE id_cita = ANY(:ids)"), {"ids": creados["citas"]})
        c.execute(text("DELETE FROM mascota WHERE id_mascota = ANY(:ids)"), {"ids": creados["mascotas"]})
        c.execute(text("DELETE FROM propietario WHERE documento = :d"), {"d": f"{marca}P"})
        if creados["usuario"]:
            c.execute(text("DELETE FROM veterinario WHERE id_usuario = :u"), {"u": creados["usuario"]})
            c.execute(text("DELETE FROM usuario_perfil WHERE id_usuario = :u"), {"u": creados["usuario"]})
            c.execute(text("DELETE FROM usuario WHERE id_usuario = :u"), {"u": creados["usuario"]})

    email_vet = f"{marca.lower()}@dogato.com"
    emails = {email_vet, ADMIN[0]}
    entradas = redis.xrange(rc.clave_bitacora_login(), min=f"({inicio_bitacora}", max="+")
    propias = [i for i, campos in entradas if campos.get("email") in emails]
    if propias:
        redis.xdel(rc.clave_bitacora_login(), *propias)
    llaves = [rc.clave_sesion(t) for t in tokens] + [rc.clave_credenciales(email_vet), rc.clave_intentos(email_vet)]
    if creados["usuario"]:
        llaves.append(rc.clave_sesiones_usuario(creados["usuario"]))
        redis.srem(rc.clave_actividad(dia), creados["usuario"])
    admin_id = creados["admin"]
    if admin_id and not admin_ya_activo:
        redis.srem(rc.clave_actividad(dia), admin_id)
    if admin_id and tokens:
        redis.srem(rc.clave_sesiones_usuario(admin_id), *tokens)
    if not cache_admin:
        llaves.append(rc.clave_credenciales(ADMIN[0]))
    redis.delete(*llaves)

    mongo.eventos_login.delete_many({"_id": {"$in": propias}})
    quitar = [u for u in (creados["usuario"], None if admin_ya_activo else admin_id) if u]
    if quitar:
        mongo.actividad_diaria.update_one({"_id": dia.isoformat()}, {"$pull": {"usuarios": {"$in": quitar}}})
    mongo.actividad_diaria.delete_one({"_id": dia.isoformat(), "usuarios": {"$size": 0}})
    esperar_recalculo(borrado)
    esperar_quietud()
    mongo.etl_ejecuciones.delete_many({"inicio": {"$gte": inicio}})
    mongo.kpi_resultados.delete_many({})
    if respaldo:
        mongo.kpi_resultados.insert_many(respaldo)


def main() -> int:
    ahora = datetime.now().replace(second=0, microsecond=0)
    if ahora.hour < 4:
        print("Ejecuta la prueba después de las 4:00: las citas de prueba deben caer el mismo día.")
        return 2
    marca = f"E2E{int(time.time()) % 100000:05d}"
    dia = ahora.date()

    esperar_quietud()
    inicio = datetime.now()
    redis_a_mongo.copiar_eventos(mongo)
    redis_a_mongo.copiar_actividad(mongo)
    conteos_antes = conteos()
    mongo_antes = {c: mongo[c].count_documents({}) for c in ("eventos_login", "actividad_diaria", "etl_ejecuciones", "kpi_resultados")}
    respaldo = list(mongo.kpi_resultados.find({}))
    huella_antes = huella_resultados()
    ultimo = redis.xrevrange(rc.clave_bitacora_login(), count=1)
    inicio_bitacora = ultimo[0][0] if ultimo else "0-0"
    with engine.connect() as c:
        id_admin = c.execute(text("SELECT id_usuario FROM usuario WHERE lower(email) = :e"), {"e": ADMIN[0]}).scalar_one()
    admin_ya_activo = bool(redis.sismember(rc.clave_actividad(dia), id_admin))
    cache_admin = bool(redis.exists(rc.clave_credenciales(ADMIN[0])))
    actividad_antes = (mongo.actividad_diaria.find_one({"_id": dia.isoformat()}) or {}).get("usuarios")
    print(f"Prueba de punta a punta {marca} · {ahora:%Y-%m-%d %H:%M}")

    try:
        with httpx.Client(base_url=API, timeout=30) as api:
            flujo(api, marca, ahora)
    except Exception as e:
        verificar("el flujo se ejecuta sin excepciones", False, repr(e))
    finally:
        creados["admin"] = creados["admin"] or id_admin
        limpiar(marca, inicio_bitacora, admin_ya_activo, cache_admin, respaldo, dia, inicio)

    print("\n10. Todo quedó como estaba")
    verificar("PostgreSQL: mismos registros en todas las tablas", conteos() == conteos_antes, conteos())
    mongo_despues = {c: mongo[c].count_documents({}) for c in mongo_antes}
    verificar("MongoDB: mismos documentos", mongo_despues == mongo_antes, f"antes {mongo_antes} · después {mongo_despues}")
    verificar("MongoDB: resultados de KPIs idénticos", huella_resultados() == huella_antes)
    actividad_despues = (mongo.actividad_diaria.find_one({"_id": dia.isoformat()}) or {}).get("usuarios")
    verificar("MongoDB: actividad de hoy igual", sorted(actividad_despues or []) == sorted(actividad_antes or []))
    restos = [k for k in redis.scan_iter(f"{rc.PREFIJO}*{marca.lower()}*")]
    verificar("Redis: sin claves de la prueba", not restos, restos)
    verificar("Redis: bitácora sin eventos de la prueba", not any(
        c.get("email") == f"{marca.lower()}@dogato.com" for _, c in redis.xrange(rc.clave_bitacora_login(), min="-", max="+")))

    print(f"\n{'Sin fallos' if not fallos else f'{len(fallos)} fallo(s): ' + '; '.join(fallos)}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())

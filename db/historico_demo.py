"""Agrega a la BD de desarrollo seis meses de operación de demostración y la bitácora de accesos de esos meses
en MongoDB, para que el ETL y el dashboard tengan datos.

Uso:
  python -m db.historico_demo            # carga inicial; solo se puede ejecutar una vez por BD
  python -m db.historico_demo --al-dia   # pone la demostración al día: cierra las citas vencidas, agrega los
                                         # clientes del mes, prolonga la agenda y completa la bitácora
Para volver a empezar: psql -U postgres -f db/DDL.sql (y borrar los documentos con demo: true en MongoDB).

El modo --al-dia se puede repetir: cada ejecución solo hace lo que falta hasta hoy. Hay que ejecutarlo antes de
una demostración si pasaron días desde la carga: si no, el mes en curso no tiene citas atendidas ni clientes
nuevos y ADM-07, ADM-10, VET-01 y VET-02 se quedan en cero por falta de datos, no por la plataforma.
"""
import argparse
import random
from datetime import datetime, time, timedelta

from pymongo import UpdateOne
from sqlalchemy import text

from core.database import engine
from core.mongo_client import db as mongo
from etl.periodos import periodos

MARCA = "HD"
DIAS_ATRAS = 183
DIAS_ADELANTE = 14
PROPIETARIOS = 320
PROPIETARIOS_BASE = 260
PROPIETARIOS_MES = 14
CANCELADAS_AL_CERRAR = 0.08

NOMBRES = ["Andrea", "Carlos", "Valentina", "Santiago", "Camila", "Juan", "Daniela", "Mateo", "Laura", "Sebastián",
           "Mariana", "Felipe", "Isabela", "Alejandro", "Natalia", "Tomás", "Sara", "Nicolás", "Paula", "Esteban"]
APELLIDOS = ["Restrepo", "Gómez", "Ramírez", "Londoño", "Zapata", "Ospina", "Cardona", "Henao", "Vélez", "Muñoz",
             "Arango", "Jaramillo", "Giraldo", "Castaño", "Mejía", "Álvarez", "Correa", "Agudelo", "Toro", "Echeverri"]
MASCOTAS = ["Luna", "Max", "Rocky", "Nala", "Simba", "Coco", "Toby", "Lola", "Bruno", "Kira", "Milo", "Canela",
            "Thor", "Mia", "Zeus", "Chispa", "Oreo", "Bella", "Tango", "Lucas"]
RAZAS = {"Perro": ["Criollo", "Labrador", "Golden Retriever", "Pastor alemán", "Bulldog francés", "Schnauzer", "Beagle"],
         "Gato": ["Criollo", "Siamés", "Persa", "Angora"]}
MOTIVOS = ["Vacunación", "Chequeo general", "Desparasitación", "Control de peso", "Problema de piel",
           "Vómito y diarrea", "Cojera", "Revisión dental", "Otitis", "Control post-operatorio", "Esterilización"]
DIAGNOSTICOS = ["Paciente sano", "Dermatitis alérgica", "Gastroenteritis leve", "Otitis externa", "Sobrepeso",
                "Enfermedad periodontal", "Esguince leve", "Parásitos intestinales", "Recuperación adecuada"]
TRATAMIENTOS = ["Refuerzo de vacuna", "Antiparasitario oral", "Dieta blanda por 5 días", "Gotas óticas cada 12 h",
                "Antiinflamatorio por 3 días", "Limpieza dental programada", "Plan de alimentación", "Shampoo medicado"]


def _al_azar_entre(rnd: random.Random, inicio: datetime, fin: datetime) -> datetime:
    return inicio + timedelta(seconds=rnd.randint(0, int((fin - inicio).total_seconds())))


def _estado_de(rnd: random.Random, hora: datetime, ahora: datetime) -> str:
    """Estado de una cita: las futuras quedan pendientes y las pasadas se reparten como en una clínica real
    (unas pocas canceladas y alguna que se quedó sin cerrar, más frecuente en los últimos días)."""
    if hora >= ahora:
        return "pendiente"
    r = rnd.random()
    reciente = (ahora - hora).days <= 14
    sin_cerrar = 0.03 if reciente else 0.003
    return "pendiente" if r < sin_cerrar else "cancelada" if r < 0.075 + sin_cerrar else "completada"


def _registrar_historial(c, rnd: random.Random, id_cita: int, hora: datetime, ahora: datetime) -> None:
    """Historial de una cita ya completada. La demora frente a la hora de la cita es la que mide VET-05."""
    r = rnd.random()
    demora = (timedelta(minutes=rnd.randint(15, 110)) if r < 0.88
              else timedelta(minutes=rnd.randint(150, 480)) if r < 0.96
              else timedelta(days=rnd.randint(1, 3)))
    c.execute(text("""
        INSERT INTO historial_clinico (id_cita, fecha_registro, diagnostico, tratamiento, observaciones)
        VALUES (:c, :f, :d, :t, :o)"""),
        {"c": id_cita, "f": min(hora + demora, ahora - timedelta(minutes=1)), "d": rnd.choice(DIAGNOSTICOS),
         "t": None if rnd.random() < 0.02 else rnd.choice(TRATAMIENTOS),
         "o": "Control en 15 días" if rnd.random() < 0.3 else None})


def _postgres(rnd: random.Random, ahora: datetime) -> dict:
    hoy = ahora.date()
    desde = hoy - timedelta(days=DIAS_ATRAS)
    with engine.begin() as c:
        if c.execute(text("SELECT 1 FROM propietario WHERE documento LIKE :m LIMIT 1"), {"m": MARCA + "%"}).first():
            return {}
        cc = c.execute(text("SELECT id_tipo_documento FROM tipo_documento WHERE abreviacion = 'CC'")).scalar_one()
        veterinarios = list(c.execute(text(
            "SELECT v.id_veterinario FROM veterinario v JOIN usuario u USING (id_usuario) WHERE u.activo ORDER BY 1"
        )).scalars())

        mascotas = []
        for i in range(PROPIETARIOS):
            base = i < PROPIETARIOS_BASE
            creado = _al_azar_entre(
                rnd,
                datetime.combine(desde - timedelta(days=200 if base else 0), time(8)),
                datetime.combine(desde if base else hoy, time(18)),
            )
            nombre, apellido = rnd.choice(NOMBRES), f"{rnd.choice(APELLIDOS)} {rnd.choice(APELLIDOS)}"
            id_propietario = c.execute(text("""
                INSERT INTO propietario (id_tipo_documento, documento, nombres, apellidos, telefono, email, fecha_creacion)
                VALUES (:cc, :doc, :n, :a, :tel, :email, :f) RETURNING id_propietario"""),
                {"cc": cc, "doc": f"{MARCA}{i + 1:05d}", "n": nombre, "a": apellido,
                 "tel": f"3{rnd.randint(100000000, 299999999)}",
                 "email": f"{nombre.lower()}.{apellido.split()[0].lower()}{i}@correo.com", "f": creado}).scalar_one()
            for _ in range(rnd.choice([1, 1, 1, 2, 2, 3])):
                especie = rnd.choice(["Perro", "Perro", "Gato"])
                id_mascota = c.execute(text("""
                    INSERT INTO mascota (id_propietario, nombre, especie, raza, sexo, fecha_nacimiento)
                    VALUES (:p, :n, :e, :r, :s, :fn) RETURNING id_mascota"""),
                    {"p": id_propietario, "n": rnd.choice(MASCOTAS), "e": especie,
                     "r": None if rnd.random() < 0.03 else rnd.choice(RAZAS[especie]),
                     "s": rnd.choice(["macho", "hembra"]),
                     "fn": None if rnd.random() < 0.025 else hoy - timedelta(days=rnd.randint(120, 4500))}).scalar_one()
                mascotas.append((id_mascota, creado))

        estados = dict(c.execute(text("SELECT nombre, id_estado_cita FROM estado_cita")).all())
        ultima_atencion: dict[int, datetime] = {}
        citas = historiales = 0
        dia = desde
        while dia <= hoy + timedelta(days=DIAS_ADELANTE):
            if dia.weekday() == 6:
                dia += timedelta(days=1)
                continue
            for orden, vet in enumerate(veterinarios):
                hora = datetime.combine(dia, time(8)) + timedelta(minutes=30 * rnd.randint(0, 2))
                cupos = rnd.randint(1, 3) if dia.weekday() == 5 else rnd.randint(4, 9 - orden % 3)
                for _ in range(cupos):
                    if hora.hour >= 18:
                        break
                    disponibles = [m for m, creado in mascotas if creado <= hora]
                    controles = [m for m in disponibles
                                 if m in ultima_atencion and 6 <= (hora - ultima_atencion[m]).days <= 28]
                    if not disponibles:
                        break
                    mascota = rnd.choice(controles) if controles and rnd.random() < 0.2 else rnd.choice(disponibles)
                    estado = _estado_de(rnd, hora, ahora)
                    id_cita = c.execute(text("""
                        INSERT INTO cita (id_mascota, id_veterinario, id_estado_cita, fecha_hora, motivo_consulta)
                        VALUES (:m, :v, :e, :f, :mot) RETURNING id_cita"""),
                        {"m": mascota, "v": vet, "e": estados[estado], "f": hora,
                         "mot": rnd.choice(MOTIVOS)}).scalar_one()
                    citas += 1
                    if estado == "completada":
                        _registrar_historial(c, rnd, id_cita, hora, ahora)
                        historiales += 1
                        ultima_atencion[mascota] = hora
                    hora += timedelta(minutes=rnd.choice([30, 45, 60, 60, 90]))
            dia += timedelta(days=1)
        return {"propietarios": PROPIETARIOS, "mascotas": len(mascotas), "citas": citas, "historiales": historiales}


def _usuarios_para_bitacora() -> list:
    with engine.connect() as c:
        return c.execute(text("SELECT id_usuario, email FROM usuario WHERE activo ORDER BY 1")).all()


def _dias_bitacora(rnd: random.Random, usuarios: list, desde, hasta, secuencia: int = 900) -> tuple[list, list]:
    """Jornadas de acceso de los días del rango [desde, hasta): quién entró cada día, con sus fallos y bloqueos.
    Devuelve las operaciones para actividad_diaria y los documentos de eventos_login."""
    actividad, eventos = [], []

    def evento(tipo: str, momento: datetime, id_usuario: int, email: str, **extra):
        nonlocal secuencia
        secuencia += 1
        eventos.append({"_id": f"{int(momento.timestamp() * 1000)}-{secuencia}", "tipo": tipo, "email": email,
                        "id_usuario": id_usuario, "fecha": momento.replace(microsecond=0), "demo": True, **extra})

    dia = desde
    while dia < hasta:
        probabilidad = {5: 0.5, 6: 0.08}.get(dia.weekday(), 0.86)
        presentes = []
        for id_usuario, email in usuarios:
            if rnd.random() >= probabilidad:
                continue
            presentes.append(id_usuario)
            entrada = datetime.combine(dia, time(7, 30)) + timedelta(minutes=rnd.randint(0, 70))
            if rnd.random() < 0.005:
                for k in range(5):
                    evento("login_fallido", entrada + timedelta(seconds=20 * k), id_usuario, email, motivo="credenciales")
                evento("bloqueo", entrada + timedelta(seconds=81), id_usuario, email)
                evento("login_bloqueado", entrada + timedelta(minutes=3), None, email)
                entrada += timedelta(minutes=16)
            elif rnd.random() < 0.08:
                evento("login_fallido", entrada - timedelta(seconds=40), id_usuario, email, motivo="credenciales")
            evento("login_ok", entrada, id_usuario, email, origen=rnd.choice(["postgres", "redis"]))
            evento("logout", datetime.combine(dia, time(17)) + timedelta(minutes=rnd.randint(0, 90)), id_usuario, email)
        if presentes:
            actividad.append(UpdateOne(
                {"_id": dia.isoformat()},
                {"$setOnInsert": {"fecha": datetime.combine(dia, time.min), "demo": True},
                 "$addToSet": {"usuarios": {"$each": presentes}}},
                upsert=True,
            ))
        dia += timedelta(days=1)
    return actividad, eventos


def _mongo(rnd: random.Random, ahora: datetime) -> dict:
    if mongo.eventos_login.find_one({"demo": True}):
        return {}
    hoy = ahora.date()
    actividad, eventos = _dias_bitacora(rnd, _usuarios_para_bitacora(), hoy - timedelta(days=DIAS_ATRAS), hoy)
    if actividad:
        mongo.actividad_diaria.bulk_write(actividad, ordered=False)
    if eventos:
        mongo.eventos_login.insert_many(eventos, ordered=False)
    return {"dias_actividad": len(actividad), "eventos_login": len(eventos)}


# ---------- Puesta al día (se puede repetir cuantas veces se quiera) ----------

def _momento_oficina(rnd: random.Random, inicio: datetime, fin: datetime) -> datetime:
    """Un instante de atención al público dentro del rango: día hábil, entre las 8 y las 18."""
    momento = _al_azar_entre(rnd, inicio, fin).replace(hour=rnd.randint(8, 17), minute=rnd.randint(0, 59), second=0)
    if momento.weekday() == 6:
        momento -= timedelta(days=1)
    if momento > fin:
        momento = fin - timedelta(minutes=rnd.randint(1, 600))
    return max(momento, inicio)


def _cerrar_vencidas(c, rnd: random.Random, ahora: datetime) -> dict:
    """Cierra las citas cuya hora ya pasó y siguen pendientes: casi todas quedan atendidas, con su historial
    fechado poco después de la consulta, y unas pocas canceladas. Es lo que mide ADM-07, VET-01 y VET-03."""
    estados = dict(c.execute(text("SELECT nombre, id_estado_cita FROM estado_cita")).all())
    vencidas = c.execute(text("""
        SELECT c.id_cita, c.fecha_hora
        FROM cita c JOIN estado_cita e USING (id_estado_cita)
        WHERE e.nombre = 'pendiente' AND c.fecha_hora < :ahora
        ORDER BY c.fecha_hora"""), {"ahora": ahora}).all()
    completadas = canceladas = 0
    for id_cita, hora in vencidas:
        cancelar = rnd.random() < CANCELADAS_AL_CERRAR
        c.execute(text("UPDATE cita SET id_estado_cita = :e WHERE id_cita = :c"),
                  {"e": estados["cancelada" if cancelar else "completada"], "c": id_cita})
        if cancelar:
            canceladas += 1
            continue
        _registrar_historial(c, rnd, id_cita, hora, ahora)
        completadas += 1
    return {"completadas": completadas, "canceladas": canceladas}


def _clientes_nuevos(c, rnd: random.Random, ahora: datetime) -> dict:
    """Completa hasta PROPIETARIOS_MES clientes nuevos por mes, desde el último mes que trae la demostración
    hasta el mes en curso, cada uno con sus mascotas. Es lo que miden ADM-10 y ADM-11."""
    ultimo = c.execute(text("SELECT max(fecha_creacion) FROM propietario WHERE documento LIKE :m"),
                       {"m": MARCA + "%"}).scalar()
    if ultimo is None:
        return {}
    cc = c.execute(text("SELECT id_tipo_documento FROM tipo_documento WHERE abreviacion = 'CC'")).scalar_one()
    consecutivo = (c.execute(text("SELECT max(CAST(substring(documento FROM 3) AS INTEGER)) FROM propietario "
                                  "WHERE documento ~ :p"), {"p": f"^{MARCA}[0-9]+$"}).scalar() or 0) + 1
    nuevos = mascotas = 0
    for p in periodos("mensual", ultimo.date(), ahora.date()):
        faltan = PROPIETARIOS_MES - c.execute(text(
            "SELECT count(*) FROM propietario WHERE fecha_creacion >= :i AND fecha_creacion < :f"),
            {"i": p.inicio, "f": p.fin}).scalar()
        for _ in range(max(faltan, 0)):
            creado = _momento_oficina(rnd, max(p.inicio, ultimo), min(p.fin, ahora))
            nombre, apellido = rnd.choice(NOMBRES), f"{rnd.choice(APELLIDOS)} {rnd.choice(APELLIDOS)}"
            id_propietario = c.execute(text("""
                INSERT INTO propietario (id_tipo_documento, documento, nombres, apellidos, telefono, email, fecha_creacion)
                VALUES (:cc, :doc, :n, :a, :tel, :email, :f) RETURNING id_propietario"""),
                {"cc": cc, "doc": f"{MARCA}{consecutivo:05d}", "n": nombre, "a": apellido,
                 "tel": f"3{rnd.randint(100000000, 299999999)}",
                 "email": f"{nombre.lower()}.{apellido.split()[0].lower()}{consecutivo}@correo.com",
                 "f": creado}).scalar_one()
            consecutivo += 1
            nuevos += 1
            for _ in range(rnd.choice([1, 1, 1, 2, 2, 3])):
                especie = rnd.choice(["Perro", "Perro", "Gato"])
                c.execute(text("""
                    INSERT INTO mascota (id_propietario, nombre, especie, raza, sexo, fecha_nacimiento)
                    VALUES (:p, :n, :e, :r, :s, :fn)"""),
                    {"p": id_propietario, "n": rnd.choice(MASCOTAS), "e": especie,
                     "r": None if rnd.random() < 0.03 else rnd.choice(RAZAS[especie]),
                     "s": rnd.choice(["macho", "hembra"]),
                     "fn": None if rnd.random() < 0.025 else ahora.date() - timedelta(days=rnd.randint(120, 4500))})
                mascotas += 1
    return {"propietarios": nuevos, "mascotas": mascotas}


def _extender_agenda(c, rnd: random.Random, ahora: datetime) -> dict:
    """Programa los días que todavía no tienen citas, hasta DIAS_ADELANTE días adelante. Una de cada cinco
    citas es un control de una mascota atendida hace poco, para que VET-08 (seguimiento) tenga de qué medir."""
    estados = dict(c.execute(text("SELECT nombre, id_estado_cita FROM estado_cita")).all())
    veterinarios = list(c.execute(text(
        "SELECT v.id_veterinario FROM veterinario v JOIN usuario u USING (id_usuario) WHERE u.activo ORDER BY 1"
    )).scalars())
    pacientes = c.execute(text("""
        SELECT m.id_mascota, p.fecha_creacion
        FROM mascota m JOIN propietario p USING (id_propietario)""")).all()
    ultima_atencion = dict(c.execute(text("""
        SELECT c.id_mascota, max(c.fecha_hora)
        FROM cita c JOIN estado_cita e USING (id_estado_cita)
        WHERE e.nombre = 'completada' GROUP BY c.id_mascota""")).all())
    ocupados = set(c.execute(text("SELECT DISTINCT fecha_hora::date FROM cita WHERE fecha_hora >= :d"),
                             {"d": ahora.date()}).scalars())
    citas = historiales = dias = 0
    dia = ahora.date()
    while dia <= ahora.date() + timedelta(days=DIAS_ADELANTE):
        if dia.weekday() == 6 or dia in ocupados:
            dia += timedelta(days=1)
            continue
        dias += 1
        for orden, vet in enumerate(veterinarios):
            hora = datetime.combine(dia, time(8)) + timedelta(minutes=30 * rnd.randint(0, 2))
            cupos = rnd.randint(1, 3) if dia.weekday() == 5 else rnd.randint(4, 9 - orden % 3)
            for _ in range(cupos):
                if hora.hour >= 18:
                    break
                disponibles = [m for m, creado in pacientes if creado <= hora]
                if not disponibles:
                    break
                controles = [m for m in disponibles
                             if m in ultima_atencion and 6 <= (hora - ultima_atencion[m]).days <= 28]
                mascota = rnd.choice(controles) if controles and rnd.random() < 0.2 else rnd.choice(disponibles)
                estado = _estado_de(rnd, hora, ahora)
                id_cita = c.execute(text("""
                    INSERT INTO cita (id_mascota, id_veterinario, id_estado_cita, fecha_hora, motivo_consulta)
                    VALUES (:m, :v, :e, :f, :mot) RETURNING id_cita"""),
                    {"m": mascota, "v": vet, "e": estados[estado], "f": hora,
                     "mot": rnd.choice(MOTIVOS)}).scalar_one()
                citas += 1
                if estado == "completada":
                    _registrar_historial(c, rnd, id_cita, hora, ahora)
                    historiales += 1
                    ultima_atencion[mascota] = hora
                hora += timedelta(minutes=rnd.choice([30, 45, 60, 60, 90]))
        dia += timedelta(days=1)
    return {"dias": dias, "citas": citas, "historiales": historiales}


def _bitacora_al_dia(rnd: random.Random, ahora: datetime) -> dict:
    """Agrega las jornadas de acceso de los días que quedaron sin bitácora, desde el último día cargado hasta
    ayer; el día de hoy lo escribe la plataforma de verdad. Es el numerador de ADM-01."""
    ultimo = mongo.eventos_login.find_one({"demo": True}, {"fecha": 1}, sort=[("fecha", -1)])
    if not ultimo:
        return {}
    desde, hoy = ultimo["fecha"].date() + timedelta(days=1), ahora.date()
    if desde >= hoy:
        return {"dias_actividad": 0, "eventos_login": 0}
    actividad, eventos = _dias_bitacora(rnd, _usuarios_para_bitacora(), desde, hoy, secuencia=90_000)
    if actividad:
        mongo.actividad_diaria.bulk_write(actividad, ordered=False)
    if eventos:
        mongo.eventos_login.bulk_write(
            [UpdateOne({"_id": e["_id"]}, {"$setOnInsert": e}, upsert=True) for e in eventos], ordered=False)
    return {"dias_actividad": len(actividad), "eventos_login": len(eventos)}


def al_dia(semilla: int | None = None) -> dict:
    """Pone la demostración al día hasta este momento. No borra nada y se puede repetir: cada ejecución solo
    hace lo que falta. Después hay que recalcular los KPIs (python -m etl.run, o reiniciar el API)."""
    ahora = datetime.now().replace(microsecond=0)
    rnd = random.Random(semilla if semilla is not None else int(ahora.timestamp()))
    with engine.begin() as c:
        resumen = {
            "citas_vencidas_cerradas": _cerrar_vencidas(c, rnd, ahora),
            "clientes_nuevos": _clientes_nuevos(c, rnd, ahora),
            "agenda_programada": _extender_agenda(c, rnd, ahora),
        }
    resumen["bitacora"] = _bitacora_al_dia(rnd, ahora)
    resumen["usuarios_alineados"] = alinear_historial()
    return resumen


def alinear_historial() -> int:
    """Los usuarios que operan en la demostración figuran activos desde el primer día de esos meses en
    usuario_estado; si no, los KPIs con historia real (ADM-01, ADM-02, ADM-09) los dejarían por fuera."""
    primero = mongo.eventos_login.find_one({"demo": True}, {"fecha": 1}, sort=[("fecha", 1)])
    if not primero:
        return 0
    inicio = datetime.combine(primero["fecha"].date(), time.min)
    ids = [i for i in mongo.eventos_login.distinct("id_usuario", {"demo": True}) if i is not None]
    with engine.begin() as c:
        return c.execute(text("""
            UPDATE usuario_estado e SET desde = :inicio
            WHERE e.id_usuario = ANY(:ids) AND e.activo AND e.desde > :inicio
              AND e.id_usuario_estado = (SELECT min(x.id_usuario_estado) FROM usuario_estado x
                                         WHERE x.id_usuario = e.id_usuario)"""), {"inicio": inicio, "ids": ids}).rowcount


def cargar(semilla: int = 2026) -> dict:
    ahora = datetime.now().replace(microsecond=0)
    rnd = random.Random(semilla)
    resumen = {"postgres": _postgres(rnd, ahora), "mongo": _mongo(rnd, ahora)}
    alinear_historial()
    return resumen


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Datos de demostración de DOG-ATO")
    parser.add_argument("--al-dia", action="store_true", dest="aldia",
                        help="pone la demostración al día en lugar de hacer la carga inicial")
    parser.add_argument("--semilla", type=int)
    args = parser.parse_args()
    if args.aldia:
        for paso, datos in al_dia(args.semilla).items():
            print(f"{paso}: {datos}")
    else:
        for destino, datos in cargar(args.semilla or 2026).items():
            print(f"{destino}: {datos or 'ya estaba cargado, no se agregó nada'}")

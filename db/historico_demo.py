"""Agrega a la BD de desarrollo seis meses de operación de demostración y la bitácora de accesos de esos meses
en MongoDB, para que el ETL y el dashboard tengan datos. Solo se puede ejecutar una vez por BD.

Uso: python -m db.historico_demo
Para volver a empezar: psql -U postgres -f db/DDL.sql (y borrar los documentos con demo: true en MongoDB).
"""
import random
from datetime import datetime, time, timedelta

from pymongo import UpdateOne
from sqlalchemy import text

from core.database import engine
from core.mongo_client import db as mongo

MARCA = "HD"
DIAS_ATRAS = 183
DIAS_ADELANTE = 14
PROPIETARIOS = 320
PROPIETARIOS_BASE = 260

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
                    if hora >= ahora:
                        estado = "pendiente"
                    else:
                        r = rnd.random()
                        reciente = (ahora - hora).days <= 14
                        estado = ("pendiente" if r < (0.03 if reciente else 0.003)
                                  else "cancelada" if r < 0.075 + (0.03 if reciente else 0.003)
                                  else "completada")
                    id_cita = c.execute(text("""
                        INSERT INTO cita (id_mascota, id_veterinario, id_estado_cita, fecha_hora, motivo_consulta)
                        VALUES (:m, :v, :e, :f, :mot) RETURNING id_cita"""),
                        {"m": mascota, "v": vet, "e": estados[estado], "f": hora,
                         "mot": rnd.choice(MOTIVOS)}).scalar_one()
                    citas += 1
                    if estado == "completada":
                        r = rnd.random()
                        demora = (timedelta(minutes=rnd.randint(15, 110)) if r < 0.88
                                  else timedelta(minutes=rnd.randint(150, 480)) if r < 0.96
                                  else timedelta(days=rnd.randint(1, 3)))
                        registro = min(hora + demora, ahora - timedelta(minutes=1))
                        c.execute(text("""
                            INSERT INTO historial_clinico (id_cita, fecha_registro, diagnostico, tratamiento, observaciones)
                            VALUES (:c, :f, :d, :t, :o)"""),
                            {"c": id_cita, "f": registro, "d": rnd.choice(DIAGNOSTICOS),
                             "t": None if rnd.random() < 0.02 else rnd.choice(TRATAMIENTOS),
                             "o": "Control en 15 días" if rnd.random() < 0.3 else None})
                        historiales += 1
                        ultima_atencion[mascota] = hora
                    hora += timedelta(minutes=rnd.choice([30, 45, 60, 60, 90]))
            dia += timedelta(days=1)
        return {"propietarios": PROPIETARIOS, "mascotas": len(mascotas), "citas": citas, "historiales": historiales}


def _mongo(rnd: random.Random, ahora: datetime) -> dict:
    if mongo.eventos_login.find_one({"demo": True}):
        return {}
    with engine.connect() as c:
        usuarios = c.execute(text("SELECT id_usuario, email FROM usuario WHERE activo ORDER BY 1")).all()
    hoy = ahora.date()
    actividad, eventos, secuencia = [], [], 900

    def evento(tipo: str, momento: datetime, id_usuario: int, email: str, **extra):
        nonlocal secuencia
        secuencia += 1
        eventos.append({"_id": f"{int(momento.timestamp() * 1000)}-{secuencia}", "tipo": tipo, "email": email,
                        "id_usuario": id_usuario, "fecha": momento.replace(microsecond=0), "demo": True, **extra})

    dia = hoy - timedelta(days=DIAS_ATRAS)
    while dia < hoy:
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
    if actividad:
        mongo.actividad_diaria.bulk_write(actividad, ordered=False)
    if eventos:
        mongo.eventos_login.insert_many(eventos, ordered=False)
    return {"dias_actividad": len(actividad), "eventos_login": len(eventos)}


def cargar(semilla: int = 2026) -> dict:
    ahora = datetime.now().replace(microsecond=0)
    rnd = random.Random(semilla)
    return {"postgres": _postgres(rnd, ahora), "mongo": _mongo(rnd, ahora)}


if __name__ == "__main__":
    resumen = cargar()
    for destino, datos in resumen.items():
        print(f"{destino}: {datos or 'ya estaba cargado, no se agregó nada'}")

from datetime import datetime

from pymongo import UpdateOne

from core import redis_client as rc
from core.redis_client import cliente

LOTE = 1000


def _evento(id_entrada: str, campos: dict) -> dict:
    doc = {
        "_id": id_entrada,
        "tipo": campos["tipo"],
        "email": campos.get("email", ""),
        "id_usuario": int(campos["id_usuario"]) if campos.get("id_usuario") else None,
        "fecha": datetime.fromisoformat(campos["fecha"]),
    }
    for extra in ("motivo", "origen"):
        if campos.get(extra):
            doc[extra] = campos[extra]
    return doc


def copiar_eventos(mongo) -> int:
    nuevos, desde = 0, "-"
    while True:
        entradas = cliente.xrange(rc.clave_bitacora_login(), min=desde, max="+", count=LOTE)
        if not entradas:
            return nuevos
        ops = [UpdateOne({"_id": i}, {"$setOnInsert": _evento(i, c)}, upsert=True) for i, c in entradas]
        nuevos += mongo.eventos_login.bulk_write(ops, ordered=False).upserted_count
        desde = f"({entradas[-1][0]}"


def copiar_actividad(mongo) -> int:
    ops = []
    for clave in cliente.scan_iter(rc.clave_actividad_patron()):
        dia = clave.rsplit(":", 1)[1]
        usuarios = sorted(int(u) for u in cliente.smembers(clave))
        ops.append(UpdateOne(
            {"_id": dia},
            {"$setOnInsert": {"fecha": datetime.fromisoformat(dia)}, "$addToSet": {"usuarios": {"$each": usuarios}}},
            upsert=True,
        ))
    if ops:
        mongo.actividad_diaria.bulk_write(ops, ordered=False)
    return len(ops)

"""Crea las colecciones de dogato_analitica con sus validadores e índices y carga el catálogo de KPIs.

Uso: python -m etl.inicializar
"""
from core.mongo_client import db
from etl.catalogo import KPIS
from etl.esquema import COLECCIONES


def inicializar() -> dict:
    existentes = set(db.list_collection_names())
    for nombre, definicion in COLECCIONES.items():
        validador = {"$jsonSchema": definicion["esquema"]}
        if nombre in existentes:
            db.command("collMod", nombre, validator=validador, validationLevel="strict", validationAction="error")
        else:
            db.create_collection(nombre, validator=validador, validationLevel="strict", validationAction="error")
        for claves, opciones in definicion["indices"]:
            db[nombre].create_index(claves, **opciones)

    for kpi in KPIS:
        db.kpi_catalogo.replace_one({"_id": kpi["_id"]}, kpi, upsert=True)
    codigos = [k["_id"] for k in KPIS]
    db.kpi_catalogo.update_many({"_id": {"$nin": codigos}}, {"$set": {"activo": False}})

    return {nombre: db[nombre].count_documents({}) for nombre in COLECCIONES}


if __name__ == "__main__":
    for nombre, total in inicializar().items():
        print(f"{nombre}: {total}")

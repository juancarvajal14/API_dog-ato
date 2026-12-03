"""Ejecuta el ETL de los KPIs y deja los resultados en MongoDB (kpi_resultados).

Uso:
  python -m etl.run                                  # desde hace 6 meses hasta hoy
  python -m etl.run --desde 2026-08-01 --hasta 2026-09-30 --kpi ADM-07 VET-02
"""
import argparse
import threading
from datetime import date, datetime

import redis
from pymongo import ReplaceOne
from sqlalchemy import text

from core.database import engine
from core.mongo_client import db
from etl import en_vivo, redis_a_mongo
from etl.kpis import KPIS, Contexto
from etl.periodos import periodo_de, periodos


_candado = threading.Lock()


def _cumple(valor, meta: dict):
    if valor is None:
        return None
    return valor >= meta["valor"] if meta["operador"] == ">=" else valor <= meta["valor"]


def _seis_meses_antes(dia: date) -> date:
    m = dia.month - 1 - 5
    return date(dia.year + m // 12, m % 12 + 1, 1)


def ejecutar(desde: date | None = None, hasta: date | None = None, codigos: list[str] | None = None,
             ahora: datetime | None = None, origen: str = "manual", motivo: list[str] | None = None) -> dict:
    en_vivo.asegurar_esquema()
    with _candado:
        return _ejecutar(desde, hasta, codigos, ahora, origen, motivo)


def _ejecutar(desde, hasta, codigos, ahora, origen, motivo) -> dict:
    ahora = ahora or datetime.now()
    hasta = hasta or ahora.date()
    desde = desde or _seis_meses_antes(hasta)
    ejecucion = {
        "inicio": datetime.now(), "fin": None, "estado": "en_curso", "origen": origen,
        "parametros": {"desde": desde.isoformat(), "hasta": hasta.isoformat(), "kpis": codigos or "todos"},
        "carga_redis": {}, "kpis": [], "errores": [],
    }
    if motivo:
        ejecucion["motivo"] = motivo
    ejecucion["_id"] = db.etl_ejecuciones.insert_one(ejecucion).inserted_id

    try:
        ejecucion["carga_redis"] = {
            "eventos_nuevos": redis_a_mongo.copiar_eventos(db),
            "dias_actividad": redis_a_mongo.copiar_actividad(db),
        }
    except redis.RedisError as e:
        ejecucion["errores"].append({"etapa": "redis", "error": str(e)})

    catalogo = {k["_id"]: k for k in db.kpi_catalogo.find({"activo": True})}
    with engine.connect() as pg:
        ctx = Contexto(pg, db, ahora)
        veterinarios = dict(pg.execute(text("""
            SELECT v.id_veterinario,
                   least(min(e.desde), (SELECT min(c.fecha_hora) FROM cita c WHERE c.id_veterinario = v.id_veterinario))
            FROM veterinario v JOIN usuario_estado e USING (id_usuario)
            GROUP BY v.id_veterinario ORDER BY 1""")).all())
        for kpi in KPIS:
            if kpi.codigo not in catalogo or (codigos and kpi.codigo not in codigos):
                continue
            definicion = catalogo[kpi.codigo]
            tipo = definicion["periodo"]
            lista = [periodo_de(tipo, ahora.date())] if kpi.foto else periodos(tipo, desde, hasta)
            try:
                ops = []
                for p in lista:
                    ambitos = [None] if definicion["ambito"] == "clinica" else [
                        v for v, alta in veterinarios.items() if alta < p.fin]
                    for vet in ambitos:
                        valor, numerador, denominador = kpi.transformar(kpi.extraer(ctx, p, vet))
                        clave = {
                            "codigo": kpi.codigo,
                            "periodo": {"tipo": tipo, "inicio": p.inicio, "fin": p.fin},
                            "ambito": {"tipo": definicion["ambito"], "id_veterinario": vet},
                        }
                        ops.append(ReplaceOne(
                            {"codigo": kpi.codigo, "periodo.tipo": tipo, "periodo.inicio": p.inicio,
                             "ambito.tipo": definicion["ambito"], "ambito.id_veterinario": vet},
                            {**clave, "valor": valor, "numerador": numerador, "denominador": denominador,
                             "meta": definicion["meta"], "cumple": _cumple(valor, definicion["meta"]),
                             "parcial": p.fin > ahora, "calculado_en": datetime.now(), "id_ejecucion": ejecucion["_id"]},
                            upsert=True,
                        ))
                if ops:
                    db.kpi_resultados.bulk_write(ops, ordered=False)
                db.kpi_resultados.delete_many({
                    "codigo": kpi.codigo, "periodo.tipo": tipo, "periodo.inicio": {"$in": [p.inicio for p in lista]},
                    "id_ejecucion": {"$ne": ejecucion["_id"]}})
                ejecucion["kpis"].append({"codigo": kpi.codigo, "resultados": len(ops)})
            except Exception as e:
                pg.rollback()
                ejecucion["errores"].append({"etapa": kpi.codigo, "error": str(e)})

    ejecucion["fin"] = datetime.now()
    ejecucion["estado"] = "con_errores" if ejecucion["errores"] else "ok"
    db.etl_ejecuciones.replace_one({"_id": ejecucion["_id"]}, ejecucion)
    return ejecucion


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ETL de KPIs de DOG-ATO")
    parser.add_argument("--desde", type=date.fromisoformat)
    parser.add_argument("--hasta", type=date.fromisoformat)
    parser.add_argument("--kpi", nargs="+", dest="codigos")
    args = parser.parse_args()
    r = ejecutar(args.desde, args.hasta, args.codigos)
    total = sum(k["resultados"] for k in r["kpis"])
    print(f"Ejecución {r['_id']}: {r['estado']} · {len(r['kpis'])} KPIs · {total} resultados · "
          f"{(r['fin'] - r['inicio']).total_seconds():.1f} s · Redis: {r['carga_redis']}")
    for error in r["errores"]:
        print(f"  ERROR {error['etapa']}: {error['error']}")

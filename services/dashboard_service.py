from datetime import date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from core.errors import ErrorNegocio
from core.mongo_client import db as mongo
from etl.run import ejecutar

MODULO = "ANA_DASHBOARD"
CAMPOS_DEFINICION = ("nombre", "rol", "ambito", "periodo", "meta", "descripcion", "formula", "fuentes")
CAMPOS_PUNTO = {"_id": 0, "periodo": 1, "valor": 1, "numerador": 1, "denominador": 1, "cumple": 1, "parcial": 1}
EJECUCION_MAXIMA = timedelta(minutes=10)


class Alcance:
    """Qué KPIs y de qué veterinarios puede ver la sesión.

    Cada usuario ve los KPIs del catálogo asociados a sus roles. Quien puede consultar el directorio de
    veterinarios (SEG_VETERINARIOS · LEER) ve además el desempeño de cualquiera de ellos; el resto solo el propio.
    """

    def __init__(self, db: Session, sesion: dict):
        self.db = db
        self.roles = set(sesion["usuario"]["roles"])
        self.puede_ver_todos = "LEER" in sesion["permisos"].get("SEG_VETERINARIOS", [])
        self.puede_actualizar = "ACTUALIZAR" in sesion["permisos"].get(MODULO, [])
        self.propio = db.execute(
            text("SELECT id_veterinario FROM veterinario WHERE id_usuario = :u"),
            {"u": sesion["usuario"]["id_usuario"]},
        ).scalar()

    def catalogo(self) -> list[dict]:
        visibles = []
        for k in mongo.kpi_catalogo.find({"activo": True}).sort("_id", 1):
            if k["rol"] in self.roles or (k["ambito"] == "veterinario" and self.puede_ver_todos):
                visibles.append(k)
        return visibles

    def kpi(self, codigo: str) -> dict:
        for k in self.catalogo():
            if k["_id"] == codigo.upper():
                return k
        raise ErrorNegocio(404, "KPI no encontrado")

    def veterinario(self, solicitado: int | None) -> int | None:
        if self.puede_ver_todos:
            return solicitado
        if solicitado is not None and solicitado != self.propio:
            raise ErrorNegocio(403, "Solo puedes consultar tus propios indicadores")
        return self.propio


def _definicion(k: dict) -> dict:
    return {"codigo": k["_id"], **{c: k.get(c) for c in CAMPOS_DEFINICION}}


def _punto(r: dict) -> dict:
    return {"inicio": r["periodo"]["inicio"], "fin": r["periodo"]["fin"], "valor": r.get("valor"),
            "numerador": r.get("numerador"), "denominador": r.get("denominador"),
            "cumple": r.get("cumple"), "parcial": r.get("parcial", False)}


def _tendencia(actual: dict | None, anterior: dict | None, meta: dict):
    if not actual or not anterior or actual["valor"] is None or anterior["valor"] is None:
        return None, None
    variacion = round(actual["valor"] - anterior["valor"], 2)
    if variacion == 0:
        return variacion, "igual"
    mejora = variacion > 0 if meta["operador"] == ">=" else variacion < 0
    return variacion, "mejora" if mejora else "empeora"


def _veterinarios(db: Session, ids: list[int] | None = None) -> dict[int, dict]:
    filas = db.execute(text("""
        SELECT v.id_veterinario AS id, u.nombres || ' ' || u.apellidos AS nombre, u.activo
        FROM veterinario v JOIN usuario u ON u.id_usuario = v.id_usuario
        WHERE CAST(:ids AS INTEGER[]) IS NULL OR v.id_veterinario = ANY (CAST(:ids AS INTEGER[]))
        ORDER BY u.apellidos, u.nombres"""), {"ids": ids}).mappings()
    return {f["id"]: dict(f) for f in filas}


def _referencia_veterinario(db: Session, id_veterinario: int | None) -> dict | None:
    if id_veterinario is None:
        return None
    datos = _veterinarios(db, [id_veterinario]).get(id_veterinario)
    if datos is None:
        raise ErrorNegocio(404, "Veterinario no encontrado")
    return datos


def _ejecucion(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    return {"id": str(doc["_id"]), "inicio": doc["inicio"], "fin": doc.get("fin"), "estado": doc["estado"],
            "origen": doc.get("origen"), "kpis": len(doc.get("kpis", [])),
            "resultados": sum(k.get("resultados", 0) for k in doc.get("kpis", [])),
            "errores": doc.get("errores", [])}


def resumen(db: Session, sesion: dict, veterinario_id: int | None) -> dict:
    alcance = Alcance(db, sesion)
    vet = alcance.veterinario(veterinario_id)
    referencia = _referencia_veterinario(db, vet)
    catalogo = [k for k in alcance.catalogo() if k["ambito"] == "clinica" or vet is not None]

    filtros = []
    clinica = [k["_id"] for k in catalogo if k["ambito"] == "clinica"]
    por_vet = [k["_id"] for k in catalogo if k["ambito"] == "veterinario"]
    if clinica:
        filtros.append({"codigo": {"$in": clinica}, "ambito.tipo": "clinica"})
    if por_vet:
        filtros.append({"codigo": {"$in": por_vet}, "ambito.tipo": "veterinario", "ambito.id_veterinario": vet})
    ultimos = {}
    if filtros:
        ultimos = {g["_id"]: g["puntos"] for g in mongo.kpi_resultados.aggregate([
            {"$match": {"$or": filtros, "periodo.inicio": {"$lte": datetime.now()}}},
            {"$group": {"_id": "$codigo", "puntos": {"$topN": {
                "n": 2, "sortBy": {"periodo.inicio": -1}, "output": "$$ROOT"}}}},
        ])}

    kpis = []
    for k in catalogo:
        puntos = [_punto(r) for r in ultimos.get(k["_id"], [])]
        actual = puntos[0] if puntos else None
        anterior = puntos[1] if len(puntos) > 1 else None
        variacion, tendencia = _tendencia(actual, anterior, k["meta"])
        kpis.append({**_definicion(k), "actual": actual, "anterior": anterior,
                     "variacion": variacion, "tendencia": tendencia})

    medidos = [k for k in kpis if k["actual"] and k["actual"]["valor"] is not None]
    cumplen = sum(1 for k in medidos if k["actual"]["cumple"])
    return {
        "veterinario": referencia,
        "puede_ver_todos": alcance.puede_ver_todos,
        "puede_actualizar": alcance.puede_actualizar,
        "ultima_ejecucion": _ejecucion(mongo.etl_ejecuciones.find_one({"estado": {"$ne": "en_curso"}},
                                                                       sort=[("inicio", -1)])),
        "totales": {
            "kpis": len(kpis), "medidos": len(medidos), "cumplen": cumplen,
            "no_cumplen": len(medidos) - cumplen, "sin_datos": len(kpis) - len(medidos),
            "porcentaje_cumplimiento": round(cumplen * 100 / len(medidos), 1) if medidos else None,
        },
        "kpis": kpis,
    }


def serie(db: Session, sesion: dict, codigo: str, veterinario_id: int | None, desde: date | None,
          hasta: date | None, limite: int) -> dict:
    alcance = Alcance(db, sesion)
    k = alcance.kpi(codigo)
    vet = alcance.veterinario(veterinario_id) if k["ambito"] == "veterinario" else None
    if k["ambito"] == "veterinario" and vet is None:
        raise ErrorNegocio(422, "Indica el veterinario para consultar este KPI")
    referencia = _referencia_veterinario(db, vet)

    rango = {"$lte": datetime.combine(hasta, datetime.min.time()) if hasta else datetime.now()}
    if desde:
        rango["$gte"] = datetime.combine(desde, datetime.min.time())
    filtro = {"codigo": k["_id"], "ambito.tipo": k["ambito"], "ambito.id_veterinario": vet, "periodo.inicio": rango}
    puntos = [_punto(r) for r in mongo.kpi_resultados.find(filtro, CAMPOS_PUNTO)
              .sort("periodo.inicio", -1).limit(limite)]
    return {"kpi": _definicion(k), "veterinario": referencia, "puntos": puntos[::-1]}


def comparativo(db: Session, sesion: dict, codigo: str, inicio: date | None) -> dict:
    alcance = Alcance(db, sesion)
    if not alcance.puede_ver_todos:
        raise ErrorNegocio(403, "No tienes permiso para comparar veterinarios")
    k = alcance.kpi(codigo)
    if k["ambito"] != "veterinario":
        raise ErrorNegocio(422, "Este KPI es de la clínica, no se mide por veterinario")

    filtro = {"codigo": k["_id"], "ambito.tipo": "veterinario"}
    if inicio:
        filtro["periodo.inicio"] = datetime.combine(inicio, datetime.min.time())
    else:
        filtro["periodo.inicio"] = {"$lte": datetime.now()}
    ultimo = mongo.kpi_resultados.find_one(filtro, CAMPOS_PUNTO, sort=[("periodo.inicio", -1)])
    resultados = {}
    if ultimo:
        resultados = {r["ambito"]["id_veterinario"]: r for r in mongo.kpi_resultados.find(
            {"codigo": k["_id"], "ambito.tipo": "veterinario", "periodo.inicio": ultimo["periodo"]["inicio"]})}

    filas = []
    for id_vet, datos in _veterinarios(db).items():
        r = resultados.get(id_vet, {})
        filas.append({**datos, "valor": r.get("valor"), "numerador": r.get("numerador"),
                      "denominador": r.get("denominador"), "cumple": r.get("cumple")})
    return {
        "kpi": _definicion(k),
        "inicio": ultimo["periodo"]["inicio"] if ultimo else None,
        "fin": ultimo["periodo"]["fin"] if ultimo else None,
        "parcial": bool(ultimo and ultimo.get("parcial")),
        "veterinarios": filas,
    }


def catalogo(db: Session, sesion: dict) -> list[dict]:
    return [_definicion(k) for k in Alcance(db, sesion).catalogo()]


def ejecuciones(limite: int) -> list[dict]:
    return [_ejecucion(d) for d in mongo.etl_ejecuciones.find().sort("inicio", -1).limit(limite)]


def actualizar() -> dict:
    en_curso = mongo.etl_ejecuciones.find_one(
        {"estado": "en_curso", "origen": {"$ne": "en_vivo"}, "inicio": {"$gte": datetime.now() - EJECUCION_MAXIMA}})
    if en_curso:
        raise ErrorNegocio(409, "Ya hay un cálculo de KPIs en curso, espera a que termine")
    return _ejecucion(ejecutar(origen="plataforma"))

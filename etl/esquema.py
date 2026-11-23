from pymongo import ASCENDING, DESCENDING

TEXTO = {"bsonType": "string"}
FECHA = {"bsonType": "date"}
NUMERO = {"bsonType": ["int", "long", "double", "decimal"]}
NUMERO_O_NULO = {"bsonType": ["int", "long", "double", "decimal", "null"]}
PERIODOS = ["diario", "semanal", "mensual", "trimestral"]
AMBITOS = ["clinica", "veterinario"]
EVENTOS = ["login_ok", "login_fallido", "bloqueo", "login_bloqueado", "logout"]


def _objeto(requeridos, propiedades):
    return {"bsonType": "object", "required": requeridos, "properties": propiedades}


META = _objeto(
    ["operador", "valor", "unidad"],
    {"operador": {"enum": [">=", "<="]}, "valor": NUMERO, "unidad": TEXTO, "texto": TEXTO},
)

COLECCIONES = {
    "kpi_catalogo": {
        "esquema": _objeto(
            ["_id", "nombre", "rol", "ambito", "periodo", "meta", "formula", "version", "activo"],
            {
                "_id": {"bsonType": "string", "pattern": "^[A-Z]{3}-[0-9]{2}$"},
                "nombre": TEXTO,
                "rol": TEXTO,
                "ambito": {"enum": AMBITOS},
                "periodo": {"enum": PERIODOS},
                "meta": META,
                "descripcion": TEXTO,
                "formula": TEXTO,
                "fuentes": TEXTO,
                "version": {"bsonType": "int"},
                "activo": {"bsonType": "bool"},
            },
        ),
        "indices": [([("rol", ASCENDING)], {})],
    },
    "kpi_resultados": {
        "esquema": _objeto(
            ["codigo", "periodo", "ambito", "valor", "meta", "cumple", "calculado_en", "id_ejecucion"],
            {
                "codigo": TEXTO,
                "periodo": _objeto(
                    ["tipo", "inicio", "fin"], {"tipo": {"enum": PERIODOS}, "inicio": FECHA, "fin": FECHA}
                ),
                "ambito": _objeto(
                    ["tipo", "id_veterinario"],
                    {"tipo": {"enum": AMBITOS}, "id_veterinario": {"bsonType": ["int", "null"]}},
                ),
                "valor": NUMERO_O_NULO,
                "numerador": NUMERO_O_NULO,
                "denominador": NUMERO_O_NULO,
                "meta": META,
                "cumple": {"bsonType": ["bool", "null"]},
                "calculado_en": FECHA,
                "id_ejecucion": {"bsonType": "objectId"},
            },
        ),
        "indices": [
            (
                [("codigo", ASCENDING), ("periodo.tipo", ASCENDING), ("periodo.inicio", ASCENDING),
                 ("ambito.tipo", ASCENDING), ("ambito.id_veterinario", ASCENDING)],
                {"unique": True, "name": "uq_resultado"},
            ),
            ([("periodo.inicio", DESCENDING)], {}),
        ],
    },
    "eventos_login": {
        "esquema": _objeto(
            ["_id", "tipo", "email", "id_usuario", "fecha"],
            {
                "_id": {"bsonType": "string", "pattern": "^[0-9]+-[0-9]+$"},
                "tipo": {"enum": EVENTOS},
                "email": TEXTO,
                "id_usuario": {"bsonType": ["int", "null"]},
                "fecha": FECHA,
                "motivo": TEXTO,
                "origen": TEXTO,
            },
        ),
        "indices": [([("fecha", ASCENDING)], {}), ([("tipo", ASCENDING), ("fecha", ASCENDING)], {})],
    },
    "actividad_diaria": {
        "esquema": _objeto(
            ["_id", "fecha", "usuarios"],
            {
                "_id": {"bsonType": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
                "fecha": FECHA,
                "usuarios": {"bsonType": "array", "items": {"bsonType": "int"}},
            },
        ),
        "indices": [([("fecha", ASCENDING)], {})],
    },
    "etl_ejecuciones": {
        "esquema": _objeto(
            ["inicio", "estado"],
            {
                "inicio": FECHA,
                "fin": {"bsonType": ["date", "null"]},
                "estado": {"enum": ["en_curso", "ok", "con_errores"]},
                "origen": TEXTO,
                "kpis": {"bsonType": "array"},
                "errores": {"bsonType": "array"},
            },
        ),
        "indices": [([("inicio", DESCENDING)], {})],
    },
}

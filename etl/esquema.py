"""Colecciones de dogato_analitica: validación ($jsonSchema) e índices.

Cada colección y cada campo llevan "title" y "description": MongoDB no los usa para validar, pero quedan guardados
en la base y se leen en Compass (pestaña Validation) o con db.getCollectionInfos(), como documentación de los datos.
"""
from pymongo import ASCENDING, DESCENDING

PERIODOS = ["diario", "semanal", "mensual", "trimestral"]
AMBITOS = ["clinica", "veterinario"]
EVENTOS = ["login_ok", "login_fallido", "bloqueo", "login_bloqueado", "logout"]


def campo(descripcion: str, **regla) -> dict:
    return {**regla, "description": descripcion}


def texto(descripcion: str, **regla) -> dict:
    return campo(descripcion, bsonType="string", **regla)


def fecha(descripcion: str) -> dict:
    return campo(descripcion, bsonType="date")


def numero(descripcion: str, nulo: bool = False) -> dict:
    tipos = ["int", "long", "double", "decimal"] + (["null"] if nulo else [])
    return campo(descripcion, bsonType=tipos)


def objeto(descripcion: str, requeridos: list[str], propiedades: dict, titulo: str | None = None) -> dict:
    esquema = {"bsonType": "object", "required": requeridos, "properties": propiedades, "description": descripcion}
    if titulo:
        esquema["title"] = titulo
    return esquema


def meta(descripcion: str) -> dict:
    return objeto(descripcion, ["operador", "valor", "unidad"], {
        "operador": campo("Cómo se compara el valor con la meta: >= (debe ser mayor o igual) o <= (debe ser menor o igual)",
                          enum=[">=", "<="]),
        "valor": numero("Número objetivo"),
        "unidad": texto("Unidad del valor: %, usuarios, citas/día, propietarios..."),
        "texto": texto("La meta escrita para mostrar en pantalla, por ejemplo «≥ 80 %»"),
    })


COLECCIONES = {
    "kpi_catalogo": {
        "esquema": objeto(
            "Un documento por KPI (19). Define qué se mide, para quién, cada cuánto y con qué meta. "
            "El ETL lo lee para calcular y el dashboard para mostrar nombres y fórmulas.",
            ["_id", "nombre", "rol", "ambito", "periodo", "meta", "formula", "version", "activo"],
            {
                "_id": texto("Código del KPI: ADM-01 a ADM-11 (Administrador) y VET-01 a VET-08 (Veterinario). "
                             "Es el mismo valor que kpi_resultados.codigo", pattern="^[A-Z]{3}-[0-9]{2}$"),
                "nombre": texto("Nombre del indicador que se ve en el dashboard"),
                "rol": texto("Rol que ve este KPI en el dashboard: Administrador o Veterinario"),
                "ambito": campo("clinica: un resultado para toda la clínica. veterinario: un resultado por cada veterinario",
                                enum=AMBITOS),
                "periodo": campo("Cada cuánto se mide: diario, semanal, mensual o trimestral", enum=PERIODOS),
                "meta": meta("Meta del KPI"),
                "descripcion": texto("Para qué sirve el KPI"),
                "formula": texto("Cómo se calcula, en palabras"),
                "fuentes": texto("De dónde salen los datos: tablas de PostgreSQL o llaves de Redis"),
                "version": campo("Versión de la definición; sube cuando cambia la fórmula", bsonType="int"),
                "activo": campo("false si el KPI se retiró; el ETL solo calcula los activos", bsonType="bool"),
            },
            titulo="Catálogo de KPIs",
        ),
        "indices": [([("rol", ASCENDING)], {})],
    },
    "kpi_resultados": {
        "esquema": objeto(
            "Un documento por cada KPI, periodo y (en los KPIs de veterinario) cada veterinario. Lo escribe el ETL "
            "y lo lee el dashboard. El nombre del KPI no se repite aquí: está en kpi_catalogo con el mismo código.",
            ["codigo", "periodo", "ambito", "valor", "meta", "cumple", "calculado_en", "id_ejecucion"],
            {
                "codigo": texto("Código del KPI; su nombre, fórmula y meta están en kpi_catalogo._id"),
                "periodo": objeto("Periodo que se midió", ["tipo", "inicio", "fin"], {
                    "tipo": campo("diario, semanal, mensual o trimestral (el mismo del catálogo)", enum=PERIODOS),
                    "inicio": fecha("Primer instante del periodo"),
                    "fin": fecha("Instante en que termina el periodo (no incluido)"),
                }),
                "ambito": objeto("De quién es el resultado", ["tipo", "id_veterinario"], {
                    "tipo": campo("clinica o veterinario", enum=AMBITOS),
                    "id_veterinario": campo("id_veterinario de PostgreSQL; null si el resultado es de toda la clínica",
                                            bsonType=["int", "null"]),
                }),
                "valor": numero("Resultado del KPI: porcentaje, conteo o razón según el KPI. null = sin datos en el periodo",
                                nulo=True),
                "numerador": numero("Parte de arriba de la fórmula (lo que se cuenta). En ADM-09 es la desviación estándar. "
                                    "null en los KPIs que son un conteo", nulo=True),
                "denominador": numero("Parte de abajo de la fórmula (el total). En ADM-09 es el promedio. "
                                      "null en los KPIs que son un conteo", nulo=True),
                "meta": meta("Meta vigente cuando se calculó (copiada del catálogo)"),
                "cumple": campo("true si el valor alcanza la meta, false si no, null si no hay datos",
                                bsonType=["bool", "null"]),
                "parcial": campo("true si el periodo todavía no termina: el valor puede cambiar", bsonType="bool"),
                "calculado_en": fecha("Fecha y hora del último cálculo de este resultado"),
                "id_ejecucion": campo("_id de la ejecución (etl_ejecuciones) que lo calculó", bsonType="objectId"),
            },
            titulo="Resultados de los KPIs",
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
        "esquema": objeto(
            "Bitácora de accesos: un documento por cada inicio de sesión, intento fallido, bloqueo o cierre. "
            "El API la escribe en Redis (Stream dogato:bitacora:login) y el ETL la copia aquí. La usa ADM-02.",
            ["_id", "tipo", "email", "id_usuario", "fecha"],
            {
                "_id": texto("Identificador del evento en el Stream de Redis (milisegundos-secuencia); "
                             "evita copiar el mismo evento dos veces", pattern="^[0-9]+-[0-9]+$"),
                "tipo": campo("login_ok, login_fallido, bloqueo (al quinto fallo), login_bloqueado (intento con la cuenta "
                              "bloqueada) o logout", enum=EVENTOS),
                "email": texto("Correo con el que se intentó entrar"),
                "id_usuario": campo("id_usuario de PostgreSQL; null si el correo no existe", bsonType=["int", "null"]),
                "fecha": fecha("Fecha y hora del evento"),
                "motivo": texto("Solo en login_fallido: credenciales (clave equivocada) o inactivo (cuenta desactivada)"),
                "origen": texto("Solo en login_ok: postgres o redis, según de dónde salió la credencial"),
                "demo": campo("true en los eventos inventados por la historia de demostración", bsonType="bool"),
            },
            titulo="Bitácora de accesos",
        ),
        "indices": [([("fecha", ASCENDING)], {}), ([("tipo", ASCENDING), ("fecha", ASCENDING)], {})],
    },
    "actividad_diaria": {
        "esquema": objeto(
            "Un documento por día con los usuarios que usaron la plataforma. El API lo escribe en Redis "
            "(dogato:actividad:<fecha>) y el ETL lo copia aquí. Es el numerador de ADM-01.",
            ["_id", "fecha", "usuarios"],
            {
                "_id": texto("Día en formato AAAA-MM-DD", pattern="^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
                "fecha": fecha("El mismo día como fecha, a las 00:00"),
                "usuarios": campo("id_usuario de quienes iniciaron sesión o usaron la plataforma ese día",
                                  bsonType="array", items={"bsonType": "int"}),
                "demo": campo("true si el día viene de la historia de demostración", bsonType="bool"),
            },
            titulo="Actividad diaria",
        ),
        "indices": [([("fecha", ASCENDING)], {})],
    },
    "etl_ejecuciones": {
        "esquema": objeto(
            "Un documento por cada cálculo de KPIs: cuándo empezó y terminó, quién lo pidió, por qué, "
            "qué calculó y si hubo errores.",
            ["inicio", "estado"],
            {
                "inicio": fecha("Cuándo empezó el cálculo"),
                "fin": campo("Cuándo terminó; null mientras sigue en curso", bsonType=["date", "null"]),
                "estado": campo("en_curso, ok o con_errores", enum=["en_curso", "ok", "con_errores"]),
                "origen": texto("Quién lo pidió: en_vivo (un cambio en los datos), plataforma (botón Actualizar KPIs) "
                                "o manual (python -m etl.run)"),
                "motivo": campo("Solo en en_vivo: qué cambió (tablas de PostgreSQL, bitacora de Redis o inicio del API)",
                                bsonType="array"),
                "parametros": campo("Rango de fechas (desde, hasta) y KPIs que se pidieron calcular", bsonType="object"),
                "carga_redis": campo("Eventos de acceso y días de actividad copiados de Redis en esta ejecución",
                                     bsonType="object"),
                "kpis": campo("Cuántos resultados guardó cada KPI", bsonType="array"),
                "errores": campo("Errores por etapa; vacío si todo salió bien", bsonType="array"),
            },
            titulo="Ejecuciones del ETL",
        ),
        "indices": [([("inicio", DESCENDING)], {})],
    },
}

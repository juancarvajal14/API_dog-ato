from dataclasses import dataclass, field
from datetime import datetime
from statistics import mean, pstdev
from typing import Callable

from sqlalchemy import text

from etl.periodos import Periodo


@dataclass
class Contexto:
    pg: object
    mongo: object
    ahora: datetime
    _cache: dict = field(default_factory=dict)

    def fila(self, sql: str, **parametros) -> dict:
        return dict(self.pg.execute(text(sql), {"ahora": self.ahora, **parametros}).one()._mapping)

    def corte(self, p: Periodo) -> datetime:
        """Momento en que se mide el estado de los usuarios: el fin del periodo, o ahora si el periodo está en curso."""
        return min(p.fin, self.ahora)

    def usuarios_activos(self, momento: datetime) -> set[int]:
        clave = ("activos", momento)
        if clave not in self._cache:
            filas = self.pg.execute(text("SELECT id_usuario FROM fn_usuarios_activos_en(:m)"), {"m": momento}).scalars()
            self._cache[clave] = set(filas)
        return self._cache[clave]

    def primera_fecha(self, coleccion: str) -> datetime | None:
        if coleccion not in self._cache:
            doc = self.mongo[coleccion].find_one(sort=[("fecha", 1)], projection={"fecha": 1})
            self._cache[coleccion] = doc["fecha"] if doc else None
        return self._cache[coleccion]


@dataclass
class Kpi:
    codigo: str
    extraer: Callable[[Contexto, Periodo, int | None], dict]
    transformar: Callable[[dict], tuple]
    foto: bool = False


def porcentaje(d: dict) -> tuple:
    n, t = d["numerador"], d["denominador"]
    return (round(100 * n / t, 1) if t else None), n, t


def razon(d: dict) -> tuple:
    n, t = d["numerador"], d["denominador"]
    return (round(n / t, 2) if t else None), n, t


def conteo(d: dict) -> tuple:
    return d["valor"], None, None


def dispersion(d: dict) -> tuple:
    cargas = d["cargas"]
    if not cargas or mean(cargas) == 0:
        return None, None, None
    desviacion, promedio = pstdev(cargas), mean(cargas)
    return round(100 * desviacion / promedio, 1), round(desviacion, 2), round(promedio, 2)


def _periodo(p: Periodo) -> dict:
    return {"inicio": p.inicio, "fin": p.fin}


# ---------- Administrador ----------

def usuarios_conectados(ctx: Contexto, p: Periodo, _) -> dict:
    activos = ctx.usuarios_activos(ctx.corte(p))
    primera = ctx.primera_fecha("actividad_diaria")
    if primera is None or p.fin <= primera:
        return {"numerador": None, "denominador": None}
    doc = ctx.mongo.actividad_diaria.find_one({"fecha": {"$gte": p.inicio, "$lt": p.fin}}) or {"usuarios": []}
    return {"numerador": len(activos & set(doc["usuarios"])), "denominador": len(activos)}


def cuentas_bloqueadas(ctx: Contexto, p: Periodo, _) -> dict:
    activos = ctx.usuarios_activos(ctx.corte(p))
    primera = ctx.primera_fecha("eventos_login")
    if primera is None or p.fin <= primera:
        return {"numerador": None, "denominador": None}
    bloqueados = ctx.mongo.eventos_login.distinct(
        "id_usuario", {"tipo": "bloqueo", "id_usuario": {"$ne": None}, "fecha": {"$gte": p.inicio, "$lt": p.fin}}
    )
    return {"numerador": len(activos & set(bloqueados)), "denominador": len(activos)}


def vigencia_directorio(ctx: Contexto, p: Periodo, _) -> dict:
    return ctx.fila("SELECT count(*) FILTER (WHERE activo) AS numerador, count(*) AS denominador FROM usuario")


def usuarios_administradores(ctx: Contexto, p: Periodo, _) -> dict:
    return ctx.fila("""
        SELECT count(DISTINCT u.id_usuario) AS valor
        FROM usuario u
        JOIN usuario_perfil up USING (id_usuario)
        JOIN perfil p USING (id_perfil)
        JOIN rol r USING (id_rol)
        WHERE u.activo AND r.nombre = 'Administrador'""")


def cobertura_modulos(ctx: Contexto, p: Periodo, _) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE EXISTS (SELECT 1 FROM perfil_modulo_permiso pmp
                                              WHERE pmp.id_modulo = m.id_modulo)) AS numerador,
               count(*) AS denominador
        FROM modulo m
        WHERE m.activo AND m.ruta IS NOT NULL""")


def perfiles_sin_usuarios(ctx: Contexto, p: Periodo, _) -> dict:
    return ctx.fila("""
        SELECT count(*) AS valor
        FROM perfil p
        WHERE p.activo AND NOT EXISTS (SELECT 1 FROM usuario_perfil up WHERE up.id_perfil = p.id_perfil)""")


def cumplimiento_agenda(ctx: Contexto, p: Periodo, _) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE e.nombre = 'completada') AS numerador, count(*) AS denominador
        FROM cita c JOIN estado_cita e USING (id_estado_cita)
        WHERE c.fecha_hora >= :inicio AND c.fecha_hora < least(:fin, :ahora)""", **_periodo(p))


def cancelacion_citas(ctx: Contexto, p: Periodo, _) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE e.nombre = 'cancelada') AS numerador, count(*) AS denominador
        FROM cita c JOIN estado_cita e USING (id_estado_cita)
        WHERE c.fecha_hora >= :inicio AND c.fecha_hora < :fin""", **_periodo(p))


def carga_veterinarios(ctx: Contexto, p: Periodo, _) -> dict:
    filas = ctx.pg.execute(text("""
        SELECT count(c.id_cita) AS n
        FROM veterinario v
        LEFT JOIN cita c ON c.id_veterinario = v.id_veterinario
                        AND c.fecha_hora >= :inicio AND c.fecha_hora < :fin
        WHERE v.id_usuario IN (SELECT id_usuario FROM fn_usuarios_activos_en(:corte))
        GROUP BY v.id_veterinario"""), {**_periodo(p), "corte": ctx.corte(p)}).scalars()
    return {"cargas": list(filas)}


def crecimiento_clientes(ctx: Contexto, p: Periodo, _) -> dict:
    return ctx.fila("""
        SELECT count(*) AS valor FROM propietario
        WHERE fecha_creacion >= :inicio AND fecha_creacion < :fin""", **_periodo(p))


def densidad_pacientes(ctx: Contexto, p: Periodo, _) -> dict:
    return ctx.fila("SELECT (SELECT count(*) FROM mascota) AS numerador, (SELECT count(*) FROM propietario) AS denominador")


# ---------- Veterinario ----------

def agenda_diaria(ctx: Contexto, p: Periodo, vet: int) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE e.nombre = 'completada') AS numerador, count(*) AS denominador
        FROM cita c JOIN estado_cita e USING (id_estado_cita)
        WHERE c.id_veterinario = :vet
          AND c.fecha_hora >= :inicio AND c.fecha_hora < least(:fin, :ahora)""", vet=vet, **_periodo(p))


def productividad(ctx: Contexto, p: Periodo, vet: int) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE e.nombre = 'completada') AS numerador,
               count(DISTINCT c.fecha_hora::date) AS denominador
        FROM cita c JOIN estado_cita e USING (id_estado_cita)
        WHERE c.id_veterinario = :vet
          AND c.fecha_hora >= :inicio AND c.fecha_hora < least(:fin, :ahora)""", vet=vet, **_periodo(p))


def pendientes_vencidas(ctx: Contexto, p: Periodo, vet: int) -> dict:
    return ctx.fila("""
        SELECT count(*) AS valor
        FROM cita c JOIN estado_cita e USING (id_estado_cita)
        WHERE e.nombre = 'pendiente' AND c.fecha_hora < :ahora AND c.id_veterinario = :vet""", vet=vet)


def cancelacion_propia(ctx: Contexto, p: Periodo, vet: int) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE e.nombre = 'cancelada') AS numerador, count(*) AS denominador
        FROM cita c JOIN estado_cita e USING (id_estado_cita)
        WHERE c.id_veterinario = :vet AND c.fecha_hora >= :inicio AND c.fecha_hora < :fin""", vet=vet, **_periodo(p))


def oportunidad_registro(ctx: Contexto, p: Periodo, vet: int) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE h.fecha_registro >= c.fecha_hora
                                  AND h.fecha_registro - c.fecha_hora <= interval '2 hours') AS numerador,
               count(*) AS denominador
        FROM historial_clinico h JOIN cita c USING (id_cita)
        WHERE c.id_veterinario = :vet AND h.fecha_registro >= :inicio AND h.fecha_registro < :fin""",
        vet=vet, **_periodo(p))


def completitud_historial(ctx: Contexto, p: Periodo, vet: int) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE btrim(coalesce(h.diagnostico, '')) <> ''
                                  AND btrim(coalesce(h.tratamiento, '')) <> '') AS numerador,
               count(*) AS denominador
        FROM historial_clinico h JOIN cita c USING (id_cita)
        WHERE c.id_veterinario = :vet AND h.fecha_registro >= :inicio AND h.fecha_registro < :fin""",
        vet=vet, **_periodo(p))


def calidad_ficha(ctx: Contexto, p: Periodo, vet: int) -> dict:
    return ctx.fila("""
        SELECT count(*) FILTER (WHERE btrim(coalesce(m.raza, '')) <> '' AND m.fecha_nacimiento IS NOT NULL) AS numerador,
               count(*) AS denominador
        FROM (SELECT DISTINCT c.id_mascota FROM cita c
              WHERE c.id_veterinario = :vet AND c.fecha_hora >= :inicio AND c.fecha_hora < :fin) a
        JOIN mascota m USING (id_mascota)""", vet=vet, **_periodo(p))


def seguimiento_paciente(ctx: Contexto, p: Periodo, vet: int) -> dict:
    return ctx.fila("""
        WITH base AS (
            SELECT c.id_mascota, c.fecha_hora
            FROM cita c JOIN estado_cita e USING (id_estado_cita)
            WHERE e.nombre = 'completada' AND c.id_veterinario = :vet
              AND c.fecha_hora >= :inicio
              AND c.fecha_hora < least(:fin, CAST(:ahora AS timestamp) - interval '30 days'))
        SELECT count(DISTINCT b.id_mascota) FILTER (
                   WHERE EXISTS (SELECT 1 FROM cita s JOIN estado_cita es USING (id_estado_cita)
                                 WHERE s.id_mascota = b.id_mascota AND es.nombre <> 'cancelada'
                                   AND s.fecha_hora > b.fecha_hora
                                   AND s.fecha_hora <= b.fecha_hora + interval '30 days')) AS numerador,
               count(DISTINCT b.id_mascota) AS denominador
        FROM base b""", vet=vet, **_periodo(p))


KPIS = [
    Kpi("ADM-01", usuarios_conectados, porcentaje),
    Kpi("ADM-02", cuentas_bloqueadas, porcentaje),
    Kpi("ADM-03", vigencia_directorio, porcentaje, foto=True),
    Kpi("ADM-04", usuarios_administradores, conteo, foto=True),
    Kpi("ADM-05", cobertura_modulos, porcentaje, foto=True),
    Kpi("ADM-06", perfiles_sin_usuarios, conteo, foto=True),
    Kpi("ADM-07", cumplimiento_agenda, porcentaje),
    Kpi("ADM-08", cancelacion_citas, porcentaje),
    Kpi("ADM-09", carga_veterinarios, dispersion),
    Kpi("ADM-10", crecimiento_clientes, conteo),
    Kpi("ADM-11", densidad_pacientes, razon, foto=True),
    Kpi("VET-01", agenda_diaria, porcentaje),
    Kpi("VET-02", productividad, razon),
    Kpi("VET-03", pendientes_vencidas, conteo, foto=True),
    Kpi("VET-04", cancelacion_propia, porcentaje),
    Kpi("VET-05", oportunidad_registro, porcentaje),
    Kpi("VET-06", completitud_historial, porcentaje),
    Kpi("VET-07", calidad_ficha, porcentaje),
    Kpi("VET-08", seguimiento_paciente, porcentaje),
]

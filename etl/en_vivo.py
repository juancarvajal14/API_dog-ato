"""KPIs en vivo.

PostgreSQL avisa por el canal dogato_kpi cada vez que cambia una tabla que usan los KPIs (triggers de la sección
«KPIs EN VIVO» de db/DDL.sql) y la bitácora avisa cuando alguien se conecta por primera vez en el día o una cuenta
se bloquea. La API escucha esos avisos y recalcula en MongoDB solo los KPIs afectados, con el mismo ETL de siempre.
"""
import hashlib
import logging
import threading
import time
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

from core.config import settings
from core.database import engine

log = logging.getLogger("uvicorn.error")

CANAL = "dogato_kpi"
ESPERA = 0.4
REINTENTO = 3

ADMIN = {f"ADM-{n:02d}" for n in range(1, 12)}
VETERINARIO = {f"VET-{n:02d}" for n in range(1, 9)}
TODOS = ADMIN | VETERINARIO

AFECTADOS = {
    "usuario": {"ADM-01", "ADM-02", "ADM-03", "ADM-04", "ADM-09"},
    "usuario_estado": {"ADM-01", "ADM-02", "ADM-09"},
    "usuario_perfil": {"ADM-04", "ADM-06"},
    "rol": {"ADM-04"},
    "perfil": {"ADM-04", "ADM-06"},
    "modulo": {"ADM-05"},
    "perfil_modulo_permiso": {"ADM-05"},
    "veterinario": {"ADM-09"} | VETERINARIO,
    "propietario": {"ADM-10", "ADM-11"},
    "mascota": {"ADM-11", "VET-07"},
    "cita": {"ADM-07", "ADM-08", "ADM-09"} | VETERINARIO,
    "historial_clinico": {"VET-05", "VET-06"},
    "bitacora": {"ADM-01", "ADM-02"},
}

_DDL = Path(__file__).parents[1] / "db" / "DDL.sql"
_INICIO, _FIN = "-- KPIs EN VIVO (inicio)", "-- KPIs EN VIVO (fin)"

_candado = threading.Lock()
_hay_trabajo = threading.Event()
_detener = threading.Event()
_pendientes: dict[str, set[str]] = {}
_hilos: list[threading.Thread] = []
_esquema_listo = False


def _seccion_sql() -> str:
    texto = _DDL.read_text(encoding="utf8")
    inicio = texto.index(_INICIO)
    return texto[texto.rindex("\n-- ----", 0, inicio) + 1:texto.index(_FIN)]


def asegurar_esquema() -> None:
    """Crea en PostgreSQL el historial de usuarios, la función y los triggers si faltan o cambiaron."""
    global _esquema_listo
    if _esquema_listo:
        return
    sql = _seccion_sql()
    huella = hashlib.sha1(sql.encode()).hexdigest()
    with engine.begin() as c:
        pg = c.connection.driver_connection
        actual = pg.execute("SELECT obj_description(to_regprocedure('fn_kpi_notificar()'), 'pg_proc')").fetchone()[0]
        if actual != huella:
            pg.execute(sql)
            pg.execute(f"COMMENT ON FUNCTION fn_kpi_notificar() IS '{huella}'")
            log.info("KPIs en vivo: triggers y historial de usuarios instalados en PostgreSQL")
    _esquema_listo = True


def encolar(codigos, motivo: str) -> None:
    """Pide recalcular esos KPIs. No hace nada si el recálculo en vivo no está encendido."""
    if not _hilos or not codigos:
        return
    with _candado:
        for codigo in codigos:
            _pendientes.setdefault(codigo, set()).add(motivo)
    _hay_trabajo.set()


def _recalcular() -> None:
    from etl.run import ejecutar

    while not _detener.is_set():
        if not _hay_trabajo.wait(1):
            continue
        time.sleep(ESPERA)
        with _candado:
            pendientes = dict(_pendientes)
            _pendientes.clear()
            _hay_trabajo.clear()
        if not pendientes:
            continue
        motivos = sorted(set().union(*pendientes.values()))
        try:
            r = ejecutar(codigos=sorted(pendientes), origen="en_vivo", motivo=motivos)
            log.info("KPIs en vivo: %s -> %s (%.1f s, %s)", ", ".join(motivos), ", ".join(sorted(pendientes)),
                     (r["fin"] - r["inicio"]).total_seconds(), r["estado"])
        except Exception as e:
            log.warning("KPIs en vivo: no se pudo recalcular (%s); se reintenta en %s s", e, REINTENTO)
            _detener.wait(REINTENTO)
            with _candado:
                for codigo, m in pendientes.items():
                    _pendientes.setdefault(codigo, set()).update(m)
            _hay_trabajo.set()


def _escuchar() -> None:
    dsn = make_url(settings.database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    while not _detener.is_set():
        try:
            with psycopg.connect(dsn, autocommit=True) as conexion:
                conexion.execute(f"LISTEN {CANAL}")
                encolar(TODOS, "inicio")
                while not _detener.is_set():
                    for aviso in conexion.notifies(timeout=1):
                        encolar(AFECTADOS.get(aviso.payload, ()), aviso.payload)
        except Exception as e:
            log.warning("KPIs en vivo: se perdió la conexión con PostgreSQL (%s); se reintenta en %s s", e, REINTENTO)
            _detener.wait(REINTENTO)


def iniciar() -> None:
    try:
        asegurar_esquema()
    except Exception as e:
        log.warning("KPIs en vivo: no se pudo preparar PostgreSQL (%s)", e)
    try:
        from db.historico_demo import alinear_historial
        from etl.inicializar import inicializar

        inicializar()
        alinear_historial()
    except Exception as e:
        log.warning("KPIs en vivo: no se pudo preparar MongoDB (%s)", e)
    if not settings.kpi_en_vivo or _hilos:
        return
    _detener.clear()
    for destino, nombre in ((_recalcular, "kpi-recalculo"), (_escuchar, "kpi-avisos")):
        hilo = threading.Thread(target=destino, name=nombre, daemon=True)
        _hilos.append(hilo)
        hilo.start()
    log.info("KPIs en vivo: escuchando cambios en PostgreSQL (canal %s) y en la bitácora de Redis", CANAL)


def detener() -> None:
    _detener.set()
    _hay_trabajo.set()
    for hilo in _hilos:
        hilo.join(timeout=5)
    _hilos.clear()

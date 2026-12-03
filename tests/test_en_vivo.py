"""KPIs en vivo: historial de usuarios, avisos de PostgreSQL y recálculo automático en MongoDB."""
import time
import uuid
from datetime import datetime, timedelta

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from core.config import settings
from core.database import engine
from core.mongo_client import db as mongo
from etl import en_vivo
from etl.inicializar import inicializar
from etl.kpis import KPIS
from etl.periodos import periodo_de


def test_cada_tabla_avisada_tiene_kpis_y_cada_kpi_tiene_quien_lo_avise():
    with engine.connect() as c:
        tablas = set(c.execute(text(
            "SELECT DISTINCT tgrelid::regclass::text FROM pg_trigger WHERE tgname LIKE 'trg_kpi_%'")).scalars())
    assert tablas == set(en_vivo.AFECTADOS) - {"bitacora"}
    assert set().union(*en_vivo.AFECTADOS.values()) == {k.codigo for k in KPIS}


def test_el_historial_de_usuarios_responde_quien_estaba_activo_en_cada_momento():
    with engine.connect() as c:
        t = c.begin()
        antes = c.execute(text("SELECT now()::timestamp - interval '1 minute'")).scalar()
        u = c.execute(text("""
            INSERT INTO usuario (id_tipo_documento, documento, nombres, apellidos, email, contrasena_hash)
            VALUES (1, :d, 'T9', 'Historial', :e, 'x') RETURNING id_usuario"""),
            {"d": "T9" + uuid.uuid4().hex[:12], "e": f"t9.{uuid.uuid4().hex[:8]}@dogato.com"}).scalar()

        def activo_en(momento):
            return u in set(c.execute(text("SELECT id_usuario FROM fn_usuarios_activos_en(:m)"), {"m": momento}).scalars())

        ahora = c.execute(text("SELECT now()::timestamp")).scalar()
        assert not activo_en(antes) and activo_en(ahora)
        c.execute(text("UPDATE usuario SET activo = FALSE WHERE id_usuario = :u"), {"u": u})
        c.execute(text("UPDATE usuario_estado SET desde = desde - interval '1 hour' WHERE id_usuario = :u AND activo"), {"u": u})
        assert c.execute(text("SELECT count(*) FROM usuario_estado WHERE id_usuario = :u"), {"u": u}).scalar() == 2
        assert activo_en(ahora - timedelta(minutes=30)) and not activo_en(ahora + timedelta(seconds=1))
        t.rollback()


def test_postgresql_avisa_el_nombre_de_la_tabla_que_cambio():
    dsn = make_url(settings.database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(dsn, autocommit=True) as escucha:
        escucha.execute(f"LISTEN {en_vivo.CANAL}")
        with engine.begin() as c:
            c.execute(text("UPDATE propietario SET telefono = telefono WHERE id_propietario = (SELECT min(id_propietario) FROM propietario)"))
        avisos = [a.payload for a in escucha.notifies(timeout=3, stop_after=1)]
    assert avisos == ["propietario"]


@pytest.fixture
def recalculo_en_vivo(monkeypatch):
    inicializar()
    monkeypatch.setattr(settings, "kpi_en_vivo", True)
    en_vivo.iniciar()
    yield
    en_vivo.detener()


def _esperar_recalculo(desde: datetime, motivo: str) -> dict:
    limite = time.time() + 20
    while time.time() < limite:
        corrida = mongo.etl_ejecuciones.find_one(
            {"origen": "en_vivo", "motivo": motivo, "estado": {"$ne": "en_curso"}, "inicio": {"$gte": desde}})
        if corrida:
            return corrida
        time.sleep(0.2)
    raise AssertionError(f"no hubo recálculo en vivo por {motivo}")


def test_un_cambio_en_la_bd_recalcula_solo_sus_kpis_sin_correr_el_etl(recalculo_en_vivo):
    _esperar_recalculo(datetime.now() - timedelta(minutes=1), "inicio")
    mes = periodo_de("mensual", datetime.now().date()).inicio

    def nuevos_del_mes():
        return (mongo.kpi_resultados.find_one({"codigo": "ADM-10", "periodo.inicio": mes}) or {}).get("valor")

    antes = nuevos_del_mes()
    documento = "T9" + uuid.uuid4().hex[:12]
    momento = datetime.now()
    with engine.begin() as c:
        c.execute(text("INSERT INTO propietario (id_tipo_documento, documento, nombres, apellidos) VALUES (1, :d, 'T9', 'Vivo')"),
                  {"d": documento})
    try:
        corrida = _esperar_recalculo(momento, "propietario")
        assert corrida["estado"] == "ok" and {k["codigo"] for k in corrida["kpis"]} == {"ADM-10", "ADM-11"}
        assert nuevos_del_mes() == antes + 1
    finally:
        momento = datetime.now()
        with engine.begin() as c:
            c.execute(text("DELETE FROM propietario WHERE documento = :d"), {"d": documento})
        _esperar_recalculo(momento, "propietario")
    assert nuevos_del_mes() == antes

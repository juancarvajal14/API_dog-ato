"""ETL de KPIs sobre los datos demo del DDL (citas de ago-sep 2026) y la base de MongoDB de pruebas."""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from core.mongo_client import cliente as mongo_cliente
from core.mongo_client import db
from etl.inicializar import inicializar
from etl.run import ejecutar
from main import app

AHORA = datetime(2026, 10, 1, 12, 0)


@pytest.fixture(scope="module")
def ejecucion():
    assert db.name == "dogato_analitica_test"
    mongo_cliente.drop_database(db.name)
    inicializar()
    return ejecutar(date(2026, 8, 1), date(2026, 9, 30), ahora=AHORA)


def resultado(codigo, inicio, vet=None):
    doc = db.kpi_resultados.find_one({"codigo": codigo, "periodo.inicio": inicio, "ambito.id_veterinario": vet})
    assert doc is not None, (codigo, inicio, vet)
    return doc


def test_la_ejecucion_termina_sin_errores_y_queda_registrada(ejecucion):
    assert ejecucion["estado"] == "ok", ejecucion["errores"]
    assert len(ejecucion["kpis"]) == 19
    guardada = db.etl_ejecuciones.find_one({"_id": ejecucion["_id"]})
    assert guardada["estado"] == "ok" and guardada["fin"] >= guardada["inicio"]


def test_kpis_de_clinica_por_mes(ejecucion):
    agosto, septiembre = datetime(2026, 8, 1), datetime(2026, 9, 1)
    r = resultado("ADM-07", agosto)
    assert (r["valor"], r["numerador"], r["denominador"], r["cumple"]) == (75.0, 3, 4, False)
    assert resultado("ADM-07", septiembre)["valor"] == 16.7
    assert resultado("ADM-08", agosto)["valor"] == 25.0
    assert resultado("ADM-08", septiembre)["cumple"] is True
    assert resultado("ADM-09", agosto)["valor"] == 0.0
    assert resultado("ADM-10", agosto)["valor"] == 0


def test_kpis_de_foto_se_calculan_en_el_periodo_actual(ejecucion):
    assert resultado("ADM-03", datetime(2026, 10, 1))["valor"] == 75.0
    assert resultado("ADM-04", datetime(2026, 10, 1))["valor"] == 1
    assert resultado("ADM-11", datetime(2026, 10, 1))["valor"] == 1.67
    assert resultado("VET-03", datetime(2026, 10, 1), vet=2)["valor"] == 3
    assert resultado("VET-03", datetime(2026, 10, 1), vet=1)["parcial"] is True


def test_kpis_por_veterinario(ejecucion):
    semana_20_ago = datetime(2026, 8, 17)
    assert resultado("VET-02", semana_20_ago, vet=1)["valor"] == 1.0
    assert resultado("VET-05", semana_20_ago, vet=1)["valor"] == 100.0
    assert resultado("VET-04", datetime(2026, 8, 1), vet=2)["valor"] == 50.0
    assert resultado("VET-01", datetime(2026, 8, 20), vet=1)["valor"] == 100.0


def test_sin_datos_el_valor_y_el_cumplimiento_quedan_vacios(ejecucion):
    r = resultado("VET-04", datetime(2026, 8, 1), vet=3)
    assert r["valor"] is None and r["cumple"] is None
    assert resultado("ADM-01", datetime(2026, 8, 20))["valor"] is None


def test_volver_a_ejecutar_no_duplica_resultados(ejecucion):
    antes = db.kpi_resultados.count_documents({})
    ejecutar(date(2026, 8, 1), date(2026, 9, 30), ahora=AHORA)
    assert db.kpi_resultados.count_documents({}) == antes


def test_la_bitacora_de_redis_llega_a_mongo_y_alimenta_usuarios_conectados(ejecucion):
    with TestClient(app) as client:
        r = client.post("/auth/login", json={"email": "admin@veterinaria.com", "password": "Admin12345*"})
        assert r.status_code == 200
        id_admin = r.json()["usuario"]["id_usuario"]
    hoy = date.today()
    ejecutar(hoy, hoy, codigos=["ADM-01", "ADM-02"])
    assert db.eventos_login.count_documents({"tipo": "login_ok", "fecha": {"$gte": datetime.combine(hoy, datetime.min.time())}}) >= 1
    assert id_admin in db.actividad_diaria.find_one({"_id": hoy.isoformat()})["usuarios"]
    r = resultado("ADM-01", datetime.combine(hoy, datetime.min.time()))
    assert r["valor"] > 0 and r["numerador"] >= 1

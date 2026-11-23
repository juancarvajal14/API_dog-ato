"""Dashboard de KPIs: alcance por rol y lectura de los resultados del ETL en la base de MongoDB de pruebas."""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

from core.mongo_client import cliente as mongo_cliente
from core.mongo_client import db
from etl.inicializar import inicializar
from etl.run import ejecutar
from main import app
from services import dashboard_service

ADMIN = {"email": "admin@veterinaria.com", "password": "Admin12345*"}
VET = {"email": "andres.gomez@dogato.com", "password": "Vet12345*"}


@pytest.fixture(scope="module")
def client():
    assert db.name == "dogato_analitica_test"
    mongo_cliente.drop_database(db.name)
    inicializar()
    ejecutar(date(2026, 8, 1), date(2026, 9, 30), ahora=datetime(2026, 10, 1, 12, 0))
    with TestClient(app) as c:
        yield c


def _cabecera(client, credenciales):
    r = client.post("/auth/login", json=credenciales)
    assert r.status_code == 200
    return r.json(), {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def admin(client):
    _, cabecera = _cabecera(client, ADMIN)
    yield cabecera
    client.post("/auth/logout", headers=cabecera)


@pytest.fixture(scope="module")
def vet(client):
    datos, cabecera = _cabecera(client, VET)
    assert "ANALITICA" in [m["codigo"] for m in datos["menu"]]
    assert datos["permisos"]["ANA_DASHBOARD"] == ["LEER"]
    yield cabecera
    client.post("/auth/logout", headers=cabecera)


def test_el_administrador_ve_los_kpis_de_la_clinica(client, admin):
    r = client.get("/dashboard/resumen", headers=admin)
    assert r.status_code == 200
    datos = r.json()
    assert datos["puede_ver_todos"] and datos["puede_actualizar"] and datos["veterinario"] is None
    assert [k["codigo"] for k in datos["kpis"]] == [f"ADM-{n:02d}" for n in range(1, 12)]
    totales = datos["totales"]
    assert totales["kpis"] == 11 and totales["cumplen"] + totales["no_cumplen"] == totales["medidos"]
    adm07 = next(k for k in datos["kpis"] if k["codigo"] == "ADM-07")
    assert adm07["actual"]["valor"] == 16.7 and adm07["anterior"]["valor"] == 75.0
    assert adm07["variacion"] == -58.3 and adm07["tendencia"] == "empeora"


def test_el_administrador_puede_ver_a_un_veterinario(client, admin):
    datos = client.get("/dashboard/resumen?veterinario_id=2", headers=admin).json()
    assert datos["veterinario"]["id"] == 2
    assert len(datos["kpis"]) == 19
    assert client.get("/dashboard/resumen?veterinario_id=999", headers=admin).status_code == 404


def test_el_veterinario_solo_ve_sus_indicadores(client, vet):
    datos = client.get("/dashboard/resumen", headers=vet).json()
    assert datos["veterinario"]["id"] == 1
    assert not datos["puede_ver_todos"] and not datos["puede_actualizar"]
    assert [k["codigo"] for k in datos["kpis"]] == [f"VET-{n:02d}" for n in range(1, 9)]
    assert len(client.get("/dashboard/kpis", headers=vet).json()) == 8
    assert client.get("/dashboard/resumen?veterinario_id=1", headers=vet).status_code == 200
    assert client.get("/dashboard/resumen?veterinario_id=2", headers=vet).status_code == 403
    assert client.get("/dashboard/kpis/VET-02/serie?veterinario_id=2", headers=vet).status_code == 403
    assert client.get("/dashboard/kpis/ADM-07/serie", headers=vet).status_code == 404
    assert client.get("/dashboard/kpis/VET-04/comparativo", headers=vet).status_code == 403
    assert client.post("/dashboard/actualizar", headers=vet).status_code == 403
    assert client.get("/dashboard/ejecuciones", headers=vet).status_code == 403


def test_serie_por_periodo(client, admin, vet):
    puntos = client.get("/dashboard/kpis/ADM-07/serie?desde=2026-08-01&hasta=2026-09-30", headers=admin).json()["puntos"]
    assert [(p["inicio"][:10], p["valor"]) for p in puntos] == [("2026-08-01", 75.0), ("2026-09-01", 16.7)]
    propia = client.get("/dashboard/kpis/vet-02/serie?limite=3", headers=vet).json()
    assert propia["veterinario"]["id"] == 1 and len(propia["puntos"]) == 3
    assert propia["puntos"][0]["inicio"] < propia["puntos"][-1]["inicio"]
    assert client.get("/dashboard/kpis/VET-02/serie", headers=admin).status_code == 422
    assert client.get("/dashboard/kpis/XXX-99/serie", headers=admin).status_code == 404


def test_comparativo_entre_veterinarios(client, admin):
    datos = client.get("/dashboard/kpis/VET-04/comparativo?inicio=2026-08-01", headers=admin).json()
    assert datos["inicio"].startswith("2026-08-01")
    valores = {v["id"]: v["valor"] for v in datos["veterinarios"]}
    assert valores[2] == 50.0 and valores[3] is None
    assert client.get("/dashboard/kpis/ADM-07/comparativo", headers=admin).status_code == 422


def test_actualizar_desde_la_plataforma_queda_registrado(client, admin):
    r = client.post("/dashboard/actualizar", headers=admin)
    assert r.status_code == 200
    assert r.json()["estado"] == "ok" and r.json()["origen"] == "plataforma" and r.json()["kpis"] == 19
    ultima = client.get("/dashboard/ejecuciones?limite=1", headers=admin).json()[0]
    assert ultima["id"] == r.json()["id"]


def test_si_mongo_no_responde_el_dashboard_lo_informa(client, admin, monkeypatch):
    def caido(*_):
        raise ServerSelectionTimeoutError("sin conexión")

    monkeypatch.setattr(dashboard_service.Alcance, "catalogo", caido)
    r = client.get("/dashboard/resumen", headers=admin)
    assert r.status_code == 503
    assert client.get("/propietarios", headers=admin).status_code == 200

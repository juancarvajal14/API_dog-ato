"""Índice de sesiones por usuario y bitácora de login en Redis."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from core import redis_client as rc
from core.config import settings
from main import app
from services import auth_service

ADMIN = ("admin@veterinaria.com", "Admin12345*")
VET = ("andres.gomez@dogato.com", "Vet12345*")
VET_INACTIVO = ("diego.salazar@dogato.com", "Vet12345*")


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def limpiar_redis():
    def limpiar():
        for patron in (f"{rc.PREFIJO}intentos:*", f"{rc.PREFIJO}cred:*"):
            for k in rc.cliente.scan_iter(patron):
                rc.cliente.delete(k)

    limpiar()
    yield
    limpiar()


def login(client, cuenta):
    return client.post("/auth/login", json={"email": cuenta[0], "password": cuenta[1]})


def cabecera(token):
    return {"Authorization": f"Bearer {token}"}


def eventos_desde(ultimo_id: str) -> list[dict]:
    return [campos for _, campos in rc.cliente.xrange(rc.clave_bitacora_login(), min=f"({ultimo_id}", max="+")]


def ultimo_id() -> str:
    ultimo = rc.cliente.xrevrange(rc.clave_bitacora_login(), count=1)
    return ultimo[0][0] if ultimo else "0-0"


# ---------- índice usuario_sesiones ----------

def test_usar_la_sesion_renueva_el_indice_de_sesiones_del_usuario(client):
    cuerpo = login(client, VET).json()
    clave = rc.clave_sesiones_usuario(cuerpo["usuario"]["id_usuario"])
    rc.cliente.expire(clave, 5)
    assert client.get("/auth/me", headers=cabecera(cuerpo["access_token"])).status_code == 200
    assert rc.cliente.ttl(clave) > settings.sesion_ttl - 60


def test_desactivar_cierra_la_sesion_aunque_el_indice_haya_vencido(client):
    cuerpo = login(client, VET).json()
    token, id_usuario = cuerpo["access_token"], cuerpo["usuario"]["id_usuario"]
    rc.cliente.delete(rc.clave_sesiones_usuario(id_usuario))
    assert client.get("/auth/me", headers=cabecera(token)).status_code == 200
    auth_service.invalidar_usuario(id_usuario, VET[0])
    assert client.get("/auth/me", headers=cabecera(token)).status_code == 401


def test_invalidar_todas_deja_en_el_indice_solo_el_token_conservado(client):
    admin = login(client, ADMIN).json()
    vet = login(client, VET).json()
    auth_service.invalidar_todas(conservar_token=admin["access_token"])
    assert rc.cliente.smembers(rc.clave_sesiones_usuario(vet["usuario"]["id_usuario"])) == set()
    assert admin["access_token"] in rc.cliente.smembers(rc.clave_sesiones_usuario(admin["usuario"]["id_usuario"]))
    assert client.get("/auth/me", headers=cabecera(admin["access_token"])).status_code == 200


# ---------- bitácora de login ----------

def test_bitacora_registra_fallos_bloqueo_rechazo_login_y_logout(client):
    desde = ultimo_id()
    for _ in range(settings.max_intentos_login):
        assert login(client, (VET[0], "mala")).status_code == 401
    assert login(client, VET).status_code == 429
    rc.cliente.delete(rc.clave_intentos(VET[0]))
    cuerpo = login(client, VET).json()
    assert client.post("/auth/logout", headers=cabecera(cuerpo["access_token"])).status_code == 204

    eventos = eventos_desde(desde)
    tipos = [e["tipo"] for e in eventos]
    n = settings.max_intentos_login
    assert tipos == ["login_fallido"] * (n - 1) + ["login_fallido", "bloqueo", "login_bloqueado", "login_ok", "logout"]
    id_vet = str(cuerpo["usuario"]["id_usuario"])
    assert all(e["email"] == VET[0] for e in eventos)
    assert {e["id_usuario"] for e in eventos if e["tipo"] != "login_bloqueado"} == {id_vet}
    assert eventos[0]["motivo"] == "credenciales"
    assert eventos[-2]["origen"] in ("redis", "postgres")
    assert date.fromisoformat(eventos[0]["fecha"][:10]) == date.today()


def test_correo_inexistente_queda_en_la_bitacora_sin_id_usuario(client):
    desde = ultimo_id()
    login(client, ("nadie@nada.com", "x"))
    (evento,) = eventos_desde(desde)
    assert evento["tipo"] == "login_fallido" and evento["id_usuario"] == ""


def test_cuenta_inactiva_queda_en_la_bitacora(client):
    desde = ultimo_id()
    assert login(client, VET_INACTIVO).status_code == 403
    (evento,) = eventos_desde(desde)
    assert evento["tipo"] == "login_fallido" and evento["motivo"] == "inactivo" and evento["id_usuario"] != ""


def test_actividad_diaria_registra_al_usuario_con_ttl(client):
    cuerpo = login(client, VET).json()
    clave = rc.clave_actividad(date.today())
    id_usuario = str(cuerpo["usuario"]["id_usuario"])
    rc.cliente.srem(clave, id_usuario)
    assert client.get("/auth/me", headers=cabecera(cuerpo["access_token"])).status_code == 200
    assert rc.cliente.sismember(clave, id_usuario)
    assert rc.cliente.ttl(clave) > settings.actividad_ttl - 60


def test_las_pruebas_no_escriben_en_las_claves_de_desarrollo():
    assert rc.PREFIJO == "dogato_test:"

"""Bitácora de autenticación en Redis: eventos de login (Stream) y usuarios activos por día (SET).
Si Redis falla se omite, el login sigue funcionando."""
from datetime import date, datetime

import redis

from core import redis_client as rc
from core.config import settings
from core.redis_client import cliente

LOGIN_OK = "login_ok"
LOGIN_FALLIDO = "login_fallido"
BLOQUEO = "bloqueo"
LOGIN_BLOQUEADO = "login_bloqueado"
LOGOUT = "logout"


def registrar_evento(tipo: str, email: str, id_usuario: int | None = None, **extra: str) -> None:
    campos = {
        "tipo": tipo,
        "email": email,
        "id_usuario": "" if id_usuario is None else str(id_usuario),
        "fecha": datetime.now().isoformat(timespec="seconds"),
        **{k: str(v) for k, v in extra.items()},
    }
    try:
        cliente.xadd(rc.clave_bitacora_login(), campos, maxlen=settings.bitacora_login_max, approximate=True)
    except redis.RedisError:
        pass


def agregar_actividad(pipe, id_usuario: int) -> None:
    clave = rc.clave_actividad(date.today())
    pipe.sadd(clave, id_usuario)
    pipe.expire(clave, settings.actividad_ttl)

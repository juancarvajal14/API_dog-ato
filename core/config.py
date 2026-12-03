from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str

    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_user: str = "dogato_api"
    redis_password: str
    redis_ssl: bool = False  # True para Redis administrado con TLS (p. ej. Upstash)
    redis_prefijo: str = "dogato:"

    mongo_url: str = "mongodb://localhost:27017/dogato_analitica"

    # "produccion" desactiva la documentación interactiva (/docs, /redoc)
    entorno: str = "desarrollo"

    # Sesión y protección del login (tiempos en segundos)
    sesion_ttl: int = 8 * 3600
    credenciales_ttl: int = 10 * 60
    max_intentos_login: int = 5
    bloqueo_login_ttl: int = 15 * 60

    bitacora_login_max: int = 100_000
    actividad_ttl: int = 40 * 24 * 3600

    # Recalcula en MongoDB los KPIs afectados cada vez que cambian los datos (etl/en_vivo.py)
    kpi_en_vivo: bool = True

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

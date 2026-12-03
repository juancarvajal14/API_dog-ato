import os
from pathlib import Path

from dotenv import dotenv_values

os.environ.setdefault("REDIS_PREFIJO", "dogato_test:")
os.environ.setdefault("KPI_EN_VIVO", "false")

if "MONGO_URL" not in os.environ:
    url = dotenv_values(Path(__file__).parents[1] / ".env").get("MONGO_URL")
    if url:
        assert "/dogato_analitica?" in url, "MONGO_URL debe apuntar a la base dogato_analitica"
        os.environ["MONGO_URL"] = url.replace("/dogato_analitica?", "/dogato_analitica_test?")

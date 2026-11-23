from pymongo import MongoClient
from pymongo.errors import PyMongoError

from core.config import settings

cliente = MongoClient(settings.mongo_url, serverSelectionTimeoutMS=2000, connectTimeoutMS=2000, tz_aware=False)
db = cliente.get_default_database()


def mongo_disponible() -> bool:
    try:
        return cliente.admin.command("ping").get("ok") == 1
    except PyMongoError:
        return False

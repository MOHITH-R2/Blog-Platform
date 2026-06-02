import os
from importlib import import_module
from dotenv import load_dotenv

load_dotenv()

def _load_file_config() -> dict:
    try:
        module = import_module("local_config")
    except ModuleNotFoundError:
        return {}

    return {
        "SECRET_KEY": getattr(module, "SECRET_KEY", ""),
        "DATABASE_PATH": getattr(module, "DATABASE_PATH", "blog.db"),
    }

file_config = _load_file_config()

SECRET_KEY = os.getenv("SECRET_KEY") or str(file_config.get("SECRET_KEY", "")).strip() or "dev"
DATABASE_PATH = os.getenv("DATABASE_PATH") or str(file_config.get("DATABASE_PATH", "blog.db")).strip() or "blog.db"

os.environ["SECRET_KEY"] = SECRET_KEY
os.environ["DATABASE_PATH"] = DATABASE_PATH

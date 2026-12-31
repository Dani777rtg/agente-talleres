"""Configuración leída del entorno (y del archivo .env si existe)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env_file(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


load_env_file()


def get(name: str, default: str = "") -> str:
    return os.environ.get(name) or default


def db_url(role: str) -> str:
    """role: 'owner' (migraciones), 'taller_app' o 'taller_admin'."""
    host, port, name = get("DB_HOST", "127.0.0.1"), get("DB_PORT", "5433"), get("DB_NAME", "talleres")
    if role == "owner":
        user, password = get("DB_OWNER", "postgres"), get("DB_OWNER_PASSWORD", "postgres")
    else:
        user = role
        password = get("DB_APP_PASSWORD" if role == "taller_app" else "DB_ADMIN_PASSWORD", "local-only")
    return f"host={host} port={port} dbname={name} user={user} password={password}"


def bot_token(slug: str) -> str:
    return get("TELEGRAM_BOT_TOKEN_" + slug.upper().replace("-", "_"))

"""Environment and CORS configuration for the AgentScope backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent

DEV_DEFAULT_ORIGINS: tuple[str, ...] = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)
ALLOWED_METHODS: tuple[str, ...] = ("GET", "POST", "OPTIONS")
ALLOWED_HEADERS: tuple[str, ...] = ("Content-Type", "Authorization")
_VALID_ENVS = frozenset({"development", "dev", "production", "prod", "test"})


def _load_env_files() -> None:
    """Load backend/.env first, then root .env, without overriding OS variables."""
    # override=False preserves OS env vars and keeps backend/.env precedence over root .env.
    for env_path in (BACKEND_DIR / ".env", ROOT_DIR / ".env"):
        if env_path.is_file():
            load_dotenv(dotenv_path=env_path, override=False)


def _parse_cors_origins(raw_origins: str | None, is_production: bool) -> list[str]:
    """Parse comma-separated CORS origins and strip wildcards in production."""
    if not raw_origins or not raw_origins.strip():
        return [] if is_production else list(DEV_DEFAULT_ORIGINS)

    origins: list[str] = []
    for item in raw_origins.split(","):
        origin = item.strip().rstrip("/")
        if not origin:
            continue
        # Block wildcard origins in production to prevent open cross-origin access.
        if is_production and origin == "*":
            continue
        if origin not in origins:
            origins.append(origin)

    if not origins and not is_production:
        return list(DEV_DEFAULT_ORIGINS)
    return origins


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the FastAPI application."""

    app_env: str
    cors_origins: tuple[str, ...]


def get_settings() -> Settings:
    """Load environment files and return validated backend settings."""
    _load_env_files()
    raw_env = os.getenv("APP_ENV", "development").strip().lower()
    app_env = raw_env if raw_env in _VALID_ENVS else "development"
    is_production = app_env in {"production", "prod"}
    origins = _parse_cors_origins(os.getenv("CORS_ORIGINS"), is_production=is_production)
    return Settings(app_env=app_env, cors_origins=tuple(origins))

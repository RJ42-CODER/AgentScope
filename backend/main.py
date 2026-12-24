"""FastAPI application entry point for AgentScope."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import ALLOWED_HEADERS, ALLOWED_METHODS, get_settings


def create_app() -> FastAPI:
    """Create and configure the AgentScope FastAPI application."""
    settings = get_settings()
    application = FastAPI(title="AgentScope API")

    # Enforce explicit origins and disable credentials to keep CORS surface minimal.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=list(ALLOWED_METHODS),
        allow_headers=list(ALLOWED_HEADERS),
    )

    @application.get("/health")
    def health() -> dict[str, bool]:
        """Return service liveness status."""
        return {"ok": True}

    return application


app = create_app()

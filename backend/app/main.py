"""Point d'entrée de l'API FridgeWise.

Lancer en local (depuis backend/) :
    uvicorn app.main:app --reload
Documentation interactive : http://localhost:8000/docs
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.config import get_settings
from app.errors import register_error_handlers
from app.routers import auth, inventory, profile, stock

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # Un seul client HTTP partagé (pool de connexions vers Supabase)
    app.state.http = httpx.Client(timeout=settings.http_timeout_seconds)
    try:
        yield
    finally:
        app.state.http.close()


def create_app() -> FastAPI:
    app = FastAPI(title="FridgeWise API", version="0.1.0", lifespan=lifespan)
    register_error_handlers(app)
    app.include_router(auth.router)
    app.include_router(profile.router)
    app.include_router(inventory.router)
    app.include_router(stock.router)

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

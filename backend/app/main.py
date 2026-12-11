"""Point d'entrée de l'API FridgeWise.

Lancer en local (depuis backend/, base démarrée avec `docker compose up -d`) :
    uvicorn app.main:app --reload
Documentation interactive : http://localhost:8000/docs
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.db import Database, create_pool
from app.errors import register_error_handlers
from app.routers import (
    ai,
    auth,
    categories,
    generation,
    inventory,
    profile,
    recipes,
    shopping,
    stock,
    suggestion,
)

logging.basicConfig(level=logging.INFO)


def create_app(database: Database | None = None) -> FastAPI:
    """`database` permet aux tests de fournir leur propre base (ou aucune)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if database is not None:
            app.state.db = database
            yield
            return
        settings = get_settings()
        pool = create_pool(settings.database_url, settings.db_pool_max_size)
        app.state.db = Database(pool)
        try:
            yield
        finally:
            pool.close()

    app = FastAPI(title="FridgeWise API", version="0.4.0", lifespan=lifespan)
    register_error_handlers(app)
    app.include_router(auth.router)
    app.include_router(profile.router)
    app.include_router(categories.router)
    app.include_router(inventory.router)
    app.include_router(recipes.router)
    app.include_router(generation.router)
    app.include_router(generation.log_router)
    app.include_router(suggestion.router)
    app.include_router(stock.router)
    app.include_router(shopping.router)
    app.include_router(ai.router)

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

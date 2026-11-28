"""Dépendances FastAPI : authentification et accès aux données par requête."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings
from app.db import Database
from app.errors import AppError
from app.repositories.generation_log import GenerationLogRepository, PgGenerationLogRepository
from app.repositories.inventory import InventoryRepository, PgInventoryRepository
from app.repositories.profile import PgProfileRepository, ProfileRepository
from app.repositories.recipes import PgRecipeRepository, RecipeRepository
from app.repositories.shopping import PgShoppingRepository, ShoppingRepository
from app.repositories.stock import PgStockRepository, StockRepository
from app.services.auth import AuthService

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    email: str | None


def get_database(request: Request) -> Database:
    return request.app.state.db


def get_auth_service(
    db: Database = Depends(get_database),
    settings: Settings = Depends(get_settings),
) -> AuthService:
    return AuthService(db, settings)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    auth: AuthService = Depends(get_auth_service),
) -> CurrentUser:
    if creds is None or not creds.credentials:
        raise AppError(401, "unauthenticated", "En-tête Authorization: Bearer <jeton> requis")
    user = auth.verify_access_token(creds.credentials)
    return CurrentUser(id=user.id, email=user.email)


def get_inventory_repo(
    user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_database)
) -> InventoryRepository:
    return PgInventoryRepository(db, user.id)


def get_profile_repo(
    user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_database)
) -> ProfileRepository:
    return PgProfileRepository(db, user.id)


def get_stock_repo(
    user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_database)
) -> StockRepository:
    return PgStockRepository(db, user.id)


def get_recipe_repo(
    user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_database)
) -> RecipeRepository:
    return PgRecipeRepository(db, user.id)


def get_shopping_repo(
    user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_database)
) -> ShoppingRepository:
    return PgShoppingRepository(db, user.id)


def get_generation_log_repo(
    user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_database)
) -> GenerationLogRepository:
    return PgGenerationLogRepository(db, user.id)

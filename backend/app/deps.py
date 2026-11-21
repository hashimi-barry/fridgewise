"""Dépendances FastAPI : authentification et accès aux données par requête."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from uuid import UUID

import httpx
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from postgrest import SyncPostgrestClient
from postgrest.constants import DEFAULT_POSTGREST_CLIENT_HEADERS

from app.config import Settings, get_settings
from app.errors import AppError
from app.repositories.inventory import InventoryRepository, PostgrestInventoryRepository
from app.repositories.profile import PostgrestProfileRepository, ProfileRepository
from app.repositories.stock import PostgrestStockRepository, StockRepository
from app.services.supabase_auth import SupabaseAuthClient

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    email: str | None
    access_token: str


def get_http_client(request: Request) -> httpx.Client:
    return request.app.state.http


def get_auth_client(
    settings: Settings = Depends(get_settings),
    http: httpx.Client = Depends(get_http_client),
) -> SupabaseAuthClient:
    return SupabaseAuthClient(settings, http)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    auth: SupabaseAuthClient = Depends(get_auth_client),
) -> CurrentUser:
    if creds is None or not creds.credentials:
        raise AppError(401, "unauthenticated", "En-tête Authorization: Bearer <jeton> requis")
    user = auth.get_user(creds.credentials)
    return CurrentUser(id=user.id, email=user.email, access_token=creds.credentials)


def get_db(
    user: CurrentUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    http: httpx.Client = Depends(get_http_client),
) -> Iterator[SyncPostgrestClient]:
    """Client PostgREST qui agit AVEC le jeton de l'utilisateur => RLS appliquée."""
    client = SyncPostgrestClient(
        f"{settings.supabase_base}/rest/v1",
        headers={
            **DEFAULT_POSTGREST_CLIENT_HEADERS,
            "apikey": settings.supabase_anon_key,
            "Authorization": f"Bearer {user.access_token}",
        },
        http_client=http,
    )
    yield client


def get_inventory_repo(db: SyncPostgrestClient = Depends(get_db)) -> InventoryRepository:
    return PostgrestInventoryRepository(db)


def get_profile_repo(db: SyncPostgrestClient = Depends(get_db)) -> ProfileRepository:
    return PostgrestProfileRepository(db)


def get_stock_repo(db: SyncPostgrestClient = Depends(get_db)) -> StockRepository:
    return PostgrestStockRepository(db)

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.deps import CurrentUser, get_auth_client, get_current_user
from app.schemas.auth import (
    AuthSession,
    AuthUser,
    LoginRequest,
    RefreshRequest,
    SignUpRequest,
    SignUpResponse,
)
from app.services.supabase_auth import SupabaseAuthClient

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/signup", response_model=SignUpResponse, status_code=status.HTTP_201_CREATED)
def signup(body: SignUpRequest, auth: SupabaseAuthClient = Depends(get_auth_client)) -> SignUpResponse:
    return auth.sign_up(body.email, body.password, body.display_name)


@router.post("/login", response_model=AuthSession)
def login(body: LoginRequest, auth: SupabaseAuthClient = Depends(get_auth_client)) -> AuthSession:
    return auth.sign_in(body.email, body.password)


@router.post("/refresh", response_model=AuthSession)
def refresh(body: RefreshRequest, auth: SupabaseAuthClient = Depends(get_auth_client)) -> AuthSession:
    return auth.refresh(body.refresh_token)


@router.get("/me", response_model=AuthUser)
def me(user: CurrentUser = Depends(get_current_user)) -> AuthUser:
    return AuthUser(id=user.id, email=user.email)

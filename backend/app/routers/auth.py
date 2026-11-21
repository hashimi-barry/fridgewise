from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.deps import CurrentUser, get_auth_service, get_current_user
from app.schemas.auth import (
    AuthSession,
    AuthUser,
    LoginRequest,
    RefreshRequest,
    SignUpRequest,
    SignUpResponse,
)
from app.services.auth import AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/signup", response_model=SignUpResponse, status_code=status.HTTP_201_CREATED)
def signup(body: SignUpRequest, auth: AuthService = Depends(get_auth_service)) -> SignUpResponse:
    return auth.sign_up(body.email, body.password, body.display_name)


@router.post("/login", response_model=AuthSession)
def login(body: LoginRequest, auth: AuthService = Depends(get_auth_service)) -> AuthSession:
    return auth.sign_in(body.email, body.password)


@router.post("/refresh", response_model=AuthSession)
def refresh(body: RefreshRequest, auth: AuthService = Depends(get_auth_service)) -> AuthSession:
    """Échange un refresh_token contre une nouvelle session. L'ancien devient inutilisable."""
    return auth.refresh(body.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest, auth: AuthService = Depends(get_auth_service)) -> Response:
    """Révoque le refresh_token. Le jeton d'accès expire de lui-même (60 min par défaut)."""
    auth.sign_out(body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=AuthUser)
def me(user: CurrentUser = Depends(get_current_user)) -> AuthUser:
    return AuthUser(id=user.id, email=user.email)

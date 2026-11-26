"""Authentification (contrat, section 1)."""

from __future__ import annotations

from pydantic import EmailStr, Field, SecretStr

from fridgewise_ui.contracts.common import RequestModel, ResponseModel


class SignUpRequest(RequestModel):
    email: EmailStr
    password: SecretStr = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=80)

    def payload(self) -> dict:
        data = super().payload()
        data["password"] = self.password.get_secret_value()
        return data


class LoginRequest(RequestModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)

    def payload(self) -> dict:
        data = super().payload()
        data["password"] = self.password.get_secret_value()
        return data


class AuthUser(ResponseModel):
    id: str
    email: str | None = None


class AuthSession(ResponseModel):
    """Session renvoyée par login, signup et refresh.

    Les jetons sont des ``SecretStr`` : masqués dans ``repr`` et dans les
    traces d'erreur affichées par Streamlit. On les lit avec
    ``get_secret_value()`` uniquement au moment de construire une requête.
    """

    access_token: SecretStr
    refresh_token: SecretStr
    expires_in: int
    token_type: str = "bearer"  # noqa: S105 - type de jeton, pas un secret
    user: AuthUser


class SignUpResponse(ResponseModel):
    user: AuthUser
    session: AuthSession | None
    email_confirmation_required: bool

"""Client minimal pour Supabase Auth (GoTrue), appelé côté serveur.

Le frontend n'a jamais besoin de connaître Supabase : il appelle
/api/v1/auth/* et conserve ensuite access_token / refresh_token.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.config import Settings
from app.errors import AppError
from app.schemas.auth import AuthSession, AuthUser, SignUpResponse


def _upstream_message(resp: httpx.Response) -> tuple[str | None, str]:
    try:
        body = resp.json()
    except ValueError:
        return None, resp.text[:200]
    code = body.get("error_code") or body.get("error")
    message = body.get("msg") or body.get("error_description") or body.get("message") or "Erreur d'authentification"
    return code, message


class SupabaseAuthClient:
    def __init__(self, settings: Settings, http: httpx.Client) -> None:
        self._base = f"{settings.supabase_base}/auth/v1"
        self._key = settings.supabase_anon_key
        self._http = http

    def _headers(self, access_token: str | None = None) -> dict[str, str]:
        headers = {"apikey": self._key, "Content-Type": "application/json"}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        return headers

    def _post(self, path: str, payload: dict[str, Any], params: dict[str, str] | None = None) -> httpx.Response:
        return self._http.post(f"{self._base}{path}", json=payload, params=params, headers=self._headers())

    @staticmethod
    def _raise_for(resp: httpx.Response, *, auth_failure: bool) -> None:
        if resp.is_success:
            return
        code, message = _upstream_message(resp)
        if resp.status_code == 429:
            raise AppError(429, "rate_limited", "Trop de tentatives, réessayez plus tard")
        if resp.status_code >= 500:
            raise AppError(503, "upstream_unavailable", "Service d'authentification indisponible")
        if auth_failure:
            raise AppError(401, "invalid_credentials", "Courriel ou mot de passe invalide", details=code)
        raise AppError(400, code or "auth_error", message)

    @staticmethod
    def _session(body: dict[str, Any]) -> AuthSession:
        user = body["user"]
        return AuthSession(
            access_token=body["access_token"],
            refresh_token=body["refresh_token"],
            expires_in=int(body.get("expires_in", 3600)),
            token_type=body.get("token_type", "bearer"),
            user=AuthUser(id=user["id"], email=user.get("email")),
        )

    def sign_up(self, email: str, password: str, display_name: str | None) -> SignUpResponse:
        payload: dict[str, Any] = {"email": email, "password": password}
        if display_name:
            payload["data"] = {"display_name": display_name}
        resp = self._post("/signup", payload)
        self._raise_for(resp, auth_failure=False)
        body = resp.json()
        if "access_token" in body:  # confirmation par courriel désactivée
            session = self._session(body)
            return SignUpResponse(user=session.user, session=session, email_confirmation_required=False)
        return SignUpResponse(
            user=AuthUser(id=body["id"], email=body.get("email")),
            session=None,
            email_confirmation_required=True,
        )

    def sign_in(self, email: str, password: str) -> AuthSession:
        resp = self._post("/token", {"email": email, "password": password}, {"grant_type": "password"})
        self._raise_for(resp, auth_failure=True)
        return self._session(resp.json())

    def refresh(self, refresh_token: str) -> AuthSession:
        resp = self._post("/token", {"refresh_token": refresh_token}, {"grant_type": "refresh_token"})
        if resp.status_code in (400, 401, 403):
            raise AppError(401, "invalid_refresh_token", "Session expirée, reconnectez-vous")
        self._raise_for(resp, auth_failure=False)
        return self._session(resp.json())

    def get_user(self, access_token: str) -> AuthUser:
        resp = self._http.get(f"{self._base}/user", headers=self._headers(access_token))
        if resp.status_code in (401, 403) or (resp.status_code == 400):
            raise AppError(401, "unauthenticated", "Jeton invalide ou expiré")
        self._raise_for(resp, auth_failure=False)
        body = resp.json()
        return AuthUser(id=body["id"], email=body.get("email"))

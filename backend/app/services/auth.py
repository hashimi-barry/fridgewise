"""Authentification locale : comptes, mots de passe argon2id, jetons JWT.

- Jeton d'accès : JWT HS256 signé avec JWT_SECRET, courte durée, vérifié sans
  accès à la base.
- Jeton de rafraîchissement : chaîne aléatoire opaque, stockée hachée (SHA-256)
  dans auth.refresh_tokens. Rotation à chaque usage ; la réutilisation d'un jeton
  déjà utilisé révoque toutes les sessions de l'utilisateur (vol probable).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from psycopg import Cursor, errors
from psycopg.types.json import Jsonb

from app.config import Settings
from app.db import Database
from app.errors import AppError
from app.schemas.auth import AuthSession, AuthUser, SignUpResponse

ISSUER = "fridgewise"
_hasher = PasswordHasher()  # paramètres argon2id recommandés par la bibliothèque
# Hachage factice : on vérifie toujours un mot de passe, même si le compte n'existe
# pas, pour ne pas révéler par le temps de réponse quels courriels sont inscrits.
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _invalid_credentials() -> AppError:
    return AppError(401, "invalid_credentials", "Courriel ou mot de passe invalide")


class AuthService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._secret = settings.jwt_secret.get_secret_value()
        self._access_ttl = timedelta(minutes=settings.access_token_minutes)
        self._refresh_ttl = timedelta(days=settings.refresh_token_days)

    # --- jetons -----------------------------------------------------------------

    def _access_token(self, user_id: UUID, email: str) -> str:
        now = datetime.now(UTC)
        claims = {"sub": str(user_id), "email": email, "type": "access", "iss": ISSUER,
                  "iat": now, "exp": now + self._access_ttl}
        return jwt.encode(claims, self._secret, algorithm="HS256")

    def _issue_session(self, cur: Cursor, user_id: UUID, email: str) -> AuthSession:
        refresh = secrets.token_urlsafe(32)
        cur.execute(
            "insert into auth.refresh_tokens (user_id, token_hash, expires_at) values (%s, %s, %s)",
            (user_id, _hash_token(refresh), datetime.now(UTC) + self._refresh_ttl),
        )
        return AuthSession(
            access_token=self._access_token(user_id, email),
            refresh_token=refresh,
            expires_in=int(self._access_ttl.total_seconds()),
            user=AuthUser(id=user_id, email=email),
        )

    def verify_access_token(self, token: str) -> AuthUser:
        try:
            claims = jwt.decode(
                token, self._secret, algorithms=["HS256"], issuer=ISSUER,
                options={"require": ["exp", "iat", "sub", "iss"]},
            )
        except jwt.ExpiredSignatureError:
            raise AppError(401, "token_expired", "Session expirée") from None
        except jwt.PyJWTError:
            raise AppError(401, "unauthenticated", "Jeton invalide") from None
        if claims.get("type") != "access":
            raise AppError(401, "unauthenticated", "Jeton invalide")
        return AuthUser(id=UUID(claims["sub"]), email=claims.get("email"))

    # --- comptes ----------------------------------------------------------------

    def sign_up(self, email: str, password: str, display_name: str | None) -> SignUpResponse:
        email = email.strip().lower()
        meta = {"display_name": display_name} if display_name else {}
        try:
            with self._db.as_api() as cur:
                row = cur.execute(
                    "insert into auth.users (email, password_hash, raw_user_meta_data) "
                    "values (%s, %s, %s) returning id",
                    (email, _hasher.hash(password), Jsonb(meta)),
                ).fetchone()
                session = self._issue_session(cur, row["id"], email)
        except errors.UniqueViolation:
            raise AppError(409, "email_taken", "Un compte existe déjà avec ce courriel") from None
        return SignUpResponse(user=session.user, session=session, email_confirmation_required=False)

    def sign_in(self, email: str, password: str) -> AuthSession:
        email = email.strip().lower()
        with self._db.as_api() as cur:
            user = cur.execute(
                "select id, password_hash from auth.users where email = %s", (email,)
            ).fetchone()
            try:
                _hasher.verify(user["password_hash"] if user else _DUMMY_HASH, password)
            except (VerifyMismatchError, VerificationError, InvalidHashError):
                raise _invalid_credentials() from None
            if user is None:
                raise _invalid_credentials()
            if _hasher.check_needs_rehash(user["password_hash"]):
                cur.execute("update auth.users set password_hash = %s where id = %s",
                            (_hasher.hash(password), user["id"]))
            cur.execute("update auth.users set last_sign_in_at = now() where id = %s", (user["id"],))
            return self._issue_session(cur, user["id"], email)

    def refresh(self, refresh_token: str) -> AuthSession:
        with self._db.as_api() as cur:
            token = cur.execute(
                "select t.id, t.user_id, t.revoked_at, t.expires_at, u.email "
                "from auth.refresh_tokens t join auth.users u on u.id = t.user_id "
                "where t.token_hash = %s for update of t",
                (_hash_token(refresh_token),),
            ).fetchone()
            if token is not None and token["revoked_at"] is not None:
                # Jeton déjà utilisé : quelqu'un d'autre l'a peut-être copié.
                cur.execute("update auth.refresh_tokens set revoked_at = now() "
                            "where user_id = %s and revoked_at is null", (token["user_id"],))
            elif token is not None and token["expires_at"] > datetime.now(UTC):
                cur.execute("update auth.refresh_tokens set revoked_at = now() where id = %s", (token["id"],))
                return self._issue_session(cur, token["user_id"], token["email"])
        # Erreur levée APRÈS la transaction : une révocation ci-dessus est bien validée
        raise AppError(401, "invalid_refresh_token", "Session expirée, reconnectez-vous")

    def sign_out(self, refresh_token: str) -> None:
        with self._db.as_api() as cur:
            cur.execute("update auth.refresh_tokens set revoked_at = now() "
                        "where token_hash = %s and revoked_at is null", (_hash_token(refresh_token),))

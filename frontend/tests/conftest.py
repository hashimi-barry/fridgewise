"""Fabriques partagées par les tests."""

from __future__ import annotations

import pytest

from fridgewise_ui.contracts import AuthSession


def make_session(access: str = "jeton-acces", refresh: str = "jeton-refresh") -> AuthSession:
    return AuthSession(
        access_token=access,
        refresh_token=refresh,
        expires_in=3600,
        user={"id": "11111111-1111-1111-1111-111111111111", "email": "a@b.ca"},
    )


class MemoryStore:
    """SessionStore en mémoire (remplace st.session_state dans les tests)."""

    def __init__(self, session: AuthSession | None = None) -> None:
        self.session = session
        self.cleared = False

    def get(self) -> AuthSession | None:
        return self.session

    def set(self, session: AuthSession) -> None:
        self.session = session

    def clear(self) -> None:
        self.session = None
        self.cleared = True


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore(make_session())


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """Chaque test part d'un environnement neutre (pas de démo, mode http)."""
    for var in ("FRIDGEWISE_DEMO", "FRIDGEWISE_API_MODE", "FRIDGEWISE_BACKEND_URL"):
        monkeypatch.delenv(var, raising=False)

"""Fabriques partagées par les tests."""

from __future__ import annotations

import html
import re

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


def plain(text: str) -> str:
    """Texte tel que lu à l'écran : sans échappements Markdown ni caractères invisibles."""
    return text.replace("\u2060", "").replace("\\", "")


def shows(at, title: str) -> bool:
    """L'écran affiché porte ce titre (titre, sous-titre ou sur-titre, sans casse)."""
    texts = [e.value for e in (*at.title, *at.subheader, *at.caption)]
    return title.lower() in (t.lower() for t in texts)


def login_demo(at):
    """Connecte l'AppTest au compte de démo par le vrai formulaire (backend simulé)."""
    at.text_input(key="fw-login-email").input("demo@fridgewise.dev")
    at.text_input(key="fw-login-password").input("demo1234")
    next(b for b in at.button if b.label == "Se connecter").click().run()
    return at


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """Chaque test part d'un environnement neutre (pas de démo, mode http)."""
    for var in ("FRIDGEWISE_DEMO", "FRIDGEWISE_API_MODE", "FRIDGEWISE_BACKEND_URL"):
        monkeypatch.delenv(var, raising=False)


_STAT = re.compile(r'data-label="([^"]*)" data-value="(\d+)"')


def stats(at) -> dict[str, int]:
    """Compteurs affichés par ``stat_tile`` : {libellé : valeur}."""
    found = {}
    for element in at.html:
        match = _STAT.search(str(element.proto.body))
        if match:
            found[html.unescape(match.group(1))] = int(match.group(2))
    return found

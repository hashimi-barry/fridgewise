"""Configuration par variables d'environnement."""

from __future__ import annotations

import pytest

from fridgewise_ui import config


def test_mode_par_defaut_http(monkeypatch):
    assert config.api_mode() == "http"


def test_mode_demo_bascule_sur_le_simule(monkeypatch):
    monkeypatch.setenv("FRIDGEWISE_DEMO", "1")
    assert config.api_mode() == "mock"


def test_mode_explicite_prioritaire(monkeypatch):
    monkeypatch.setenv("FRIDGEWISE_DEMO", "1")
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "http")
    assert config.api_mode() == "http"


def test_mode_invalide_refuse(monkeypatch):
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "prod")
    with pytest.raises(ValueError):
        config.api_mode()


@pytest.mark.parametrize(
    "url", ["ftp://x", "localhost:8000", "http://", "http://user:pass@host:8000"]
)
def test_url_backend_invalide(monkeypatch, url):
    monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", url)
    with pytest.raises(ValueError):
        config.backend_url()


def test_url_backend_normalisee(monkeypatch):
    monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", "http://127.0.0.1:8000/")
    assert config.backend_url() == "http://127.0.0.1:8000"

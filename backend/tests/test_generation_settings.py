"""LLM_PROVIDER : défaut « fake », valeur inconnue refusée."""

import pytest
from pydantic import ValidationError

from app.services.llm.settings import LLMSettings


def test_llm_provider_defaults_to_fake(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert LLMSettings(_env_file=None).llm_provider == "fake"


def test_llm_provider_from_env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "real")
    assert LLMSettings(_env_file=None).llm_provider == "real"


def test_unknown_llm_provider_rejected(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValidationError):
        LLMSettings(_env_file=None)


def test_settings_ignore_other_variables(monkeypatch):
    # backend/.env contient aussi DATABASE_URL, JWT_SECRET… : ils ne doivent pas gêner
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert LLMSettings(_env_file=None).llm_provider == "fake"

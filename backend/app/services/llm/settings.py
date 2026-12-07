"""Configuration propre au module de génération (indépendante de app/config.py).

Variables lues dans l'environnement ou dans backend/.env :
    LLM_PROVIDER      = fake (défaut : réponses simulées, aucun appel réseau)
                      | real (Claude, via le SDK anthropic : voir real.py)
    LLM_MODEL         = modèle appelé quand LLM_PROVIDER=real (défaut : claude-haiku-5-5)
    VISION_PROVIDER   = fake (défaut) | real : extraction des photos (/ai/extract), réglée à part
                        pour que LLM_PROVIDER=real ne casse pas l'extraction tant que le client
                        de vision réel n'est pas branché (membre 2, 7 décembre)
    ANTHROPIC_API_KEY = clé d'API Anthropic, uniquement dans backend/.env (ignoré par git),
                        jamais dans le code ni dans .env.example
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProvider = Literal["fake", "real"]

DEFAULT_MODEL = "claude-haiku-5-5"


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    llm_provider: LLMProvider = "fake"
    llm_model: str = Field(default=DEFAULT_MODEL, min_length=1)
    vision_provider: LLMProvider = "fake"
    # SecretStr : la clé n'apparaît ni dans repr() ni dans les journaux
    anthropic_api_key: SecretStr | None = None


@lru_cache
def get_llm_settings() -> LLMSettings:
    return LLMSettings()

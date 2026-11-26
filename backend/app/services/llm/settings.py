"""Configuration propre au module de génération (indépendante de app/config.py).

Variable lue dans l'environnement ou dans backend/.env :
    LLM_PROVIDER = fake (défaut : réponses simulées, aucun appel réseau)
                 | real (fournisseur à brancher plus tard)
Les clés du futur fournisseur iront aussi dans backend/.env, jamais dans le code.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProvider = Literal["fake", "real"]


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    llm_provider: LLMProvider = "fake"


@lru_cache
def get_llm_settings() -> LLMSettings:
    return LLMSettings()

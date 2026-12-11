"""Choix du client LLM selon LLM_PROVIDER.

`get_llm_client` sert de dépendance FastAPI (`Depends(get_llm_client)`) ; les
tests la remplacent par un FakeLLMClient avec des réponses prédéfinies.
Elle ne prend aucun paramètre : sinon FastAPI chercherait à les lire dans la requête.
"""

from __future__ import annotations

from app.services.llm.client import LLMClient
from app.services.llm.fake import FakeLLMClient
from app.services.llm.real import RealLLMClient
from app.services.llm.settings import LLMSettings, get_llm_settings


def make_llm_client(settings: LLMSettings) -> LLMClient:
    if settings.llm_provider == "fake":
        # Recette fabriquée à partir du bloc <donnees> (aucun appel réseau)
        from app.services.generation.dev_responder import dev_responder

        return FakeLLMClient(responder=dev_responder)
    if settings.llm_provider == "real":
        key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
        return RealLLMClient(api_key=key, model=settings.llm_model)
    raise ValueError(f"LLM_PROVIDER inconnu : {settings.llm_provider}")  # impossible : validé par LLMSettings


def get_llm_client() -> LLMClient:
    return make_llm_client(get_llm_settings())

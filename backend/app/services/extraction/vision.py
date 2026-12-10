"""Interface commune aux fournisseurs de vision, version simulée et version réelle (Claude).

Même idée que app/services/llm/ (membre 4), mais avec une image en entrée. Le client
ne fait qu'une chose : envoyer l'image et les consignes, renvoyer le texte brut.
Le parsing et la validation sont faits par parsing.py.
"""

from __future__ import annotations

import base64
import copy
import json
from collections import deque
from collections.abc import Iterable
from datetime import timedelta
from typing import Any, Protocol

from app.services.dates import today
from app.services.llm.client import LLMUnavailableError
from app.services.llm.real import (
    MAX_RETRIES,
    Usage,
    create_message,
    import_sdk,
    read_response,
)
from app.services.llm.settings import DEFAULT_MODEL, get_llm_settings

# Réglages du banc d'essai (backend/eval/providers.py) qui a mesuré le prompt v2 : 4000 jetons,
# 90 s (un long reçu prend plus de temps qu'une recette).
VISION_MAX_TOKENS = 4000
VISION_TIMEOUT_S = 90.0


class VisionClient(Protocol):
    provider: str

    def extract(self, image: bytes, media_type: str, system: str, instruction: str) -> str:
        """Renvoie la réponse brute (normalement du JSON). Lève LLMUnavailableError en cas de panne."""
        ...


def _demo_response() -> str:
    """Réponse de développement : un reçu fictif, avec un produit volontairement incertain."""
    d = today()
    return json.dumps(
        {
            "items": [
                {"name": "Yogourt grec", "category": "produits_laitiers", "quantity": 750, "unit": "g",
                 "expiry_date": str(d + timedelta(days=9)), "confidence": 0.93},
                {"name": "Lait 2 %", "category": "Produits laitiers", "quantity": 2, "unit": "L",
                 "expiry_date": None, "confidence": 0.88},
                {"name": "Pain", "category": "boulangerie", "quantity": None, "unit": None,
                 "expiry_date": None, "confidence": 0.41},
            ],
            "warnings": ["Quantité illisible pour « Pain »"],
        },
        ensure_ascii=False,
    )


class FakeVisionClient:
    """Aucun appel réseau. Tests : file de réponses (une exception est levée au lieu d'être
    renvoyée). Développement : sans argument, renvoie un reçu fictif."""

    provider = "fake"

    def __init__(self, responses: Iterable[str | Exception] | None = None) -> None:
        self._responses = deque(responses) if responses is not None else None
        self.calls: list[dict] = []

    def extract(self, image: bytes, media_type: str, system: str, instruction: str) -> str:
        self.calls.append(copy.deepcopy(
            {"image_bytes": len(image), "media_type": media_type, "system": system, "instruction": instruction}
        ))
        if self._responses is None:
            return _demo_response()
        if not self._responses:
            raise AssertionError("FakeVisionClient : plus de réponse prédéfinie (appel non prévu par le test)")
        item = self._responses.popleft()
        if isinstance(item, Exception):
            raise item
        return item


class RealVisionClient:
    """Client de vision réel : Claude (par défaut Claude Haiku 5.5) via le SDK `anthropic`.

    Mêmes réglages que le banc d'essai qui a mesuré le prompt v2 (backend/eval/providers.py,
    AnthropicVisionClient) : image en base64 puis consigne dans un seul message utilisateur,
    prompt système à part, max_tokens 4000, effort par défaut du modèle. Seule différence :
    le SDK officiel au lieu d'urllib, comme pour la génération (app/services/llm/real.py).

    Toute panne devient LLMUnavailableError (502 `llm_unavailable`) : clé ou SDK absent,
    réseau, délai, erreur HTTP, refus du modèle, réponse coupée ou sans texte.
    L'image n'est ni conservée ni journalisée.
    """

    provider = "anthropic"

    def __init__(self, api_key: str | None = None, model: str = DEFAULT_MODEL, *, client: Any | None = None) -> None:
        self.model = model
        self.provider = f"anthropic/{model}"
        self._api_key = api_key
        self._client = client  # injecté par les tests ; sinon créé au premier appel
        self.last_usage: Usage | None = None

    def _sdk_client(self) -> Any:
        if self._client is None:
            if not self._api_key:
                raise LLMUnavailableError("Clé absente : ajouter ANTHROPIC_API_KEY=... dans backend/.env")
            anthropic = import_sdk()
            self._client = anthropic.Anthropic(
                api_key=self._api_key, timeout=VISION_TIMEOUT_S, max_retries=MAX_RETRIES
            )
        return self._client

    def extract(self, image: bytes, media_type: str, system: str, instruction: str) -> str:
        self.last_usage = None
        client = self._sdk_client()
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": VISION_MAX_TOKENS,
            "system": system,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image", "source": {
                        "type": "base64", "media_type": media_type,
                        "data": base64.b64encode(image).decode("ascii"),
                    }},
                    {"type": "text", "text": instruction},
                ],
            }],
        }
        response = create_message(client, request, VISION_TIMEOUT_S)
        usage = getattr(response, "usage", None)
        if usage is not None:
            self.last_usage = Usage(self.model, int(usage.input_tokens or 0), int(usage.output_tokens or 0))
        return read_response(response)


def get_vision_client() -> VisionClient:
    """Dépendance FastAPI : choisit selon VISION_PROVIDER (défaut : fake).

    Variable distincte de LLM_PROVIDER : on peut appeler Claude pour la génération et garder
    l'extraction simulée (ou l'inverse). Le modèle est LLM_MODEL, comme pour la génération.
    """
    settings = get_llm_settings()
    if settings.vision_provider == "fake":
        return FakeVisionClient()
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
    return RealVisionClient(api_key=key, model=settings.llm_model)

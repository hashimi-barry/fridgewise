"""Interface commune aux fournisseurs de vision, et versions simulée et « à brancher ».

Même idée que app/services/llm/ (membre 4), mais avec une image en entrée. Le client
ne fait qu'une chose : envoyer l'image et les consignes, renvoyer le texte brut.
Le parsing et la validation sont faits par parsing.py.
"""

from __future__ import annotations

import copy
import json
from collections import deque
from collections.abc import Iterable
from datetime import timedelta
from typing import Protocol

from app.services.dates import today
from app.services.llm.client import LLMUnavailableError
from app.services.llm.settings import get_llm_settings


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
    """À brancher quand l'équipe aura choisi le fournisseur et le modèle de vision.

    1. ajouter le SDK dans requirements.txt (demander au membre 2) ;
    2. lire la clé dans backend/.env, jamais en dur ;
    3. implémenter extract() : envoyer l'image (base64) + `system` + `instruction`, renvoyer
       le texte brut, et traduire toute panne ou dépassement de délai en LLMUnavailableError.
    """

    provider = "real"

    def extract(self, image: bytes, media_type: str, system: str, instruction: str) -> str:
        raise LLMUnavailableError("Fournisseur de vision non configuré (VISION_PROVIDER=real)")


def get_vision_client() -> VisionClient:
    """Dépendance FastAPI : choisit selon VISION_PROVIDER (défaut : fake).

    Variable distincte de LLM_PROVIDER : la génération peut appeler Claude pendant que
    l'extraction reste simulée, tant que RealVisionClient n'est pas branché.
    """
    if get_llm_settings().vision_provider == "fake":
        return FakeVisionClient()
    return RealVisionClient()

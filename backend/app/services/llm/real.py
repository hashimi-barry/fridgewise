"""Client LLM réel : Claude (par défaut Claude Haiku 5.5) via le SDK officiel `anthropic`.

Le SDK n'est importé qu'au premier appel de complete() : les tests et
LLM_PROVIDER=fake fonctionnent sans lui (il est dans requirements.txt depuis le 2 décembre).

Conversion de la conversation du module vers l'API Messages :
- les messages `system` vont dans le paramètre `system=` (l'API n'en accepte pas en tête de `messages`) ;
- le dernier message doit venir de l'utilisateur (Haiku 5.5 refuse une réponse pré-remplie : erreur 400).

Toute panne devient LLMUnavailableError (HTTP 502 `llm_unavailable` côté routeur) :
clé ou SDK absent, erreur réseau, délai, erreur HTTP de l'API, refus du modèle
(stop_reason `refusal`), réponse coupée (stop_reason `max_tokens`) ou réponse sans texte.

Coût : après chaque appel, `last_usage` garde les jetons et le coût estimé ; `usages`
garde tous les appels de ce client (une génération en fait jusqu'à 3).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.llm.client import LLMUnavailableError, Message
from app.services.llm.settings import DEFAULT_MODEL

# Réglages de l'appel. Effort : `low` (défaut du modèle : `medium`) ; le raisonnement
# est facturé comme du texte généré et compte dans max_tokens.
EFFORT = "low"
MAX_TOKENS = 4000
TIMEOUT_S = 60.0
MAX_RETRIES = 2  # nouvelles tentatives du SDK (connexion, 408, 409, 429, 5xx)
PROVIDER_MAX_LENGTH = 40  # contrainte de generation_runs.provider

# Tarifs de Claude Haiku 5.5, en dollars US par million de jetons
# (docs.claude.com, page Pricing, vérifiés le 2 décembre 2026).
# Au-delà de 100 000 jetons d'entrée, toute la requête passe au tarif long.
PRICES_PER_MTOK = {
    "claude-haiku-5-5": {"threshold": 100_000, "short": (0.10, 0.50), "long": (0.50, 2.50)},
}


@dataclass(frozen=True)
class Usage:
    model: str
    input_tokens: int
    output_tokens: int  # inclut le raisonnement (thinking), facturé comme sortie

    @property
    def cost_usd(self) -> float | None:
        """Coût estimé de l'appel ; None si le tarif du modèle n'est pas connu ici."""
        prices = PRICES_PER_MTOK.get(self.model)
        if prices is None:
            return None
        price_in, price_out = prices["long" if self.input_tokens > prices["threshold"] else "short"]
        return (self.input_tokens * price_in + self.output_tokens * price_out) / 1_000_000


def to_anthropic_request(messages: list[Message]) -> tuple[str | None, list[dict[str, str]]]:
    """Sépare le prompt système de la conversation et vérifie l'ordre des rôles."""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system") or None
    conversation = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
    if not conversation or conversation[0]["role"] != "user":
        raise LLMUnavailableError("Conversation invalide : le premier message doit venir de l'utilisateur")
    if conversation[-1]["role"] != "user":
        raise LLMUnavailableError("Conversation invalide : le dernier message doit venir de l'utilisateur")
    return system, conversation


def read_response(response: Any) -> str:
    """Texte de la réponse ; refus, réponse coupée ou sans texte -> LLMUnavailableError."""
    if response.stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        category = getattr(details, "category", None) if details is not None else None
        raise LLMUnavailableError(f"Le modèle a refusé de répondre (catégorie : {category or 'inconnue'})")
    if response.stop_reason == "max_tokens":
        raise LLMUnavailableError(f"Réponse coupée : limite de {MAX_TOKENS} jetons atteinte")
    text = "".join(block.text for block in response.content if block.type == "text")
    if not text.strip():
        raise LLMUnavailableError(f"Réponse sans texte (stop_reason : {response.stop_reason})")
    return text


class RealLLMClient:
    provider = "anthropic"  # remplacé par instance : « anthropic/<modèle> »

    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        *,
        client: Any | None = None,
    ) -> None:
        self.model = model
        # Enregistré dans generation_runs.provider (texte de 1 à 40 caractères, migration 0005) :
        # le journal garde ainsi le modèle qui a produit chaque recette.
        self.provider = f"anthropic/{model}"[:PROVIDER_MAX_LENGTH]
        self._api_key = api_key
        self._client = client  # injecté par les tests ; sinon créé au premier appel
        self.last_usage: Usage | None = None
        self.usages: list[Usage] = []

    def _sdk_client(self) -> Any:
        if self._client is None:
            if not self._api_key:
                raise LLMUnavailableError("Clé absente : ajouter ANTHROPIC_API_KEY=... dans backend/.env")
            anthropic = import_sdk()
            self._client = anthropic.Anthropic(api_key=self._api_key, timeout=TIMEOUT_S, max_retries=MAX_RETRIES)
        return self._client

    def complete(self, messages: list[Message]) -> str:
        self.last_usage = None
        system, conversation = to_anthropic_request(messages)
        client = self._sdk_client()

        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "messages": conversation,
            "output_config": {"effort": EFFORT},
        }
        if system:
            request["system"] = system

        response = create_message(client, request)

        usage = getattr(response, "usage", None)
        if usage is not None:
            self.last_usage = Usage(self.model, int(usage.input_tokens or 0), int(usage.output_tokens or 0))
            self.usages.append(self.last_usage)
        return read_response(response)


def create_message(client: Any, request: dict[str, Any], timeout_s: float = TIMEOUT_S) -> Any:
    """Appel de l'API Messages ; toute erreur du SDK devient LLMUnavailableError.

    Partagé avec le client de vision (app/services/extraction/vision.py).
    """
    anthropic = import_sdk()
    try:
        return client.messages.create(**request)
    except anthropic.APITimeoutError as exc:
        raise LLMUnavailableError(f"Délai dépassé ({timeout_s:.0f} s)") from exc
    except anthropic.APIConnectionError as exc:
        raise LLMUnavailableError("Connexion impossible à l'API Anthropic") from exc
    except anthropic.APIStatusError as exc:
        raise LLMUnavailableError(f"Erreur de l'API Anthropic (HTTP {exc.status_code}) : {_short(exc)}") from exc
    except anthropic.APIError as exc:
        raise LLMUnavailableError(f"Erreur de l'API Anthropic : {_short(exc)}") from exc


def import_sdk() -> Any:
    try:
        import anthropic
    except ImportError as exc:  # SDK pas encore dans requirements.txt
        raise LLMUnavailableError("SDK anthropic non installé (pip install anthropic)") from exc
    return anthropic


def _short(exc: Exception) -> str:
    return (getattr(exc, "message", None) or str(exc))[:300]

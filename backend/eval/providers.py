"""Connecteurs des fournisseurs de vision, pour le banc d'essai seulement (membre 3).

Ils respectent le même contrat que app.services.extraction.vision.VisionClient :
extract(image, media_type, system, instruction) -> texte brut, et toute panne devient
LLMUnavailableError. Aucun SDK : le module de la bibliothèque standard `urllib` suffit,
donc aucune dépendance à ajouter. Le client de production sera écrit après le choix du modèle.

Les clés se lisent dans l'environnement ou dans backend/.env (jamais dans le code, jamais
affichées) : ANTHROPIC_API_KEY, OPENAI_API_KEY.

    python eval/run_eval.py run --provider providers:anthropic_haiku --label haiku
    python eval/run_eval.py run --provider providers:anthropic_sonnet --label sonnet
    python eval/run_eval.py run --provider providers:openai_mini --label gpt-mini

Prix (dollars US par million de jetons, au 1er décembre 2026, à revérifier) : ils servent
au calcul du coût de l'essai.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.services.llm.client import LLMUnavailableError

try:  # certificats du système (macOS) : le Python d'un environnement virtuel n'a parfois aucun certificat
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # sans truststore : certificats par défaut de Python
    pass

BACKEND = Path(__file__).resolve().parent.parent

Post = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


def read_key(name: str, env_file: Path | None = None) -> str:
    """Clé d'accès : variable d'environnement d'abord, sinon ligne NOM=valeur de backend/.env."""
    value = os.environ.get(name)
    if not value:
        path = env_file or BACKEND / ".env"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                key, sep, raw = line.partition("=")
                if sep and key.strip() == name:
                    value = raw.strip().strip("'\"")
                    break
    if not value:
        raise LLMUnavailableError(f"Clé absente : ajouter {name}=... dans backend/.env (fichier ignoré par git)")
    return value


def post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    """POST JSON avec la bibliothèque standard. Le corps d'erreur est résumé, jamais la clé."""
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", **headers}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise LLMUnavailableError(f"HTTP {exc.code} : {detail}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        cause = str(getattr(exc, "reason", "") or exc)[:200]  # jamais la clé : elle n'est que dans les en-têtes
        raise LLMUnavailableError(f"Appel impossible : {type(exc).__name__} ({cause})") from exc


class AnthropicVisionClient:
    provider = "anthropic"
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(
        self,
        model: str,
        price_in: float = 0.0,
        price_out: float = 0.0,
        api_key: str | None = None,
        post: Post = post_json,
        timeout: float = 90.0,
        max_tokens: int = 4000,
    ) -> None:
        self.model = model
        self.price_in, self.price_out = price_in, price_out
        self._api_key = api_key
        self._post = post
        self._timeout = timeout
        self._max_tokens = max_tokens
        self.last_usage: tuple[int, int] | None = None
        self.last_stop: str | None = None  # raison d'arrêt (ex. max_tokens = réponse tronquée)

    def extract(self, image: bytes, media_type: str, system: str, instruction: str) -> str:
        self.last_usage = None
        self.last_stop = None
        headers = {"x-api-key": self._api_key or read_key("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01"}
        payload = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "system": system,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": base64.b64encode(image).decode("ascii"),
                            },
                        },
                        {"type": "text", "text": instruction},
                    ],
                }
            ],
        }
        data = self._post(self.URL, headers, payload, self._timeout)
        usage = data.get("usage") or {}
        self.last_usage = (int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)))
        self.last_stop = data.get("stop_reason")
        texts = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
        if not texts:
            raise LLMUnavailableError("Réponse sans texte")
        return "".join(texts)


class OpenAIVisionClient:
    provider = "openai"
    URL = "https://api.openai.com/v1/chat/completions"

    def __init__(
        self,
        model: str,
        price_in: float = 0.0,
        price_out: float = 0.0,
        api_key: str | None = None,
        post: Post = post_json,
        timeout: float = 90.0,
        max_tokens: int = 4000,
    ) -> None:
        self.model = model
        self.price_in, self.price_out = price_in, price_out
        self._api_key = api_key
        self._post = post
        self._timeout = timeout
        self._max_tokens = max_tokens  # inclut le raisonnement interne des modèles qui en font
        self.last_usage: tuple[int, int] | None = None

    def extract(self, image: bytes, media_type: str, system: str, instruction: str) -> str:
        self.last_usage = None
        headers = {"Authorization": f"Bearer {self._api_key or read_key('OPENAI_API_KEY')}"}
        data_url = f"data:{media_type};base64,{base64.b64encode(image).decode('ascii')}"
        payload = {
            "model": self.model,
            "max_completion_tokens": self._max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": instruction},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                },
            ],
        }
        data = self._post(self.URL, headers, payload, self._timeout)
        usage = data.get("usage") or {}
        self.last_usage = (int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0)))
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailableError("Réponse inattendue") from exc
        if not text:
            raise LLMUnavailableError("Réponse sans texte")
        return text


# --- Fabriques utilisables avec --provider providers:<nom> -------------------------------------


def anthropic_haiku() -> AnthropicVisionClient:
    return AnthropicVisionClient("claude-haiku-5-5", price_in=0.10, price_out=0.50)


def anthropic_sonnet() -> AnthropicVisionClient:
    return AnthropicVisionClient("claude-sonnet-5-5", price_in=2.0, price_out=10.0)


def openai_mini() -> OpenAIVisionClient:
    return OpenAIVisionClient("gpt-5.4-mini", price_in=0.75, price_out=4.50)

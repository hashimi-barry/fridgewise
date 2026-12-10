"""RealVisionClient (Claude via le SDK anthropic) : aucun appel réseau.

Vrai client du SDK, branché sur un transport HTTP simulé (httpx2.MockTransport), comme
tests/test_generation_real.py. Sautés si le SDK n'est pas installé.
"""

from __future__ import annotations

import base64
import json

import pytest

from app.services.extraction.vision import (
    VISION_MAX_TOKENS,
    FakeVisionClient,
    RealVisionClient,
    get_vision_client,
)
from app.services.llm.client import LLMUnavailableError
from app.services.llm.real import Usage
from app.services.llm.settings import get_llm_settings

IMAGE = b"\xff\xd8\xff\xe0" + b"\x01" * 16
ITEMS = '{"items": [], "warnings": []}'


# --- Choix du client : VISION_PROVIDER -------------------------------------------

@pytest.fixture
def settings_env(monkeypatch):
    get_llm_settings.cache_clear()
    yield monkeypatch
    get_llm_settings.cache_clear()


def test_fake_by_default(settings_env):
    settings_env.delenv("VISION_PROVIDER", raising=False)
    assert isinstance(get_vision_client(), FakeVisionClient)


def test_real_gets_key_and_model(settings_env):
    settings_env.setenv("VISION_PROVIDER", "real")
    settings_env.setenv("ANTHROPIC_API_KEY", "cle-de-test")
    settings_env.setenv("LLM_MODEL", "claude-haiku-5-5")
    client = get_vision_client()
    assert isinstance(client, RealVisionClient)
    assert client.model == "claude-haiku-5-5" and client._api_key == "cle-de-test"
    assert "cle-de-test" not in repr(get_llm_settings())


@pytest.mark.parametrize("key", [None, ""])
def test_missing_key_fails_before_any_network(key):
    with pytest.raises(LLMUnavailableError, match="ANTHROPIC_API_KEY"):
        RealVisionClient(api_key=key).extract(IMAGE, "image/jpeg", "système", "consigne")


# --- Appel complet, transport HTTP simulé ----------------------------------------

@pytest.fixture
def httpx2():
    pytest.importorskip("anthropic")
    return pytest.importorskip("httpx2")


def _client(handler, sent: list | None = None) -> RealVisionClient:
    import anthropic
    import httpx2

    def recording(request):
        if sent is not None:
            sent.append(json.loads(request.content))
        return handler(request)

    sdk = anthropic.Anthropic(
        api_key="test-key", base_url="http://anthropic.test", max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(recording)),
    )
    return RealVisionClient(model="claude-haiku-5-5", client=sdk)


def _message(text=ITEMS, stop_reason="end_turn", usage=(1500, 200)):
    return {
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": usage[0], "output_tokens": usage[1]},
    }


def test_sends_image_then_instruction_like_the_evaluation(httpx2):
    sent: list = []
    vision = _client(lambda r: httpx2.Response(200, json=_message()), sent)

    assert vision.extract(IMAGE, "image/jpeg", "système", "consigne") == ITEMS

    body, = sent
    assert body["model"] == "claude-haiku-5-5"
    assert body["system"] == "système"
    assert body["max_tokens"] == VISION_MAX_TOKENS
    assert "output_config" not in body  # effort par défaut, comme le banc d'essai du prompt v2
    message, = body["messages"]
    assert message["role"] == "user"
    image, text = message["content"]
    assert image == {"type": "image", "source": {
        "type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(IMAGE).decode("ascii")}}
    assert text == {"type": "text", "text": "consigne"}
    assert vision.last_usage == Usage("claude-haiku-5-5", 1500, 200)


def test_truncated_answer_is_unavailable(httpx2):
    vision = _client(lambda r: httpx2.Response(200, json=_message(stop_reason="max_tokens")))
    with pytest.raises(LLMUnavailableError, match="coupée"):
        vision.extract(IMAGE, "image/png", "s", "c")


@pytest.mark.parametrize("status", [400, 401, 429, 500, 529])
def test_http_errors_become_unavailable(status, httpx2):
    error = {"type": "error", "error": {"type": "api_error", "message": "boom"}}
    vision = _client(lambda r: httpx2.Response(status, json=error))
    with pytest.raises(LLMUnavailableError, match=f"HTTP {status}"):
        vision.extract(IMAGE, "image/webp", "s", "c")


def test_connection_error_becomes_unavailable(httpx2):
    def fail(request):
        raise httpx2.ConnectError("réseau coupé", request=request)

    with pytest.raises(LLMUnavailableError, match="Connexion"):
        _client(fail).extract(IMAGE, "image/jpeg", "s", "c")


def test_route_returns_items_with_the_real_client(httpx2):
    """Bout en bout dans l'API : /ai/extract avec le vrai client, réponse simulée."""
    from fastapi.testclient import TestClient

    from app.deps import CurrentUser, get_current_user
    from app.main import create_app
    from tests.conftest import USER_ID, NoDatabase

    answer = json.dumps({"items": [{"name": "Farine", "category": "epicerie_seche", "quantity": 1,
                                    "unit": "kg", "confidence": 0.9}], "warnings": []})
    vision = _client(lambda r: httpx2.Response(200, json=_message(text=answer)))
    app = create_app(database=NoDatabase())
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "t@x.dev")
    app.dependency_overrides[get_vision_client] = lambda: vision
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = c.post("/api/v1/ai/extract", files={"image": ("recu.jpg", IMAGE, "image/jpeg")})
    assert resp.status_code == 200
    assert resp.json()["items"][0]["name"] == "Farine"

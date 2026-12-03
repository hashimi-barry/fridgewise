"""RealLLMClient (Claude via le SDK anthropic) : aucun appel réseau.

Deux niveaux :
- conversion et lecture de la réponse : fonctions pures, sans SDK ;
- appel complet : vrai client du SDK, mais branché sur un transport HTTP simulé
  (httpx2.MockTransport) qui renvoie des réponses écrites ici. Ces tests sont
  sautés si le SDK n'est pas installé.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.services.generation.prompts import build_messages, retry_messages
from app.services.llm.client import LLMUnavailableError
from app.services.llm.factory import make_llm_client
from app.services.llm.real import (
    EFFORT,
    MAX_TOKENS,
    RealLLMClient,
    Usage,
    read_response,
    to_anthropic_request,
)
from app.services.llm.settings import LLMSettings

MESSAGES = [{"role": "system", "content": "consignes"}, {"role": "user", "content": "stock"}]
RECIPE = '{"titre": "Omelette"}'


# --- Réglages : LLM_MODEL et ANTHROPIC_API_KEY -----------------------------------

def test_model_defaults_to_haiku_and_key_to_none(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    settings = LLMSettings(_env_file=None)
    assert settings.llm_model == "claude-haiku-5-5"
    assert settings.anthropic_api_key is None


def test_model_and_key_from_env_and_key_hidden(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
    settings = LLMSettings(_env_file=None)
    assert settings.llm_model == "claude-sonnet-5-5"
    assert settings.anthropic_api_key.get_secret_value() == "sk-ant-secret"
    assert "sk-ant-secret" not in repr(settings)


def test_factory_passes_key_and_model():
    settings = LLMSettings(_env_file=None, llm_provider="real", llm_model="claude-x", anthropic_api_key="k")
    client = make_llm_client(settings)
    assert isinstance(client, RealLLMClient) and client.model == "claude-x" and client._api_key == "k"


def test_provider_records_the_model():
    assert RealLLMClient().provider == "anthropic/claude-haiku-5-5"
    assert RealLLMClient(model="claude-sonnet-5-5").provider == "anthropic/claude-sonnet-5-5"


def test_provider_fits_the_journal_column():
    # generation_runs.provider : 1 à 40 caractères (migration 0005)
    provider = RealLLMClient(model="claude-" + "x" * 60).provider
    assert len(provider) == 40 and provider.startswith("anthropic/claude-")


def test_provider_goes_into_the_journal():
    """Ce que la boucle transmet au journal (GenerationResult.provider)."""
    from app.services.generation.loop import generate_recipe
    from app.services.generation.validator import GenerationContext

    llm = RealLLMClient(client=object())
    llm.complete = lambda messages: "pas du json"  # aucun appel : réponse rejetée par le parsing
    result = generate_recipe(llm, GenerationContext(stock={}), max_retries=0)
    assert result.provider == "anthropic/claude-haiku-5-5"


@pytest.mark.parametrize("key", [None, ""])
def test_missing_key_fails_before_any_network(key):
    with pytest.raises(LLMUnavailableError, match="Clé absente"):
        RealLLMClient(api_key=key).complete(MESSAGES)


# --- Conversion de la conversation --------------------------------------------------

def test_system_goes_to_system_parameter():
    system, conversation = to_anthropic_request(MESSAGES)
    assert system == "consignes"
    assert conversation == [{"role": "user", "content": "stock"}]


def test_without_system_message():
    assert to_anthropic_request([{"role": "user", "content": "x"}]) == (None, [{"role": "user", "content": "x"}])


def test_last_message_must_be_user():
    with pytest.raises(LLMUnavailableError, match="dernier message"):
        to_anthropic_request(MESSAGES + [{"role": "assistant", "content": "{"}])


def test_first_message_must_be_user():
    with pytest.raises(LLMUnavailableError, match="premier message"):
        to_anthropic_request([{"role": "system", "content": "s"}, {"role": "assistant", "content": "a"},
                              {"role": "user", "content": "u"}])


def test_real_generation_conversations_are_valid():
    """Ce que la boucle envoie vraiment : prompt initial, puis après un rejet."""
    from app.services.generation.validator import GenerationContext

    ctx = GenerationContext(stock={})
    first = build_messages(ctx)
    system, conversation = to_anthropic_request(first)
    assert system and conversation[-1]["role"] == "user"

    retry = first + retry_messages("pas du json", [{"field": "recette", "code": "invalid_json", "message": "x"}])
    _, conversation = to_anthropic_request(retry)
    assert [m["role"] for m in conversation] == ["user", "assistant", "user"]


# --- Lecture de la réponse ----------------------------------------------------------

def _response(stop_reason="end_turn", blocks=None, category=None):
    blocks = blocks if blocks is not None else [SimpleNamespace(type="text", text=RECIPE)]
    details = SimpleNamespace(category=category) if stop_reason == "refusal" else None
    return SimpleNamespace(stop_reason=stop_reason, content=blocks, stop_details=details)


def test_reads_text_and_skips_thinking_blocks():
    blocks = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=RECIPE)]
    assert read_response(_response(blocks=blocks)) == RECIPE


def test_refusal_is_unavailable_with_category():
    with pytest.raises(LLMUnavailableError, match="refusé.*cyber"):
        read_response(_response("refusal", blocks=[], category="cyber"))


def test_max_tokens_is_unavailable():
    with pytest.raises(LLMUnavailableError, match="coupée"):
        read_response(_response("max_tokens"))


def test_empty_text_is_unavailable():
    with pytest.raises(LLMUnavailableError, match="sans texte"):
        read_response(_response(blocks=[SimpleNamespace(type="thinking", thinking="")]))


# --- Coût ---------------------------------------------------------------------------

def test_cost_haiku_short_prompt():
    # 3 000 × 0,10 $ + 1 500 × 0,50 $ par million = 0,00105 $
    assert Usage("claude-haiku-5-5", 3_000, 1_500).cost_usd == pytest.approx(0.00105)


def test_cost_haiku_long_prompt_uses_higher_prices():
    # au-delà de 100 000 jetons d'entrée : 0,50 $ / 2,50 $
    assert Usage("claude-haiku-5-5", 200_000, 1_000).cost_usd == pytest.approx(0.1025)


def test_cost_unknown_model_is_none():
    assert Usage("claude-x", 10, 10).cost_usd is None


# --- Appel complet, transport HTTP simulé ---------------------------------------

@pytest.fixture
def httpx2():
    """Sans le SDK (pas encore dans requirements.txt), seuls ces tests sont sautés."""
    pytest.importorskip("anthropic")
    return pytest.importorskip("httpx2")


def _client(handler, sent: list | None = None) -> RealLLMClient:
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
    return RealLLMClient(model="claude-haiku-5-5", client=sdk)


def _message(text=RECIPE, stop_reason="end_turn", usage=(1200, 300)):
    return {
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": [{"type": "thinking", "thinking": "", "signature": "sig"}, {"type": "text", "text": text}],
        "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": usage[0], "output_tokens": usage[1]},
    }


def test_complete_sends_expected_request_and_keeps_usage(httpx2):
    sent: list = []
    llm = _client(lambda r: httpx2.Response(200, json=_message()), sent)

    assert llm.complete(MESSAGES) == RECIPE

    body, = sent
    assert body["model"] == "claude-haiku-5-5"
    assert body["system"] == "consignes"
    assert body["messages"] == [{"role": "user", "content": "stock"}]
    assert body["max_tokens"] == MAX_TOKENS
    assert body["output_config"] == {"effort": EFFORT}
    assert "thinking" not in body  # pensée adaptative par défaut
    assert llm.last_usage == Usage("claude-haiku-5-5", 1200, 300)
    assert llm.last_usage.cost_usd == pytest.approx((1200 * 0.10 + 300 * 0.50) / 1e6)


def test_usages_accumulate_over_regenerations(httpx2):
    llm = _client(lambda r: httpx2.Response(200, json=_message()))
    llm.complete(MESSAGES)
    llm.complete(MESSAGES + [{"role": "assistant", "content": "x"}, {"role": "user", "content": "erreurs"}])
    assert len(llm.usages) == 2
    assert sum(u.cost_usd for u in llm.usages) == pytest.approx(2 * llm.last_usage.cost_usd)


def test_refusal_through_sdk_keeps_usage(httpx2):
    refusal = {**_message(stop_reason="refusal"), "content": [],
               "stop_details": {"type": "refusal", "category": "bio", "explanation": None}}
    llm = _client(lambda r: httpx2.Response(200, json=refusal))
    with pytest.raises(LLMUnavailableError, match="bio"):
        llm.complete(MESSAGES)
    assert llm.last_usage is not None  # un refus peut être facturé


def test_max_tokens_through_sdk(httpx2):
    llm = _client(lambda r: httpx2.Response(200, json=_message(stop_reason="max_tokens")))
    with pytest.raises(LLMUnavailableError, match="coupée"):
        llm.complete(MESSAGES)


@pytest.mark.parametrize(("status", "kind"), [
    (400, "invalid_request_error"), (401, "authentication_error"),
    (429, "rate_limit_error"), (529, "overloaded_error"),
])
def test_http_errors_become_unavailable(status, kind, httpx2):
    error = {"type": "error", "error": {"type": kind, "message": "détail de l'API"}}
    llm = _client(lambda r: httpx2.Response(status, json=error))
    with pytest.raises(LLMUnavailableError, match=f"HTTP {status}") as info:
        llm.complete(MESSAGES)
    assert "test-key" not in str(info.value)
    assert llm.last_usage is None


def test_connection_error_becomes_unavailable(httpx2):
    def broken(request):
        raise httpx2.ConnectError("réseau coupé", request=request)

    with pytest.raises(LLMUnavailableError, match="Connexion impossible"):
        _client(broken).complete(MESSAGES)


def test_timeout_becomes_unavailable(httpx2):
    def slow(request):
        raise httpx2.ReadTimeout("trop long", request=request)

    with pytest.raises(LLMUnavailableError, match="Délai"):
        _client(slow).complete(MESSAGES)


def test_invalid_conversation_sends_nothing(httpx2):
    sent: list = []
    llm = _client(lambda r: httpx2.Response(200, json=_message()), sent)
    with pytest.raises(LLMUnavailableError):
        llm.complete(MESSAGES + [{"role": "assistant", "content": "{"}])
    assert sent == []

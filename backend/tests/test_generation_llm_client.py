"""Étape 2 : LLMClient, FakeLLMClient, stub réel et choix par LLM_PROVIDER. Aucun appel réseau."""

import pytest

from app.services.llm.client import LLMClient, LLMUnavailableError
from app.services.llm.factory import get_llm_client, make_llm_client
from app.services.llm.fake import FakeLLMClient
from app.services.llm.real import RealLLMClient
from app.services.llm.settings import LLMSettings, get_llm_settings

MESSAGES = [{"role": "system", "content": "consignes"}, {"role": "user", "content": "stock"}]


# --- FakeLLMClient : file de réponses (tests) -----------------------------------

def test_fake_returns_responses_in_order_and_records_calls():
    llm = FakeLLMClient(['{"a": 1}', "pas du json"])
    assert llm.complete(MESSAGES) == '{"a": 1}'
    assert llm.complete(MESSAGES + [{"role": "user", "content": "erreurs"}]) == "pas du json"
    assert llm.remaining == 0
    assert len(llm.calls) == 2 and llm.calls[1][-1]["content"] == "erreurs"


def test_fake_records_a_copy_of_messages():
    llm = FakeLLMClient(["x"])
    messages = [dict(m) for m in MESSAGES]
    llm.complete(messages)
    messages.append({"role": "user", "content": "ajout après coup"})
    messages[0]["content"] = "modifié"
    assert llm.calls[0] == MESSAGES


def test_fake_raises_queued_exception():
    llm = FakeLLMClient([LLMUnavailableError("panne"), "ok"])
    with pytest.raises(LLMUnavailableError, match="panne"):
        llm.complete(MESSAGES)
    assert llm.complete(MESSAGES) == "ok"


def test_fake_fails_loudly_when_exhausted():
    llm = FakeLLMClient(["seule"])
    llm.complete(MESSAGES)
    with pytest.raises(AssertionError, match="plus de réponse"):
        llm.complete(MESSAGES)


# --- FakeLLMClient : responder (développement) ----------------------------------

def test_fake_responder_receives_messages():
    llm = FakeLLMClient(responder=lambda msgs: f"{len(msgs)} messages")
    assert llm.complete(MESSAGES) == "2 messages"
    assert llm.remaining == 0


def test_fake_without_configuration_is_unavailable():
    with pytest.raises(LLMUnavailableError):
        FakeLLMClient().complete(MESSAGES)


def test_fake_rejects_both_modes():
    with pytest.raises(ValueError):
        FakeLLMClient(["x"], responder=lambda m: "y")


# --- Client réel sans clé (détails : test_generation_real.py) -----------------------

def test_real_client_without_key_is_unavailable_without_network():
    with pytest.raises(LLMUnavailableError, match="Clé absente"):
        RealLLMClient().complete(MESSAGES)


# --- Choix par LLM_PROVIDER ------------------------------------------------------

def _clients_satisfy_protocol(client: LLMClient) -> str:
    return client.provider


@pytest.mark.parametrize(("provider", "cls", "name"),
                         [("fake", FakeLLMClient, "fake"),
                          ("real", RealLLMClient, "anthropic/claude-haiku-5-5")])
def test_make_llm_client(provider, cls, name):
    client = make_llm_client(LLMSettings(_env_file=None, llm_provider=provider))
    assert isinstance(client, cls) and _clients_satisfy_protocol(client) == name


def test_get_llm_client_reads_environment(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "real")
    get_llm_settings.cache_clear()
    try:
        assert isinstance(get_llm_client(), RealLLMClient)
    finally:
        get_llm_settings.cache_clear()


def test_get_llm_client_usable_as_fastapi_dependency():
    """Sans paramètre : FastAPI n'attend rien de la requête pour cette dépendance."""
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()

    @app.get("/provider")
    def provider(llm: LLMClient = Depends(get_llm_client)) -> dict:
        return {"provider": llm.provider}

    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(["x"])
    with TestClient(app) as client:
        assert client.get("/provider").json() == {"provider": "fake"}

"""Tests des connecteurs du banc d'essai (eval/providers.py), sans aucun appel réseau."""

from __future__ import annotations

import base64
import json
import urllib.error

import pytest

from app.services.llm.client import LLMUnavailableError
from eval import providers
from eval.providers import (
    AnthropicVisionClient,
    OpenAIVisionClient,
    post_json,
    read_key,
)

IMAGE = b"\xff\xd8\xff-photo"


class FakePost:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def __call__(self, url, headers, payload, timeout):
        self.calls.append((url, headers, payload, timeout))
        if self.error:
            raise self.error
        return self.response


def test_anthropic_builds_request_and_returns_text_and_usage():
    post = FakePost({"content": [{"type": "text", "text": '{"items": []}'}], "usage": {"input_tokens": 1200, "output_tokens": 80}})
    client = AnthropicVisionClient("claude-haiku-5-5", api_key="cle-test", post=post)
    assert client.extract(IMAGE, "image/jpeg", "SYSTEME", "CONSIGNE") == '{"items": []}'
    url, headers, payload, _ = post.calls[0]
    assert url == AnthropicVisionClient.URL
    assert headers["x-api-key"] == "cle-test" and "anthropic-version" in headers
    assert payload["model"] == "claude-haiku-5-5" and payload["system"] == "SYSTEME"
    image_block, text_block = payload["messages"][0]["content"]
    assert image_block["source"]["media_type"] == "image/jpeg"
    assert base64.b64decode(image_block["source"]["data"]) == IMAGE
    assert text_block["text"] == "CONSIGNE"
    assert client.last_usage == (1200, 80)


def test_anthropic_without_text_is_unavailable():
    client = AnthropicVisionClient("m", api_key="k", post=FakePost({"content": []}))
    with pytest.raises(LLMUnavailableError):
        client.extract(IMAGE, "image/png", "s", "i")


def test_openai_builds_request_and_returns_text_and_usage():
    post = FakePost({"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 900, "completion_tokens": 60}})
    client = OpenAIVisionClient("gpt-5.4-mini", api_key="cle-test", post=post)
    assert client.extract(IMAGE, "image/png", "SYSTEME", "CONSIGNE") == "{}"
    _, headers, payload, _ = post.calls[0]
    assert headers["Authorization"] == "Bearer cle-test"
    assert payload["messages"][0] == {"role": "system", "content": "SYSTEME"}
    image_part = payload["messages"][1]["content"][1]
    assert image_part["image_url"]["url"].startswith("data:image/png;base64,")
    assert client.last_usage == (900, 60)


def test_openai_unexpected_shape_is_unavailable():
    client = OpenAIVisionClient("m", api_key="k", post=FakePost({"choices": []}))
    with pytest.raises(LLMUnavailableError):
        client.extract(IMAGE, "image/png", "s", "i")


def test_network_error_propagates_as_unavailable():
    client = AnthropicVisionClient("m", api_key="k", post=FakePost(error=LLMUnavailableError("HTTP 529")))
    with pytest.raises(LLMUnavailableError, match="529"):
        client.extract(IMAGE, "image/jpeg", "s", "i")


def test_read_key_prefers_environment_then_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("AUTRE=x\nANTHROPIC_API_KEY='cle-fichier'\n", encoding="utf-8")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert read_key("ANTHROPIC_API_KEY", env_file) == "cle-fichier"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "cle-env")
    assert read_key("ANTHROPIC_API_KEY", env_file) == "cle-env"


def test_missing_key_message_names_the_variable_not_a_value(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(LLMUnavailableError, match="OPENAI_API_KEY"):
        read_key("OPENAI_API_KEY", tmp_path / "absent.env")


def test_post_json_http_error_hides_secrets(monkeypatch):
    class Boom(urllib.error.HTTPError):
        def read(self):
            return b'{"error": "overloaded"}'

    def fake_urlopen(request, timeout):
        raise Boom(request.full_url, 529, "overloaded", {}, None)

    monkeypatch.setattr(providers.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(LLMUnavailableError) as info:
        post_json("https://exemple.test", {"x-api-key": "SECRET"}, {}, 1.0)
    assert "529" in str(info.value) and "SECRET" not in str(info.value)


def test_factories_carry_model_and_prices():
    haiku, sonnet, mini = providers.anthropic_haiku(), providers.anthropic_sonnet(), providers.openai_mini()
    assert (haiku.model, haiku.price_in, haiku.price_out) == ("claude-haiku-5-5", 0.10, 0.50)
    assert (sonnet.model, sonnet.price_in) == ("claude-sonnet-5-5", 2.0)
    assert mini.model == "gpt-5.4-mini"
    json.dumps({"ok": True})  # les fabriques n'appellent rien : aucune clé requise

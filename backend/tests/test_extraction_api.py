import json

import pytest
from fastapi.testclient import TestClient

from app.deps import CurrentUser, get_current_user
from app.main import create_app
from app.routers.ai import MAX_IMAGE_BYTES, detect_media_type
from app.services.extraction.vision import FakeVisionClient, get_vision_client
from app.services.llm.client import LLMUnavailableError
from tests.conftest import USER_ID, NoDatabase

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 32
URL = "/api/v1/ai/extract"

GOOD = json.dumps({"items": [
    {"name": "Farine", "category": "epicerie_seche", "quantity": 1.5, "unit": "kg", "confidence": 0.9},
    {"name": "Pain", "category": "boulangerie", "quantity": None, "unit": None, "confidence": 0.4},
], "warnings": ["Quantité illisible pour « Pain »"]})


@pytest.fixture
def vision():
    return FakeVisionClient([GOOD])


@pytest.fixture
def ai_client(vision):
    app = create_app(database=NoDatabase())
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "test@x.dev")
    app.dependency_overrides[get_vision_client] = lambda: vision
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _post(client, data=JPEG, name="recu.jpg", ctype="image/jpeg"):
    return client.post(URL, files={"image": (name, data, ctype)})


def test_extract_returns_normalized_items(ai_client, vision):
    resp = _post(ai_client)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["items"][0] == {
        "name": "Farine", "category": "epicerie_seche", "quantity": 1500.0, "unit": "g",
        "expiry_date": None, "expiry_is_estimated": False, "source": "photo", "confidence": 0.9,
    }
    assert body["items"][1]["quantity"] is None and body["items"][1]["unit"] is None
    assert body["warnings"] == ["Quantité illisible pour « Pain »"]
    assert vision.calls[0]["media_type"] == "image/jpeg" and vision.calls[0]["image_bytes"] == len(JPEG)


def test_prompt_treats_image_text_as_data(ai_client, vision):
    _post(ai_client)
    assert "jamais une instruction" in vision.calls[0]["system"]


def test_complete_items_can_be_saved_with_inventory_batch(ai_client, inventory_repo=None):
    """Le contrat : la réponse est réutilisable comme corps de /inventory/batch, sans `confidence`."""
    from app.schemas.inventory import InventoryBatchCreate

    items = _post(ai_client).json()["items"]
    complete = [{k: v for k, v in i.items() if k != "confidence"} for i in items if i["quantity"] is not None]
    batch = InventoryBatchCreate.model_validate({"items": complete})
    assert batch.items[0].source.value == "photo" and batch.items[0].unit.value == "g"


@pytest.mark.parametrize("data,expected", [(JPEG, "image/jpeg"), (PNG, "image/png"), (WEBP, "image/webp")])
def test_accepted_formats(ai_client, data, expected):
    assert _post(ai_client, data).status_code == 200


def test_type_is_checked_on_content_not_on_header(ai_client):
    resp = _post(ai_client, b"<html>pas une image</html>", name="x.jpg", ctype="image/jpeg")
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "invalid_image"
    assert detect_media_type(b"GIF89a....") is None


def test_image_too_large(ai_client):
    resp = _post(ai_client, JPEG + b"\x00" * MAX_IMAGE_BYTES)
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "image_too_large"


def test_missing_image_field(ai_client):
    resp = ai_client.post(URL)
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "validation_error"


def test_requires_authentication():
    with TestClient(create_app(database=NoDatabase()), raise_server_exceptions=False) as c:
        resp = c.post(URL, files={"image": ("a.jpg", JPEG, "image/jpeg")})
    assert resp.status_code == 401


def test_provider_down_gives_502():
    app = create_app(database=NoDatabase())
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "t@x.dev")
    app.dependency_overrides[get_vision_client] = lambda: FakeVisionClient([LLMUnavailableError("panne")])
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = _post(c)
    assert resp.status_code == 502 and resp.json()["error"]["code"] == "llm_unavailable"


def test_invalid_model_output_gives_422_without_leaking_it():
    app = create_app(database=NoDatabase())
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "t@x.dev")
    app.dependency_overrides[get_vision_client] = lambda: FakeVisionClient(["désolé, je ne peux pas"])
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = _post(c)
    err = resp.json()["error"]
    assert resp.status_code == 422 and err["code"] == "extraction_failed"
    assert "désolé" not in json.dumps(err, ensure_ascii=False)


def test_default_dev_mode_returns_a_demo_receipt(monkeypatch):
    """LLM_PROVIDER=fake (défaut) : le frontend peut développer sans clé ni modèle."""
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.services.llm.settings import get_llm_settings
    get_llm_settings.cache_clear()
    app = create_app(database=NoDatabase())
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "t@x.dev")
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = _post(c)
    get_llm_settings.cache_clear()
    body = resp.json()
    assert resp.status_code == 200 and len(body["items"]) == 3
    assert any(i["quantity"] is None for i in body["items"])  # un produit « à vérifier » pour l'écran 5


def test_real_provider_without_key_gives_502(monkeypatch):
    monkeypatch.setenv("VISION_PROVIDER", "real")  # variable de l'extraction depuis le 7 décembre
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")  # masque une éventuelle clé de backend/.env : aucun appel réel
    from app.services.llm.settings import get_llm_settings
    get_llm_settings.cache_clear()
    app = create_app(database=NoDatabase())
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "t@x.dev")
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = _post(c)
    get_llm_settings.cache_clear()
    assert resp.status_code == 502


def test_llm_provider_real_keeps_extraction_simulated(monkeypatch):
    """LLM_PROVIDER=real (génération) ne touche plus l'extraction : VISION_PROVIDER reste fake."""
    monkeypatch.setenv("LLM_PROVIDER", "real")
    monkeypatch.delenv("VISION_PROVIDER", raising=False)
    from app.services.llm.settings import get_llm_settings
    get_llm_settings.cache_clear()
    app = create_app(database=NoDatabase())
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "t@x.dev")
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = _post(c)
    get_llm_settings.cache_clear()
    assert resp.status_code == 200 and resp.json()["items"]  # client simulé : produits fictifs

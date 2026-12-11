"""Intégration de bout en bout contre le VRAI backend du membre 2.

Ignoré par défaut. Pour l'exécuter (backend démarré, base avec seed.sql) :

    FRIDGEWISE_INTEGRATION_URL=http://localhost:8000 pytest tests/integration -q
    # PowerShell :
    #   $env:FRIDGEWISE_INTEGRATION_URL="http://localhost:8000"
    #   pytest tests/integration -q

Le test crée puis supprime ses propres données sur le compte de démo.
"""

from __future__ import annotations

import os
import uuid
from datetime import date, timedelta

import pytest

from fridgewise_ui.api.errors import ApiError
from fridgewise_ui.api.http import HttpApi, build_client
from fridgewise_ui.api.mock import DEMO_EMAIL, DEMO_PASSWORD
from fridgewise_ui.contracts import (
    InventoryItemCreate,
    InventoryItemUpdate,
    LoginRequest,
    ProfileUpdate,
    PurchaseRequest,
    ShoppingItemCreate,
)
from tests.conftest import MemoryStore

URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")
pytestmark = pytest.mark.skipif(not URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")


@pytest.fixture
def api() -> HttpApi:
    client = HttpApi(build_client(URL), MemoryStore(None))
    client.login(LoginRequest(email=DEMO_EMAIL, password=DEMO_PASSWORD))
    return client


def _tag() -> str:
    return f"test-{uuid.uuid4().hex[:8]}"


def test_sante_et_categories():
    api = HttpApi(build_client(URL), MemoryStore(None))
    assert api.health()
    assert {c.value for c in api.categories()} >= {"fruits", "autre"}


def test_mauvais_mot_de_passe():
    api = HttpApi(build_client(URL), MemoryStore(None))
    with pytest.raises(ApiError) as exc:
        api.login(LoginRequest(email=DEMO_EMAIL, password="pas-le-bon"))
    assert (exc.value.status, exc.value.code) == (401, "invalid_credentials")
    assert exc.value.message  # message rédigé par le backend


def test_inventaire_de_demo_valide_le_contrat(api):
    items = api.list_inventory()
    assert items, "seed.sql devrait fournir des aliments"
    assert {i.expiry_status for i in items} <= {"expired", "expiring_soon", "ok", "unknown"}


def test_cycle_complet_d_un_aliment(api):
    name = _tag()
    created = api.create_item(
        InventoryItemCreate(
            name=name, category="produits_laitiers", quantity=1.5, unit="l",
            expiry_date=date.today() + timedelta(days=2),
        )
    )  # fmt: skip
    try:
        assert (created.quantity, created.unit, created.expiry_status) == (
            1500,
            "ml",
            "expiring_soon",
        )
        updated = api.update_item(created.id, InventoryItemUpdate(quantity=500, unit="ml"))
        assert updated.quantity == 500
        assert api.get_item(created.id).name == name
    finally:
        api.delete_item(created.id)
    with pytest.raises(ApiError) as exc:
        api.get_item(created.id)
    assert exc.value.status == 404


def test_lot_apres_extraction(api):
    tag = _tag()
    created = api.create_items(
        [
            InventoryItemCreate(name=f"{tag}-a", quantity=2, unit="unit", source="photo",
                                expiry_is_estimated=True),
            InventoryItemCreate(name=f"{tag}-b", quantity=250, unit="g", source="photo"),
        ]
    )  # fmt: skip
    try:
        assert [i.source for i in created] == ["photo", "photo"]
        assert created[0].expiry_is_estimated
    finally:
        for item in created:
            api.delete_item(item.id)


def test_erreur_de_validation_traduite(api):
    with pytest.raises(ApiError) as exc:
        api.create_item(InventoryItemCreate(name=_tag(), quantity=1, unit="boisseaux"))
    assert exc.value.status == 422
    assert exc.value.code == "validation_error"


def test_profil_modifie_puis_restaure(api):
    before = api.get_profile()
    try:
        after = api.update_profile(ProfileUpdate(household_size=3))
        assert after.household_size == 3
    finally:
        api.update_profile(ProfileUpdate(household_size=before.household_size))


def test_liste_epicerie_puis_achat(api):
    name = _tag()
    item = api.add_shopping(ShoppingItemCreate(name=name, quantity=1, unit="l"))
    merged = api.add_shopping(ShoppingItemCreate(name=name, quantity=500, unit="ml"))
    assert merged.id == item.id and merged.quantity == 1500
    bought = api.purchase(item.id, PurchaseRequest(category="boissons"))
    try:
        assert bought.name == name and bought.quantity == 1500
        assert all(s.id != item.id for s in api.list_shopping())
    finally:
        api.delete_item(bought.id)


def test_recettes_lisibles(api):
    for summary in api.list_recipes(limit=5):
        assert api.get_recipe(summary.id).id == summary.id


def test_rafraichissement_rotation_puis_deconnexion(api):
    store = api._store
    old_refresh = store.session.refresh_token.get_secret_value()
    api._refresh()
    new_refresh = store.session.refresh_token.get_secret_value()
    assert new_refresh != old_refresh  # jeton à usage unique, renouvelé
    assert api.get_profile()  # le nouveau jeton d'accès fonctionne
    api.logout()
    assert store.session is None

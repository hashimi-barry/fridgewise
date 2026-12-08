"""Backend simulé : mêmes règles visibles que le vrai (contrat)."""

from __future__ import annotations

from datetime import date

import pytest

from fridgewise_ui.api.errors import ApiError
from fridgewise_ui.api.mock import DEMO_EMAIL, DEMO_PASSWORD, MockApi, normalize_quantity
from fridgewise_ui.contracts import (
    InventoryItemCreate,
    InventoryItemUpdate,
    LoginRequest,
    ProfileUpdate,
    PurchaseRequest,
    RecipeRating,
    ShoppingItemCreate,
    SignUpRequest,
)
from tests.conftest import MemoryStore

TODAY = date(2026, 11, 25)


@pytest.fixture
def api() -> MockApi:
    mock = MockApi(MemoryStore(None), today=TODAY)
    mock.login(LoginRequest(email=DEMO_EMAIL, password=DEMO_PASSWORD))
    return mock


def test_connexion_refusee_sans_bon_mot_de_passe():
    mock = MockApi(MemoryStore(None), today=TODAY)
    with pytest.raises(ApiError) as exc:
        mock.login(LoginRequest(email=DEMO_EMAIL, password="mauvais"))
    assert (exc.value.status, exc.value.code) == (401, "invalid_credentials")


def test_acces_refuse_sans_session():
    with pytest.raises(ApiError) as exc:
        MockApi(MemoryStore(None), today=TODAY).list_inventory()
    assert exc.value.status == 401


def test_inscription_puis_courriel_deja_pris():
    mock = MockApi(MemoryStore(None), today=TODAY)
    mock.signup(SignUpRequest(email="new@x.ca", password="motdepasse"))
    assert mock.list_inventory() == []  # nouveau compte : inventaire vide
    with pytest.raises(ApiError) as exc:
        mock.signup(SignUpRequest(email="NEW@x.ca", password="motdepasse"))
    assert exc.value.code == "email_taken"


@pytest.mark.parametrize(
    ("quantity", "unit", "expected"),
    [
        (1.5, "kg", (1500, "g")),
        (2, "l", (2000, "ml")),
        (25, "cl", (250, "ml")),
        (3, "pc", (3, "unit")),
    ],
)
def test_conversion_des_unites(quantity, unit, expected):
    assert normalize_quantity(quantity, unit) == expected


def test_inventaire_trie_et_statuts_calcules(api):
    items = api.list_inventory()
    statuses = [i.expiry_status for i in items]
    assert statuses[0] == "expired"
    assert statuses[-1] == "unknown"  # sans date en dernier
    days = [i.days_until_expiry for i in items if i.days_until_expiry is not None]
    assert days == sorted(days)
    assert {i.expiry_status for i in api.list_inventory(expiring_within_days=3)} <= {
        "expired",
        "expiring_soon",
    }


def test_seuil_bientot_trois_jours(api):
    status = {i.days_until_expiry: i.expiry_status for i in api.list_inventory()}
    assert status[3] == "expiring_soon"
    assert status[8] == "ok"


def test_lot_tout_ou_rien(api):
    before = len(api.list_inventory())
    with pytest.raises(ApiError):
        api.create_items(
            [
                InventoryItemCreate(name="Lait", quantity=1, unit="l"),
                InventoryItemCreate(name="Bizarre", quantity=1, unit="boisseaux"),
            ]
        )
    assert len(api.list_inventory()) == before


def test_lot_limite_a_50(api):
    with pytest.raises(ApiError) as exc:
        api.create_items(
            [InventoryItemCreate(name=f"x{i}", quantity=1, unit="g") for i in range(51)]
        )
    assert exc.value.status == 422


def test_modification_unite_sans_quantite_refusee(api):
    item = api.list_inventory()[0]
    with pytest.raises(ApiError):
        api.update_item(item.id, InventoryItemUpdate(unit="kg"))
    updated = api.update_item(item.id, InventoryItemUpdate(quantity=0.5, unit="kg"))
    assert (updated.quantity, updated.unit) == (500, "g")


def test_profil_modifiable(api):
    profile = api.update_profile(ProfileUpdate(max_prep_minutes=20, household_size=2))
    assert (profile.max_prep_minutes, profile.household_size) == (20, 2)


def test_consommation_tout_ou_rien_puis_conflit(api):
    recipe = api.list_recipes(status="proposed")[0]
    result = api.consume_recipe(recipe.id)
    assert {line.name for line in result.consumed} == {
        "Œufs",
        "Épinards",
    }  # ciboulette manquante ignorée
    with pytest.raises(ApiError) as exc:
        api.consume_recipe(recipe.id)
    assert exc.value.status == 409


def test_liste_epicerie_fusion_et_achat(api):
    api.add_shopping(ShoppingItemCreate(name="Lait", quantity=1, unit="l"))
    merged = api.add_shopping(ShoppingItemCreate(name=" lait ", quantity=500, unit="ml"))
    assert merged.quantity == 1500
    assert len(api.list_shopping()) == 1
    bought = api.purchase(merged.id, PurchaseRequest(category="produits_laitiers"))
    assert bought.name == "Lait" and bought.quantity == 1500
    assert api.list_shopping() == []


def test_manquants_d_une_recette_ajoutes_une_seule_fois(api):
    recipe = api.list_recipes(status="proposed")[0]
    eggs = next(i for i in api.get_recipe(recipe.id).ingredients if i.name == "Œufs")
    api.delete_item(eggs.inventory_item_id)  # lot disparu : obligatoire à racheter
    result = api.add_missing_from_recipe(recipe.id)
    assert [i.name for i in result.items] == ["Œufs"]  # jamais la ciboulette facultative
    with pytest.raises(ApiError) as exc:
        api.add_missing_from_recipe(recipe.id)
    assert exc.value.code == "already_added"


def test_lot_disparu_bloque_la_preparation(api):
    recipe = api.list_recipes(status="proposed")[0]
    eggs = next(i for i in api.get_recipe(recipe.id).ingredients if i.name == "Œufs")
    api.delete_item(eggs.inventory_item_id)
    after = api.get_recipe(recipe.id)
    removed = next(i for i in after.ingredients if i.name == "Œufs")
    assert removed.is_missing and removed.lot_removed
    assert not after.can_consume
    chives = next(i for i in after.ingredients if i.name == "Ciboulette")
    assert chives.optional and chives.substitute and not chives.lot_removed


def test_note_de_1_a_5_puis_effacee(api):
    recipe = api.list_recipes(status="proposed")[0]
    rated = api.rate_recipe(recipe.id, RecipeRating(rating=4))
    assert rated.rating == 4 and rated.rated_at is not None
    cleared = api.rate_recipe(recipe.id, RecipeRating(rating=None))
    assert cleared.rating is None and cleared.rated_at is None
    api.discard_recipe(recipe.id)
    with pytest.raises(ApiError) as exc:
        api.rate_recipe(recipe.id, RecipeRating(rating=5))
    assert exc.value.code == "conflict"


def test_suggestion_deduit_le_type_de_repas(api):
    from fridgewise_ui.contracts import SuggestionRequest

    result = api.suggest_recipe(SuggestionRequest())
    assert result.meal_type in {"dejeuner", "diner", "souper", "collation"}
    assert result.recipe.status == "proposed" and result.recipe.justification


def test_inventaire_sans_aliment_utilisable(api):
    from fridgewise_ui.contracts import GenerateRequest

    for item in api.list_inventory():
        if item.expiry_status != "expired":
            api.delete_item(item.id)
    with pytest.raises(ApiError) as exc:
        api.generate_recipe(GenerateRequest())
    assert exc.value.code == "empty_inventory"


def test_extraction_simulee_signale_une_ligne_douteuse(api):
    result = api.extract(b"jpeg", "image/jpeg")
    assert any(item.needs_review for item in result.items)
    assert result.warnings


# --- Génération simulée ----------------------------------------------------------------


def test_generation_enregistre_une_recette_avec_les_aliments_urgents(api):
    from fridgewise_ui.contracts import GenerateRequest

    result = api.generate_recipe(GenerateRequest(meal_type="souper", available_minutes=15))
    recipe = result.recipe
    assert recipe.status == "proposed" and recipe.can_consume
    assert recipe.prep_minutes <= 15
    names = [i.name for i in recipe.ingredients]
    assert "Yogourt grec" not in names  # expiré : jamais proposé
    assert names[0] == "Épinards"  # le plus urgent d'abord
    assert api.get_recipe(recipe.id).id == recipe.id


def test_generation_respecte_les_exclusions(api):
    from fridgewise_ui.contracts import GenerateRequest

    api.update_profile(ProfileUpdate(excluded_ingredients=["épinard"]))
    names = [i.name for i in api.generate_recipe(GenerateRequest()).recipe.ingredients]
    assert all("pinard" not in n for n in names)


def test_nouveau_compte_inventaire_vide():
    from fridgewise_ui.contracts import GenerateRequest

    mock = MockApi(MemoryStore(None), today=TODAY)
    mock.signup(SignUpRequest(email="vide@test.ca", password="motdepasse1"))
    with pytest.raises(ApiError) as exc:
        mock.generate_recipe(GenerateRequest())
    assert exc.value.code == "empty_inventory"


def test_exclusions_qui_retirent_tout_le_stock(api):
    from fridgewise_ui.contracts import GenerateRequest

    names = [i.name for i in api.list_inventory()]
    api.update_profile(ProfileUpdate(excluded_ingredients=[n[:30] for n in names][:20]))
    with pytest.raises(ApiError) as exc:
        api.generate_recipe(GenerateRequest())
    assert exc.value.code == "generation_failed"


def test_plat_cible_incomplet_n_enregistre_rien(api):
    from fridgewise_ui.contracts import TargetRequest

    before = len(api.list_recipes())
    result = api.target_dish(TargetRequest(dish="Pâtes à la crème"))
    assert not result.complete and result.recipe is None
    assert {line.name for line in result.classification.missing_required} == {
        "Pâtes",
        "Crème 35 %",
    }
    assert result.classification.missing_optional[0].substitute == "Cheddar"
    assert len(api.list_recipes()) == before


def test_plat_cible_complet_enregistre_la_recette(api):
    from fridgewise_ui.contracts import TargetRequest

    result = api.target_dish(TargetRequest(dish="omelette"))
    assert result.complete and result.recipe is not None
    assert result.classification.available[0].name == "Œufs"
    assert result.recipe.status == "proposed"

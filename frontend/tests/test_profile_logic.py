"""Logique de l'écran Profil (sans Streamlit)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fridgewise_ui.contracts import Profile
from fridgewise_ui.profile import build_profile_update, normalize_tags

PROFILE = Profile(
    id="u", display_name="Awa", dietary_preferences=["végétarien"], excluded_ingredients=[],
    max_prep_minutes=30, household_size=1,
    created_at="2026-11-26T10:00:00Z", updated_at="2026-11-26T10:00:00Z",
)  # fmt: skip


def _update(**overrides):
    values = dict(
        display_name="Awa", dietary_preferences=["végétarien"], excluded_ingredients=[],
        max_prep_minutes=30, household_size=1,
    )  # fmt: skip
    values.update(overrides)
    return build_profile_update(PROFILE, **values)


def test_etiquettes_nettoyees():
    assert normalize_tags(["  sans  gluten ", "Sans gluten", "", "halal"]) == [
        "sans gluten",
        "halal",
    ]


def test_profil_inchange():
    assert _update() is None


def test_profil_seulement_les_champs_modifies():
    assert _update(household_size=3).payload() == {"household_size": 3}


def test_temps_illimite_envoie_null():
    assert _update(max_prep_minutes=None).payload() == {"max_prep_minutes": None}


def test_nom_vide_devient_null():
    assert _update(display_name="   ").payload() == {"display_name": None}


def test_etiquette_trop_longue_refusee():
    with pytest.raises(ValidationError):
        _update(excluded_ingredients=["x" * 41])


@pytest.mark.parametrize("size", [0, 21])
def test_taille_du_foyer_hors_limites(size):
    with pytest.raises(ValidationError):
        _update(household_size=size)

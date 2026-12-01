"""Logique de l'ajout par photo (sans Streamlit)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from fridgewise_ui.contracts import ExtractionResult
from fridgewise_ui.extraction import (
    MAX_IMAGE_BYTES,
    check_image,
    count_to_review,
    rows_to_creates,
    to_rows,
)

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"0" * 100


@pytest.mark.parametrize(("data", "mime"), [(JPEG, "image/jpeg"), (PNG, "image/png"),
                                             (WEBP, "image/webp")])  # fmt: skip
def test_images_reconnues_par_leur_contenu(data, mime):
    assert check_image(data).mime == mime


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "vide"),
        (b"%PDF-1.7 pas une image", "Format non reconnu"),
        (b"RIFF\x00\x00\x00\x00AVI LIST", "Format non reconnu"),
        (b"\xff\xd8\xff" + b"0" * MAX_IMAGE_BYTES, "5 Mo"),
    ],
)
def test_images_refusees(data, message):
    check = check_image(data)
    assert check.mime is None and message in check.error


RESULT = ExtractionResult.model_validate(
    {
        "items": [
            {"name": "Bananes", "quantity": 6, "unit": "unit", "category": "fruits",
             "confidence": 0.9},
            {"name": "Pain", "quantity": None, "unit": None, "category": "boulangerie",
             "confidence": 0.5},
            {"name": "Lait", "quantity": 2, "unit": "boisseau", "confidence": 0.95},
        ]
    }
)  # fmt: skip


def test_lignes_a_verifier_en_premier():
    rows = to_rows(RESULT)
    assert [r["name"] for r in rows][0] == "Pain"
    assert rows[0]["a_verifier"].startswith("⚠")
    assert rows[0]["a_verifier"] == "⚠ quantité · incertain"
    assert count_to_review(rows) == 1


def test_unite_inconnue_videe_pour_etre_choisie():
    lait = next(r for r in to_rows(RESULT) if r["name"] == "Lait")
    assert lait["unit"] is None


def test_lignes_incompletes_bloquent_l_envoi():
    creates, errors = rows_to_creates(to_rows(RESULT))
    assert creates == [] or errors
    assert any(e.startswith("Ligne 1 :") and "quantité" in e for e in errors)
    assert any("unité" in e for e in errors)


def test_lignes_corrigees_envoyees_sans_confidence():
    rows = to_rows(RESULT)
    rows[0].update(quantity=1, unit="unit")
    next(r for r in rows if r["name"] == "Lait").update(unit="l")
    creates, errors = rows_to_creates(rows)
    assert errors == []
    payloads = [c.payload() for c in creates]
    assert all("confidence" not in p and p["source"] == "photo" for p in payloads)
    assert {p["name"] for p in payloads} == {"Pain", "Bananes", "Lait"}


def test_ligne_vide_ignoree_et_valeurs_pandas():
    frame = pd.DataFrame(
        [
            {"a_verifier": "✓", "name": "Yogourt", "quantity": 750.0, "unit": "g",
             "category": "produits_laitiers", "expiry_date": pd.Timestamp("2026-12-01"),
             "estimated": True},
            {"a_verifier": None, "name": None, "quantity": float("nan"), "unit": None,
             "category": None, "expiry_date": pd.NaT, "estimated": None},
        ]
    )  # fmt: skip
    records = frame.astype(object).where(pd.notna(frame), None).to_dict("records")
    creates, errors = rows_to_creates(records)
    assert errors == []
    assert len(creates) == 1
    assert creates[0].expiry_date == date(2026, 12, 1)
    assert creates[0].expiry_is_estimated is True


def test_sans_date_jamais_estimee():
    creates, _ = rows_to_creates(
        [{"name": "Riz", "quantity": 1, "unit": "kg", "category": "epicerie_seche",
          "expiry_date": None, "estimated": True}]
    )  # fmt: skip
    assert creates[0].expiry_is_estimated is False


def test_categorie_inconnue_devient_autre():
    creates, _ = rows_to_creates(
        [{"name": "Truc", "quantity": 1, "unit": "unit", "category": "inventée"}]
    )
    assert creates[0].category == "autre"


def test_rien_a_enregistrer():
    assert rows_to_creates([])[1] == ["Aucun produit à enregistrer."]


def test_plus_de_50_produits_refuse():
    rows = [{"name": f"x{i}", "quantity": 1, "unit": "g"} for i in range(51)]
    assert any("50" in e for e in rows_to_creates(rows)[1])

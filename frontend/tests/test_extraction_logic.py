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
    keep_user_dates,
    proposed_date,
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
    assert rows[0]["a_verifier"] == "⚠ quantité\u2003incertain"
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


SHELF = {"fruits": 5, "boulangerie": 3, "boissons": None}
TODAY_ = date(2026, 12, 8)


def test_date_proposee_selon_la_categorie():
    assert proposed_date("fruits", SHELF, TODAY_) == date(2026, 12, 13)
    assert proposed_date("boissons", SHELF, TODAY_) is None  # trop variable
    assert proposed_date(None, SHELF, TODAY_) is None


def test_dates_manquantes_preremplies_et_estimees():
    rows = {r["name"]: r for r in to_rows(RESULT, SHELF, TODAY_)}
    assert rows["Bananes"]["expiry_date"] == date(2026, 12, 13)
    assert rows["Bananes"]["estimated"] and rows["Bananes"]["prefilled"]
    assert rows["Pain"]["expiry_date"] == date(2026, 12, 11)
    assert rows["Lait"]["expiry_date"] is None and not rows["Lait"]["prefilled"]


def test_date_proposee_gardee_reste_estimee():
    rows = to_rows(RESULT, SHELF, TODAY_)
    kept = keep_user_dates(rows, [dict(r) for r in rows])
    bananas = next(r for r in kept if r["name"] == "Bananes")
    assert bananas["estimated"] is True


def test_date_proposee_modifiee_devient_saisie():
    rows = to_rows(RESULT, SHELF, TODAY_)
    edited = [dict(r) for r in rows]
    for row in edited:
        if row["name"] == "Bananes":
            row["expiry_date"] = pd.Timestamp("2026-12-20")
    bananas = next(r for r in keep_user_dates(rows, edited) if r["name"] == "Bananes")
    assert bananas["estimated"] is False


def test_date_proposee_effacee_part_sans_date():
    rows = to_rows(RESULT, SHELF, TODAY_)
    edited = [{**r, "expiry_date": None} if r["name"] == "Bananes" else dict(r) for r in rows]
    edited = [{**r, "quantity": r["quantity"] or 1, "unit": r["unit"] or "unit"} for r in edited]
    creates, errors = rows_to_creates(keep_user_dates(rows, edited))
    assert errors == []
    bananas = next(c for c in creates if c.name == "Bananes")
    assert bananas.expiry_date is None and bananas.expiry_is_estimated is False


# --- Doublons d'un même reçu ----------------------------------------------------------

from fridgewise_ui.extraction import (  # noqa: E402
    count_to_save,
    describe_duplicates,
    find_duplicates,
    merge_rows,
    name_key,
)


def _row(
    name, quantity, unit, expiry=None, *, category="autre", note="✓", estimated=False, **extra
):
    return {
        "a_verifier": note, "name": name, "quantity": quantity, "unit": unit, "category": category,
        "expiry_date": expiry, "estimated": estimated, "prefilled": False, "remove": False, **extra,
    }  # fmt: skip


def test_nom_comparable_sans_accents_casse_ni_pluriel():
    assert name_key("Bananes") == name_key("  banane ") == name_key("BANANES")
    assert name_key("Pâtes") == name_key("pates")
    assert name_key("Œufs") != name_key("Lait")
    assert name_key("") == "" and name_key(None) == ""


def test_doublons_meme_nom_et_meme_famille_d_unite():
    rows = [
        _row("Bananes", 6, "unit"), _row("Lait", 1, "l"), _row("banane", 2, "unit"),
        _row("Lait", 500, "ml"), _row("Riz", 1, "kg"), _row("Riz", 2, "unit"),
    ]  # fmt: skip
    # le riz en kg et le riz à l'unité ne se fusionnent pas : la somme n'aurait aucun sens
    assert find_duplicates(rows) == [[0, 2], [1, 3]]


def test_ligne_retiree_n_est_pas_un_doublon():
    rows = [_row("Pain", 1, "unit"), _row("Pain", 1, "unit", remove=True)]
    assert find_duplicates(rows) == []


def test_fusion_additionne_en_convertissant_les_unites():
    rows = [_row("Lait", 1, "l"), _row("Pain", 1, "unit"), _row("Lait", 500, "ml")]
    merged, gone = merge_rows(rows)
    assert gone == 1
    assert [r["name"] for r in merged] == ["Lait", "Pain"]  # la première ligne garde sa place
    assert merged[0]["quantity"] == 1500 and merged[0]["unit"] == "ml"


def test_fusion_garde_la_date_la_plus_proche_et_son_caractere_estime():
    rows = [
        _row("Yogourt", 1, "unit", date(2026, 12, 20), estimated=False),
        _row("Yogourt", 2, "unit", date(2026, 12, 12), estimated=True),
    ]
    merged, _ = merge_rows(rows)
    assert merged[0]["quantity"] == 3
    assert merged[0]["expiry_date"] == date(2026, 12, 12) and merged[0]["estimated"] is True


def test_fusion_quantite_manquante_reste_a_verifier_sinon_elle_se_complete():
    unknown = [
        _row("Oignon", None, None, note="⚠ quantité"),
        _row("Oignon", None, None, note="⚠ quantité"),
    ]
    merged, _ = merge_rows(unknown)
    assert merged[0]["quantity"] is None and merged[0]["a_verifier"].startswith("⚠")
    mixed = [_row("Sel", None, "g", note="⚠ quantité"), _row("Sel", 500, "g")]
    merged, _ = merge_rows(mixed)
    assert merged[0]["quantity"] == 500 and merged[0]["a_verifier"] == "✓"


def test_fusion_garde_la_premiere_categorie_utile_et_une_incertitude():
    rows = [_row("Tomates", 2, "unit", category="autre", note="⚠ incertain"),
            _row("tomate", 1, "unit", category="legumes")]  # fmt: skip
    merged, _ = merge_rows(rows)
    assert merged[0]["category"] == "legumes" and merged[0]["a_verifier"] == "⚠ incertain"


def test_apercu_des_doublons():
    rows = [_row("Bananes", 6, "unit"), _row("Pain", 1, "unit"), _row("Banane", 2, "unit")]
    (line,) = describe_duplicates(rows, find_duplicates(rows))
    assert line == "Bananes : 2 lignes (n° 1, 3) → 8 unit"


def test_dates_estimees_alignees_par_ligne_d_origine_apres_une_suppression():
    original = [
        {"name": "A", "expiry_date": date(2026, 12, 1), "estimated": True, "prefilled": True},
        {"name": "B", "expiry_date": date(2026, 12, 8), "estimated": True, "prefilled": True},
    ]
    # la ligne 0 est supprimée : B devient la première ligne éditée, sa date n'a pas bougé
    edited = [{"name": "B", "expiry_date": date(2026, 12, 8), "estimated": True}]
    assert keep_user_dates(original, edited, ids=[1])[0]["estimated"] is True
    # sans identifiant, B serait comparée à la date de A : bug corrigé
    assert keep_user_dates(original, edited)[0]["estimated"] is False


def test_ligne_retiree_ignoree_a_l_enregistrement_et_numerotation_conservee():
    rows = [_row("Pain", 1, "unit", remove=True), _row("Lait", None, "unit")]
    creates, errors = rows_to_creates(rows)
    assert creates == [] and errors == ["Ligne 2 : indiquez une quantité supérieure à 0."]
    assert count_to_save(rows) == 1
    assert count_to_save([_row("", None, None, category=None)]) == 0


# --- Grosses photos : réduites, pas refusées --------------------------------------------

import io  # noqa: E402
import os  # noqa: E402

from PIL import Image  # noqa: E402

from fridgewise_ui.extraction import MAX_UPLOAD_BYTES, prepare_image  # noqa: E402


def _noisy_jpeg(side: int, quality: int = 95) -> bytes:
    """Photo bruitée : le bruit ne se compresse pas, donc le fichier est lourd."""
    picture = Image.frombytes("RGB", (side, side), os.urandom(side * side * 3))
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def test_petite_photo_inchangee():
    prepared = prepare_image(JPEG)
    assert prepared.data == JPEG and prepared.mime == "image/jpeg" and not prepared.resized


def test_photo_de_plus_de_5_mo_reduite_au_lieu_d_etre_refusee():
    big = _noisy_jpeg(2300)
    assert MAX_IMAGE_BYTES < len(big) < MAX_UPLOAD_BYTES  # sinon le test ne prouve rien
    prepared = prepare_image(big)
    assert prepared.error is None and prepared.resized and prepared.mime == "image/jpeg"
    assert len(prepared.data) <= MAX_IMAGE_BYTES
    assert check_image(prepared.data).mime == "image/jpeg"  # le serveur l'acceptera
    with Image.open(io.BytesIO(prepared.data)) as out:
        assert max(out.size) <= 2000


def test_photo_trop_lourde_meme_pour_la_reduction():
    prepared = prepare_image(b"\xff\xd8\xff" + b"0" * MAX_UPLOAD_BYTES)
    assert prepared.error == "Image trop lourde : 25 Mo au maximum." and prepared.data == b""


def test_gros_fichier_qui_n_est_pas_une_image():
    prepared = prepare_image(b"%PDF-1.7" + b"0" * (MAX_IMAGE_BYTES + 10))
    assert prepared.error and "Format non reconnu" in prepared.error


def test_gros_fichier_corrompu_message_clair():
    prepared = prepare_image(b"\xff\xd8\xff" + b"0" * (MAX_IMAGE_BYTES + 10))
    assert prepared.error == "Cette image n'a pas pu être lue : essayez une autre photo."


def test_image_vide():
    assert prepare_image(b"").error == "L'image est vide."


def _heic_bytes() -> bytes:
    pillow_heif = pytest.importorskip("pillow_heif")
    pillow_heif.register_heif_opener()
    buffer = io.BytesIO()
    Image.new("RGB", (400, 300), (120, 200, 90)).save(buffer, "HEIF")
    return buffer.getvalue()


def test_photo_heic_convertie_en_jpeg():
    prepared = prepare_image(_heic_bytes())
    assert prepared.error is None
    assert prepared.mime == "image/jpeg"
    assert prepared.resized
    assert prepared.data[:3] == b"\xff\xd8\xff"


def test_heic_corrompu_refuse_proprement():
    fake = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64
    prepared = prepare_image(fake)
    assert prepared.data == b""
    assert prepared.error


def test_a_verifier_ignore_les_lignes_retirees_ou_completees():
    from fridgewise_ui.extraction import count_to_review

    rows = [
        {"a_verifier": "⚠ quantité", "quantity": None, "unit": None, "remove": False},
        {"a_verifier": "⚠ quantité", "quantity": 2, "unit": "unit", "remove": False},
        {"a_verifier": "⚠ incertain", "quantity": 1, "unit": "g", "remove": False},
        {"a_verifier": "⚠ incertain", "quantity": 1, "unit": "g", "remove": True},
        {"a_verifier": "✓", "quantity": 1, "unit": "g", "remove": False},
    ]
    assert count_to_review(rows) == 2

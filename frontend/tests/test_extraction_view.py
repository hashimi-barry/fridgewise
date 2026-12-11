"""Parcours photo → analyse → correction → enregistrement (AppTest, backend simulé)."""

from __future__ import annotations

import os
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui import state
from fridgewise_ui.contracts import ExtractionResult
from tests.conftest import login_demo, plain, shows

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PNG = ("recu.png", b"\x89PNG\r\n\x1a\n" + b"0" * 200, "image/png")
EDITOR = "fw-confirm-editor"


@pytest.fixture
def at(monkeypatch) -> AppTest:
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "mock")
    app = login_demo(AppTest.from_file(APP, default_timeout=20).run())
    app.switch_page("views/add_items.py").run()
    assert not app.exception
    return app


def _button(at, label):
    return next(b for b in at.button if b.label.startswith(label))


def _analyse(at) -> AppTest:
    at.file_uploader(key="fw-add-upload").set_value(PNG).run()
    _button(at, "Analyser l'image").click().run()
    assert shows(at, "Confirmer les produits")  # st.switch_page exécuté par l'écran
    # AppTest revient à la page fixée par le test à l'exécution suivante ; dans le vrai
    # Streamlit, l'utilisateur reste sur la confirmation. On fixe donc cette page.
    return at.switch_page("views/confirm_extraction.py").run()


def test_bouton_desactive_sans_image(at):
    assert _button(at, "Analyser l'image").disabled


def test_fichier_qui_n_est_pas_une_image(at):
    at.file_uploader(key="fw-add-upload").set_value(("faux.png", b"%PDF-1.7", "image/png")).run()
    _button(at, "Analyser l'image").click().run()
    assert any("Format non reconnu" in e.value for e in at.error)


def test_analyse_mene_a_la_confirmation(at):
    at = _analyse(at)
    assert not at.exception
    assert shows(at, "Confirmer les produits")
    assert any("1 produit(s) à vérifier" in w.value for w in at.warning)
    assert at.data_editor(key=EDITOR).value.iloc[0]["name"] == "Pain de blé"


def test_enregistrement_bloque_tant_qu_une_ligne_est_incomplete(at):
    at = _analyse(at)
    _button(at, "Enregistrer").click().run()
    assert any("Ligne 1" in e.value for e in at.error)
    assert shows(at, "Confirmer les produits")


def test_correction_puis_enregistrement(at):
    at = _analyse(at)
    at.session_state[EDITOR] = {
        "edited_rows": {0: {"quantity": 1, "unit": "unit"}},
        "added_rows": [],
        "deleted_rows": [],
    }
    at.run()
    _button(at, "Enregistrer").click().run()
    assert not at.exception
    assert shows(at, "Mon inventaire")
    assert any("3 produit(s) ajouté(s)" in plain(s.value) for s in at.success)
    names = [m.value for m in at.markdown if m.value.startswith("**")]
    assert "**Pain de blé**" in names and "**Bananes**" in names


def test_suppression_d_une_ligne_douteuse(at):
    at = _analyse(at)
    at.session_state[EDITOR] = {"edited_rows": {}, "added_rows": [], "deleted_rows": [0]}
    at.run()
    _button(at, "Enregistrer").click().run()
    assert any("2 produit(s) ajouté(s)" in plain(s.value) for s in at.success)


def test_date_proposee_pour_un_produit_sans_date(at):
    _analyse(at)
    frame = at.data_editor(key="fw-confirm-editor").value
    bananas = frame[frame["name"] == "Bananes"].iloc[0]
    assert bananas["expiry_date"].date() == date.today() + timedelta(days=5)  # fruits
    assert bool(bananas["estimated"])
    assert any("une date est proposée" in plain(c.value) for c in at.caption)


def test_recommencer_vide_l_analyse(at):
    at = _analyse(at)
    _button(at, "Recommencer").click().run()
    assert any("Aucune analyse en attente" in i.value for i in at.info)


def test_confirmation_sans_analyse(at):
    at.switch_page("views/confirm_extraction.py").run()
    assert any("Aucune analyse en attente" in i.value for i in at.info)


# --- Contre le vrai backend (facultatif) ----------------------------------------

LIVE_URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")
live = pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")


@pytest.fixture
def live_at(monkeypatch) -> AppTest:
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "http")
    monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", LIVE_URL or "")
    app = login_demo(AppTest.from_file(APP, default_timeout=20).run())
    app.switch_page("views/add_items.py").run()
    return app


@live
def test_vrai_backend_extraction_propose_des_produits_a_confirmer(live_at):
    # LLM simulé côté serveur (LLM_PROVIDER=fake) : trois produits, dont un à vérifier.
    live_at.file_uploader(key="fw-add-upload").set_value(PNG).run()
    _button(live_at, "Analyser l'image").click().run()
    assert not live_at.exception
    pending = live_at.session_state[state.PENDING_EXTRACTION]
    assert pending is not None and pending.items
    assert any(item.needs_review for item in pending.items)


@live
def test_vrai_backend_confirmation_enregistre_le_lot(live_at):
    tag = f"Test {uuid.uuid4().hex[:6]}"
    live_at.session_state[state.PENDING_EXTRACTION] = ExtractionResult.model_validate(
        {"items": [{"name": f"{tag} a", "quantity": 2, "unit": "unit", "confidence": 0.9},
                   {"name": f"{tag} b", "quantity": 250, "unit": "g", "confidence": 0.95}]}
    )  # fmt: skip
    live_at.switch_page("views/confirm_extraction.py").run()
    _button(live_at, "Enregistrer").click().run()
    assert any("2 produit(s) ajouté(s)" in plain(s.value) for s in live_at.success)
    # Nettoyage dans la vraie base
    live_at.switch_page("views/inventory.py").run()
    for suffix in ("a", "b"):
        live_at.text_input(key="fw-inv-query").input(f"{tag} {suffix}").run()
        next(b for b in live_at.button if b.label == "Supprimer").click().run()
        next(b for b in live_at.button if (b.key or "").startswith("delete-ok")).click().run()
    live_at.text_input(key="fw-inv-query").input(tag).run()
    assert any("Aucun aliment" in i.value for i in live_at.info)


# --- Doublons d'un même reçu ------------------------------------------------------------


def _line(name, quantity, unit, category):
    return {
        "name": name,
        "quantity": quantity,
        "unit": unit,
        "category": category,
        "confidence": 0.9,
    }


def _with_duplicates(at) -> AppTest:
    items = [
        _line("Bananes", 6, "unit", "fruits"),
        _line("Lait", 1, "l", "produits_laitiers"),
        _line("banane", 2, "unit", "fruits"),
        _line("Lait", 500, "ml", "produits_laitiers"),
        _line("Pain", 1, "unit", "boulangerie"),
    ]
    at.session_state[state.PENDING_EXTRACTION] = ExtractionResult.model_validate({"items": items})
    return at.switch_page("views/confirm_extraction.py").run()


def test_doublons_signales_avec_apercu(at):
    at = _with_duplicates(at)
    assert not at.exception
    text = " ".join(plain(m.value) for m in at.markdown) + " ".join(
        plain(c.value) for c in at.caption
    )
    assert "2 produit(s) en double" in text
    assert "Bananes : 2 lignes" in text and "Lait : 2 lignes" in text
    assert at.data_editor(key=EDITOR).value.shape[0] == 5  # rien n'est fusionné sans clic


def test_fusion_des_doublons_puis_enregistrement(at):
    at = _with_duplicates(at)
    _button(at, "Fusionner les doublons").click().run()
    assert not at.exception
    assert any("2 ligne(s) fusionnée(s)" in plain(s.value) for s in at.success)
    frame = at.data_editor(key=f"{EDITOR}-1").value
    assert list(frame["name"]) == ["Bananes", "Lait", "Pain"]
    assert list(frame["quantity"]) == [8, 1500, 1] and list(frame["unit"]) == ["unit", "ml", "unit"]
    assert not any("en double" in plain(m.value) for m in at.markdown)  # plus de doublon à signaler
    _button(at, "Enregistrer 3").click().run()
    assert any("3 produit(s) ajouté(s)" in plain(s.value) for s in at.success)


def test_retirer_une_ligne_sans_la_supprimer(at):
    at = _with_duplicates(at)
    at.session_state[EDITOR] = {
        "edited_rows": {4: {"remove": True}},
        "added_rows": [],
        "deleted_rows": [],
    }
    at.run()
    assert any(b.label == "Enregistrer 4 produit(s)" for b in at.button)
    _button(at, "Enregistrer 4").click().run()
    assert any("4 produit(s) ajouté(s)" in plain(s.value) for s in at.success)


def test_une_ligne_retiree_n_est_pas_un_doublon(at):
    at = _with_duplicates(at)
    at.session_state[EDITOR] = {
        "edited_rows": {2: {"remove": True}, 3: {"remove": True}},
        "added_rows": [],
        "deleted_rows": [],
    }
    at.run()
    assert not any("en double" in plain(m.value) for m in at.markdown)


def test_grosse_photo_reduite_puis_analysee(at):
    import io

    from PIL import Image

    side = 2300  # bruit : ~7 Mo en JPEG, donc au-dessus de la limite de 5 Mo du serveur
    picture = Image.frombytes("RGB", (side, side), os.urandom(side * side * 3))
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=95)
    assert len(buffer.getvalue()) > 5 * 1024 * 1024
    at.file_uploader(key="fw-add-upload").set_value(
        ("grosse.jpg", buffer.getvalue(), "image/jpeg")
    ).run()
    _button(at, "Analyser l'image").click().run()
    assert not at.exception and not at.error
    assert shows(at, "Confirmer les produits")  # elle est passée au lieu d'être refusée

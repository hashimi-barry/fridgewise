"""Écran Liste d'épicerie dans l'interface (AppTest)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import login_demo

APP = str(Path(__file__).resolve().parent.parent / "app.py")
LIVE_URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")
live = pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")


def _open(monkeypatch, page: str, *, url: str | None = None) -> AppTest:
    if url:
        monkeypatch.setenv("FRIDGEWISE_API_MODE", "http")
        monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", url)
    else:
        monkeypatch.setenv("FRIDGEWISE_API_MODE", "mock")
    app = login_demo(AppTest.from_file(APP, default_timeout=20).run())
    app.switch_page(f"views/{page}").run()
    assert not app.exception
    return app


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def _successes(at):
    return [s.value for s in at.success]


# --- Liste d'épicerie -------------------------------------------------------------


def _shop_labels(at):
    return [c.label for c in at.checkbox if (c.key or "").startswith("shop-check-")]


def _add(at, name, quantity=None, unit=None):
    at.text_input(key="fw-shop-name").input(name)
    if quantity is not None:
        at.number_input(key="fw-shop-qty").set_value(quantity)
    if unit is not None:
        at.selectbox(key="fw-shop-unit").set_value(unit)
    return _button(at, "Ajouter à la liste").click().run()


def test_liste_vide(monkeypatch):
    at = _open(monkeypatch, "shopping_list.py")
    assert any("liste est vide" in m.value for m in at.markdown)


def test_ajout_et_fusion_des_doublons(monkeypatch):
    at = _open(monkeypatch, "shopping_list.py")
    _add(at, "Lait", 1, "l")
    _add(at, "lait", 500, "ml")
    labels = _shop_labels(at)
    assert len(labels) == 1
    assert "1,5 l" in labels[0].replace("\\", "")


def test_cocher_puis_retirer_les_articles_coches(monkeypatch):
    at = _open(monkeypatch, "shopping_list.py")
    _add(at, "Pain")
    _add(at, "Sel")
    next(c for c in at.checkbox if "Pain" in c.label).check().run()
    assert any("Dans le panier (1)" == s.value for s in at.subheader)
    _button(at, "Retirer les articles cochés").click().run()
    assert [label.replace("\\", "") for label in _shop_labels(at)] == ["Sel"]


def test_achete_range_dans_l_inventaire(monkeypatch):
    at = _open(monkeypatch, "shopping_list.py")
    _add(at, "Tofu", 400, "g")
    _button(at, "Acheté").click().run()
    _button(at, "Ranger dans l'inventaire").click().run()
    assert any("Tofu" in s for s in _successes(at))
    assert _shop_labels(at) == []
    at.switch_page("views/inventory.py").run()
    assert any(m.value == "**Tofu**" for m in at.markdown)


def test_retirer_un_article(monkeypatch):
    at = _open(monkeypatch, "shopping_list.py")
    _add(at, "Moutarde")
    _button(at, "Retirer").click().run()
    assert _shop_labels(at) == []


# --- Contre le vrai backend --------------------------------------------------------


@live
def test_vrai_backend_epicerie_ajout_achat(monkeypatch):
    at = _open(monkeypatch, "shopping_list.py", url=LIVE_URL)
    name = f"Test {uuid.uuid4().hex[:6]}"
    _add(at, name, 2, "unit")
    assert any(name in label for label in _shop_labels(at))
    buy = next(
        b for b in at.button
        if b.label == "Acheté"
        and any(name in c.label for c in at.checkbox if c.key == f"shop-check-{b.key[9:]}")
    )  # fmt: skip
    buy.click().run()
    _button(at, "Ranger dans l'inventaire").click().run()
    assert all(name not in label for label in _shop_labels(at))
    # Nettoyage : l'article acheté est maintenant dans l'inventaire.
    at.switch_page("views/inventory.py").run()
    at.text_input(key="fw-inv-query").input(name).run()
    _button(at, "Supprimer").click().run()
    next(b for b in at.button if (b.key or "").startswith("delete-ok")).click().run()

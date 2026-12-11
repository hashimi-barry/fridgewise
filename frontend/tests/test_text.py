"""Échappement des textes non fiables affichés en Markdown."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui.text import escape_md, spaced


@pytest.mark.parametrize(
    "hostile",
    [
        "![](http://pirate.test/pixel.png)",
        "[cliquez ici](http://pirate.test)",
        ":red[Alerte] :material/warning:",
        "$\\frac{1}{0}$",
        "**gras** _italique_ `code`",
        "a@b.ca",
        "<img src=x onerror=alert(1)>",
    ],
)
def test_syntaxe_neutralisee(hostile):
    escaped = escape_md(hostile)
    for char in "![]():$*_`@<>":
        # Chaque caractère spécial restant est précédé d'une barre oblique.
        positions = [i for i, c in enumerate(escaped) if c == char]
        assert all(escaped[i - 1] == "\\" for i in positions), (char, escaped)


def test_texte_ordinaire_lisible():
    assert escape_md("Lait 2 %") == "Lait 2 %"
    assert escape_md("Épinards frais") == "Épinards frais"


def test_retour_a_la_ligne_aplati():
    assert "\n" not in escape_md("ligne 1\n# titre")


def test_carte_d_aliment_affiche_le_nom_hostile_tel_quel():
    script = """
from fridgewise_ui.components import food_card
food_card(uid="1", name="![](http://pirate.test/x.png)", quantity=1, unit="g",
          expiry_status="ok", days_until_expiry=3)
"""
    path = Path(__file__).parent / "_tmp_card_app.py"
    path.write_text(script, encoding="utf-8")
    try:
        at = AppTest.from_file(str(path), default_timeout=15).run()
        assert not at.exception
        rendered = [m.value for m in at.markdown]
        assert f"**{escape_md('![](http://pirate.test/x.png)')}**" in rendered
    finally:
        path.unlink()


def test_liens_automatiques_casses():
    # Un caractère invisible encadre @, . et : pour empêcher la création de liens.
    assert "\u2060" in escape_md("www.pirate.test")
    assert "\u2060" in escape_md("a@b.ca")


def test_aucun_point_median_ni_tiret_separateur_dans_l_interface():
    # Choix de l'équipe : les informations sont séparées par un blanc, sans « · » ni « — ».
    root = Path(__file__).resolve().parent.parent
    offenders = []
    for path in [*root.glob("fridgewise_ui/**/*.py"), *root.glob("views/*.py"), root / "app.py"]:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            if any(mark in code for mark in ("·", "—", "–")):
                offenders.append(f"{path.relative_to(root)}:{number}")
    assert offenders == []


def test_informations_espacees():
    assert spaced(["Légumes", None, "demain", ""]) == "Légumes demain"

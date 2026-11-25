"""Système de design : jetons, formats et contrastes WCAG du thème."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from fridgewise_ui.design.theme import LOGO_MARK_PATH, LOGO_PATH, STYLES_PATH
from fridgewise_ui.design.tokens import (
    EXPIRY_ORDER,
    EXPIRY_STYLES,
    expiry_detail,
    expiry_style,
    format_quantity,
)

CONFIG = Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml"


# --- Statuts ----------------------------------------------------------------


def test_chaque_statut_du_backend_a_un_style():
    assert set(EXPIRY_STYLES) == {"expired", "expiring_soon", "ok", "unknown"}
    assert set(EXPIRY_ORDER) == set(EXPIRY_STYLES)


def test_statut_toujours_texte_et_icone():
    for style in EXPIRY_STYLES.values():
        assert style.label and style.icon.startswith(":material/")


@pytest.mark.parametrize("value", [None, "", "inattendu"])
def test_statut_inconnu_ne_plante_pas(value):
    assert expiry_style(value) is EXPIRY_STYLES["unknown"]


@pytest.mark.parametrize(
    ("days", "estimated", "expected"),
    [
        (None, True, "aucune date"),
        (-3, False, "depuis 3 jours"),
        (-1, False, "depuis hier"),
        (0, False, "aujourd'hui"),
        (1, True, "demain · estimée"),
        (5, False, "dans 5 jours"),
    ],
)
def test_detail_peremption(days, estimated, expected):
    assert expiry_detail(days, estimated) == expected


@pytest.mark.parametrize(
    ("quantity", "unit", "expected"),
    [
        (1500, "g", "1,5 kg"),
        (750, "g", "750 g"),
        (2000, "ml", "2 l"),
        (3, "unit", "3 u."),
        (0.5, "unit", "0,5 u."),
    ],
)
def test_format_quantite(quantity, unit, expected):
    assert format_quantity(quantity, unit) == expected


# --- Fichiers ----------------------------------------------------------------


def test_ressources_presentes():
    for path in (STYLES_PATH, LOGO_PATH, LOGO_MARK_PATH):
        assert path.is_file()


def test_css_respecte_moins_de_mouvement():
    assert "prefers-reduced-motion" in STYLES_PATH.read_text(encoding="utf-8")


# --- Contrastes (WCAG 2.2, critère 1.4.3 : texte >= 4,5:1) -------------------


def _luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    channels = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


TEXT_KEYS = (
    "textColor",
    "linkColor",
    "redTextColor",
    "orangeTextColor",
    "greenTextColor",
    "grayTextColor",
)


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize("key", TEXT_KEYS)
@pytest.mark.parametrize("surface", ["backgroundColor", "secondaryBackgroundColor"])
def test_contraste_texte(mode, key, surface):
    theme = tomllib.loads(CONFIG.read_text(encoding="utf-8"))["theme"][mode]
    ratio = _contrast(theme[key], theme[surface])
    assert ratio >= 4.5, f"{mode}.{key} sur {surface} : {ratio:.2f}:1"


def _theme(mode: str) -> dict:
    return tomllib.loads(CONFIG.read_text(encoding="utf-8"))["theme"][mode]


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_texte_blanc_des_boutons_primaires(mode):
    # Streamlit écrit le libellé des boutons primaires en blanc.
    ratio = _contrast("#FFFFFF", _theme(mode)["primaryColor"])
    assert ratio >= 4.5, f"{mode} : {ratio:.2f}:1"


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize("surface", ["backgroundColor", "secondaryBackgroundColor"])
def test_primaire_visible_comme_composant(mode, surface):
    # WCAG 1.4.11 : composants d'interface >= 3:1 avec leur fond.
    theme = _theme(mode)
    ratio = _contrast(theme["primaryColor"], theme[surface])
    assert ratio >= 3.0, f"{mode} sur {surface} : {ratio:.2f}:1"

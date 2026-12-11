"""Système de design : jetons, formats et contrastes WCAG du thème."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from fridgewise_ui.design.markup import count_html, ring_html
from fridgewise_ui.design.theme import LOGO_MARK_PATH, LOGO_PATH, STYLES_PATH
from fridgewise_ui.design.tokens import (
    EXPIRY_ORDER,
    EXPIRY_STYLES,
    expiry_detail,
    expiry_style,
    format_quantity,
    freshness,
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
        (1, True, "demain\u2003estimée"),
        (5, False, "dans 5 jours"),
    ],
)
def test_detail_peremption(days, estimated, expected):
    assert expiry_detail(days, estimated) == expected


@pytest.mark.parametrize(
    ("quantity", "unit", "expected"),
    [
        (1500, "g", "1,5 kg"),
        (1260, "g", "1,26 kg"),  # pas arrondi à « 1,3 kg »
        (1005, "g", "1 kg"),
        (750, "g", "750 g"),
        (2000, "ml", "2 l"),
        (3, "unit", "3 u."),
        (0.5, "unit", "0,5 u."),
    ],
)
def test_format_quantite(quantity, unit, expected):
    assert format_quantity(quantity, unit) == expected


@pytest.mark.parametrize(
    ("status", "days", "expected"),
    [
        ("expired", -1, (100, "Périmé", "expired")),
        ("expiring_soon", 0, (95, "Auj.", "soon")),
        ("expiring_soon", 1, (85, "1 j", "soon")),
        ("expiring_soon", 3, (45, "3 j", "soon")),
        ("ok", 7, (21, "7 j", "ok")),
        ("ok", 365, (8, "+99j", "ok")),
        ("unknown", None, (0, "?", "unknown")),
        (None, None, (0, "?", "unknown")),
    ],
)
def test_anneau_de_fraicheur(status, days, expected):
    ring = freshness(status, days)
    assert (ring.percent, ring.label, ring.tone) == expected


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
    "yellowTextColor",
    "greenTextColor",
    "blueTextColor",
    "violetTextColor",
    "grayTextColor",
)

# Fond de l'application, cartes et barre latérale.
SURFACES = ("#13111C", "#1D1A2B", "#100E18")
ON_PRIMARY = "#13111C"  # libellé des boutons citron, imposé par styles.css


def _theme() -> dict:
    return tomllib.loads(CONFIG.read_text(encoding="utf-8"))["theme"]


def test_theme_sombre_unique():
    theme = _theme()
    assert theme["base"] == "dark"
    assert "light" not in theme and "dark" not in theme  # pas de bascule selon la machine
    assert {theme["backgroundColor"], theme["secondaryBackgroundColor"]} <= set(SURFACES)
    assert theme["sidebar"]["backgroundColor"] in SURFACES


@pytest.mark.parametrize("key", TEXT_KEYS)
@pytest.mark.parametrize("surface", SURFACES)
def test_contraste_texte(key, surface):
    ratio = _contrast(_theme()[key], surface)
    assert ratio >= 4.5, f"{key} sur {surface} : {ratio:.2f}:1"


def test_libelle_des_boutons_primaires():
    ratio = _contrast(ON_PRIMARY, _theme()["primaryColor"])
    assert ratio >= 4.5, f"{ratio:.2f}:1"
    css = STYLES_PATH.read_text(encoding="utf-8")
    assert ON_PRIMARY in css and 'kind="primary"' in css  # surcharge bien présente


@pytest.mark.parametrize("surface", SURFACES)
def test_primaire_visible_comme_composant(surface):
    # WCAG 1.4.11 : composants d'interface >= 3:1 avec leur fond.
    ratio = _contrast(_theme()["primaryColor"], surface)
    assert ratio >= 3.0, f"sur {surface} : {ratio:.2f}:1"


def test_polices_auto_hebergees_presentes():
    root = CONFIG.parent.parent
    for face in _theme()["fontFaces"]:
        assert (root / face["url"].replace("app/", "", 1)).is_file(), face["family"]


# --- Fragments HTML statiques (compteurs, anneaux) ------------------------------


def test_compteur_echappe_et_lisible():
    fragment = count_html(7, "warn", 'En "stock" <b>')
    assert 'style="--to: 7"' in fragment and "fw-count--warn" in fragment
    assert '<span class="fw-sr">7</span>' in fragment  # lu par les lecteurs d'écran
    assert "<b>" not in fragment and "&lt;b&gt;" in fragment


def test_compteur_jamais_negatif():
    assert 'data-value="0"' in count_html(-3)


def test_anneau_porte_un_libelle_accessible():
    fragment = ring_html("expiring_soon", 1, True)
    assert 'aria-label="Péremption : demain\u2003estimée"' in fragment
    assert "fw-ring--soon" in fragment and 'style="--to: 85"' in fragment
    assert "<span>1 j</span>" in fragment


def test_css_sans_chevron_brut():
    # st.html passe la feuille par un assainisseur HTML : un « < » la ferait rejeter.
    assert "<" not in STYLES_PATH.read_text(encoding="utf-8")

"""Registre des écrans et construction de la navigation.

Le registre ``PAGES`` est la carte unique de l'application : chaque écran du
document d'organisation (v2) y figure avec l'endpoint backend qu'il consomme.
Les tests vérifient que chaque fichier existe et s'affiche sans erreur.

Contrôle d'accès : une page absente de ``st.navigation`` n'est pas routable,
ni par l'URL ni par ``st.switch_page``. Les écrans privés ne sont donc
enregistrés que lorsque la session est authentifiée.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import streamlit as st

FRONTEND_DIR = Path(__file__).resolve().parent.parent
VIEWS_DIR = FRONTEND_DIR / "views"

Section = Literal["Accueil", "Inventaire", "Cuisine", "Courses", "Compte"]
SECTION_ORDER: tuple[Section, ...] = ("Accueil", "Inventaire", "Cuisine", "Courses", "Compte")


@dataclass(frozen=True, slots=True)
class PageSpec:
    """Description déclarative d'un écran."""

    file: str  # nom du fichier dans views/
    title: str
    url_path: str
    icon: str
    section: Section | None  # None : écran public (non connecté)
    piece: int  # pièce du plan de progression qui livre l'écran
    endpoints: tuple[str, ...] = ()
    hidden: bool = False  # routable mais absent du menu
    default: bool = False
    demo_only: bool = False  # enregistré seulement si FRIDGEWISE_DEMO=1

    @property
    def path(self) -> Path:
        return VIEWS_DIR / self.file

    @property
    def requires_auth(self) -> bool:
        return self.section is not None


PAGES: tuple[PageSpec, ...] = (
    # --- Public ---------------------------------------------------------------
    PageSpec(
        "auth_login.py",
        "Connexion",
        "connexion",
        ":material/login:",
        None,
        3,
        ("POST /api/v1/auth/login", "POST /api/v1/auth/refresh"),
        default=True,
    ),
    PageSpec(
        "auth_signup.py",
        "Inscription",
        "inscription",
        ":material/person_add:",
        None,
        3,
        ("POST /api/v1/auth/signup",),
    ),
    # --- Accueil --------------------------------------------------------------
    PageSpec(
        "dashboard.py",
        "Tableau de bord",
        "tableau-de-bord",
        ":material/home:",
        "Accueil",
        7,
        (
            "GET /api/v1/inventory",
            "GET /api/v1/shopping-list",
            "POST /api/v1/recipes/suggestion",
            "POST /api/v1/recipes/{id}/discard",
        ),
        default=True,
    ),
    # --- Inventaire -----------------------------------------------------------
    PageSpec(
        "inventory.py",
        "Mon inventaire",
        "inventaire",
        ":material/kitchen:",
        "Inventaire",
        4,
        ("GET/POST/PATCH/DELETE /api/v1/inventory", "GET /api/v1/categories"),
    ),
    PageSpec(
        "add_items.py",
        "Ajouter des aliments",
        "ajouter",
        ":material/add_a_photo:",
        "Inventaire",
        5,
        ("POST /api/v1/ai/extract",),
    ),
    PageSpec(
        "confirm_extraction.py",
        "Confirmer les produits",
        "confirmer",
        ":material/fact_check:",
        "Inventaire",
        5,
        ("POST /api/v1/inventory/batch",),
        hidden=True,
    ),
    # --- Cuisine --------------------------------------------------------------
    PageSpec(
        "meal_on_demand.py",
        "Repas sur demande",
        "repas",
        ":material/restaurant:",
        "Cuisine",
        8,
        (
            "POST /api/v1/recipes/generate",
            "GET /api/v1/inventory",
            "GET /api/v1/profile",
            "GET /api/v1/recipes",
        ),
    ),
    PageSpec(
        "target_dish.py",
        "Plat ciblé",
        "plat-cible",
        ":material/search:",
        "Cuisine",
        9,
        (
            "POST /api/v1/recipes/target",
            "POST /api/v1/shopping-list",
            "POST /api/v1/shopping-list/from-recipe/{id}",
        ),
    ),
    PageSpec(
        "recipe.py",
        "Recette",
        "recette",
        ":material/menu_book:",
        "Cuisine",
        8,
        (
            "GET /api/v1/recipes/{id}",
            "POST /api/v1/recipes/{id}/consume",
            "POST /api/v1/recipes/{id}/discard",
            "PUT /api/v1/recipes/{id}/rating",
            "POST /api/v1/shopping-list/from-recipe/{id}",
        ),
        hidden=True,
    ),
    # --- Courses --------------------------------------------------------------
    PageSpec(
        "shopping_list.py",
        "Liste d'épicerie",
        "epicerie",
        ":material/shopping_cart:",
        "Courses",
        9,
        (
            "GET/POST/PATCH/DELETE /api/v1/shopping-list",
            "POST /api/v1/shopping-list/from-recipe/{id}",
            "POST /api/v1/shopping-list/{id}/purchase",
        ),
    ),
    # --- Compte ---------------------------------------------------------------
    PageSpec(
        "profile.py",
        "Profil",
        "profil",
        ":material/person:",
        "Compte",
        6,
        ("GET/PATCH /api/v1/profile",),
    ),
    PageSpec(
        "design_gallery.py",
        "Système de design",
        "design",
        ":material/palette:",
        "Compte",
        1,
        (),
        demo_only=True,
    ),
)


def public_pages() -> list[PageSpec]:
    return [p for p in PAGES if not p.requires_auth]


def private_pages(*, demo: bool = False) -> list[PageSpec]:
    return [p for p in PAGES if p.requires_auth and (demo or not p.demo_only)]


def get_spec(file: str) -> PageSpec:
    for spec in PAGES:
        if spec.file == file:
            return spec
    raise KeyError(f"Écran inconnu dans le registre : {file}")


def _to_st_page(spec: PageSpec) -> st.Page:
    return st.Page(
        spec.path,
        title=spec.title,
        icon=spec.icon,
        url_path=spec.url_path,
        default=spec.default,
        visibility="hidden" if spec.hidden else "visible",
    )


def build_navigation(
    authenticated: bool, *, demo: bool = False
) -> list[st.Page] | dict[str, list[st.Page]]:
    """Construit la structure attendue par ``st.navigation``.

    Non connecté : uniquement les écrans publics.
    Connecté : écrans privés groupés par section, plus la déconnexion.
    Les écrans ``demo_only`` n'existent que si le mode démo est actif.
    """
    if not authenticated:
        return [_to_st_page(p) for p in public_pages()]

    grouped: dict[str, list[st.Page]] = {section: [] for section in SECTION_ORDER}
    for spec in private_pages(demo=demo):
        grouped[spec.section].append(_to_st_page(spec))  # type: ignore[index]
    grouped["Compte"].append(
        st.Page(
            VIEWS_DIR / "logout.py",
            title="Déconnexion",
            icon=":material/logout:",
            url_path="deconnexion",
        )
    )
    return {section: pages for section, pages in grouped.items() if pages}

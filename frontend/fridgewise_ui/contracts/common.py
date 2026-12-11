"""Types partagés du contrat d'API (docs/api-contracts.md, section 0).

Les valeurs reprennent exactement les énumérations du backend. Un test compare
ces listes à l'instantané OpenAPI (``tests/contract/openapi.json``).

Conventions des modèles du frontend :
- réponses du backend : ``extra="ignore"`` (un champ ajouté côté serveur ne casse
  pas l'interface) ;
- corps envoyés au backend : ``extra="forbid"`` (le backend refuse les champs
  inconnus avec un 422, autant l'attraper avant l'envoi).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

Unit = Literal["g", "ml", "unit"]
UNITS: tuple[str, ...] = ("g", "ml", "unit")

Category = Literal[
    "fruits",
    "legumes",
    "viandes",
    "poissons",
    "produits_laitiers",
    "oeufs",
    "boulangerie",
    "epicerie_seche",
    "conserves",
    "surgeles",
    "condiments",
    "boissons",
    "collations",
    "autre",
]
CATEGORIES: tuple[str, ...] = Category.__args__  # type: ignore[attr-defined]

ExpiryStatus = Literal["expired", "expiring_soon", "ok", "unknown"]
ItemSource = Literal["manual", "photo"]
RecipeStatus = Literal["proposed", "consumed", "discarded"]


class ResponseModel(BaseModel):
    """Base des réponses : tolère les champs ajoutés plus tard par le backend."""

    model_config = ConfigDict(extra="ignore", frozen=True)


class RequestModel(BaseModel):
    """Base des corps de requête : refuse les champs que le backend refuserait."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    def payload(self) -> dict:
        """Corps JSON : seuls les champs renseignés, dates au format ISO."""
        return self.model_dump(mode="json", exclude_unset=True)

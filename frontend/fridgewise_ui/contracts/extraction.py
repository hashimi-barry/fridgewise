"""Extraction par photo (contrat, section 7, membre 3).

Le frontend garde ``confidence`` pour signaler les produits à vérifier, puis le
retire avant ``POST /inventory/batch`` (le backend refuse les champs inconnus).
"""

from __future__ import annotations

from datetime import date

from pydantic import Field

from fridgewise_ui.contracts.common import Category, ResponseModel
from fridgewise_ui.contracts.inventory import InventoryItemCreate

# En dessous de ce seuil, la ligne est signalée « à vérifier » à l'écran.
CONFIDENCE_REVIEW_THRESHOLD = 0.7


class ExtractedItem(ResponseModel):
    name: str
    quantity: float | None = None
    unit: str | None = None
    category: Category = "autre"
    expiry_date: date | None = None
    expiry_is_estimated: bool = False  # l'extraction ne renvoie que des dates imprimées
    source: str = "photo"
    confidence: float | None = Field(default=None, ge=0, le=1)

    @property
    def needs_review(self) -> bool:
        """À vérifier si la confiance est basse ou si une donnée obligatoire manque."""
        low = self.confidence is not None and self.confidence < CONFIDENCE_REVIEW_THRESHOLD
        return low or self.quantity is None or self.unit is None

    def to_create(self) -> InventoryItemCreate:
        """Corps de ``/inventory/batch`` sans ``confidence``. Lève une erreur de
        validation si une donnée obligatoire manque encore (à corriger à l'écran)."""
        return InventoryItemCreate(
            name=self.name,
            category=self.category,
            quantity=self.quantity,
            unit=self.unit,
            expiry_date=self.expiry_date,
            expiry_is_estimated=self.expiry_is_estimated,
            source="photo",
        )


class ExtractionResult(ResponseModel):
    items: list[ExtractedItem]
    warnings: list[str] = []

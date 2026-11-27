"""Modèles Pydantic de l'extraction par photo (contrat de POST /api/v1/ai/extract).

La réponse est « directement réutilisable » comme corps de POST /inventory/batch,
à une différence près : `confidence` (voir docs/api-contracts.md, section 7).
Un champ incertain vaut `null` : le service ne devine jamais, c'est l'utilisateur
qui complète à l'écran de confirmation.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from app.services.categories import Category
from app.services.units import Unit


class ExtractedItem(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: Category = Category.autre
    quantity: float | None = Field(default=None, gt=0, description="Dans l'unité canonique ; null si illisible")
    unit: Unit | None = Field(default=None, description="g, ml ou unit ; null si illisible")
    expiry_date: date | None = Field(default=None, description="Seulement si elle est visible sur la photo")
    expiry_is_estimated: bool = False
    source: str = "photo"
    confidence: float | None = Field(default=None, ge=0, le=1)


class ExtractionResult(BaseModel):
    items: list[ExtractedItem]
    warnings: list[str] = []

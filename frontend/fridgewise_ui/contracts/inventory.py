"""Inventaire et catégories (contrat, sections 3 et 3 bis)."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field

from fridgewise_ui.contracts.common import (
    Category,
    ExpiryStatus,
    ItemSource,
    RequestModel,
    ResponseModel,
    Unit,
)


class CategoryOption(ResponseModel):
    value: Category
    label: str
    shelf_life_days: int | None = None  # durée proposée ; null quand elle est trop variable


class InventoryItem(ResponseModel):
    id: str
    name: str
    category: Category
    category_label: str
    quantity: float
    unit: Unit
    expiry_date: date | None
    expiry_is_estimated: bool
    source: ItemSource
    created_at: datetime
    updated_at: datetime
    days_until_expiry: int | None
    expiry_status: ExpiryStatus


class InventoryItemCreate(RequestModel):
    """Ajout manuel ou ligne d'un lot confirmé après extraction.

    ``unit`` accepte aussi les alias que le backend convertit (kg, l, cl…).
    """

    name: str = Field(min_length=1, max_length=120)
    category: Category = "autre"
    quantity: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=20)
    expiry_date: date | None = None
    expiry_is_estimated: bool = False
    source: ItemSource = "manual"

    def payload(self) -> dict:
        # Le backend applique lui-même ses valeurs par défaut ; on envoie tout
        # pour que l'intention soit explicite (source photo, date estimée).
        return self.model_dump(mode="json")


class InventoryItemUpdate(RequestModel):
    """PATCH : seuls les champs renseignés sont envoyés. ``unit`` va avec ``quantity``."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: Category | None = None
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    expiry_date: date | None = None
    expiry_is_estimated: bool | None = None


class ConsumedLine(ResponseModel):
    item_id: str
    name: str
    quantity: float
    unit: Unit
    remaining: float


class ConsumeResult(ResponseModel):
    recipe_id: str
    consumed: list[ConsumedLine]

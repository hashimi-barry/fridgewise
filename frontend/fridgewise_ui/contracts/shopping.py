"""Liste d'épicerie (contrat, section 5)."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field, model_validator

from fridgewise_ui.contracts.common import Category, RequestModel, ResponseModel, Unit


class ShoppingItem(ResponseModel):
    id: str
    name: str
    quantity: float | None
    unit: Unit | None
    recipe_id: str | None
    is_checked: bool
    created_at: datetime


class FromRecipeResult(ResponseModel):
    recipe_id: str
    items: list[ShoppingItem]


def _quantity_with_unit(model):
    """``quantity`` et ``unit`` vont ensemble : les deux, ou aucun (règle du backend)."""
    if (model.quantity is None) != (model.unit is None):
        raise ValueError("La quantité et l'unité vont ensemble.")
    return model


class ShoppingItemCreate(RequestModel):
    name: str = Field(min_length=1, max_length=120)
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, min_length=1, max_length=20)

    _pair = model_validator(mode="after")(_quantity_with_unit)


class ShoppingItemUpdate(RequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    is_checked: bool | None = None


class PurchaseRequest(RequestModel):
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    category: Category | None = None
    expiry_date: date | None = None
    expiry_is_estimated: bool = False

    _pair = model_validator(mode="after")(_quantity_with_unit)

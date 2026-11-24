"""Modèles Pydantic de la liste d'épicerie."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.inventory import Quantity, _check_expiry, _normalize_payload
from app.services.units import Unit


def _quantity_with_unit(data: Any, *, partial: bool) -> Any:
    """quantity et unit vont ensemble : les deux, ou aucun (« sel » sans quantité)."""
    if not isinstance(data, dict):
        return data
    has_q, has_u = data.get("quantity") is not None, data.get("unit") is not None
    if has_u and not has_q:
        raise ValueError("« unit » doit être envoyé avec « quantity »")
    if has_q and not has_u and not partial:
        raise ValueError("« quantity » doit être envoyé avec « unit »")
    if partial and "quantity" in data and data["quantity"] is None:
        data = {**data, "unit": None}  # effacer la quantité efface aussi l'unité
    return _normalize_payload(data)


class ShoppingItemCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120, examples=["Lait 2 %"])
    quantity: Quantity | None = Field(default=None, gt=0, examples=[1])
    unit: Unit | None = Field(default=None, examples=["l"])

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        return _quantity_with_unit(data, partial=False)


class ShoppingItemUpdate(BaseModel):
    """PATCH : seuls les champs envoyés changent. Cocher = is_checked: true."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    quantity: Quantity | None = Field(default=None, gt=0)
    unit: Unit | None = None
    is_checked: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        return _quantity_with_unit(data, partial=True)

    @model_validator(mode="after")
    def _non_nullable(self) -> ShoppingItemUpdate:
        if not self.model_fields_set:
            raise ValueError("aucun champ à modifier")
        for field in ("name", "is_checked"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"« {field} » ne peut pas être null")
        return self

    def changes(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class ShoppingItem(BaseModel):
    id: UUID
    name: str
    quantity: Quantity | None
    unit: Unit | None
    recipe_id: UUID | None
    is_checked: bool
    created_at: datetime


class FromRecipeResult(BaseModel):
    recipe_id: UUID
    # Articles créés ou augmentés par cet ajout (vide si rien ne manquait)
    items: list[ShoppingItem]


class PurchaseRequest(BaseModel):
    """Ranger un article acheté dans l'inventaire. Tout est optionnel : par défaut,
    la quantité et l'unité de la liste. Obligatoire si l'article n'a pas de quantité."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    quantity: Quantity | None = Field(default=None, gt=0)
    unit: Unit | None = None
    category: str | None = Field(default=None, description="Valeur ou libellé de GET /api/v1/categories")
    expiry_date: date | None = None
    expiry_is_estimated: bool = False

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        return _quantity_with_unit(data, partial=False)

    @model_validator(mode="after")
    def _expiry(self) -> PurchaseRequest:
        _check_expiry(self.expiry_date)
        return self

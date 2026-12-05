"""Modèles Pydantic de l'inventaire (contrat JSON avec le frontend et les services IA)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    computed_field,
    field_validator,
    model_validator,
)

from app.config import get_settings
from app.services.categories import LABELS, Category, normalize_category
from app.services.dates import today
from app.services.units import Unit, normalize_quantity

# Decimal en interne (pas d'erreurs d'arrondi), nombre JSON en sortie
Quantity = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]

MAX_FUTURE_EXPIRY = timedelta(days=5 * 365)


class ItemSource(StrEnum):
    manual = "manual"
    photo = "photo"


ExpiryStatus = Literal["expired", "expiring_soon", "ok", "unknown"]


def _normalize_payload(data: Any) -> Any:
    """Convertit quantité + unité libres (ex. 1.5 kg) en unité canonique (1500 g)."""
    if isinstance(data, dict) and data.get("quantity") is not None and data.get("unit") is not None:
        quantity, unit = normalize_quantity(data["quantity"], data["unit"])
        data = {**data, "quantity": quantity, "unit": unit}
    return data


def _check_expiry(value: date | None) -> date | None:
    if value is not None and value > today() + MAX_FUTURE_EXPIRY:
        raise ValueError("date de péremption trop éloignée (max. 5 ans)")
    return value


class InventoryItemCreate(BaseModel):
    """Corps de POST /api/v1/inventory (et éléments de /batch)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120, examples=["Lait 2 %"])
    category: Category = Field(
        default=Category.autre, examples=["produits_laitiers"],
        description="Valeur de GET /api/v1/categories ; le libellé (« Produits laitiers ») est aussi accepté",
    )
    quantity: Quantity = Field(gt=0, examples=[1])
    unit: Unit = Field(examples=["l"], description="g, kg, ml, cl, l, unit… converti en g / ml / unit")
    expiry_date: date | None = None
    expiry_is_estimated: bool = False
    source: ItemSource = ItemSource.manual

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        return _normalize_payload(data)

    @field_validator("expiry_date")
    @classmethod
    def _expiry(cls, v: date | None) -> date | None:
        return _check_expiry(v)

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, v: Any) -> Any:
        return normalize_category(v) if v is not None else v

    def row(self) -> dict[str, Any]:
        """Ligne à insérer (user_id est rempli par la base via auth.uid())."""
        return self.model_dump()


class InventoryBatchCreate(BaseModel):
    """Corps de POST /api/v1/inventory/batch — produits confirmés après extraction photo."""

    model_config = ConfigDict(extra="forbid")
    items: list[InventoryItemCreate] = Field(min_length=1, max_length=50)


class InventoryItemUpdate(BaseModel):
    """Corps de PATCH /api/v1/inventory/{id} — seuls les champs envoyés sont modifiés."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: Category | None = None
    quantity: Quantity | None = Field(default=None, gt=0)
    unit: Unit | None = None
    expiry_date: date | None = None
    expiry_is_estimated: bool | None = None

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, v: Any) -> Any:
        return normalize_category(v) if v is not None else v

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("unit") is not None and data.get("quantity") is None:
            raise ValueError("« unit » doit être envoyé avec « quantity »")
        return _normalize_payload(data)

    @model_validator(mode="after")
    def _non_nullable(self) -> InventoryItemUpdate:
        if not self.model_fields_set:
            raise ValueError("aucun champ à modifier")
        for field in ("name", "quantity", "category", "expiry_is_estimated"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"« {field} » ne peut pas être null")
        return self

    @field_validator("expiry_date")
    @classmethod
    def _expiry(cls, v: date | None) -> date | None:
        return _check_expiry(v)

    def changes(self) -> dict[str, Any]:
        """Champs à écrire en base (seulement ceux envoyés par le client).

        Une date modifiée sans `expiry_is_estimated` est une date saisie par l'utilisateur :
        elle n'est plus « estimée ». Une date effacée n'est pas estimée non plus.
        """
        changes = self.model_dump(exclude_unset=True)
        if "expiry_date" in changes:
            if changes["expiry_date"] is None:
                changes["expiry_is_estimated"] = False
            else:
                changes.setdefault("expiry_is_estimated", False)
        return changes


class InventoryItem(BaseModel):
    """Représentation renvoyée par l'API."""

    id: UUID
    name: str
    category: Category
    quantity: Quantity
    unit: Unit
    expiry_date: date | None
    expiry_is_estimated: bool
    source: ItemSource
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def category_label(self) -> str:
        return LABELS[self.category]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def days_until_expiry(self) -> int | None:
        return None if self.expiry_date is None else (self.expiry_date - today()).days

    @computed_field  # type: ignore[prop-decorator]
    @property
    def expiry_status(self) -> ExpiryStatus:
        days = self.days_until_expiry
        if days is None:
            return "unknown"
        if days < 0:
            return "expired"
        if days <= get_settings().expiring_soon_days:
            return "expiring_soon"
        return "ok"


class ConsumedLine(BaseModel):
    item_id: UUID
    name: str
    quantity: Quantity
    unit: Unit
    remaining: Quantity


class ConsumeResult(BaseModel):
    recipe_id: UUID
    consumed: list[ConsumedLine]

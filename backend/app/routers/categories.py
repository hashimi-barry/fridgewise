"""Liste fermée des catégories d'aliments — /api/v1/categories."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.categories import LABELS, SHELF_LIFE_DAYS, Category

router = APIRouter(prefix="/api/v1/categories", tags=["categories"])


class CategoryOut(BaseModel):
    value: Category
    label: str
    shelf_life_days: int | None = Field(
        description="Durée de conservation proposée (jours) pour un aliment sans date imprimée : le frontend "
                    "pré-remplit aujourd'hui + ce nombre, marqué expiry_is_estimated, modifiable par "
                    "l'utilisateur. null : pas de proposition.",
        examples=[5],
    )


@router.get("", response_model=list[CategoryOut])
def list_categories() -> list[CategoryOut]:
    """Pour les menus déroulants du frontend, le prompt d'extraction et la date proposée
    d'un aliment sans date (sans authentification)."""
    return [CategoryOut(value=c, label=LABELS[c], shelf_life_days=SHELF_LIFE_DAYS[c]) for c in Category]

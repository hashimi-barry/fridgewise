"""Liste fermée des catégories d'aliments — /api/v1/categories."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.services.categories import LABELS, Category

router = APIRouter(prefix="/api/v1/categories", tags=["categories"])


class CategoryOut(BaseModel):
    value: Category
    label: str


@router.get("", response_model=list[CategoryOut])
def list_categories() -> list[CategoryOut]:
    """Pour les menus déroulants du frontend et le prompt d'extraction (sans authentification)."""
    return [CategoryOut(value=c, label=LABELS[c]) for c in Category]

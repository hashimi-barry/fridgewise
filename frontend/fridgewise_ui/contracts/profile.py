"""Profil et préférences (contrat, section 2)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import Field, StringConstraints

from fridgewise_ui.contracts.common import RequestModel, ResponseModel

# Étiquette de préférence ou d'exclusion : 1 à 40 caractères (règle du backend).
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class Profile(ResponseModel):
    id: str
    display_name: str | None
    dietary_preferences: list[str]
    excluded_ingredients: list[str]
    max_prep_minutes: int | None
    household_size: int
    created_at: datetime
    updated_at: datetime


class ProfileUpdate(RequestModel):
    display_name: str | None = Field(default=None, max_length=80)
    dietary_preferences: list[Tag] | None = Field(default=None, max_length=20)
    excluded_ingredients: list[Tag] | None = Field(default=None, max_length=50)
    max_prep_minutes: int | None = Field(default=None, ge=5, le=600)
    household_size: int | None = Field(default=None, ge=1, le=20)

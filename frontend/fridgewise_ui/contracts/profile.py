"""Profil et préférences (contrat, section 2)."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from fridgewise_ui.contracts.common import RequestModel, ResponseModel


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
    dietary_preferences: list[str] | None = Field(default=None, max_length=20)
    excluded_ingredients: list[str] | None = Field(default=None, max_length=50)
    max_prep_minutes: int | None = Field(default=None, ge=5, le=600)
    household_size: int | None = Field(default=None, ge=1, le=20)

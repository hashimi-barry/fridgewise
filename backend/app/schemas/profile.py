from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class Profile(BaseModel):
    id: UUID
    display_name: str | None
    dietary_preferences: list[str]
    excluded_ingredients: list[str]
    max_prep_minutes: int | None
    household_size: int
    created_at: datetime
    updated_at: datetime


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    display_name: str | None = Field(default=None, max_length=80)
    dietary_preferences: list[Tag] | None = Field(default=None, max_length=20)
    excluded_ingredients: list[Tag] | None = Field(default=None, max_length=50)
    max_prep_minutes: int | None = Field(default=None, ge=5, le=600)
    household_size: int | None = Field(default=None, ge=1, le=20)

    @model_validator(mode="after")
    def _check(self) -> ProfileUpdate:
        if not self.model_fields_set:
            raise ValueError("aucun champ à modifier")
        for field in ("dietary_preferences", "excluded_ingredients", "household_size"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"« {field} » ne peut pas être null")
        return self

    def changes(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_unset=True)

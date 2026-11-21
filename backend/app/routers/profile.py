from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import CurrentUser, get_current_user, get_profile_repo
from app.errors import AppError
from app.repositories.profile import ProfileRepository
from app.schemas.profile import Profile, ProfileUpdate

router = APIRouter(prefix="/api/v1/profile", tags=["profile"])

def _not_found() -> AppError:
    return AppError(404, "not_found", "Profil introuvable")


@router.get("", response_model=Profile)
def get_profile(
    user: CurrentUser = Depends(get_current_user),
    repo: ProfileRepository = Depends(get_profile_repo),
) -> dict:
    profile = repo.get(user.id)
    if profile is None:
        raise _not_found()
    return profile


@router.patch("", response_model=Profile)
def update_profile(
    body: ProfileUpdate,
    user: CurrentUser = Depends(get_current_user),
    repo: ProfileRepository = Depends(get_profile_repo),
) -> dict:
    profile = repo.update(user.id, body.changes())
    if profile is None:
        raise _not_found()
    return profile

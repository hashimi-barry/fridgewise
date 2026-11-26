"""Validation des formulaires d'authentification (sans Streamlit, testable).

Les règles reprennent celles du backend (courriel valide, mot de passe de 8 à
128 caractères à l'inscription) pour répondre tout de suite à l'utilisateur.
Le backend revalide de toute façon.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError

from fridgewise_ui.contracts import LoginRequest, SignUpRequest

PASSWORD_MIN = 8
PASSWORD_MAX = 128

_FIELD_MESSAGES = {
    "email": "Entrez une adresse courriel valide.",
    "password": f"Le mot de passe doit contenir entre {PASSWORD_MIN} et {PASSWORD_MAX} caractères.",
    "display_name": "Le nom affiché ne doit pas dépasser 80 caractères.",
}


@dataclass(frozen=True, slots=True)
class FormResult:
    """Requête prête à envoyer, ou liste de messages à afficher."""

    request: LoginRequest | SignUpRequest | None
    errors: tuple[str, ...] = ()


def _messages(error: ValidationError) -> tuple[str, ...]:
    seen: list[str] = []
    for item in error.errors():
        field = str(item["loc"][0]) if item["loc"] else ""
        message = _FIELD_MESSAGES.get(field, "Certaines informations sont invalides.")
        if message not in seen:
            seen.append(message)
    return tuple(seen)


def validate_login(email: str, password: str) -> FormResult:
    email = email.strip()
    if not email or not password:
        return FormResult(None, ("Entrez votre courriel et votre mot de passe.",))
    try:
        return FormResult(LoginRequest(email=email, password=password))
    except ValidationError as error:
        return FormResult(None, _messages(error))


def validate_signup(email: str, password: str, confirm: str, display_name: str = "") -> FormResult:
    errors: list[str] = []
    if password != confirm:
        errors.append("Les deux mots de passe ne correspondent pas.")
    try:
        request = SignUpRequest(
            email=email.strip(),
            password=password,
            display_name=display_name.strip() or None,
        )
    except ValidationError as error:
        errors.extend(m for m in _messages(error) if m not in errors)
        request = None
    if errors:
        return FormResult(None, tuple(errors))
    return FormResult(request)

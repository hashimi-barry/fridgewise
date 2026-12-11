"""Extraction des produits d'une photo — /api/v1/ai (membre 3).

POST /ai/extract ne lit ni n'écrit rien en base : il renvoie des produits PROPOSÉS.
L'utilisateur les confirme ou les corrige, puis le frontend les enregistre avec
POST /inventory/batch. L'image est traitée en mémoire et jamais conservée.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, UploadFile

from app.deps import CurrentUser, get_current_user
from app.errors import AppError
from app.schemas.extraction import ExtractionResult
from app.services.extraction.parsing import ExtractionError, parse_extraction
from app.services.extraction.prompts import SYSTEM_PROMPT, build_instruction
from app.services.extraction.vision import VisionClient, get_vision_client
from app.services.llm.client import LLMUnavailableError

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])
logger = logging.getLogger("fridgewise")

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 Mo


def detect_media_type(data: bytes) -> str | None:
    """Type réel de l'image d'après ses premiers octets (l'en-tête envoyé par le client n'est pas fiable)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.post("/extract", response_model=ExtractionResult)
def extract(
    image: UploadFile,
    _user: CurrentUser = Depends(get_current_user),
    vision: VisionClient = Depends(get_vision_client),
) -> ExtractionResult:
    """Photo (JPEG, PNG ou WebP, 5 Mo max.) -> produits proposés, avec avertissements.

    Fonction synchrone (def) : FastAPI l'exécute dans un thread, donc l'appel bloquant au
    fournisseur de vision ne fige pas le serveur.
    """
    data = image.file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise AppError(400, "image_too_large", "Image trop volumineuse (5 Mo maximum)")
    media_type = detect_media_type(data)
    if media_type is None:
        raise AppError(400, "invalid_image", "Format non pris en charge : envoyer une image JPEG, PNG ou WebP")

    try:
        raw = vision.extract(data, media_type, SYSTEM_PROMPT, build_instruction())
    except LLMUnavailableError as exc:
        logger.warning("Service de vision indisponible: %s", exc)
        raise AppError(502, "llm_unavailable", "Le service d'extraction est indisponible, réessayez") from exc

    try:
        return parse_extraction(raw)
    except ExtractionError as exc:
        # Le texte brut n'est volontairement pas journalisé : il peut contenir des données d'un reçu
        logger.warning("Sortie d'extraction invalide: %s", exc)
        raise AppError(422, "extraction_failed", "L'image n'a pas pu être lue, réessayez avec une photo plus nette") from exc

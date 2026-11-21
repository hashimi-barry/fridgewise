"""Format d'erreur commun à toute l'API.

Toutes les réponses d'erreur ont la forme :
    {"error": {"code": "snake_case", "message": "Texte lisible", "details": ...}}
Voir docs/api-contracts.md, section « Erreurs ».
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from postgrest import APIError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("fridgewise")

_STATUS_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "database_error",
    503: "upstream_unavailable",
}


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def error_response(status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "details": details}},
    )


def map_postgrest_error(exc: APIError) -> AppError:
    """Traduit une erreur PostgREST/PostgreSQL en erreur API."""
    code = str(exc.code or "")
    message = exc.message or "Erreur de base de données"

    # Erreurs levées volontairement dans les fonctions SQL : errcode 'PTxxx' => HTTP xxx
    if code.startswith("PT") and code[2:].isdigit():
        status = int(code[2:])
        return AppError(status, _STATUS_CODES.get(status, "error"), message)

    if code in {"PGRST301", "PGRST302", "PGRST303"}:
        return AppError(401, "unauthenticated", "Jeton invalide ou expiré")
    if code == "PGRST116":
        return AppError(404, "not_found", "Ressource introuvable")
    if code == "42501":  # RLS ou privilège insuffisant
        return AppError(403, "forbidden", "Action non autorisée sur cette ressource")
    if code in {"23502", "23503", "23514", "22P02", "22003", "23505"}:
        return AppError(422, "constraint_violation", "Données refusées par la base", details=message)

    logger.error("Erreur PostgREST non gérée: code=%s message=%s details=%s", code, message, exc.details)
    return AppError(502, "database_error", "Erreur lors de l'accès à la base de données")


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(APIError)
    async def _postgrest_error(_: Request, exc: APIError) -> JSONResponse:
        err = map_postgrest_error(exc)
        return error_response(err.status, err.code, err.message, err.details)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(p) for p in e.get("loc", ()) if p not in ("body", "query", "path")),
                "message": e.get("msg", ""),
            }
            for e in exc.errors()
        ]
        return error_response(422, "validation_error", "Données invalides", details)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _STATUS_CODES.get(exc.status_code, "error")
        return error_response(exc.status_code, code, str(exc.detail))

    @app.exception_handler(httpx.HTTPError)
    async def _upstream_error(_: Request, exc: httpx.HTTPError) -> JSONResponse:
        logger.error("Supabase injoignable: %r", exc)
        return error_response(503, "upstream_unavailable", "Service de données momentanément indisponible")

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Erreur interne", exc_info=exc)
        return error_response(500, "internal_error", "Erreur interne du serveur")

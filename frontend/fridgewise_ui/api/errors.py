"""Erreurs d'API typées et messages en français.

Règle du contrat : afficher ``error.message`` (rédigé par le backend) et
utiliser ``error.code`` pour la logique. Les messages de repli ci-dessous ne
servent que si le backend ne fournit pas de message (panne réseau, réponse
non JSON, proxy…).
"""

from __future__ import annotations

from dataclasses import dataclass, field

FALLBACK_BY_STATUS: dict[int, str] = {
    400: "La demande n'a pas pu être traitée.",
    401: "Votre session a expiré. Reconnectez-vous.",
    403: "Accès refusé.",
    404: "Élément introuvable. Il a peut-être été supprimé.",
    409: "Action impossible dans l'état actuel (déjà fait ou stock insuffisant).",
    422: "Certaines données sont invalides.",
    429: "Trop de tentatives. Patientez une minute avant de réessayer.",
    500: "Erreur interne du serveur. Réessayez dans un instant.",
    502: "Le service d'IA est indisponible. Réessayez dans un instant.",
    503: "Le service est momentanément indisponible. Réessayez dans un instant.",
    504: "Le service met trop de temps à répondre. Réessayez.",
}

# Codes produits par le client lui-même (pas par le backend).
NETWORK = "network_error"
TIMEOUT = "timeout"
SESSION_EXPIRED = "session_expired"
BAD_RESPONSE = "bad_response"

# Codes qui imposent un retour à la connexion.
LOGIN_REQUIRED_CODES = frozenset(
    {"unauthenticated", "invalid_refresh_token", SESSION_EXPIRED, "token_expired"}
)


@dataclass(frozen=True, slots=True)
class ErrorDetail:
    message: str
    field: str | None = None
    code: str | None = None


@dataclass(slots=True)
class ApiError(Exception):
    status: int
    code: str
    message: str
    details: list[ErrorDetail] = field(default_factory=list)

    def __str__(self) -> str:
        return f"{self.status} {self.code}: {self.message}"

    @property
    def requires_login(self) -> bool:
        return self.status == 401 and self.code in LOGIN_REQUIRED_CODES

    @property
    def retryable(self) -> bool:
        """Vaut la peine de proposer « Réessayer »."""
        return self.status in {429, 500, 502, 503, 504} or self.code in {NETWORK, TIMEOUT}

    @classmethod
    def from_payload(cls, status: int, payload: object) -> ApiError:
        """Construit l'erreur depuis l'enveloppe ``{"error": {...}}`` du backend.

        Toute forme inattendue retombe sur un message générique : on n'affiche
        jamais un corps de réponse brut à l'utilisateur.
        """
        envelope = payload.get("error") if isinstance(payload, dict) else None
        if not isinstance(envelope, dict):
            return cls(status, "unknown", FALLBACK_BY_STATUS.get(status, "Erreur inattendue."))
        details = []
        raw_details = envelope.get("details")
        if isinstance(raw_details, list):
            for item in raw_details:
                if isinstance(item, dict) and isinstance(item.get("message"), str):
                    details.append(
                        ErrorDetail(
                            message=item["message"],
                            field=item.get("field") if isinstance(item.get("field"), str) else None,
                            code=item.get("code") if isinstance(item.get("code"), str) else None,
                        )
                    )
        message = envelope.get("message")
        return cls(
            status=status,
            code=str(envelope.get("code") or "unknown"),
            message=message
            if isinstance(message, str) and message
            else FALLBACK_BY_STATUS.get(status, "Erreur inattendue."),
            details=details,
        )

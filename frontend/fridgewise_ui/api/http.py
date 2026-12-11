"""Client du vrai backend FastAPI (httpx, synchrone).

Responsabilités :
- ajouter ``Authorization: Bearer`` aux routes protégées ;
- sur ``401 token_expired`` : appeler ``/auth/refresh`` une fois, puis rejouer
  la requête ; si le rafraîchissement échoue, vider la session ;
- transformer toute erreur (HTTP, réseau, délai, réponse non conforme) en
  ``ApiError`` typée ;
- valider chaque réponse avec les modèles du contrat (une dérive du backend
  devient une erreur claire au lieu d'un plantage plus loin dans une vue).

Sécurité : les jetons ne sont jamais journalisés ni placés dans l'URL ; le
``httpx.Client`` partagé ne contient aucun jeton (passé requête par requête).
"""

from __future__ import annotations

from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from fridgewise_ui.api.base import SessionStore
from fridgewise_ui.api.errors import BAD_RESPONSE, NETWORK, SESSION_EXPIRED, TIMEOUT, ApiError
from fridgewise_ui.contracts import (
    AuthSession,
    CategoryOption,
    ConsumeResult,
    ExtractionResult,
    FromRecipeResult,
    GenerateRequest,
    GenerateResponse,
    InventoryItem,
    InventoryItemCreate,
    InventoryItemUpdate,
    LoginRequest,
    Profile,
    ProfileUpdate,
    PurchaseRequest,
    Recipe,
    RecipeRating,
    RecipeSummary,
    ShoppingItem,
    ShoppingItemCreate,
    ShoppingItemUpdate,
    SignUpRequest,
    SuggestionRequest,
    TargetRequest,
    TargetResponse,
)
from fridgewise_ui.contracts.auth import SignUpResponse

API = "/api/v1"
T = TypeVar("T")

# Lecture longue : l'extraction par photo et la génération passent par un LLM.
DEFAULT_TIMEOUT = httpx.Timeout(10.0, read=90.0)


def build_client(base_url: str) -> httpx.Client:
    """Client partagé (pool de connexions). Ne contient aucun jeton."""
    return httpx.Client(base_url=base_url, timeout=DEFAULT_TIMEOUT, follow_redirects=False)


class HttpApi:
    mode = "http"

    def __init__(self, client: httpx.Client, store: SessionStore) -> None:
        self._client = client
        self._store = store

    # --- Mécanique -----------------------------------------------------------

    def _send(self, method: str, path: str, *, auth: bool, **kwargs: Any) -> httpx.Response:
        headers: dict[str, str] = {}
        if auth:
            session = self._store.get()
            if session is None:
                raise ApiError(401, SESSION_EXPIRED, "Connectez-vous pour continuer.")
            headers["Authorization"] = f"Bearer {session.access_token.get_secret_value()}"
        try:
            return self._client.request(method, path, headers=headers, **kwargs)
        except httpx.TimeoutException as exc:
            raise ApiError(504, TIMEOUT, "Le service met trop de temps à répondre.") from exc
        except httpx.RequestError as exc:
            raise ApiError(
                503, NETWORK, "Impossible de joindre le serveur FridgeWise. Est-il démarré ?"
            ) from exc

    @staticmethod
    def _error(response: httpx.Response) -> ApiError:
        try:
            payload = response.json()
        except ValueError:
            payload = None
        return ApiError.from_payload(response.status_code, payload)

    def _request(self, method: str, path: str, *, auth: bool = True, **kwargs: Any) -> Any:
        response = self._send(method, path, auth=auth, **kwargs)

        if response.status_code == 401 and auth:
            error = self._error(response)
            if error.code == "token_expired":
                self._refresh()
                response = self._send(method, path, auth=True, **kwargs)
            else:
                self._store.clear()
                raise error

        if response.is_error:
            error = self._error(response)
            if error.status == 401 and auth:
                self._store.clear()
            raise error

        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError(502, BAD_RESPONSE, "Réponse du serveur illisible.") from exc

    def _refresh(self) -> None:
        """Échange le refresh_token (à usage unique) contre une nouvelle session."""
        session = self._store.get()
        if session is None:
            raise ApiError(401, SESSION_EXPIRED, "Votre session a expiré. Reconnectez-vous.")
        try:
            data = self._request(
                "POST",
                f"{API}/auth/refresh",
                auth=False,
                json={"refresh_token": session.refresh_token.get_secret_value()},
            )
        except ApiError as exc:
            self._store.clear()
            raise ApiError(
                401, SESSION_EXPIRED, "Votre session a expiré. Reconnectez-vous."
            ) from exc
        self._store.set(_parse(AuthSession, data))

    # --- Système ---------------------------------------------------------------

    def health(self) -> bool:
        try:
            data = self._request("GET", "/health", auth=False)
        except ApiError:
            return False
        return isinstance(data, dict) and data.get("status") == "ok"

    # --- Authentification ---------------------------------------------------

    def signup(self, request: SignUpRequest) -> AuthSession:
        data = self._request("POST", f"{API}/auth/signup", auth=False, json=request.payload())
        result = _parse(SignUpResponse, data)
        if result.session is None:
            raise ApiError(
                400,
                "email_confirmation_required",
                "Compte créé : confirmez votre courriel avant de vous connecter.",
            )
        self._store.set(result.session)
        return result.session

    def login(self, request: LoginRequest) -> AuthSession:
        data = self._request("POST", f"{API}/auth/login", auth=False, json=request.payload())
        session = _parse(AuthSession, data)
        self._store.set(session)
        return session

    def logout(self) -> None:
        """Révoque le refresh_token côté serveur (au mieux), puis vide la session."""
        session = self._store.get()
        try:
            if session is not None:
                self._request(
                    "POST",
                    f"{API}/auth/logout",
                    auth=False,
                    json={"refresh_token": session.refresh_token.get_secret_value()},
                )
        except ApiError:
            pass  # la session locale est vidée quoi qu'il arrive
        finally:
            self._store.clear()

    # --- Référentiels -----------------------------------------------------------

    def categories(self) -> list[CategoryOption]:
        return _parse(list[CategoryOption], self._request("GET", f"{API}/categories", auth=False))

    # --- Profil ------------------------------------------------------------------

    def get_profile(self) -> Profile:
        return _parse(Profile, self._request("GET", f"{API}/profile"))

    def update_profile(self, changes: ProfileUpdate) -> Profile:
        return _parse(Profile, self._request("PATCH", f"{API}/profile", json=changes.payload()))

    # --- Inventaire ----------------------------------------------------------------

    def list_inventory(
        self, *, expiring_within_days: int | None = None, category: str | None = None
    ) -> list[InventoryItem]:
        params = {
            key: value
            for key, value in {
                "expiring_within_days": expiring_within_days,
                "category": category,
            }.items()
            if value is not None
        }
        return _parse(list[InventoryItem], self._request("GET", f"{API}/inventory", params=params))

    def get_item(self, item_id: str) -> InventoryItem:
        return _parse(InventoryItem, self._request("GET", f"{API}/inventory/{_id(item_id)}"))

    def create_item(self, item: InventoryItemCreate) -> InventoryItem:
        return _parse(InventoryItem, self._request("POST", f"{API}/inventory", json=item.payload()))

    def create_items(self, items: list[InventoryItemCreate]) -> list[InventoryItem]:
        body = {"items": [item.payload() for item in items]}
        return _parse(
            list[InventoryItem], self._request("POST", f"{API}/inventory/batch", json=body)
        )

    def update_item(self, item_id: str, changes: InventoryItemUpdate) -> InventoryItem:
        data = self._request("PATCH", f"{API}/inventory/{_id(item_id)}", json=changes.payload())
        return _parse(InventoryItem, data)

    def delete_item(self, item_id: str) -> None:
        self._request("DELETE", f"{API}/inventory/{_id(item_id)}")

    # --- Extraction (membre 3) ------------------------------------------

    def extract(self, image: bytes, mime_type: str) -> ExtractionResult:
        files = {"image": ("photo", image, mime_type)}
        return _parse(ExtractionResult, self._request("POST", f"{API}/ai/extract", files=files))

    # --- Recettes ------------------------------------------------------------------------

    def list_recipes(self, *, status: str | None = None, limit: int = 20) -> list[RecipeSummary]:
        params: dict[str, Any] = {"limit": limit}
        if status is not None:
            params["status"] = status
        return _parse(list[RecipeSummary], self._request("GET", f"{API}/recipes", params=params))

    def get_recipe(self, recipe_id: str) -> Recipe:
        return _parse(Recipe, self._request("GET", f"{API}/recipes/{_id(recipe_id)}"))

    def consume_recipe(self, recipe_id: str) -> ConsumeResult:
        data = self._request("POST", f"{API}/recipes/{_id(recipe_id)}/consume")
        return _parse(ConsumeResult, data)

    def discard_recipe(self, recipe_id: str) -> Recipe:
        return _parse(Recipe, self._request("POST", f"{API}/recipes/{_id(recipe_id)}/discard"))

    # --- Génération (membres 2 et 4) ---------------------------------------------------
    # Pas de nouvel essai automatique : un appel réussi enregistre une recette, le
    # rejouer après un délai dépassé pourrait en créer deux.

    def generate_recipe(self, request: GenerateRequest) -> GenerateResponse:
        data = self._request("POST", f"{API}/recipes/generate", json=request.payload())
        return _parse(GenerateResponse, data)

    def target_dish(self, request: TargetRequest) -> TargetResponse:
        data = self._request("POST", f"{API}/recipes/target", json=request.payload())
        return _parse(TargetResponse, data)

    def suggest_recipe(self, request: SuggestionRequest) -> GenerateResponse:
        data = self._request("POST", f"{API}/recipes/suggestion", json=request.payload())
        return _parse(GenerateResponse, data)

    def rate_recipe(self, recipe_id: str, rating: RecipeRating) -> Recipe:
        path = f"{API}/recipes/{_id(recipe_id)}/rating"
        return _parse(Recipe, self._request("PUT", path, json=rating.model_dump()))

    # --- Liste d'épicerie ------------------------------------------------------------------

    def list_shopping(self, *, include_checked: bool = True) -> list[ShoppingItem]:
        params = {"include_checked": str(include_checked).lower()}
        return _parse(
            list[ShoppingItem], self._request("GET", f"{API}/shopping-list", params=params)
        )

    def add_shopping(self, item: ShoppingItemCreate) -> ShoppingItem:
        data = self._request("POST", f"{API}/shopping-list", json=item.payload())
        return _parse(ShoppingItem, data)

    def add_missing_from_recipe(self, recipe_id: str) -> FromRecipeResult:
        data = self._request("POST", f"{API}/shopping-list/from-recipe/{_id(recipe_id)}")
        return _parse(FromRecipeResult, data)

    def update_shopping(self, item_id: str, changes: ShoppingItemUpdate) -> ShoppingItem:
        data = self._request("PATCH", f"{API}/shopping-list/{_id(item_id)}", json=changes.payload())
        return _parse(ShoppingItem, data)

    def delete_shopping(self, item_id: str) -> None:
        self._request("DELETE", f"{API}/shopping-list/{_id(item_id)}")

    def delete_checked_shopping(self) -> None:
        self._request("DELETE", f"{API}/shopping-list/checked")

    def purchase(self, item_id: str, details: PurchaseRequest | None = None) -> InventoryItem:
        body = details.payload() if details is not None else None
        data = self._request("POST", f"{API}/shopping-list/{_id(item_id)}/purchase", json=body)
        return _parse(InventoryItem, data)


# --- Utilitaires ------------------------------------------------------------------------


def _id(value: str) -> str:
    """Les identifiants sont des UUID : on refuse tout ce qui pourrait altérer le chemin."""
    allowed = set("0123456789abcdefABCDEF-")
    if not value or len(value) > 64 or not set(value) <= allowed:
        raise ApiError(400, "invalid_id", "Identifiant invalide.")
    return value


def _parse(model: type[T] | Any, data: Any) -> T:
    """Valide une réponse avec le contrat. Non conforme → ApiError 502 claire."""
    try:
        if isinstance(model, type) and issubclass(model, BaseModel):
            return model.model_validate(data)  # type: ignore[return-value]
        return TypeAdapter(model).validate_python(data)
    except ValidationError as exc:
        raise ApiError(
            502, BAD_RESPONSE, "Réponse du serveur inattendue (contrat d'API non respecté)."
        ) from exc

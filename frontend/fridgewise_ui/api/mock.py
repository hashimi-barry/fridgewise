"""Backend simulé en mémoire, fidèle au contrat (docs/api-contracts.md).

Sert à développer et démontrer l'interface sans PostgreSQL ni FastAPI. Il
reproduit les règles visibles par le frontend : conversion d'unités, statut de
péremption (seuil 3 jours), tri, lots de 1 à 50, fusion des doublons dans la
liste d'épicerie, consommation tout ou rien, codes d'erreur.

Ce n'est pas une source de vérité : en cas de doute, le vrai backend gagne.
Une instance par session de navigateur (voir ``fridgewise_ui.api.get_api``).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fridgewise_ui.api.base import SessionStore
from fridgewise_ui.api.errors import ApiError, ErrorDetail
from fridgewise_ui.contracts import (
    AuthSession,
    CategoryOption,
    ConsumeResult,
    ExtractionResult,
    FromRecipeResult,
    InventoryItem,
    InventoryItemCreate,
    InventoryItemUpdate,
    LoginRequest,
    Profile,
    ProfileUpdate,
    PurchaseRequest,
    Recipe,
    RecipeSummary,
    ShoppingItem,
    ShoppingItemCreate,
    ShoppingItemUpdate,
    SignUpRequest,
)

EXPIRING_SOON_DAYS = 3
MAX_BATCH = 50

# Compte de démo identique à database/seed.sql du backend (données locales publiques).
DEMO_EMAIL = "demo@fridgewise.dev"
DEMO_PASSWORD = "demo1234"  # noqa: S105 - compte de démo local documenté par le backend

CATEGORY_LABELS: dict[str, str] = {
    "fruits": "Fruits",
    "legumes": "Légumes",
    "viandes": "Viandes et volailles",
    "poissons": "Poissons et fruits de mer",
    "produits_laitiers": "Produits laitiers",
    "oeufs": "Œufs",
    "boulangerie": "Boulangerie",
    "epicerie_seche": "Épicerie sèche",
    "conserves": "Conserves",
    "surgeles": "Surgelés",
    "condiments": "Condiments et sauces",
    "boissons": "Boissons",
    "collations": "Collations",
    "autre": "Autre",
}

_UNIT_ALIASES: dict[str, tuple[str, float]] = {
    "g": ("g", 1), "gr": ("g", 1), "gramme": ("g", 1), "grammes": ("g", 1),
    "kg": ("g", 1000), "kilo": ("g", 1000), "kilos": ("g", 1000),
    "ml": ("ml", 1), "cl": ("ml", 10), "dl": ("ml", 100), "l": ("ml", 1000),
    "litre": ("ml", 1000), "litres": ("ml", 1000),
    "unit": ("unit", 1), "unite": ("unit", 1), "unité": ("unit", 1), "unités": ("unit", 1),
    "pc": ("unit", 1), "pièce": ("unit", 1), "pièces": ("unit", 1),
    "piece": ("unit", 1), "pieces": ("unit", 1),
}  # fmt: skip


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return str(uuid.uuid4())


def normalize_quantity(quantity: float, unit: str) -> tuple[float, str]:
    """1,5 kg → (1500, "g"). Unité inconnue → 422 comme le backend."""
    key = unit.strip().lower()
    if key not in _UNIT_ALIASES:
        raise ApiError(
            422,
            "validation_error",
            "Données invalides",
            [ErrorDetail(field="unit", message=f"Unité inconnue : « {unit} »")],
        )
    canonical, factor = _UNIT_ALIASES[key]
    return round(quantity * factor, 2), canonical


class MockApi:
    mode = "mock"

    def __init__(self, store: SessionStore, *, today: date | None = None) -> None:
        self._store = store
        self._today = today
        self._users: dict[str, tuple[str, str]] = {}  # courriel → (mot de passe, id)
        self._profiles: dict[str, dict[str, Any]] = {}
        self._items: dict[str, dict[str, dict[str, Any]]] = {}  # user → id → aliment
        self._recipes: dict[str, dict[str, dict[str, Any]]] = {}
        self._shopping: dict[str, dict[str, dict[str, Any]]] = {}
        self._recipes_added: set[str] = set()
        self._create_user(DEMO_EMAIL, DEMO_PASSWORD, "Démo")
        self._seed_demo(self._users[DEMO_EMAIL][1])

    # --- Outils internes ---------------------------------------------------------

    @property
    def today(self) -> date:
        return self._today or date.today()

    def _user(self) -> str:
        session = self._store.get()
        if session is None or session.user.id not in self._profiles:
            raise ApiError(401, "unauthenticated", "Authentification requise.")
        return session.user.id

    def _create_user(self, email: str, password: str, display_name: str | None) -> str:
        user_id = _new_id()
        self._users[email.lower()] = (password, user_id)
        now = _now()
        self._profiles[user_id] = {
            "id": user_id,
            "display_name": display_name,
            "dietary_preferences": [],
            "excluded_ingredients": [],
            "max_prep_minutes": None,
            "household_size": 1,
            "created_at": now,
            "updated_at": now,
        }
        self._items[user_id] = {}
        self._recipes[user_id] = {}
        self._shopping[user_id] = {}
        return user_id

    def _session_for(self, user_id: str, email: str) -> AuthSession:
        session = AuthSession(
            access_token=f"mock-{_new_id()}",
            refresh_token=f"mock-{_new_id()}",
            expires_in=3600,
            user={"id": user_id, "email": email},
        )
        self._store.set(session)
        return session

    def _to_item(self, raw: dict[str, Any]) -> InventoryItem:
        expiry: date | None = raw["expiry_date"]
        days = (expiry - self.today).days if expiry else None
        if days is None:
            status = "unknown"
        elif days < 0:
            status = "expired"
        elif days <= EXPIRING_SOON_DAYS:
            status = "expiring_soon"
        else:
            status = "ok"
        return InventoryItem(
            **raw,
            category_label=CATEGORY_LABELS[raw["category"]],
            days_until_expiry=days,
            expiry_status=status,
        )

    def _find(self, table: dict[str, dict[str, Any]], key: str) -> dict[str, Any]:
        if key not in table:
            raise ApiError(404, "not_found", "Ressource introuvable.")
        return table[key]

    def _insert_item(self, user_id: str, item: InventoryItemCreate) -> dict[str, Any]:
        quantity, unit = normalize_quantity(item.quantity, item.unit)
        now = _now()
        raw = {
            "id": _new_id(),
            "name": item.name,
            "category": item.category,
            "quantity": quantity,
            "unit": unit,
            "expiry_date": item.expiry_date,
            "expiry_is_estimated": item.expiry_is_estimated,
            "source": item.source,
            "created_at": now,
            "updated_at": now,
        }
        self._items[user_id][raw["id"]] = raw
        return raw

    # --- Système --------------------------------------------------------------------

    def health(self) -> bool:
        return True

    # --- Authentification -------------------------------------------------------------

    def signup(self, request: SignUpRequest) -> AuthSession:
        email = str(request.email).lower()
        if email in self._users:
            raise ApiError(409, "email_taken", "Un compte existe déjà avec ce courriel.")
        user_id = self._create_user(
            email, request.password.get_secret_value(), request.display_name
        )
        return self._session_for(user_id, email)

    def login(self, request: LoginRequest) -> AuthSession:
        email = str(request.email).lower()
        record = self._users.get(email)
        if record is None or record[0] != request.password.get_secret_value():
            raise ApiError(401, "invalid_credentials", "Courriel ou mot de passe incorrect.")
        return self._session_for(record[1], email)

    def logout(self) -> None:
        self._store.clear()

    # --- Référentiels ---------------------------------------------------------------

    def categories(self) -> list[CategoryOption]:
        return [CategoryOption(value=v, label=label) for v, label in CATEGORY_LABELS.items()]

    # --- Profil ----------------------------------------------------------------------

    def get_profile(self) -> Profile:
        return Profile(**self._profiles[self._user()])

    def update_profile(self, changes: ProfileUpdate) -> Profile:
        data = changes.payload()
        if not data:
            raise ApiError(422, "validation_error", "Aucun champ à modifier.")
        profile = self._profiles[self._user()]
        profile.update(data, updated_at=_now())
        return Profile(**profile)

    # --- Inventaire --------------------------------------------------------------------

    def list_inventory(
        self, *, expiring_within_days: int | None = None, category: str | None = None
    ) -> list[InventoryItem]:
        items = [self._to_item(raw) for raw in self._items[self._user()].values()]
        if category is not None:
            items = [i for i in items if i.category == category]
        if expiring_within_days is not None:
            items = [
                i
                for i in items
                if i.days_until_expiry is not None and i.days_until_expiry <= expiring_within_days
            ]
        # Trié par péremption, sans date en dernier (comme le backend).
        return sorted(
            items, key=lambda i: (i.expiry_date is None, i.expiry_date or date.max, i.name)
        )

    def get_item(self, item_id: str) -> InventoryItem:
        return self._to_item(self._find(self._items[self._user()], item_id))

    def create_item(self, item: InventoryItemCreate) -> InventoryItem:
        return self._to_item(self._insert_item(self._user(), item))

    def create_items(self, items: list[InventoryItemCreate]) -> list[InventoryItem]:
        user_id = self._user()
        if not 1 <= len(items) <= MAX_BATCH:
            raise ApiError(422, "validation_error", f"Entre 1 et {MAX_BATCH} aliments par envoi.")
        for item in items:  # tout ou rien : on valide avant d'insérer
            normalize_quantity(item.quantity, item.unit)
        return [self._to_item(self._insert_item(user_id, item)) for item in items]

    def update_item(self, item_id: str, changes: InventoryItemUpdate) -> InventoryItem:
        raw = self._find(self._items[self._user()], item_id)
        data = changes.payload()
        if not data:
            raise ApiError(422, "validation_error", "Aucun champ à modifier.")
        if "unit" in data and "quantity" not in data:
            raise ApiError(422, "validation_error", "« unit » doit être envoyé avec « quantity ».")
        if data.get("name", "") is None or ("quantity" in data and data["quantity"] is None):
            raise ApiError(422, "validation_error", "Ce champ ne peut pas être vide.")
        if "quantity" in data:
            data["quantity"], data["unit"] = normalize_quantity(
                data["quantity"], data.get("unit") or raw["unit"]
            )
        if "expiry_date" in data and data["expiry_date"] is not None:
            data["expiry_date"] = date.fromisoformat(data["expiry_date"])
        raw.update(data, updated_at=_now())
        return self._to_item(raw)

    def delete_item(self, item_id: str) -> None:
        table = self._items[self._user()]
        self._find(table, item_id)
        del table[item_id]

    # --- Extraction (proposition, membre 3) ----------------------------------------------

    def extract(self, image: bytes, mime_type: str) -> ExtractionResult:
        self._user()
        if not image:
            raise ApiError(400, "invalid_image", "Image vide ou illisible.")
        soon = (self.today + timedelta(days=6)).isoformat()
        return ExtractionResult.model_validate(
            {
                "items": [
                    {"name": "Yogourt grec", "quantity": 750, "unit": "g",
                     "category": "produits_laitiers", "expiry_date": soon,
                     "expiry_is_estimated": True, "confidence": 0.92},
                    {"name": "Bananes", "quantity": 6, "unit": "unit", "category": "fruits",
                     "expiry_is_estimated": True, "confidence": 0.81},
                    {"name": "Pain de blé", "quantity": None, "unit": None,
                     "category": "boulangerie", "expiry_is_estimated": True,
                     "confidence": 0.48},
                ],
                "warnings": ["Quantité illisible pour « Pain de blé »"],
            }
        )  # fmt: skip

    # --- Recettes ------------------------------------------------------------------------

    def _to_recipe(self, user_id: str, raw: dict[str, Any]) -> Recipe:
        stock = self._items[user_id]
        ingredients = []
        for ing in raw["ingredients"]:
            lot = stock.get(ing["inventory_item_id"]) if ing["inventory_item_id"] else None
            missing = lot is None
            ingredients.append(
                {
                    **ing,
                    "is_missing": missing,
                    "available_quantity": None if missing else lot["quantity"],
                }
            )
        can_consume = raw["status"] == "proposed" and all(
            i["is_missing"] or i["available_quantity"] >= i["quantity"] for i in ingredients
        )
        return Recipe(
            **{k: v for k, v in raw.items() if k != "ingredients"},
            ingredients=ingredients,
            missing_count=sum(i["is_missing"] for i in ingredients),
            can_consume=can_consume,
        )

    def list_recipes(self, *, status: str | None = None, limit: int = 20) -> list[RecipeSummary]:
        user_id = self._user()
        recipes = [self._to_recipe(user_id, r) for r in self._recipes[user_id].values()]
        if status is not None:
            recipes = [r for r in recipes if r.status == status]
        recipes.sort(key=lambda r: r.created_at, reverse=True)
        return [
            RecipeSummary(
                id=r.id, title=r.title, status=r.status, prep_minutes=r.prep_minutes,
                created_at=r.created_at, consumed_at=r.consumed_at,
                ingredient_count=len(r.ingredients), missing_count=r.missing_count,
            )
            for r in recipes[: max(1, min(limit, 100))]
        ]  # fmt: skip

    def get_recipe(self, recipe_id: str) -> Recipe:
        user_id = self._user()
        return self._to_recipe(user_id, self._find(self._recipes[user_id], recipe_id))

    def consume_recipe(self, recipe_id: str) -> ConsumeResult:
        user_id = self._user()
        raw = self._find(self._recipes[user_id], recipe_id)
        if raw["status"] != "proposed":
            raise ApiError(409, "conflict", "Cette recette a déjà été consommée ou rejetée.")
        recipe = self._to_recipe(user_id, raw)
        if not recipe.can_consume:
            raise ApiError(409, "conflict", "Stock insuffisant pour préparer cette recette.")
        stock = self._items[user_id]
        consumed = []
        for ing in recipe.ingredients:  # tout est vérifié : on peut décrémenter
            if ing.is_missing:
                continue
            lot = stock[ing.inventory_item_id]
            lot["quantity"] = round(lot["quantity"] - ing.quantity, 2)
            consumed.append(
                {"item_id": lot["id"], "name": lot["name"], "quantity": ing.quantity,
                 "unit": lot["unit"], "remaining": lot["quantity"]}
            )  # fmt: skip
            if lot["quantity"] <= 0:
                del stock[lot["id"]]
        raw.update(status="consumed", consumed_at=_now())
        return ConsumeResult(recipe_id=recipe_id, consumed=consumed)

    def discard_recipe(self, recipe_id: str) -> Recipe:
        user_id = self._user()
        raw = self._find(self._recipes[user_id], recipe_id)
        if raw["status"] != "proposed":
            raise ApiError(409, "conflict", "Cette recette n'est plus proposée.")
        raw["status"] = "discarded"
        return self._to_recipe(user_id, raw)

    # --- Liste d'épicerie -------------------------------------------------------------

    def _shopping_items(self, user_id: str) -> dict[str, dict[str, Any]]:
        return self._shopping[user_id]

    def _merge_shopping(
        self, user_id: str, name: str, quantity: float | None, unit: str | None, recipe_id=None
    ) -> dict[str, Any]:
        if quantity is not None and unit is not None:
            quantity, unit = normalize_quantity(quantity, unit)
        key = name.strip().lower()
        for raw in self._shopping_items(user_id).values():
            if not raw["is_checked"] and raw["name"].strip().lower() == key and raw["unit"] == unit:
                if quantity is not None:
                    raw["quantity"] = round((raw["quantity"] or 0) + quantity, 2)
                return raw
        raw = {
            "id": _new_id(), "name": name.strip(), "quantity": quantity, "unit": unit,
            "recipe_id": recipe_id, "is_checked": False, "created_at": _now(),
        }  # fmt: skip
        self._shopping_items(user_id)[raw["id"]] = raw
        return raw

    def list_shopping(self, *, include_checked: bool = True) -> list[ShoppingItem]:
        items = [ShoppingItem(**r) for r in self._shopping_items(self._user()).values()]
        if not include_checked:
            items = [i for i in items if not i.is_checked]
        return sorted(items, key=lambda i: (i.is_checked, i.created_at))

    def add_shopping(self, item: ShoppingItemCreate) -> ShoppingItem:
        user_id = self._user()
        return ShoppingItem(**self._merge_shopping(user_id, item.name, item.quantity, item.unit))

    def add_missing_from_recipe(self, recipe_id: str) -> FromRecipeResult:
        user_id = self._user()
        recipe = self.get_recipe(recipe_id)
        if recipe.status != "proposed":
            raise ApiError(409, "conflict", "Cette recette n'est plus proposée.")
        if recipe_id in self._recipes_added:
            raise ApiError(
                409, "already_added", "Les ingrédients de cette recette sont déjà dans la liste."
            )
        added = []
        for ing in recipe.ingredients:
            needed = (
                ing.quantity if ing.is_missing else ing.quantity - (ing.available_quantity or 0)
            )
            if needed > 0:
                added.append(self._merge_shopping(user_id, ing.name, needed, ing.unit, recipe_id))
        self._recipes_added.add(recipe_id)
        return FromRecipeResult(recipe_id=recipe_id, items=[ShoppingItem(**r) for r in added])

    def update_shopping(self, item_id: str, changes: ShoppingItemUpdate) -> ShoppingItem:
        raw = self._find(self._shopping_items(self._user()), item_id)
        data = changes.payload()
        if not data:
            raise ApiError(422, "validation_error", "Aucun champ à modifier.")
        if data.get("quantity") is not None:
            data["quantity"], data["unit"] = normalize_quantity(
                data["quantity"], data.get("unit") or raw["unit"] or "unit"
            )
        raw.update(data)
        return ShoppingItem(**raw)

    def delete_shopping(self, item_id: str) -> None:
        table = self._shopping_items(self._user())
        self._find(table, item_id)
        del table[item_id]

    def delete_checked_shopping(self) -> None:
        table = self._shopping_items(self._user())
        for key in [k for k, v in table.items() if v["is_checked"]]:
            del table[key]

    def purchase(self, item_id: str, details: PurchaseRequest | None = None) -> InventoryItem:
        user_id = self._user()
        table = self._shopping_items(user_id)
        raw = self._find(table, item_id)
        details = details or PurchaseRequest()
        quantity = details.quantity if details.quantity is not None else raw["quantity"]
        unit = details.unit if details.unit is not None else raw["unit"]
        if quantity is None or unit is None:
            raise ApiError(422, "quantity_required", "Indiquez la quantité achetée.")
        item = self._insert_item(
            user_id,
            InventoryItemCreate(
                name=raw["name"], category=details.category or "autre", quantity=quantity,
                unit=unit, expiry_date=details.expiry_date,
                expiry_is_estimated=details.expiry_is_estimated,
            ),
        )  # fmt: skip
        del table[item_id]
        return self._to_item(item)

    # --- Données de démonstration -------------------------------------------------------

    def _seed_demo(self, user_id: str) -> None:
        def add(name, category, quantity, unit, days, estimated=False):
            expiry = self.today + timedelta(days=days) if days is not None else None
            return self._insert_item(
                user_id,
                InventoryItemCreate(
                    name=name, category=category, quantity=quantity, unit=unit,
                    expiry_date=expiry, expiry_is_estimated=estimated,
                ),
            )["id"]  # fmt: skip

        add("Yogourt grec", "produits_laitiers", 750, "g", -1)
        spinach = add("Épinards", "legumes", 200, "g", 1, estimated=True)
        eggs = add("Œufs", "oeufs", 12, "unit", 2)
        add("Poitrines de poulet", "viandes", 1.2, "kg", 3)
        add("Lait 2 %", "produits_laitiers", 2, "l", 8)
        add("Petits pois", "surgeles", 500, "g", 120, estimated=True)
        add("Riz basmati", "epicerie_seche", 2, "kg", None)
        add("Pommes", "fruits", 6, "unit", 10, estimated=True)

        recipe_id = _new_id()
        self._recipes[user_id][recipe_id] = {
            "id": recipe_id,
            "title": "Omelette aux épinards",
            "servings": 2,
            "prep_minutes": 15,
            "instructions": [
                "Battre les œufs avec une pincée de sel.",
                "Faire revenir les épinards 2 minutes à la poêle.",
                "Verser les œufs et cuire 5 minutes à feu moyen.",
            ],
            "status": "proposed",
            "created_at": _now(),
            "consumed_at": None,
            "ingredients": [
                {"id": _new_id(), "position": 0, "name": "Œufs", "quantity": 4.0,
                 "unit": "unit", "inventory_item_id": eggs},
                {"id": _new_id(), "position": 1, "name": "Épinards", "quantity": 100.0,
                 "unit": "g", "inventory_item_id": spinach},
                {"id": _new_id(), "position": 2, "name": "Ciboulette", "quantity": 10.0,
                 "unit": "g", "inventory_item_id": None},
            ],
        }  # fmt: skip

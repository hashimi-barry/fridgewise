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
from zoneinfo import ZoneInfo

from fridgewise_ui.api.base import SessionStore
from fridgewise_ui.api.errors import ApiError, ErrorDetail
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
from fridgewise_ui.contracts.generation import AttemptOut, GenerationInfo
from fridgewise_ui.text import strip_accents

EXPIRING_SOON_DAYS = 3
MAX_BATCH = 50
MOCK_PROVIDER = "mock"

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

# Durées proposées par le backend (``SHELF_LIFE_DAYS``) ; None = trop variable.
SHELF_LIFE_DAYS: dict[str, int | None] = {
    "fruits": 5, "legumes": 5, "viandes": 1, "poissons": 1, "produits_laitiers": 7,
    "oeufs": 21, "boulangerie": 3, "epicerie_seche": 180, "conserves": 365, "surgeles": 90,
    "condiments": 30, "boissons": None, "collations": 30, "autre": None,
}  # fmt: skip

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


def _fold(text: str) -> str:
    """« Œufs » → « oeufs » : comparaison sans accents ni casse."""
    return strip_accents(text.replace("œ", "oe").replace("Œ", "Oe")).lower()


# Plages de /recipes/suggestion côté backend (à valider par l'équipe, B9).
_MEAL_HOURS = ((5, 11, "dejeuner"), (11, 15, "diner"), (17, 21, "souper"))

_MEAL_TITLES = {
    "dejeuner": "Déjeuner",
    "diner": "Assiette du midi",
    "souper": "Poêlée du soir",
    "collation": "Collation",
}

# Plats connus du backend simulé pour /recipes/target :
# (nom affiché, mot-clé cherché dans l'inventaire, quantité, unité, obligatoire, substitut)
_TARGET_DISHES: dict[str, tuple[tuple[str, str, float, str, bool, str | None], ...]] = {
    "omelette": (
        ("Œufs", "oeuf", 4, "unit", True, None),
        ("Épinards", "epinard", 100, "g", False, "Poivron"),
        ("Fromage râpé", "fromage", 30, "g", False, None),
    ),
    "pates": (
        ("Pâtes", "pate", 200, "g", True, None),
        ("Crème 35 %", "creme", 200, "ml", True, None),
        ("Parmesan", "parmesan", 30, "g", False, "Cheddar"),
    ),
}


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
        return [
            CategoryOption(value=v, label=label, shelf_life_days=SHELF_LIFE_DAYS[v])
            for v, label in CATEGORY_LABELS.items()
        ]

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

    # --- Extraction simulée (membre 3) ----------------------------------------------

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
                     "expiry_is_estimated": False, "confidence": 0.92},
                    {"name": "Bananes", "quantity": 6, "unit": "unit", "category": "fruits",
                     "confidence": 0.81},
                    {"name": "Pain de blé", "quantity": None, "unit": None,
                     "category": "boulangerie", "confidence": 0.48},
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
                    # lié à un lot à la création, mais ce lot a été supprimé ou épuisé depuis
                    "lot_removed": missing and ing["inventory_item_id"] is not None,
                    "available_quantity": None if missing else lot["quantity"],
                }
            )
        can_consume = raw["status"] == "proposed" and all(
            (i["is_missing"] and not i["lot_removed"])
            or (not i["is_missing"] and i["available_quantity"] >= i["quantity"])
            for i in ingredients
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

    def rate_recipe(self, recipe_id: str, rating: RecipeRating) -> Recipe:
        user_id = self._user()
        raw = self._find(self._recipes[user_id], recipe_id)
        if raw["status"] == "discarded":
            raise ApiError(409, "conflict", "Une recette rejetée ne peut pas être notée.")
        raw["rating"] = rating.rating
        raw["rated_at"] = _now() if rating.rating is not None else None
        return self._to_recipe(user_id, raw)

    # --- Génération (membres 2 et 4) -------------------------------------------------

    @staticmethod
    def _trace() -> GenerationInfo:
        return GenerationInfo(
            provider=MOCK_PROVIDER,
            prompt_version="mock",
            attempts=[AttemptOut(attempt=1, raw_output=None, accepted=True, errors=[])],
            log_id=None,
        )

    def _time_limit(self, user_id: str, available: int | None) -> int | None:
        """min(temps disponible, temps maximal du profil), comme le backend."""
        limits = [m for m in (available, self._profiles[user_id]["max_prep_minutes"]) if m]
        return min(limits) if limits else None

    def _usable_stock(self, user_id: str) -> list[dict[str, Any]]:
        """Lots non expirés, sans ingrédient exclu, les plus urgents d'abord."""
        excluded = [_fold(x) for x in self._profiles[user_id]["excluded_ingredients"]]
        items = [
            i for i in self.list_inventory()
            if i.expiry_status != "expired" and not any(x in _fold(i.name) for x in excluded)
        ]  # fmt: skip
        return [self._items[user_id][i.id] for i in items]

    def _save_recipe(
        self,
        user_id: str,
        title: str,
        minutes: int | None,
        ingredients: list[dict[str, Any]],
        justification: str,
    ) -> Recipe:
        recipe_id = _new_id()
        names = ", ".join(i["name"].lower() for i in ingredients[:3])
        self._recipes[user_id][recipe_id] = {
            "id": recipe_id,
            "title": title,
            "servings": self._profiles[user_id]["household_size"],
            "prep_minutes": minutes,
            "instructions": [
                f"Préparer les ingrédients : {names}.",
                "Cuire à feu moyen en remuant, 10 minutes environ.",
                "Assaisonner, goûter et servir aussitôt.",
            ],
            "status": "proposed",
            "created_at": _now(),
            "consumed_at": None,
            "justification": justification,
            "rating": None,
            "rated_at": None,
            "ingredients": [{"id": _new_id(), "position": n, **ing}
                            for n, ing in enumerate(ingredients)],
        }  # fmt: skip
        return self._to_recipe(user_id, self._recipes[user_id][recipe_id])

    def _generate(self, meal_type: str | None, available: int | None) -> Recipe:
        user_id = self._user()
        if not any(i.expiry_status != "expired" for i in self.list_inventory()):
            # comme le backend (B6) : le LLM n'est pas appelé
            raise ApiError(
                422, "empty_inventory", "Aucun aliment utilisable : votre inventaire est vide."
            )
        stock = self._usable_stock(user_id)[:3]
        if not stock:
            raise ApiError(
                422,
                "generation_failed",
                "Aucune recette valide n'a pu être générée avec votre inventaire",
            )
        limit = self._time_limit(user_id, available)
        ingredients = [
            {"name": lot["name"], "quantity": round(lot["quantity"] / 2, 2) or lot["quantity"],
             "unit": lot["unit"], "inventory_item_id": lot["id"]}
            for lot in stock
        ]  # fmt: skip
        ingredients.append(
            {"name": "Herbes fraîches", "quantity": 5.0, "unit": "g", "inventory_item_id": None,
             "optional": True, "substitute": "Herbes séchées"}
        )  # fmt: skip
        base = _MEAL_TITLES.get(meal_type or "", "Recette du frigo")
        title = f"{base} : {stock[0]['name'].lower()}"
        why = (
            f"{stock[0]['name']} est l'aliment le plus urgent de votre inventaire : "
            "cette recette l'utilise en priorité, sans rien de périmé."
        )
        return self._save_recipe(user_id, title, min(limit or 20, 20), ingredients, why)

    def generate_recipe(self, request: GenerateRequest) -> GenerateResponse:
        recipe = self._generate(request.meal_type, request.available_minutes)
        return GenerateResponse(
            recipe=recipe, meal_type=request.meal_type, generation=self._trace()
        )

    def suggest_recipe(self, request: SuggestionRequest) -> GenerateResponse:
        hour = datetime.now(ZoneInfo("America/Toronto")).hour
        meal = next((m for start, end, m in _MEAL_HOURS if start <= hour < end), "collation")
        recipe = self._generate(meal, request.available_minutes)
        return GenerateResponse(recipe=recipe, meal_type=meal, generation=self._trace())

    def target_dish(self, request: TargetRequest) -> TargetResponse:
        user_id = self._user()
        dish = request.dish.strip()
        if not dish:
            raise ApiError(422, "validation_error", "Indiquez le plat souhaité.")
        stock = self._usable_stock(user_id)
        folded = _fold(dish)
        template = next((t for key, t in _TARGET_DISHES.items() if key in folded), None)
        if template is None:  # plat inconnu : on cuisine avec les deux lots les plus urgents
            template = tuple(
                (lot["name"], _fold(lot["name"]), round(lot["quantity"] / 2, 2) or lot["quantity"],
                 lot["unit"], True, None)
                for lot in stock[:2]
            )  # fmt: skip
        if not template:
            raise ApiError(
                422,
                "generation_failed",
                "Aucune recette valide n'a pu être générée avec votre inventaire",
            )

        available, required, optional = [], [], []
        for name, keyword, quantity, unit, mandatory, substitute in template:
            lot = next(
                (lot for lot in stock
                 if keyword in _fold(lot["name"]) and lot["unit"] == unit
                 and lot["quantity"] >= quantity),
                None,
            )  # fmt: skip
            line = {
                "name": name,
                "quantity": float(quantity),
                "unit": unit,
                "inventory_item_id": lot["id"] if lot else None,
                "substitute": substitute,
            }
            if lot:
                available.append(line)
            elif mandatory:
                required.append(line)
            else:
                optional.append(line)

        # seulement les obligatoires manquants (décision d'équipe du 2 décembre)
        shopping = [{"name": n["name"], "quantity": n["quantity"], "unit": n["unit"]}
                    for n in required]  # fmt: skip
        complete = not required
        recipe = None
        if complete:
            ingredients = [
                {k: line[k] for k in ("name", "quantity", "unit", "inventory_item_id")}
                for line in available
            ] + [
                {**{k: line[k] for k in ("name", "quantity", "unit", "inventory_item_id")},
                 "optional": True, "substitute": line["substitute"]}
                for line in optional
            ]  # fmt: skip
            limit = self._time_limit(user_id, request.available_minutes)
            recipe = self._save_recipe(
                user_id,
                dish[:1].upper() + dish[1:],
                min(limit or 25, 25),
                ingredients,
                f"Vous avez déjà l'essentiel pour « {dish} » dans votre inventaire.",
            )
        return TargetResponse.model_validate(
            {
                "complete": complete,
                "recipe": recipe,
                "classification": {"available": available, "missing_required": required,
                                   "missing_optional": optional},
                "shopping_list": shopping,
                "generation": self._trace(),
            }
        )  # fmt: skip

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
            if ing.optional:  # les facultatifs ne vont jamais sur la liste (décision d'équipe)
                continue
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
            "justification": "Les épinards expirent demain : cette omelette les utilise "
                             "en entier avec des œufs que vous avez déjà.",
            "rating": None,
            "rated_at": None,
            "ingredients": [
                {"id": _new_id(), "position": 0, "name": "Œufs", "quantity": 4.0,
                 "unit": "unit", "inventory_item_id": eggs},
                {"id": _new_id(), "position": 1, "name": "Épinards", "quantity": 100.0,
                 "unit": "g", "inventory_item_id": spinach},
                {"id": _new_id(), "position": 2, "name": "Ciboulette", "quantity": 10.0,
                 "unit": "g", "inventory_item_id": None, "optional": True,
                 "substitute": "Persil séché"},
            ],
        }  # fmt: skip

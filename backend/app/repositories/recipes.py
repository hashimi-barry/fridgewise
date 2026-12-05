"""Accès aux recettes. Chaque méthode = une transaction au nom de l'utilisateur (RLS active)."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from psycopg import Cursor
from psycopg.types.json import Jsonb

from app.db import Database, adapt
from app.errors import AppError
from app.services.recipes import can_consume, check_stock, find_excluded_ingredients

Row = dict[str, Any]


class RecipeRepository(Protocol):
    def create(self, recipe: Row, ingredients: list[Row]) -> Row: ...
    def list(self, *, status: str | None, limit: int) -> list[Row]: ...
    def get(self, recipe_id: UUID) -> Row | None: ...
    def discard(self, recipe_id: UUID) -> Row | None: ...
    def rate(self, recipe_id: UUID, rating: int | None) -> Row | None: ...


_INGREDIENTS_SQL = """
    select ri.id, ri.position, ri.name, ri.quantity, ri.unit, ri.inventory_item_id, ri.linked_to_stock,
           ri.optional, ri.substitute,
           i.quantity as stock_quantity, i.unit as stock_unit
    from public.recipe_ingredients ri
    left join public.inventory_items i on i.id = ri.inventory_item_id
    where ri.recipe_id = %s
    order by ri.position
"""


def _assemble(recipe: Row, ingredients: list[Row]) -> Row:
    out_ings = [
        {
            **{k: ing[k] for k in ("id", "position", "name", "quantity", "unit", "inventory_item_id")},
            "is_missing": ing["inventory_item_id"] is None,
            "lot_removed": bool(ing.get("linked_to_stock")) and ing["inventory_item_id"] is None,
            "available_quantity": ing["stock_quantity"],
            "optional": ing["optional"],
            "substitute": ing["substitute"],
        }
        for ing in ingredients
    ]
    return {
        **recipe,
        "ingredients": out_ings,
        "missing_count": sum(1 for i in out_ings if i["is_missing"]),
        "can_consume": can_consume(recipe["status"], ingredients),
    }


class PgRecipeRepository:
    def __init__(self, db: Database, user_id: UUID) -> None:
        self._db = db
        self._user_id = user_id

    def _load(self, cur: Cursor, recipe_id: UUID) -> Row | None:
        recipe = cur.execute(
            "select id, title, servings, prep_minutes, instructions, status, created_at, consumed_at, "
            "justification, rating, rated_at "
            "from public.recipes where id = %s and user_id = auth.uid()",
            (recipe_id,),
        ).fetchone()
        if recipe is None:
            return None
        return _assemble(recipe, cur.execute(_INGREDIENTS_SQL, (recipe_id,)).fetchall())

    def create(self, recipe: Row, ingredients: list[Row]) -> Row:
        ingredients = [adapt(i) for i in ingredients]
        with self._db.as_user(self._user_id) as cur:
            # 1. Préférences de l'utilisateur : aucun ingrédient exclu
            profile = cur.execute(
                "select excluded_ingredients from public.profiles where id = auth.uid()"
            ).fetchone()
            excluded = profile["excluded_ingredients"] if profile else []
            problems = find_excluded_ingredients([i["name"] for i in ingredients], excluded)
            # Un substitut conseillé ne doit pas non plus être un ingrédient exclu
            subs = [(n, i["substitute"]) for n, i in enumerate(ingredients) if i.get("substitute")]
            for problem in find_excluded_ingredients([sub for _, sub in subs], excluded):
                index = int(problem["field"].split(".")[1])
                problems.append({**problem, "field": f"ingredients.{subs[index][0]}.substitute",
                                 "message": problem["message"] + " (substitut)"})

            # 2. Lots référencés : à l'utilisateur, même unité, stock suffisant.
            #    FOR SHARE : personne ne peut modifier ces lots avant la fin de la transaction.
            item_ids = list({i["inventory_item_id"] for i in ingredients if i["inventory_item_id"]})
            stock = {}
            if item_ids:
                rows = cur.execute(
                    "select id, quantity, unit from public.inventory_items "
                    "where id = any(%s) and user_id = auth.uid() for share",
                    (item_ids,),
                ).fetchall()
                stock = {r["id"]: r for r in rows}
            problems += check_stock(ingredients, stock)

            if problems:
                # Lever ici annule la transaction : rien n'est enregistré
                raise AppError(422, "invalid_recipe", "Recette refusée par les règles de validation", problems)

            recipe_id = cur.execute(
                "insert into public.recipes (title, servings, prep_minutes, instructions, justification, llm_payload) "
                "values (%s, %s, %s, %s, %s, %s) returning id",
                (recipe["title"], recipe["servings"], recipe["prep_minutes"],
                 Jsonb(recipe["instructions"]), recipe.get("justification"),
                 Jsonb(recipe["llm_payload"]) if recipe["llm_payload"] is not None else None),
            ).fetchone()["id"]

            for position, ing in enumerate(ingredients):
                cur.execute(
                    "insert into public.recipe_ingredients "
                    "(recipe_id, inventory_item_id, name, quantity, unit, position, optional, substitute) "
                    "values (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (recipe_id, ing["inventory_item_id"], ing["name"], ing["quantity"], ing["unit"], position,
                     ing.get("optional", False), ing.get("substitute")),
                )
            return self._load(cur, recipe_id)

    def list(self, *, status: str | None, limit: int) -> list[Row]:
        query = """
            select r.id, r.title, r.status, r.prep_minutes, r.created_at, r.consumed_at,
                   count(ri.id)::int as ingredient_count,
                   count(ri.id) filter (where ri.inventory_item_id is null)::int as missing_count
            from public.recipes r
            left join public.recipe_ingredients ri on ri.recipe_id = r.id
            where r.user_id = auth.uid() {status_filter}
            group by r.id
            order by r.created_at desc
            limit %s
        """
        params: list[Any] = []
        status_filter = ""
        if status:
            status_filter = "and r.status = %s"
            params.append(status)
        params.append(limit)
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(query.format(status_filter=status_filter), params).fetchall()

    def get(self, recipe_id: UUID) -> Row | None:
        with self._db.as_user(self._user_id) as cur:
            return self._load(cur, recipe_id)

    def discard(self, recipe_id: UUID) -> Row | None:
        """Rejette une recette proposée. 404 si absente, 409 si déjà consommée ou rejetée."""
        with self._db.as_user(self._user_id) as cur:
            row = cur.execute(
                "select status from public.recipes where id = %s and user_id = auth.uid() for update",
                (recipe_id,),
            ).fetchone()
            if row is None:
                return None
            if row["status"] != "proposed":
                raise AppError(409, "conflict", f"Recette non modifiable (statut actuel : {row['status']})")
            cur.execute("update public.recipes set status = 'discarded' where id = %s", (recipe_id,))
            return self._load(cur, recipe_id)

    def rate(self, recipe_id: UUID, rating: int | None) -> Row | None:
        """Note (1 à 5) ou efface la note. 404 si absente, 409 si la recette a été rejetée."""
        with self._db.as_user(self._user_id) as cur:
            row = cur.execute(
                "select status from public.recipes where id = %s and user_id = auth.uid() for update",
                (recipe_id,),
            ).fetchone()
            if row is None:
                return None
            if row["status"] == "discarded":
                raise AppError(409, "conflict", "Une recette rejetée ne se note pas")
            cur.execute(
                "update public.recipes set rating = %s, rated_at = case when %s::smallint is null then null "
                "else now() end where id = %s",
                (rating, rating, recipe_id),
            )
            return self._load(cur, recipe_id)

"""Accès à la liste d'épicerie. Chaque méthode = une transaction au nom de l'utilisateur."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from psycopg import Cursor, sql
from pydantic import ValidationError

from app.db import Database, adapt
from app.errors import AppError
from app.repositories.recipes import _INGREDIENTS_SQL
from app.schemas.inventory import InventoryItemCreate
from app.services.shopping import shopping_needs

Row = dict[str, Any]

_COLUMNS = "id, name, quantity, unit, recipe_id, is_checked, created_at"
WRITABLE_COLUMNS = frozenset({"name", "quantity", "unit", "is_checked"})

# Ajout avec fusion : un article non coché de même nom et même unité voit sa quantité augmenter
_UPSERT_WITH_UNIT = f"""
    insert into public.shopping_list_items (name, quantity, unit, recipe_id)
    values (%s, %s, %s, %s)
    on conflict (user_id, name_key, unit) where not is_checked and unit is not null
    do update set quantity = public.shopping_list_items.quantity + excluded.quantity
    returning {_COLUMNS}
"""
_INSERT_WITHOUT_UNIT = f"""
    insert into public.shopping_list_items (name, recipe_id)
    values (%s, %s)
    on conflict (user_id, name_key) where not is_checked and unit is null do nothing
    returning {_COLUMNS}
"""


class ShoppingRepository(Protocol):
    def list(self, *, include_checked: bool) -> list[Row]: ...
    def add(self, name: str, quantity: Decimal | None, unit: Any) -> Row: ...
    def update(self, item_id: UUID, changes: Row) -> Row | None: ...
    def delete(self, item_id: UUID) -> bool: ...
    def clear_checked(self) -> int: ...
    def add_from_recipe(self, recipe_id: UUID) -> Row: ...
    def purchase(self, item_id: UUID, overrides: Row) -> Row: ...


def _not_found() -> AppError:
    return AppError(404, "not_found", "Article introuvable dans la liste d'épicerie")


class PgShoppingRepository:
    def __init__(self, db: Database, user_id: UUID) -> None:
        self._db = db
        self._user_id = user_id

    @staticmethod
    def _upsert(cur: Cursor, name: str, quantity: Decimal | None, unit: str | None,
                recipe_id: UUID | None = None) -> Row:
        if unit is not None:
            return cur.execute(_UPSERT_WITH_UNIT, (name, quantity, unit, recipe_id)).fetchone()
        row = cur.execute(_INSERT_WITHOUT_UNIT, (name, recipe_id)).fetchone()
        if row is None:  # déjà dans la liste sans quantité : on renvoie l'existant
            row = cur.execute(
                f"select {_COLUMNS} from public.shopping_list_items "
                "where user_id = auth.uid() and name_key = lower(btrim(%s)) and unit is null and not is_checked",
                (name,),
            ).fetchone()
        return row

    def list(self, *, include_checked: bool) -> list[Row]:
        query = f"select {_COLUMNS} from public.shopping_list_items where user_id = auth.uid()"
        if not include_checked:
            query += " and not is_checked"
        query += " order by is_checked, created_at, name"
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(query).fetchall()

    def add(self, name: str, quantity: Decimal | None, unit: Any) -> Row:
        values = adapt({"unit": unit})
        with self._db.as_user(self._user_id) as cur:
            return self._upsert(cur, name, quantity, values["unit"])

    def update(self, item_id: UUID, changes: Row) -> Row | None:
        values = adapt(changes)
        unknown = set(values) - WRITABLE_COLUMNS
        if unknown:
            raise ValueError(f"colonnes non autorisées : {sorted(unknown)}")
        cols = list(values)
        query = sql.SQL(
            "update public.shopping_list_items set {} where id = %s and user_id = auth.uid() returning "
            + _COLUMNS
        ).format(sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in cols))
        # Renommer ou décocher vers un doublon => 23505 => 409 (voir errors.py)
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(query, [*(values[c] for c in cols), item_id]).fetchone()

    def delete(self, item_id: UUID) -> bool:
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(
                "delete from public.shopping_list_items where id = %s and user_id = auth.uid() returning id",
                (item_id,),
            ).fetchone() is not None

    def clear_checked(self) -> int:
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(
                "delete from public.shopping_list_items where user_id = auth.uid() and is_checked"
            ).rowcount

    def add_from_recipe(self, recipe_id: UUID) -> Row:
        with self._db.as_user(self._user_id) as cur:
            # Verrou : deux clics rapprochés ne peuvent pas ajouter deux fois
            recipe = cur.execute(
                "select status, shopping_list_added_at from public.recipes "
                "where id = %s and user_id = auth.uid() for update",
                (recipe_id,),
            ).fetchone()
            if recipe is None:
                raise AppError(404, "not_found", "Recette introuvable")
            if recipe["status"] != "proposed":
                raise AppError(409, "conflict", f"Recette non modifiable (statut actuel : {recipe['status']})")
            if recipe["shopping_list_added_at"] is not None:
                raise AppError(409, "already_added", "Les ingrédients de cette recette sont déjà dans la liste")

            needs = shopping_needs(cur.execute(_INGREDIENTS_SQL, (recipe_id,)).fetchall())
            items = [self._upsert(cur, n["name"], n["quantity"], n["unit"], recipe_id) for n in needs]
            cur.execute("update public.recipes set shopping_list_added_at = now() where id = %s", (recipe_id,))
            return {"recipe_id": recipe_id, "items": items}

    def purchase(self, item_id: UUID, overrides: Row) -> Row:
        """Article acheté -> nouvel aliment dans l'inventaire, et retiré de la liste (une transaction)."""
        with self._db.as_user(self._user_id) as cur:
            item = cur.execute(
                "select name, quantity, unit from public.shopping_list_items "
                "where id = %s and user_id = auth.uid() for update",
                (item_id,),
            ).fetchone()
            if item is None:
                raise _not_found()
            data = {
                "name": item["name"],
                "quantity": overrides.get("quantity") or item["quantity"],
                "unit": overrides.get("unit") or item["unit"],
                "expiry_date": overrides.get("expiry_date"),
                "expiry_is_estimated": overrides.get("expiry_is_estimated", False),
                "source": "manual",
            }
            if overrides.get("category") is not None:
                data["category"] = overrides["category"]  # sinon : « autre » par défaut
            if data["quantity"] is None:
                raise AppError(422, "quantity_required",
                               "Indiquez la quantité achetée (l'article n'en a pas dans la liste)")
            try:
                row = adapt(InventoryItemCreate.model_validate(data).row())
            except ValidationError as exc:
                raise AppError(422, "validation_error", "Données invalides",
                               [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()]) from None
            cols = list(row)
            created = cur.execute(
                sql.SQL("insert into public.inventory_items ({}) values ({}) returning *").format(
                    sql.SQL(", ").join(map(sql.Identifier, cols)),
                    sql.SQL(", ").join(sql.Placeholder() * len(cols)),
                ),
                [row[c] for c in cols],
            ).fetchone()
            cur.execute("delete from public.shopping_list_items where id = %s", (item_id,))
            return created

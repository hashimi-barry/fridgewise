"""Aliments sans date de péremption (ex. ajoutés par photo) : jamais traités comme urgents."""

import contextlib
import uuid
from datetime import UTC, date, datetime, timedelta

from app.repositories.inventory import PgInventoryRepository
from app.schemas.generation import MealType
from app.schemas.inventory import InventoryItem
from app.services.generation.dev_responder import dev_responder
from app.services.generation.loop import generate_recipe
from app.services.generation.prompts import SYSTEM_PROMPT, build_data, build_messages
from app.services.generation.validator import GenerationContext
from app.services.llm.fake import FakeLLMClient


def _row(name: str, expiry: date | None, source: str = "manual") -> dict:
    now = datetime.now(UTC)
    return {"id": uuid.uuid4(), "name": name, "category": "autre", "quantity": 2, "unit": "unit",
            "expiry_date": expiry, "expiry_is_estimated": False, "source": source,
            "created_at": now, "updated_at": now}


def _ctx(rows: list[dict]) -> GenerationContext:
    # Même chemin que le routeur : InventoryItem calcule days_until_expiry et expiry_status
    items = [InventoryItem.model_validate(r).model_dump() for r in rows]
    return GenerationContext.build(items, {}, mode="suggestion", meal_type=MealType.souper)


# Ordre de GET /inventory : dates croissantes, sans date à la fin
ROWS = [_row("Épinards", date.today() + timedelta(days=1)),
        _row("Pommes", date.today() + timedelta(days=12)),
        _row("Tofu", None, source="photo")]


def test_undated_item_is_unknown_not_urgent():
    data = build_data(_ctx(ROWS))
    tofu = data["inventaire"][-1]
    assert tofu["nom"] == "Tofu"
    assert tofu["jours_avant_peremption"] is None
    assert tofu["statut_peremption"] == "unknown"
    assert [i["statut_peremption"] for i in data["inventaire"]] == ["expiring_soon", "ok", "unknown"]


def test_prompt_says_unknown_is_not_a_priority():
    rule = SYSTEM_PROMPT.split("2. ", 1)[1].split("\n3. ", 1)[0]
    assert "unknown" in rule and "jamais en priorité" in rule


def test_undated_item_order_is_kept_until_the_prompt():
    content = build_messages(_ctx(ROWS))[-1]["content"]
    assert content.index("pinards") < content.index("Pommes") < content.index("Tofu")


def test_dev_responder_does_not_call_undated_item_urgent():
    only_undated = [_row("Tofu", None, source="photo"), _row("Riz", None)]
    result = generate_recipe(FakeLLMClient(responder=dev_responder), _ctx(only_undated))
    assert result.ok
    assert "périment bientôt" not in result.recipe_create.llm_payload["justification"]


def test_sql_puts_undated_items_last():
    """PgInventoryRepository.list : `nulls last`, sinon PostgreSQL mettrait les NULL en premier
    (tri croissant) et les aliments sans date passeraient devant les urgents."""
    seen: list[str] = []

    class _Cursor:
        def execute(self, query, params):
            seen.append(query)
            return self

        def fetchall(self):
            return []

    class _Db:
        @contextlib.contextmanager
        def as_user(self, _user_id):
            yield _Cursor()

    PgInventoryRepository(_Db(), uuid.uuid4()).list()
    assert "order by expiry_date asc nulls last" in seen[0]

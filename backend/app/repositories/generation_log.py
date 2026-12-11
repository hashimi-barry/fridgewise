"""Journal des générations (livrable 7). Ajout seul : rien n'est modifié ni supprimé.

Une demande (`generation_runs`) et ses appels au LLM (`generation_attempts`) sont
écrits dans une seule transaction, au nom de l'utilisateur (RLS active).
"""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from psycopg.types.json import Jsonb

from app.db import Database

Row = dict[str, Any]


class GenerationLogRepository(Protocol):
    def record(self, run: Row, attempts: list[Row]) -> UUID: ...
    def list(self, *, limit: int) -> list[Row]: ...
    def get(self, run_id: UUID) -> Row | None: ...


_RUN_COLUMNS = ("id, mode, request, provider, prompt_version, outcome, recipe_id, final_errors, created_at, "
                "(select count(*) from public.generation_attempts a where a.run_id = r.id)::int as attempt_count, "
                "(select sum(a.cost_usd) from public.generation_attempts a where a.run_id = r.id) as cost_usd")


class PgGenerationLogRepository:
    def __init__(self, db: Database, user_id: UUID) -> None:
        self._db = db
        self._user_id = user_id

    def record(self, run: Row, attempts: list[Row]) -> UUID:
        with self._db.as_user(self._user_id) as cur:
            run_id = cur.execute(
                "insert into public.generation_runs "
                "(mode, request, provider, prompt_version, outcome, recipe_id, final_errors) "
                "values (%s, %s, %s, %s, %s, %s, %s) returning id",
                (run["mode"], Jsonb(run["request"]), run["provider"], run["prompt_version"],
                 run["outcome"], run["recipe_id"], Jsonb(run["final_errors"])),
            ).fetchone()["id"]
            if attempts:
                cur.executemany(
                    "insert into public.generation_attempts "
                    "(run_id, attempt, raw_output, accepted, errors, input_tokens, output_tokens, cost_usd) "
                    "values (%s, %s, %s, %s, %s, %s, %s, %s)",
                    [(run_id, a["attempt"], a["raw_output"], a["accepted"], Jsonb(a["errors"]),
                      a.get("input_tokens"), a.get("output_tokens"), a.get("cost_usd")) for a in attempts],
                )
            return run_id

    def list(self, *, limit: int) -> list[Row]:
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(
                f"select {_RUN_COLUMNS} from public.generation_runs r "
                "where r.user_id = auth.uid() order by r.created_at desc, r.id limit %s",
                (limit,),
            ).fetchall()

    def get(self, run_id: UUID) -> Row | None:
        with self._db.as_user(self._user_id) as cur:
            run = cur.execute(
                f"select {_RUN_COLUMNS} from public.generation_runs r where r.id = %s and r.user_id = auth.uid()",
                (run_id,),
            ).fetchone()
            if run is None:
                return None
            run["attempts"] = cur.execute(
                "select attempt, raw_output, accepted, errors, input_tokens, output_tokens, cost_usd "
                "from public.generation_attempts "
                "where run_id = %s order by attempt",
                (run_id,),
            ).fetchall()
            return run

"""Layer listing: GET /v1/layers with keyset (cursor) pagination."""
from typing import Literal

from fastapi import APIRouter, Query
from psycopg.rows import dict_row

from .db import pool

router = APIRouter(prefix="/v1/layers", tags=["layers"])


@router.get("")
async def list_layers(
    limit: int = Query(50, ge=1, le=200),
    cursor: int | None = None,
    kind: Literal["real", "synthetic"] | None = None,
):
    sql = """
        SELECT id, slug, name, kind, source, created_at
        FROM layers
        WHERE id > %(cursor)s
            AND (%(kind)s::text IS NULL OR kind = %(kind)s)
        ORDER BY id
        LIMIT %(limit)s
    """
    params = {
        "limit": limit + 1,
        "cursor": cursor or 0,
        "kind": kind
    }

    async with pool.connection() as conn:
        cur = conn.cursor(row_factory=dict_row)   # rows as dicts instead of tuples
        await cur.execute(sql, params)
        rows = await cur.fetchall()

    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = rows[-1]["id"]
    else:
        next_cursor = None

    return {"items": rows, "next_cursor": next_cursor}

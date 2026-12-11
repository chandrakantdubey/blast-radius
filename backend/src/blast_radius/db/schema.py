"""Idempotent schema setup: constraints first, then the full-text indexes."""

from typing import Any

from blast_radius.db.cypher import SCHEMA_DDL


def ensure_schema(conn: Any) -> None:
    """Run each DDL statement on its own; running this twice is a no-op."""
    for statement in SCHEMA_DDL:
        conn.cursor().execute(statement)

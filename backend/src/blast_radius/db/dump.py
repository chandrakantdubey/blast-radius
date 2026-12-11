"""Canonical dump of the store: sorted JSON lines, no internal ids."""

import json
from typing import Any

from blast_radius.db.cypher import DUMP_QUERIES


def canonical_dump(conn: Any) -> list[str]:
    """Return every node and relationship as one JSON line, sorted.

    Each line is ``{"kind": ..., "row": {...}}`` with sorted keys and compact
    separators, so two dumps compare equal as lists.
    """
    lines: list[str] = []
    for kind, query in DUMP_QUERIES:
        cur = conn.cursor()
        cur.execute(query)
        for row in cur.fetchall():
            lines.append(
                json.dumps(
                    {"kind": kind, "row": dict(row)},
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=False,
                    default=str,
                )
            )
    lines.sort()
    return lines

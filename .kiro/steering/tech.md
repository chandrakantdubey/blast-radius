---
inclusion: always
---

# Tech stack

## Backend

Python 3.12 managed with uv. FastAPI, uvicorn, pydantic v2, `relate-db==1.6.0`, `packaging` (PEP 440). Dev: pytest, Hypothesis (>= 6), httpx, ruff, `semver` (oracle for semver comparator tests only). No `python-multipart`; uploads use a raw body.

## Frontend

TypeScript, Vite, React, `@tanstack/react-query`, Cytoscape.js with `cytoscape-dagre`. Tests: Vitest, `@testing-library/react`, fast-check. Playwright is P1.

## Relate findings that change how code is written

- F1: One writer process per store. A single `DbWorker` thread owns the connection, and a connection is bound to its creating thread. No other process opens the store. `--read-only` opens with `read_only=True`.
- F2: Writes on a read-only connection raise `OperationalError`. The API returns 403 first.
- F3: MERGE/MATCH on composite properties is very slow. `Package` and `PackageVersion` carry a single-property `key` with a unique constraint. Use `key` in all hot-path MERGE/MATCH.
- F4: Variable-length bounds cannot be parameters. Use the `PATH_QUERIES[depth]` dictionary (depth 1..13) compiled once. Never concatenate request values into Cypher.
- F5: Variable-length paths can repeat nodes in cyclic graphs. Every all-paths query filters with `all(n IN nodes(p) WHERE single(m IN nodes(p) WHERE m = n))`.
- F6: `shortestPath` accepts a `WHERE all(r IN relationships(p) WHERE r.via = s.name)` predicate but not a relationship property map. All-paths enumeration uses `{via:$svc}`.
- F7: Anchor path queries. Bind both the Service and the affected PackageVersion before matching paths. Unanchored all-paths queries can run for over a minute.
- F8: Set `connection.statement_timeout` to 5 s for API reads and 120 s for import and reseed. A timeout maps to HTTP 503 `query_timeout`. The connection stays usable.
- F9: Key-matched edge writes are about 40x faster than composite-matched ones. Expect import under 5 s for 1,500 packages.
- F10: Sanitize full-text queries to alphanumerics and `. - _ @ /` tokens. A remaining `ProgrammingError` maps to HTTP 422.
- F11: Imports are single transactions (`autocommit = False`, commit or rollback). Orphan cleanup runs in the same transaction.

## Rules

- Always bind values with `params`. Cypher text lives only in `db/cypher.py`.
- Secrets never go in code or logs. Strip control characters from logged values.

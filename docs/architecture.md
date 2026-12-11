# Architecture

Blast Radius is one Python process. FastAPI serves the REST API and the built React UI, and an
embedded Relate store (`data/demo.rl`, a single file) holds the graph. There is no other database,
queue or service.

```text
browser ──HTTP──▶ FastAPI (uvicorn, asyncio)
                    │  api/routes_*.py      validation, error envelope, JSON
                    │  services/*.py        pure shaping: ordering, path merge, search sanitizing
                    │  fixplan.py           pure greedy planner
                    ▼
                  Repository (db/repo.py)   the only module that calls Relate; all Cypher in db/cypher.py
                    │  submit(job) → Future
                    ▼
                  DbWorker thread (db/worker.py)  owns the one relate.Connection
                    ▼
                  data/demo.rl  (Relate 1.6.0 single-file store, WAL + checkpoint)
```

## Why one writer thread

Relate is an embedded database for one process. Two facts we verified on relate-db 1.6.0 shape
the design:

- **Single writer per store.** A second process that opens the same store gets `storage locked`.
  The server is therefore the only process that opens the store. Judges can still inspect it with
  `relate info -d data/demo.rl`, which does not open it for writing, or by stopping the server and
  running the queries in [judge-queries.md](judge-queries.md).
- **Thread affinity.** A connection belongs to the thread that opened it (`ProgrammingError`,
  kind `WrongThread`). FastAPI handles requests on an event loop and a thread pool, so routes never
  touch the connection. `DbWorker` opens it on its own thread and runs submitted jobs one at a time.
  `Repository.run()` awaits the job's future with `asyncio.wrap_future`.

Each job runs either as a read (autocommit, 5 s statement timeout) or a write (one transaction,
commit on success, rollback on any exception, 120 s timeout). A lockfile import is one write job, so
a failed import changes nothing.

## Findings that changed the design

These come from experiments against relate-db 1.6.0 on the development laptop (i5-10210U, 8 GB).

| # | Finding | What we did |
|---|---|---|
| F1 | One writer process per store; a connection is bound to its thread. | `DbWorker` owns the connection; `--read-only` opens the store read-only. |
| F3 | MERGE on composite properties slows down sharply as the store grows (8,000 MERGEs: 25 s vs 0.2 s on one key). | `Package` and `PackageVersion` carry a derived unique `key`; all MERGE/MATCH use it. |
| F4 | Variable-length bounds cannot be parameters. | One path statement per depth 1..13, built at import time from a constant template; the request picks one. |
| F5 | Variable-length paths may repeat nodes in cyclic graphs. | All-paths queries filter repeated nodes. |
| F6 | `shortestPath` honours a `WHERE all(r IN relationships(p) ...)` predicate. | Exposure uses `shortestPath` restricted to the service's own edges (`via`). |
| F7 | Anchoring both endpoints matters (unanchored all-paths: 78 s). | Exposure binds the Service and each affected version first, and skips services that have no edge into that version (`EXISTS` pre-filter): the slowest demo advisory went from 3.1 s to 0.02 s. |
| F8 | `statement_timeout` raises `OperationalError` and leaves the connection usable. | Timeouts map to HTTP 503 `query_timeout`. |
| F10 | Malformed full-text queries raise `ProgrammingError`. | Search reduces input to safe tokens; any remaining error is a 422. |
| F11 | Rollback restores state after DELETE and MERGE. | Imports are single transactions with orphan cleanup inside. |

## The `via` property

Two lockfiles can resolve the same `lodash@4.17.15` to different dependency versions. If both
services shared one set of `DEPENDS_ON` edges, the graph would invent paths that neither lockfile
contains. Every `USES_VERSION` and `DEPENDS_ON` edge therefore carries `via`, the name of the service
whose lockfile produced it, and exposure follows only edges with `via = service`. Package versions
stay shared, which is what makes "the same vulnerable version in three services" a single node.
Re-importing a lockfile deletes that service's edges by `via` and writes the new ones.

## Approved deviations from the original requirements

1. The fix plan bumps the affected package itself (a direct upgrade, or a pin/override when it is
   transitive). It cannot tell which newer parent version would drop a vulnerable child, because
   the store holds only installed versions.
2. `via` on dependency edges (above).
3. One lockfile per service name.
4. Severity comes from the OSV record (`database_specific.severity`); missing values are `UNKNOWN`.
5. The npm root entry and `link: true` entries are not package versions.

## Persistence

`data/demo.rl` is committed. `reseed` rebuilds it offline from `data/osv/` and `data/seeds/` with a
fixed import timestamp, so two rebuilds produce the same canonical dump
(`tests/integration/test_demo_store.py`). Durability across `kill -9` is tested in
`tests/integration/test_store_durability.py`.

## Security model

Local, single-user tool bound to `127.0.0.1` by default. See the README's Security section for the
controls (parameterized Cypher only, upload cap, traversal-safe names, CORS allow-list, sanitized
JSON logs, no stack traces in responses) and the remaining limitations (no authentication).

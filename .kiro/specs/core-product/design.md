# Design Document: Blast Radius (core-product)

## Overview

Blast Radius answers three questions for a team that owns several services: which services are exposed to a published advisory, through which transitive dependency path, and which smallest set of version bumps clears the most exposure. All graph storage and traversal run as Cypher on Relate (`relate-db` 1.6.0, single `.rl` file). Python 3.12 is used for parsing, version arithmetic, and the greedy planner. A FastAPI process serves a JSON API and a React + Cytoscape.js single-page UI.

The design is shaped by facts measured on the target machine (Python 3.12, relate-db 1.6.0). Where a measurement changed the design, it is called out as a **Finding**.

### Verified Relate facts and findings

| # | Fact or finding | Design consequence |
|---|---|---|
| F1 | One writer process per store (`storage locked`); a writer also blocks read-only openers in other processes. Several `read_only=True` connections in separate processes coexist. A connection is bound to its creating thread. | One `DbWorker` thread owns the connection. The backend is the only process opening the store. A `--read-only` mode opens with `read_only=True`. `relate info -d demo.rl` does not open the store and works while the backend runs. |
| F2 | Writes on a `read_only=True` connection raise `OperationalError` (`WriteOnReadOnlyAccessDatabase`). | `--read-only` import requests are rejected by the API (403) before reaching the database; the error mapping is the second line of defense. |
| F3 | **MERGE or MATCH on a composite property pattern degrades sharply with store size.** 8,000 composite-key MERGEs took 25 s and 1,000 edge MERGEs matched on composite keys took 2.1 s. The same operations keyed on one unique property took 0.2 s and 0.05 s. | `Package` and `PackageVersion` carry a derived single-property `key` with a unique constraint. All MERGE/MATCH in hot paths use `key`. The composite constraints from Requirement 6.3 are also created. With both constraints present, 6,000 key-based MERGEs took 0.49 s, so the cost is small. |
| F4 | Variable-length bounds cannot be parameters (`*1..$n` is a syntax error). | Path queries with a depth bound come from a template compiled once per integer depth 1..13 into a dictionary. The request value selects a dictionary entry; it is never concatenated into Cypher. |
| F5 | **Variable-length paths can repeat nodes in cyclic graphs** (relationships are unique within a path, nodes are not). `a->b->c->b->d` was returned for a graph with a `b<->c` cycle. | Every all-paths query filters with `all(n IN nodes(p) WHERE single(m IN nodes(p) WHERE m = n))`. This is covered by a property test. |
| F6 | `shortestPath(...)` with a `WHERE all(r IN relationships(p) WHERE r.via = s.name)` predicate returns the shortest path that satisfies the predicate (verified on a graph where another service's shorter edge exists). `shortestPath` does not accept a relationship property map. | Exposure uses `shortestPath` with the predicate. All-paths enumeration uses a relationship property map `{via:$svc}`. |
| F7 | Anchoring matters. `shortestPath` from a bound Service to each bound affected PackageVersion: 40 pairs in 30 ms on a 3,000-node, 8,800-edge synthetic graph. An unanchored all-paths query on the same graph ran for 78 s. | Exposure queries always bind both endpoints (Service and affected PackageVersion) before path matching. The affected-version set is small because it comes from `AFFECTS` edges. |
| F8 | `connection.statement_timeout` (seconds) raises `OperationalError("query timed out after Ns")` and leaves the connection usable. `connection.autocommit` is a settable attribute. | The worker sets `statement_timeout = 5` for API reads and 120 for import and reseed. Timeouts map to HTTP 503 `query_timeout`. |
| F9 | Bulk write throughput: about 0.6 s for 2,000 PackageVersion MERGEs by key, and about 3.4 s for 6,000 composite-matched edges. Key-matched edges are about 40x faster. | A 1,500-package lockfile imports in well under 5 s. Full reseed of the demo store is expected to take under 30 s. |
| F10 | Full-text queries with unbalanced quotes, parentheses, or a trailing backslash raise `ProgrammingError("Invalid fulltext query ...")`. `*` and `foo:bar` do not. | The search layer reduces the query to alphanumeric, `.`, `-`, `_`, `@`, and `/` tokens before passing it as the parameter. A `ProgrammingError` that still occurs maps to HTTP 422. |
| F11 | `ROLLBACK` after DELETE and MERGE inside `autocommit = False` restores the prior state. `MATCH (v) WHERE NOT (v)<-[:USES_VERSION\|DEPENDS_ON]-() DETACH DELETE v` works. Lists of strings are valid properties. | Imports are single transactions. Orphan cleanup runs in the same transaction. |

### Requirement deviations and clarifications (approved by the user)

These are places where the requirements could not be implemented as originally worded. The user approved all of them and `requirements.md` has been updated to match.

1. **Requirement 9.2 and 9.3 (fix plan targets "Direct_Dependency" upgrades).** The Store holds only the versions that lockfiles installed. It cannot tell which newer version of a *direct* dependency stops pulling in a vulnerable *transitive* package. The design therefore plans bumps of the **affected PackageVersion itself** (the node that has an `AFFECTS` edge). When that package is a direct dependency of a service, the step is a direct upgrade. When it is transitive, the step is a pin/override of that package (npm `overrides`, pip constraints). Each step carries `scope: direct | transitive` per service. Upgrading a parent package is out of scope and is stated in the plan's disclaimer.
2. **Requirement 6.3 (composite uniqueness constraints).** Created as written, plus a derived `key` property with its own unique constraint, used for all lookups (Finding F3).
3. **Requirement 6.2 (`DEPENDS_ON` and `USES_VERSION` properties).** Both gain a `via` property holding the owning Service name. Two lockfiles can resolve the same `name@version` to different dependency versions, so a shared edge set would invent paths. `via` keeps exposure per service exact, makes "replace the dependency relationships of that Service" (1.6) a delete by `via`, and costs one extra property per edge.
4. **Requirement 4.2 and the Severity glossary entry (severity source).** Severity is read from `database_specific.severity` of the OSV record (GitHub Advisory Database sets it). No CVSS vector is computed. Records without it get `UNKNOWN`.
5. **Requirement 1.1 (`packages` map entries).** The root entry `""` and `link: true` entries (workspace links, no version) do not create PackageVersion nodes. The root entry supplies the direct dependency list.
6. **One lockfile per Service name.** A repository with an npm lockfile and a `requirements.txt` is imported as two Services (for example `api-web`, `api-worker`). This keeps replace-on-reimport unambiguous.

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[React SPA + Cytoscape.js]
  end
  subgraph Backend["FastAPI process (single process, uvicorn, 127.0.0.1)"]
    API[api/ routers + Pydantic models]
    SVC[services: exposure, fixplan, search, ingest]
    ING[ingest/ parsers + OSV + matcher]
    VER[versions/ evaluator]
    REPO[db/repo.py Repository_Layer]
    W[db/worker.py DbWorker thread]
  end
  RL[(Relate .rl file)]
  CLI[CLI: reset, reseed, import-advisories, bench]
  UI -->|HTTP JSON /api| API
  API --> SVC
  SVC --> ING
  SVC --> VER
  SVC --> REPO
  ING --> REPO
  REPO -->|submit callable, await future| W
  W -->|Cypher + params| RL
  CLI --> ING
  CLI --> REPO
```

### Threading model

`DbWorker` starts one thread that calls `relate.connect(path)` and then loops over a `queue.Queue` of jobs (a job is a callable that receives the connection plus a `concurrent.futures.Future`). Routes call `await repo.run(fn)`, which enqueues the job and awaits `asyncio.wrap_future(future)`. The same design is equivalent to a `ThreadPoolExecutor(max_workers=1)` with an `initializer` that opens the connection into a `threading.local`; the explicit thread is chosen because it lets the shutdown path close the connection on the owning thread (Requirement 14.4) and apply `statement_timeout` per job.

Rules enforced by the worker:

- Every job runs `conn.autocommit = True` for reads. Write jobs set `conn.autocommit = False`, run, then `commit()`. Any exception triggers `rollback()` and is re-raised to the caller as a typed repository error. The thread keeps running (Requirement 14.5).
- A job that exceeds `statement_timeout` raises `QueryTimeout`; the connection stays usable (F8).
- `shutdown()` enqueues a sentinel, joins with a 5 s timeout, and closes the connection on the worker thread.
- A write job is one transaction. Read jobs may issue several statements (for example exposure query then path expansion), executed back to back on the worker so no other job interleaves.

### Package layout

```
relate-hackathon/
  backend/
    pyproject.toml            # Python 3.12, uv, ruff, pytest, hypothesis
    uv.lock
    src/blast_radius/
      __main__.py             # CLI entry: serve | reset | reseed | import-advisories | bench | dump
      config.py               # Settings from env: store path, CORS origins, read_only, log level
      logging_setup.py        # JSON log formatter, control-character stripping, request id
      errors.py               # ApiError(code, status, message), error handlers
      app.py                  # create_app(settings): lifespan, middleware, routers, static mount
      api/
        deps.py               # get_repo(), get_settings()
        models.py             # Pydantic request/response models (section Data Models)
        routes_health.py      # /api/health, /api/stats
        routes_services.py    # /api/services, /api/services/{name}/exposures, lockfile import
        routes_advisories.py  # /api/advisories, /api/advisories/{id}, /api/advisories/{id}/exposure
        routes_packages.py    # /api/packages/{eco}/{name}/exposure
        routes_fixplan.py     # /api/fix-plan
        routes_search.py      # /api/search
        routes_shared.py      # P1 /api/shared-exposure
        routes_compare.py     # P2 /api/compare
      db/
        worker.py             # DbWorker thread, job queue, timeouts, shutdown
        repo.py               # Repository: one method per graph operation, all parameterized
        cypher.py             # Every Cypher string as a module constant; PATH_QUERIES dict
        schema.py             # ensure_schema(): idempotent DDL
        dump.py               # canonical sorted dump of nodes and relationships
      ingest/
        npm_lock.py           # parse_package_lock(bytes) -> ParsedLockfile
        pip_requirements.py   # parse_requirements(bytes) -> ParsedLockfile
        cargo_lock.py         # P1, uses tomllib
        poetry_uv_lock.py     # P2, uses tomllib
        osv.py                # validate_osv(dict) -> OsvAdvisory
        matcher.py            # match_advisory(), match_new_versions() using versions/
        pipeline.py           # import_lockfile(), import_advisories(); transaction boundaries
        models.py             # ParsedLockfile, ParsedPackage, ParsedEdge, ParseError
      versions/
        semver.py             # SemVer parse + compare (npm, crates.io)
        pep440.py             # thin wrapper over packaging.version
        ranges.py             # OsvRange, evaluate(), lowest_fixed_outside()
      fixplan.py              # pure greedy planner; no I/O
      services/
        exposure.py           # builds ExposureResponse from repo rows (pure transforms)
        search.py             # query sanitizer and result merge
      bench.py                # benchmark script (Requirement 20)
    tests/
      unit/ integration/ property/
  frontend/
    package.json, package-lock.json, vite.config.ts, tsconfig.json
    src/
      main.tsx, App.tsx
      api/client.ts, api/types.ts
      lib/                    # pure logic under Vitest
        buildElements.ts      # API response -> Cytoscape elements
        collapse.ts           # >300 element rule
        filters.ts            # severity, ecosystem, scope filters
        paths.ts              # path highlight set computation
      graph/GraphView.tsx, graph/style.ts
      components/             # ServiceList, SearchBox, AdvisoryList, PathList, InspectPanel,
                              # FixPlanPanel, Legend, StateViews, ImportPage, NodeListView
    tests/                    # Vitest
    e2e/smoke.spec.ts         # Playwright (P1)
  data/
    demo.rl                   # committed Demo_Store
    seeds/<project>/package-lock.json | requirements.txt
    seeds/manifest.json       # project, url, commit sha, license, retrieved date, sha256
    osv/<ecosystem>/<id>.json
    osv/manifest.json         # retrieved date, source url, sha256 per file
  docs/data-model.md, docs/architecture.md, docs/ai-disclosure.md, docs/benchmark.md
  .github/workflows/ci.yml
  README.md, LICENSE, THIRD_PARTY_NOTICES
```

Module boundaries: `api/` never imports `relate`. Only `db/` imports `relate`. `versions/`, `fixplan.py`, `ingest/*` parsers, and `services/*` are pure and have no database imports, which makes them fit for property tests. `ingest/pipeline.py` is the only place that combines parsers with the repository.

### Dependencies

Backend: `fastapi`, `uvicorn`, `pydantic` v2, `relate-db==1.6.0`, `packaging` (PEP 440, battle-tested, not reimplemented), `python-multipart` is **not** needed (raw body upload). Dev: `pytest`, `hypothesis`, `httpx`, `ruff`, `semver` (oracle for the semver comparator tests only).
Frontend: `react`, `vite`, `typescript`, `@tanstack/react-query`, `cytoscape`, `cytoscape-dagre`; dev: `vitest`, `@testing-library/react`, `eslint`, `@playwright/test` (P1), `fast-check` (property tests for pure TS functions).

## Components and Interfaces

### Repository_Layer (`db/repo.py`)

Async methods; each submits one job to `DbWorker`. Names map to the Cypher in the next section.

```python
class Repository:
    async def ensure_schema(self) -> None
    async def counts(self) -> StoreCounts
    async def list_services(self) -> list[ServiceRow]
    async def get_service(self, name: str) -> ServiceRow | None
    async def get_advisory(self, advisory_id: str) -> AdvisoryRow | None
    async def list_advisories(self, limit: int, offset: int, exposed_only: bool) -> list[AdvisoryRow]
    async def package_exists(self, eco: str, name: str) -> bool
    async def advisories_for_package(self, eco: str, name: str) -> list[str]
    async def exposure_for_advisory(self, advisory_id: str, max_len: int) -> list[ExposureRow]
    async def all_paths(self, service: str, vkey: str, max_depth: int, limit: int) -> list[PathRow]
    async def service_exposures(self, service: str | None) -> list[ServiceExposureRow]   # None = all services
    async def search(self, q: str, limit: int) -> list[SearchHit]
    async def import_lockfile(self, parsed: ParsedLockfile, meta: ImportMeta, force: bool) -> ImportResult
    async def import_advisory(self, adv: OsvAdvisory, meta: ImportMeta) -> AdvisoryImportResult
    async def reset_store_contents(self) -> None          # DETACH DELETE everything, used by tests only
    async def dump(self) -> list[str]                     # canonical sorted dump
    async def close(self) -> None
```

Rules: values are always bound with `params`. Cypher text comes only from `db/cypher.py`. The only dynamic selection is the `PATH_QUERIES[depth]` dictionary lookup (F4).

### Ingest_Pipeline

`ParsedLockfile` is a frozen dataclass: `format`, `ecosystem`, `packages: tuple[ParsedPackage]` (`name`, `version`), `direct: tuple[DirectRef]` (`name`, `version`, `dev`), `edges: tuple[ParsedEdge]` (`from_name`, `from_version`, `to_name`, `to_version`). Parsers are pure functions `bytes -> ParsedLockfile` and raise `ParseError(file_name, location, reason)` (location is a JSON path such as `packages.node_modules/foo.version`, or `line 12`). The parsers collect the first error only (Requirement 1.7).

**npm `package-lock.json` (v2/v3).**

1. Reject if the body is not a JSON object, if `lockfileVersion` is not 2 or 3, or if `packages` is missing or not an object.
2. For each key `K` other than `""`: skip entries with `link: true` or without a `version`. The package name is `entry.name` if present (aliases), else the segment after the last `node_modules/` in `K`. Create one package per distinct `(name, version)`; nested copies with different versions become distinct nodes (Requirement 1.9).
3. Dependency edges for the entry at key `K`: for each name in `dependencies`, `optionalDependencies`, and `peerDependencies`, resolve with Node's rule: try `K + "/node_modules/" + n`, then strip the last `/node_modules/<x>` from `K` and retry, down to `node_modules/<n>`. If found and it has a version, emit the edge; if not found (optional or unmet peer) skip silently.
4. Direct dependencies come from the root entry `""`: `dependencies`, `devDependencies`, `optionalDependencies`, resolved from `node_modules/<n>`. `dev` is true for names that appear only in `devDependencies`.
5. Edges are de-duplicated; self-edges are kept out; cycles are allowed.

**`requirements.txt`.** Join lines ending in `\`. Strip comments (`#` preceded by whitespace or at line start), then environment markers (text after `;`), then `--hash=...` tokens. Blank lines are skipped. A pin matches `^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?\s*==\s*([^\s;]+)$`. Any other non-blank line is a `ParseError` at `line N` (this includes `-r`, `-e`, URLs, and unpinned requirements). PyPI names are normalized per PEP 503 (`re.sub(r"[-_.]+", "-", n).lower()`). Every pin becomes a package and a direct dependency; no transitive edges exist (the file is flat). If versions repeat for one name with different versions, the file is rejected (`duplicate pin`).

**Pipeline transaction (`import_lockfile`).**

```
bytes -> size check (API layer, 413) -> sha256 -> parse (pure, may raise ParseError) ->
worker job:
  autocommit=False
  existing = MATCH Service by name -> sha256, format
  if existing.sha256 == sha and not force: return ImportResult(unchanged=True)   # fast idempotent path
  DELETE old USES_VERSION and DEPENDS_ON by via (Q-I1)
  MERGE Service + provenance (Q-I2)
  UNWIND batches of 500: packages (Q-I3), direct (Q-I4), edges (Q-I5)
  advisory matching for the lockfile's package keys (Q-I7, Q-I8) using the Version_Evaluator
  orphan cleanup (Q-I6)
  commit   (any exception -> rollback, nothing is written)
```

The "same bytes twice leaves counts unchanged" property holds both through the sha256 shortcut and, with `force=True`, through MERGE semantics. Property tests run with `force=True` so they exercise MERGE rather than the shortcut.

**OSV import (`import_advisory`).** `validate_osv` requires `id` (str), `modified` (str), and `affected` (non-empty list of objects with `package.ecosystem` and `package.name`), and rejects records whose ecosystem is not in `{npm, PyPI, crates.io}` with a skip reason (not an error). Fields stored: `id`, `summary` (falls back to the first 200 characters of `details`), `severity`, `published`, `modified`, `aliases`. A bad file is skipped and reported as `{file, field, reason}`; remaining files continue (4.7).

For each `affected` entry the importer builds `ranges` (only `SEMVER` and `ECOSYSTEM` types; `GIT` ranges are ignored and counted in the report), `versions` (explicit list), and `fixed` (every `fixed` event value, sorted by the ecosystem's version order, de-duplicated). Several entries for one package are merged by union. Then, in one transaction: delete the advisory's old `AFFECTS` edges, upsert the node, upsert `AFFECTS -> Package` with `ranges` (JSON text), `versions`, `fixed`, then fetch installed versions of the package (Q-I8a), evaluate in Python, and `MERGE` `AFFECTS -> PackageVersion` for matches. Versions the evaluator cannot parse are returned in the report as `unmatched` with a reason and get no edge (4.8).

### Version_Evaluator (`versions/`)

```python
Ecosystem = Literal["npm", "PyPI", "crates.io"]

@dataclass(frozen=True)
class OsvRange:
    type: Literal["SEMVER", "ECOSYSTEM"]
    events: tuple[Event, ...]        # Event(kind="introduced"|"fixed"|"last_affected", version=str)

class Verdict(Enum): AFFECTED; NOT_AFFECTED; UNMATCHED

def parse(eco: Ecosystem, v: str) -> ParsedVersion        # raises VersionParseError
def compare(eco: Ecosystem, a: str, b: str) -> int        # -1, 0, 1; raises on unparseable
def evaluate(eco: Ecosystem, version: str, ranges: Sequence[OsvRange], versions: Sequence[str]) -> tuple[Verdict, str | None]
def lowest_fixed_outside(eco, current: str, candidates: Iterable[str], constraints: Iterable[AdvisoryRule]) -> str | None
```

Ordering: `npm` and `crates.io` use SemVer 2.0.0 precedence (`versions/semver.py`): parse `MAJOR.MINOR.PATCH[-pre][+build]` with the official regex, compare the three integers, then a version without prerelease is greater than one with it, then prerelease identifiers compare left to right (numeric identifiers numerically and lower than alphanumeric ones, alphanumerics by ASCII order, a shorter list is lower when all preceding identifiers are equal). Build metadata is ignored. `PyPI` uses `packaging.version.Version`; `InvalidVersion` becomes `VersionParseError`. The type field of a range does not choose the ordering; the package ecosystem does (PyPI `ECOSYSTEM` ranges are PEP 440; npm `SEMVER` and `ECOSYSTEM` are semver).

Range evaluation turns the event list into half-open intervals, then tests membership:

1. Sort events by version using the ecosystem order. `introduced: "0"` sorts before every version. At equal versions the order is `introduced`, then `last_affected`, then `fixed`.
2. Walk the sorted list. Each `introduced` event opens an interval at its version (inclusive). The next `fixed` event closes it (exclusive). The next `last_affected` event closes it (inclusive). An interval never closed is unbounded above. An `introduced` seen while an interval is open is ignored (the interval is already open).
3. `affected = version in any interval of any range`, **or** `version` equals an entry of the explicit `versions` list (string equality after ecosystem normalization: compare parsed versions, not text).
4. If `version` fails to parse, return `UNMATCHED` with reason `unparseable version "<v>" for <eco>`. If a boundary in a range fails to parse, that range is skipped and the reason is returned in the import report; it never turns into `AFFECTED`.

`lowest_fixed_outside(eco, current, candidates, rules)` returns the minimum candidate `t` with `t > current` such that for every rule `r` in `rules`, `evaluate(eco, t, r.ranges, r.versions) == NOT_AFFECTED`. Candidates that do not parse are ignored.

### Exposure and service views

Queries return one row per `(service, affected PackageVersion)` pair with its shortest path (Cypher `shortestPath`). Python then picks, for the advisory view, one row per service (minimum `len`, ties broken by path text ascending). `scope` is `direct` when `len == 1` (the service uses the affected version directly) and `transitive` otherwise. A path is `[Service, PackageVersion, ..., PackageVersion]`; `length(p)` counts relationships, so `len - 1` is the dependency depth below the direct dependency. The depth limit `max_depth` (default 8, max 12) translates to `max_len = max_depth + 1`.

`paths=all` calls `Repository.all_paths(service, vkey, max_depth, limit)` for each exposed service. The query is anchored on both endpoints, uses the cycle filter (F5), orders by length, and applies `LIMIT max_paths_per_service`. The shortest path is always included in the result and de-duplicated against the extra paths.

### Fix planner (`fixplan.py`, pure)

Input: list of exposure atoms from `service_exposures(None)` (or one service), where an atom is `(service, advisory_id, severity, affected_key, eco, name, version, path, scope, fixed[], ranges, versions)`. Output: `FixPlan`.

1. **Atoms and pairs.** An atom is one `(service, advisory, affected PackageVersion)`. A *pair* is `(service, advisory)`; its atoms are all affected versions through which the service is exposed to that advisory.
2. **Target per affected version.** Group atoms by `affected_key`. Let `F` be the advisories on that key that have a non-empty `fixed` list. If `F` is empty, every atom of the key is unfixable with reason `no_fixed_version`. Otherwise `target = lowest_fixed_outside(eco, version, union(fixed of F), rules of F)`. If none exists, all atoms of the key whose advisory is in `F` are unfixable with reason `no_compatible_target`. Atoms of advisories not in `F` are unfixable with `no_fixed_version`.
3. **Universe.** A pair is *clearable* when all its atoms have a target. Pairs with any unfixable atom are reported in `unfixable` (listing each atom and its reason) and excluded from the greedy loop (Requirement 9.5).
4. **Candidate.** One per affected key that has a target. A candidate covers the atoms of that key whose advisory is in `F`.
5. **Greedy loop.** While uncleared clearable pairs remain: for each candidate compute `cleared` (uncleared pairs whose remaining atoms are all covered by the candidate) and `covered` (remaining atoms covered). Choose the maximum by `(cleared, covered)`, then smallest `(name, ecosystem, version)` ascending (Requirement 9.1 tie-break). Mark the covered atoms; a pair is cleared when it has no remaining atoms. Record the step with `remaining_pairs` after it. Because each chosen candidate covers at least one remaining atom, the loop terminates in at most as many steps as there are candidates.
6. **Output per step.** Package, ecosystem, `from_version`, `to_version`, `services` (name, scope, removed path), `advisories_cleared` (ids), `paths_removed`, `cleared_pairs`, `remaining_pairs`.
7. **Determinism.** All lists are sorted with total orders; floats are not used; the response is serialized with sorted keys and compact separators; no timestamp is included (Requirement 9.7).
8. **Honest labels.** The response always contains `disclaimer`: the plan does not verify that the target version is compatible with the version ranges the service declares, is greedy and not provably minimal, and covers only the advisories in the OSV snapshot (Requirement 9.6, 21.9).

Why greedy and not optimal: choosing the fewest bumps that clear every clearable pair is a set-cover problem (NP-hard). Because every candidate here is keyed to one affected version, candidates overlap only through multi-atom pairs, and greedy gives the same result as an exhaustive search in the common case; the README states that optimality is not proven.

### REST API

All paths are under `/api`. Errors use one envelope:

```json
{"error": {"code": "advisory_not_found", "message": "Advisory GHSA-xxxx was not found", "details": []}}
```

| Method and path | Purpose | Success | Errors |
|---|---|---|---|
| `GET /health` | liveness, Relate version, store file name, read-only flag | 200 | |
| `GET /stats` | node and relationship counts computed from the Store (Requirement 15.9) | 200 | |
| `GET /services` | Service list with provenance and exposure counts | 200 | |
| `GET /services/{name}/exposures` | Requirement 8 | 200 | 404 `service_not_found`, 422 |
| `POST /services/{name}/lockfile?format=npm\|pip\|cargo&filename=...` | import (raw body) | 200 | 403 `read_only`, 413 `file_too_large`, 422 `invalid_lockfile` or `validation_error` |
| `GET /advisories?limit&offset&exposed_only` | list for the UI | 200 | 422 |
| `GET /advisories/{id}` | node properties and provenance | 200 | 404 `advisory_not_found` |
| `GET /advisories/{id}/exposure?paths=shortest\|all&max_depth&max_paths_per_service` | Requirement 7.1 and 7.2 | 200 | 404, 422, 503 `query_timeout` |
| `GET /packages/{ecosystem}/{name:path}/exposure?...` | Requirement 7.3 (scoped npm names contain `/`) | 200 | 404 `package_not_found`, 422 |
| `GET /fix-plan?service=&max_depth=` | Requirement 9 | 200 | 404 `service_not_found`, 422 |
| `GET /search?q&limit` | Requirement 11 | 200 | 422 |
| `GET /shared-exposure?min_services=` | P1, Requirement 10 | 200 | 422 |
| `GET /compare?a=&b=` | P2, Requirement 12 | 200 | 404, 422 |

Machine-readable codes: `validation_error`, `service_not_found`, `advisory_not_found`, `package_not_found`, `invalid_lockfile`, `file_too_large`, `read_only`, `query_timeout`, `store_locked`, `internal_error`.

### Pydantic models (`api/models.py`)

```python
Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]
Ecosystem = Literal["npm", "PyPI", "crates.io"]
SERVICE_NAME = r"^[A-Za-z0-9._-]{1,64}$"

class ErrorBody(BaseModel):
    code: str; message: str; details: list[dict[str, str]] = []
class ErrorResponse(BaseModel):
    error: ErrorBody

class PathNode(BaseModel):
    label: Literal["Service", "PackageVersion"]
    name: str
    version: str | None = None
    ecosystem: str | None = None
class ExposurePath(BaseModel):
    length: int                       # relationship count, Service -> ... -> affected version
    nodes: list[PathNode]             # first is the Service
class AffectedVersion(BaseModel):
    ecosystem: Ecosystem; name: str; version: str

class ServiceExposure(BaseModel):
    service: str
    affected: AffectedVersion
    scope: Literal["direct", "transitive"]
    shortest_path: ExposurePath
    extra_paths: list[ExposurePath] = []
    paths_truncated: bool = False

class AdvisorySummary(BaseModel):
    id: str; summary: str; severity: Severity
    published: str | None; modified: str
    aliases: list[str] = []
    source_file: str; sha256: str; imported_at: str     # Provenance
class AdvisoryExposureResponse(BaseModel):
    advisory: AdvisorySummary
    exposed_services: list[ServiceExposure]
    fixed_versions: dict[str, list[str]]                 # "ecosystem:name" -> fixed versions
class PackageExposureResponse(BaseModel):
    package: dict[str, str]
    advisories: list[AdvisoryExposureResponse]

class ServiceExposureEntry(BaseModel):
    advisory_id: str; summary: str; severity: Severity
    affected: AffectedVersion
    scope: Literal["direct", "transitive"]
    shortest_path: ExposurePath
    fixed_versions: list[str]
class ServiceExposureResponse(BaseModel):
    service: str
    entries: list[ServiceExposureEntry]                   # sorted: severity, path length, advisory id

class ServiceInfo(BaseModel):
    name: str; format: str; ecosystem: Ecosystem
    source_file: str; sha256: str; imported_at: str
    package_version_count: int; direct_count: int; exposure_count: int

class FixStepService(BaseModel):
    service: str; scope: Literal["direct", "transitive"]; removed_path: ExposurePath
class FixStep(BaseModel):
    rank: int
    ecosystem: Ecosystem; package: str
    from_version: str; to_version: str
    services: list[FixStepService]
    advisories_cleared: list[str]
    cleared_pairs: int
    remaining_pairs: int
class UnfixableExposure(BaseModel):
    service: str; advisory_id: str
    affected: AffectedVersion
    reason: Literal["no_fixed_version", "no_compatible_target"]
class FixPlanResponse(BaseModel):
    scope: str                       # "all" or the service name
    total_pairs: int
    steps: list[FixStep]
    unfixable: list[UnfixableExposure]
    remaining_pairs: int
    disclaimer: str

class SearchHit(BaseModel):
    type: Literal["advisory", "package"]
    id: str                          # advisory id, or "ecosystem:name"
    name: str | None = None
    ecosystem: str | None = None
    summary: str | None = None
    score: float
class SearchResponse(BaseModel):
    query: str; hits: list[SearchHit]

class ImportResult(BaseModel):
    service: str; sha256: str; unchanged: bool
    package_versions: int; package_versions_created: int
    direct_dependencies: int; advisory_matches: int
    unmatched: list[dict[str, str]] = []
```

Validation: `max_depth: int = Query(8, ge=1, le=12)`, `max_paths_per_service: int = Query(5, ge=1, le=20)`, `limit: int = Query(20, ge=1, le=50)`, `q: str = Query(min_length=2, max_length=200)`, `min_services: int = Query(1, ge=1)`, service name pattern `SERVICE_NAME`. Any string that becomes a path component or file name (`filename` query parameter, `X-Filename` header) is rejected with 422 when it contains `..`, `/` at position 0 or `\`, or a NUL byte. Advisory id and package name path parameters are used only as Cypher parameters, never as file paths.

### UI workflows

Stack: Vite, React 18, TypeScript, TanStack Query, Cytoscape.js with `cytoscape-dagre`. The built bundle is served by FastAPI `StaticFiles` from `frontend/dist`, with a fallback to `index.html`.

```mermaid
flowchart TD
  Load[Open /] --> SL[GET /services + /stats]
  SL --> Home[Service list, search field, advisory list]
  Home -->|type query| S[GET /search]
  S --> Pick[Select advisory or package]
  Home -->|click advisory in list| Pick
  Pick --> E[GET /advisories/id/exposure]
  E --> G[Cytoscape graph: Services -> path -> affected versions]
  G -->|select path in path list or graph| H[highlight path, fade others]
  G -->|select node| I[InspectPanel with properties and provenance]
  G -->|more than 300 elements| C[show shortest path per service + Expand button]
  Home -->|Fix plan tab| F[GET /fix-plan]
  F --> FP[Step list]
  FP -->|select step| FH[highlight removed paths on graph]
  Home -->|Service click| SV[GET /services/name/exposures, severity-ordered table]
  Home -->|P1 Import tab| IM[POST lockfile, show counts or error list]
```

Layout: a left column with the service list and search; a centre Cytoscape canvas with a legend; a right column with tabs `Inspect`, `Paths`, `Fix plan`. Every request has three states rendered by `StateViews`: loading skeleton, empty message, error panel showing `error.code`. Counts shown anywhere in the UI come from `/api/stats` or from the response being displayed (Requirement 15.9).

Graph encoding (text labels on every node, so color is never the only channel):

| Element | Shape | Color | Label |
|---|---|---|---|
| Service | round rectangle | blue | service name |
| PackageVersion | ellipse | grey; affected versions red outline | `name@version` |
| Advisory | diamond | orange | advisory id |
| `USES_VERSION` (direct) | solid line | dark | none |
| `DEPENDS_ON` (transitive) | dashed line | grey | none |

`lib/buildElements.ts` converts an `AdvisoryExposureResponse` into elements (dedupe nodes by `ecosystem:name@version`, edges by endpoints and scope). `lib/collapse.ts` returns shortest paths only when the element count exceeds 300 and exposes `expand(service)`. `lib/paths.ts` returns the set of node and edge ids to highlight for a path or a fix step. These three modules are pure and unit-tested with Vitest, with `fast-check` property tests for element de-duplication.

## Data Models

### Graph schema

```mermaid
erDiagram
  Service ||--o{ PackageVersion : "USES_VERSION (direct, via)"
  PackageVersion }o--o{ PackageVersion : "DEPENDS_ON (transitive, via)"
  PackageVersion }o--|| Package : RESOLVES_TO
  Advisory }o--o{ Package : "AFFECTS (ranges, versions, fixed)"
  Advisory }o--o{ PackageVersion : "AFFECTS (matched)"
```

| Label | Properties | Notes |
|---|---|---|
| `Service` | `name` (unique), `format` (`npm-lock`, `pip`, `cargo`), `ecosystem`, `source_file`, `sha256`, `imported_at` (ISO 8601 UTC), `pv_count`, `direct_count` | Provenance (Requirement 1.4). Counts are computed in Python at import time so list views never enumerate paths. |
| `Package` | `key` (unique, `"{ecosystem}:{name}"`), `ecosystem`, `name` | PyPI names are PEP 503 normalized. |
| `PackageVersion` | `key` (unique, `"{ecosystem}:{name}@{version}"`), `ecosystem`, `name`, `version` | |
| `Advisory` | `id` (unique), `summary`, `severity`, `published`, `modified`, `aliases` (list), `source_file`, `sha256`, `imported_at` | Provenance (Requirement 4.2). |

| Relationship | From -> To | Properties |
|---|---|---|
| `USES_VERSION` | Service -> PackageVersion | `scope = 'direct'`, `via` (service name), `dev` (bool) |
| `DEPENDS_ON` | PackageVersion -> PackageVersion | `scope = 'transitive'`, `via` (service name) |
| `RESOLVES_TO` | PackageVersion -> Package | none |
| `AFFECTS` | Advisory -> Package | `ranges` (JSON text of normalized `OsvRange` list), `versions` (list of strings), `fixed` (list of strings) |
| `AFFECTS` | Advisory -> PackageVersion | none (derived by the Version_Evaluator) |

`docs/data-model.md` is generated from this table plus `relate info` output (Requirement 6.8).

### Schema DDL (`db/schema.py`, idempotent)

```cypher
CREATE CONSTRAINT service_name IF NOT EXISTS FOR (n:Service) REQUIRE n.name IS UNIQUE
CREATE CONSTRAINT advisory_id IF NOT EXISTS FOR (n:Advisory) REQUIRE n.id IS UNIQUE
CREATE CONSTRAINT package_key IF NOT EXISTS FOR (n:Package) REQUIRE n.key IS UNIQUE
CREATE CONSTRAINT pv_key IF NOT EXISTS FOR (n:PackageVersion) REQUIRE n.key IS UNIQUE
CREATE CONSTRAINT package_eco_name IF NOT EXISTS FOR (n:Package) REQUIRE (n.ecosystem, n.name) IS UNIQUE
CREATE CONSTRAINT pv_eco_name_ver IF NOT EXISTS FOR (n:PackageVersion) REQUIRE (n.ecosystem, n.name, n.version) IS UNIQUE
CREATE FULLTEXT INDEX advisory_ft IF NOT EXISTS FOR (n:Advisory) ON EACH [n.summary, n.id]
CREATE FULLTEXT INDEX package_ft IF NOT EXISTS FOR (n:Package) ON EACH [n.name]
```

Constraint creation order matters for speed: the `key` constraints are created before the composite ones, and MERGE statements use `key` only (F3). Each statement is executed on its own; running the set twice is a no-op (verified for `IF NOT EXISTS`).

### Exact Cypher

All statements live in `db/cypher.py`. `$name` values are parameters. Statements marked *verified* were run against relate-db 1.6.0 on this machine while writing this design; the remainder are small variations of verified statements and are covered by integration tests.

**Import (write transaction, `autocommit = False`)**

```cypher
-- Q-I1 replace a service's edges (verified: DELETE by relationship property, rollback restores)
MATCH ()-[r:DEPENDS_ON {via:$svc}]->() DELETE r
MATCH (:Service {name:$svc})-[r:USES_VERSION]->() DELETE r

-- Q-I2 service upsert with provenance
MERGE (s:Service {name:$svc})
SET s.format=$fmt, s.ecosystem=$eco, s.source_file=$file, s.sha256=$sha,
    s.imported_at=$ts, s.pv_count=$pv_count, s.direct_count=$direct_count

-- Q-I3 package versions, batches of 500 (verified)
UNWIND $rows AS r
MERGE (p:Package {key:r.pkey})  SET p.ecosystem=r.eco, p.name=r.name
MERGE (v:PackageVersion {key:r.vkey})  SET v.ecosystem=r.eco, v.name=r.name, v.version=r.ver
MERGE (v)-[:RESOLVES_TO]->(p)

-- Q-I4 direct dependencies (verified)
UNWIND $rows AS r
MATCH (s:Service {name:$svc})
MATCH (v:PackageVersion {key:r.vkey})
MERGE (s)-[e:USES_VERSION {via:$svc}]->(v)  SET e.scope='direct', e.dev=r.dev

-- Q-I5 transitive edges (verified)
UNWIND $rows AS r
MATCH (a:PackageVersion {key:r.from_key})
MATCH (b:PackageVersion {key:r.to_key})
MERGE (a)-[e:DEPENDS_ON {via:$svc}]->(b)  SET e.scope='transitive'

-- Q-I6 orphan cleanup after a replace (verified)
MATCH (v:PackageVersion) WHERE NOT (v)<-[:USES_VERSION|DEPENDS_ON]-() DETACH DELETE v
```

```cypher
-- Q-I7 advisories that already name the packages of a new lockfile
UNWIND $pkeys AS k
MATCH (a:Advisory)-[e:AFFECTS]->(p:Package {key:k})
RETURN a.id AS id, p.ecosystem AS eco, p.name AS name, e.ranges AS ranges, e.versions AS versions

-- Q-I8 advisory node and package edges (four statements, in this order, one transaction)
-- Q-I8.1
MERGE (a:Advisory {id:$id})
SET a.summary=$summary, a.severity=$severity, a.published=$published, a.modified=$modified,
    a.aliases=$aliases, a.source_file=$file, a.sha256=$sha, a.imported_at=$ts
-- Q-I8.2 drop stale edges so a changed record is re-matched from scratch
MATCH (a:Advisory {id:$id})-[r:AFFECTS]->() DELETE r
-- Q-I8.3
UNWIND $rows AS r
MATCH (a:Advisory {id:$id})
MERGE (p:Package {key:r.pkey})  SET p.ecosystem=r.eco, p.name=r.name
MERGE (a)-[e:AFFECTS]->(p)  SET e.ranges=r.ranges, e.versions=r.versions, e.fixed=r.fixed     -- verified
-- Q-I8a installed versions of a package
MATCH (p:Package {key:$pkey})<-[:RESOLVES_TO]-(v:PackageVersion) RETURN v.version AS version
-- Q-I8b link matched versions (verified)
UNWIND $vkeys AS k
MATCH (a:Advisory {id:$id}), (v:PackageVersion {key:k})
MERGE (a)-[:AFFECTS]->(v)
```

The Q-I8 delete of old `AFFECTS` edges also removes edges to `Package` nodes; they are re-created by the following statement in the same transaction.

**Read queries**

```cypher
-- Q-R1 advisory exposure, shortest path per (service, affected version)  (verified)
MATCH (a:Advisory {id:$id})-[:AFFECTS]->(v:PackageVersion)
MATCH (s:Service)
MATCH p = shortestPath((s)-[:USES_VERSION|DEPENDS_ON*1..13]->(v))
WHERE all(r IN relationships(p) WHERE r.via = s.name) AND length(p) <= $maxlen
RETURN s.name AS service, v.key AS vkey, v.ecosystem AS eco, v.name AS name, v.version AS version,
       length(p) AS len,
       [n IN nodes(p) | {label: labels(n)[0], name: n.name, version: n.version, ecosystem: n.ecosystem}] AS path
ORDER BY service, len, name, version
```

```cypher
-- Q-R2 all acyclic paths for one (service, affected version), depth-templated (F4, F5)
-- PATH_QUERIES[d] is this text with {D} replaced by the integer d in 1..13
MATCH (s:Service {name:$svc}), (v:PackageVersion {key:$vkey})
MATCH p = (s)-[:USES_VERSION|DEPENDS_ON*1..{D} {via:$svc}]->(v)
WHERE all(n IN nodes(p) WHERE single(m IN nodes(p) WHERE m = n))
RETURN length(p) AS len,
       [n IN nodes(p) | {label: labels(n)[0], name: n.name, version: n.version, ecosystem: n.ecosystem}] AS path
ORDER BY len, path
LIMIT $lim
```

```cypher
-- Q-R3 service view and fix-plan atoms; $svc = null means all services  (verified)
MATCH (s:Service)
WHERE $svc IS NULL OR s.name = $svc
MATCH (a:Advisory)-[:AFFECTS]->(v:PackageVersion)
MATCH p = shortestPath((s)-[:USES_VERSION|DEPENDS_ON*1..13]->(v))
WHERE all(r IN relationships(p) WHERE r.via = s.name)
MATCH (v)-[:RESOLVES_TO]->(:Package)<-[ap:AFFECTS]-(a)
RETURN s.name AS service, a.id AS advisory, a.summary AS summary, a.severity AS severity,
       v.key AS vkey, v.ecosystem AS eco, v.name AS name, v.version AS version,
       ap.fixed AS fixed, ap.ranges AS ranges, ap.versions AS versions, length(p) AS len,
       [n IN nodes(p) | {label: labels(n)[0], name: n.name, version: n.version, ecosystem: n.ecosystem}] AS path
ORDER BY service, advisory, len, name, version

-- Q-R4 package lookup and its advisories (verified)
MATCH (p:Package {key:$pkey}) RETURN p.ecosystem AS eco, p.name AS name
MATCH (a:Advisory)-[:AFFECTS]->(p:Package {key:$pkey}) RETURN a.id AS id ORDER BY id

-- Q-R5 full-text search, two statements, merged by score in Python (verified)
MATCH (n:Advisory) SEARCH n IN (FULLTEXT INDEX advisory_ft FOR $q LIMIT $lim) SCORE AS s
RETURN n.id AS id, n.summary AS summary, s ORDER BY s DESC, id
MATCH (n:Package) SEARCH n IN (FULLTEXT INDEX package_ft FOR $q LIMIT $lim) SCORE AS s
RETURN n.ecosystem AS eco, n.name AS name, s ORDER BY s DESC, name

-- Q-R6 lists and counts
MATCH (s:Service) RETURN s.name AS name, s.format AS format, s.ecosystem AS eco, s.source_file AS file,
       s.sha256 AS sha, s.imported_at AS ts, s.pv_count AS pv_count, s.direct_count AS direct_count ORDER BY name
MATCH (a:Advisory) RETURN a.id AS id, a.summary AS summary, a.severity AS severity, a.published AS published,
       a.modified AS modified, a.aliases AS aliases, a.source_file AS file, a.sha256 AS sha, a.imported_at AS ts
       ORDER BY id SKIP $offset LIMIT $lim
MATCH (n) WHERE n:Service OR n:Package OR n:PackageVersion OR n:Advisory
RETURN labels(n)[0] AS label, count(*) AS c ORDER BY label                                  -- verified
MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS c ORDER BY t                              -- verified

-- Q-R7 P1 shared exposure: Q-R3 over all services, grouped in Python by advisory
```

`exposed_only` for the advisory list is computed in Python from Q-R3 (advisory ids that appear), so no extra Cypher is needed. The `Service.exposure_count` in `GET /services` also comes from one Q-R3 call (about 30 ms for 40 affected versions per service in the synthetic test, F7).

**Search sanitizer.** `services/search.py`: `tokens = re.findall(r"[A-Za-z0-9._@/-]+", q)`; if `tokens` is empty, return 422 `validation_error`; the query passed to Relate is `" ".join(tokens)`. The text is a bound parameter (Requirement 11.5). A `ProgrammingError` from the index is mapped to 422, never 500.

**Canonical dump (`db/dump.py`, used by the reseed identity test).**

```cypher
MATCH (n:Service) RETURN n.name AS k, n.format AS a, n.ecosystem AS b, n.source_file AS c, n.sha256 AS d, n.imported_at AS e, n.pv_count AS f, n.direct_count AS g ORDER BY k
MATCH (n:Package) RETURN n.key AS k, n.ecosystem AS a, n.name AS b ORDER BY k
MATCH (n:PackageVersion) RETURN n.key AS k, n.version AS a ORDER BY k
MATCH (n:Advisory) RETURN n.id AS k, n.summary AS a, n.severity AS b, n.published AS c, n.modified AS d, n.sha256 AS e, n.imported_at AS f ORDER BY k
MATCH (x)-[r]->(y) RETURN type(r) AS t, coalesce(x.key, x.name, x.id) AS f, coalesce(y.key, y.name, y.id) AS g, r.via AS via, r.scope AS scope, r.fixed AS fixed ORDER BY t, f, g, via
```

The Python function renders each row as one JSON line and sorts the lines; two dumps are compared as lists. Internal Relate ids never enter the dump. Timestamps used for `imported_at` during reseed come from `data/seeds/manifest.json` (a fixed value), so two reseeds produce identical dumps.

### Persistence and reseed model

- The Demo_Store is `data/demo.rl`, committed to git (about a few MB; checked at the end of the build against the 100 MB GitHub file limit).
- `python -m blast_radius reset --store data/demo.rl` deletes the file and creates an initialized empty store (`ensure_schema`).
- `python -m blast_radius reseed --store data/demo.rl` runs `reset`, then imports the committed advisories (`data/osv/**/*.json`, sorted by path) and the seed lockfiles (`data/seeds/*/…`, sorted by project name), with the clock fixed to the manifest date. It performs no network access. Import order does not change the result: matching runs from both sides (lockfile import matches existing advisories; advisory import matches installed versions). That equivalence is a property test.
- The backend refuses to start when the file is missing or unreadable (Requirement 13.9): it prints the path and `uv run python -m blast_radius reseed` and exits with status 2. If the store is locked, it exits with status 3 and a message that another process owns the store.
- Defaults: `--store data/demo.rl`, `--read-only` off. The README documents running the Demo_Store with `--read-only` so a judge can also run `relate` queries in another terminal only when the backend is stopped, or inspect with `relate info -d data/demo.rl` at any time (F1).
- Durability: a committed transaction survives `kill -9` (verified by the user; the SIGKILL test in Requirement 19.5 re-verifies it in CI).

### Failure handling summary

| Failure | Where detected | Behavior |
|---|---|---|
| Invalid lockfile | parser | `ParseError` -> 422 `invalid_lockfile` with `{file, location, reason}`; nothing written |
| Body over 5 MiB | `Content-Length` check, plus a streaming byte counter for chunked bodies | 413 `file_too_large` before parsing |
| Constraint violation (`relate.IntegrityError`) | worker | rollback, 409 `conflict`; should not occur because writes use MERGE on constrained keys |
| Cypher syntax (`ProgrammingError`) | worker | rollback; 500 `internal_error`, logged with request id (only search maps it to 422) |
| Store locked (`OperationalError`, message `storage locked`) | startup | exit status 3 with message |
| Query timeout (`OperationalError`, message `timed out`) | worker | 503 `query_timeout`; connection stays open |
| Write while read-only | route guard, then `OperationalError` | 403 `read_only` |
| Unparseable version | evaluator | `UNMATCHED` entry in the import report; no `AFFECTS` edge |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Reflection on the prework: it produced about 45 testable criteria. Criteria that restate the same invariant were merged (for example 1.5, 4.9, and 6.4 are all idempotence; 7.1, 7.3, and 8.1 share one graph oracle; 9.4 and 9.5 share the plan accounting invariant). Criteria that are examples, smoke checks, or integration checks (UI rendering, p95 latency, repository content, documentation) are covered in the Testing Strategy instead.

Store-backed properties use `relate.connect(":memory:")` through a real `DbWorker` (real Relate, no mocks) so each Hypothesis example gets a fresh empty store cheaply. File-backed behavior (persistence, SIGKILL, lock) is covered by integration tests.

### Property 1: npm lockfile parsing is faithful

*For any* generated npm `package-lock.json` (lockfileVersion 2 or 3) whose `packages` map contains nested `node_modules` copies at different versions, parsing produces exactly one package per distinct `(name, version)` among non-root, non-link entries, every emitted edge equals the Node-resolution of a declared dependency, the direct set equals the resolved root dependencies, and no edge has the Service as an endpoint.

**Validates: Requirements 1.1, 1.3, 1.9**

### Property 2: requirements.txt render-parse round trip

*For any* list of distinct pinned requirements (names with `.`, `-`, `_`, and mixed case, optional extras, optional markers, optional `--hash` continuations, interleaved comments and blank lines), parsing the rendered text yields exactly those pins with PEP 503 normalized names, each marked direct.

**Validates: Requirements 1.2, 1.3**

### Property 3: Invalid lockfiles are rejected with a location and write nothing

*For any* valid lockfile mutated by one of: truncating the JSON, setting `lockfileVersion` outside {2, 3}, removing `packages`, or inserting a line that is not a pin, comment, or blank into a `requirements.txt`, the parser raises `ParseError` carrying the file name, a non-empty location, and a reason, and importing it leaves the store dump unchanged.

**Validates: Requirements 1.7**

### Property 4: Imports are idempotent

*For any* valid lockfile and any OSV snapshot subset, importing it a second time with `force=True` leaves the canonical dump (all nodes, all relationships with properties) identical to the dump after the first import.

**Validates: Requirements 1.5, 2.3, 4.9, 6.4**

### Property 5: Re-importing a changed lockfile equals a fresh import

*For any* two valid lockfiles A and B for the same Service name, importing A and then B produces the same canonical dump as importing B into an empty store (replace semantics, orphan cleanup included, advisory matches included).

**Validates: Requirements 1.6**

### Property 6: SemVer range evaluation agrees with an independent oracle

*For any* semver version string (including prerelease and build metadata) and any OSV event list over `introduced`, `fixed`, and `last_affected`, `evaluate("npm", v, ranges, [])` equals the verdict from a reference implementation that orders versions with the `semver` package and tests membership with a direct interval definition. The same holds for `crates.io`. Strings that are not valid semver return `UNMATCHED` and never `AFFECTED`.

**Validates: Requirements 4.4, 4.8, 5.1**

### Property 7: PEP 440 range evaluation agrees with an independent oracle

*For any* PEP 440 version string (epoch, pre, post, dev, local segments) and any OSV event list, `evaluate("PyPI", v, ranges, [])` equals the verdict from the reference implementation using `packaging.version.Version` ordering. Invalid version strings return `UNMATCHED`.

**Validates: Requirements 4.5, 4.8**

### Property 8: Normalized ranges survive storage

*For any* list of `OsvRange` values, serializing to the JSON text stored on `AFFECTS.ranges` and parsing it back yields an equal list, and reading `ranges`, `versions`, and `fixed` back from the store after import equals what was written.

**Validates: Requirements 4.3**

### Property 9: Advisory matching is complete and exact

*For any* set of installed versions of a package and any advisory ranges and explicit `versions` list, the set of PackageVersions linked by `AFFECTS` from the advisory equals the set `{v : evaluate(v) == AFFECTED}`, and no version with verdict `UNMATCHED` is linked. The result is the same whether the advisory or the lockfile is imported first.

**Validates: Requirements 4.6, 4.8, 4.9**

### Property 10: OSV validation skips bad files and keeps good ones

*For any* batch of OSV records in which each record independently may lack `id`, `modified`, or `affected`, the set of Advisory ids in the store equals the set of ids of the valid records, and each invalid record produces exactly one report entry naming its file and the first failing field.

**Validates: Requirements 4.2, 4.7**

### Property 11: Exposure equals a graph-search oracle

*For any* generated multi-service dependency graph (including cycles and different resolutions of the same package per service) and any advisory with affected versions, the set of exposed services returned by Q-R1 equals the set of services that reach an affected PackageVersion in a breadth-first search over that service's own edges, and each returned `len` equals the BFS distance. The service view (Q-R3) returns exactly the advisories whose affected versions are reachable from the service. The package exposure result equals the union over advisories with an `AFFECTS` edge to the Package.

**Validates: Requirements 7.1, 7.3, 8.1**

### Property 12: Returned paths are acyclic and within bounds

*For any* generated graph (cycles allowed), `max_depth` in 1..12, and `max_paths_per_service` in 1..20, every path returned by the exposure endpoint with `paths=all` has no repeated node, has `length <= max_depth + 1`, begins at the Service and ends at an affected PackageVersion, each service has at most `max_paths_per_service` extra paths, and the shortest path is present. The query terminates with a result.

**Validates: Requirements 7.2, 7.4, 7.8**

### Property 13: Service view ordering

*For any* list of service exposure entries, the output order is non-decreasing under the key `(severity rank with CRITICAL first, shortest path length, advisory id)`.

**Validates: Requirements 8.2**

### Property 14: Greedy choice is maximal with deterministic tie-break

*For any* set of exposure atoms, at every step of the plan the chosen candidate has the maximum `(cleared, covered)` among all remaining candidates, and among candidates with equal values it has the smallest `(name, ecosystem, version)`.

**Validates: Requirements 9.1**

### Property 15: Target version is the lowest fixed version outside every claimed range

*For any* affected version with advisory data, the proposed `to_version` is greater than `from_version`, appears in the union of the claimed advisories' `fixed` lists, evaluates `NOT_AFFECTED` for every claimed advisory, and no smaller candidate from that union satisfies the same conditions (checked against a brute-force scan).

**Validates: Requirements 9.2**

### Property 16: Plan accounting

*For any* set of exposure atoms, `remaining_pairs` after each step equals the previous value minus that step's `cleared_pairs`, is non-increasing, and the final value equals the number of pairs that appear in `unfixable`; every pair is either cleared by exactly one step or listed under `unfixable`; no atom without a fixed version appears in any step.

**Validates: Requirements 9.4, 9.5**

### Property 17: Fix plan clears the advisories it claims

*For any* set of exposure atoms, after replacing each affected version with its step's `to_version`, re-evaluating each claimed advisory at that version yields `NOT_AFFECTED`, and the union of cleared pairs and unfixable pairs equals the full set of pairs, so no clearable exposure is left uncleared.

**Validates: Requirements 9.1, 9.2, 9.3, 9.4**

### Property 18: Fix plan output is deterministic

*For any* set of exposure atoms, planning the atoms in any permutation produces byte-identical canonical JSON, and planning twice produces identical bytes.

**Validates: Requirements 9.7**

### Property 19: A single-service plan equals the plan over that service's atoms

*For any* set of exposure atoms and any service in it, the plan requested for that service equals the plan computed from only that service's atoms, and every step lists only that service.

**Validates: Requirements 9.8**

### Property 20: Search never fails with a server error and orders by score

*For any* string of 2 to 200 characters (arbitrary Unicode, quotes, parentheses, backslashes, operators), `GET /api/search` returns status 200 or 422, never 500; when 200, hits are ordered by non-increasing score with ties broken by id, and the number of hits is at most `limit`.

**Validates: Requirements 11.1, 11.2, 11.5**

### Property 21: Frontend collapse keeps one shortest path per service above 300 elements

*For any* exposure response whose element count exceeds 300, `collapse` returns for each service exactly its shortest path, and for responses at or below 300 elements it returns every path unchanged.

**Validates: Requirements 15.7**

### Property 22: Filters return a subset that satisfies every active filter

*For any* list of exposure entries and any combination of severity, ecosystem, and scope filters, the filtered list is a subset of the input in the same order, and every element satisfies all active filters; with no active filter the list is unchanged.

**Validates: Requirements 16.6**

### Property 23: Service name validation accepts exactly the specified pattern

*For any* string, the import endpoint accepts the service name if and only if it matches `^[A-Za-z0-9._-]{1,64}$`; every other string returns 422.

**Validates: Requirements 17.4**

### Property 24: Path-traversal inputs never reach the file system

*For any* string built from traversal fragments (`..`, `../`, absolute paths, NUL bytes, backslashes) used as a file name parameter or header, the API returns 422 and no file-system call is made with that value.

**Validates: Requirements 18.1, 18.2**

### Property 25: Log sanitization removes control characters and keeps everything else

*For any* string, the sanitized log value contains no Unicode control characters (category `Cc`), and every non-control character of the input is preserved in order.

**Validates: Requirements 18.6**

### Property 26: The database worker serializes access and survives failures

*For any* interleaving of concurrent jobs submitted from many asyncio tasks, every Cypher statement executes on the same single thread, no `WrongThread` error occurs, and after a job that raises, the store state equals the result of applying only the jobs that succeeded and the worker still accepts jobs.

**Validates: Requirements 14.1, 14.5**

### Property 27: Shared exposure ordering and filter (P1)

*For any* set of exposure atoms and `min_services = N >= 1`, the returned advisories are exactly those exposing at least N services, ordered by exposed service count descending then advisory id ascending.

**Validates: Requirements 10.1, 10.2**

### Property 28: Comparison partitions the union and Jaccard is well defined (P2)

*For any* two services, the three returned sets (both, only first, only second) are pairwise disjoint and their union equals the union of the two reachable sets; the Jaccard value is in [0, 1], symmetric in its arguments, equals 1 when the sets are equal and non-empty, and is rounded to 3 decimals.

**Validates: Requirements 12.1, 12.2**

## Error Handling

Mapping from internal exceptions to responses (one handler per exception type in `errors.py`; handlers never include stack traces, file content, or file-system paths in the body, per Requirement 18.5):

| Exception | HTTP | Code | Notes |
|---|---|---|---|
| `ParseError` | 422 | `invalid_lockfile` | `details: [{file, location, reason}]`; the user-supplied file name is sanitized for logs |
| `RequestValidationError` (Pydantic) | 422 | `validation_error` | `details` lists field names and messages only |
| `ApiError(not_found)` | 404 | `service_not_found`, `advisory_not_found`, `package_not_found` | |
| Body larger than 5 MiB | 413 | `file_too_large` | checked from `Content-Length` before reading; chunked bodies are cut at 5 MiB + 1 byte |
| Write on `--read-only` | 403 | `read_only` | checked in the route before any parsing |
| `QueryTimeout` (`OperationalError`, "timed out") | 503 | `query_timeout` | suggests lowering `max_depth` |
| `relate.OperationalError` (other) | 503 | `store_unavailable` | |
| `relate.IntegrityError` | 409 | `conflict` | writes use MERGE, so this indicates a bug |
| `relate.ProgrammingError` from search | 422 | `validation_error` | only on the search route |
| `relate.ProgrammingError` elsewhere, any other exception | 500 | `internal_error` | logged with request id; body has no detail |

Startup failures exit the process: missing or unreadable store (status 2, message names the path and the reseed command), store locked (status 3). Worker shutdown failures are logged and do not hang the process: the join has a 5 s timeout.

Import atomicity: parse and validate before opening the transaction, so a bad file never reaches the database; inside the transaction any exception triggers `rollback()` (Property 3 and Property 26).

Advisory import is best effort per file: one bad file is skipped and reported, the rest continue. Lockfile import is all or nothing.

## Security and Threat Model

Scope: a local developer tool bound to `127.0.0.1`, no authentication, no remote deployment (out of scope per requirements). Assets: the host file system, the Store contents, and the integrity of advisory data.

| Threat | Control | Requirement |
|---|---|---|
| Cypher injection through service names, package names, advisory ids, or search text | Every value is a bound parameter. Cypher text exists only as constants in `db/cypher.py`. The depth bound selects a precompiled query by integer key. A lint test fails if `db/` formats strings into `execute` calls. | 6.7, 11.5 |
| Path traversal and arbitrary file write or read via upload names | Uploads are read from the request body only. The `filename` and `X-Filename` values are used for display and provenance, never as a path. Traversal sequences are rejected with 422. | 18.1, 18.2 |
| Oversized or malicious uploads (zip-bomb style JSON, deep nesting) | 5 MiB cap before parsing; JSON parsed with the standard library plus a nesting guard (reject depth > 100 by catching `RecursionError`); TOML parsed with `tomllib`. No `eval`, no `pickle`, no YAML. | 1.8 |
| Hostile OSV files | Schema validation of required fields and types; ranges with unparseable boundaries are skipped; only the three supported ecosystems are accepted; summaries are stored as plain text and rendered by React (escaped), never as HTML. | 4.2, 4.7 |
| Stored XSS through package names or summaries | The React UI never uses `dangerouslySetInnerHTML`. Cytoscape labels are plain text. | 15 |
| Cross-origin requests from other web pages to the local API | CORS allow-list from `BR_CORS_ORIGINS` (default `http://localhost:5173,http://127.0.0.1:8000`). The server binds to `127.0.0.1`. State-changing import requires `Content-Type: application/octet-stream`, which a cross-site form cannot send without a preflight. | 18.3, 18.7 |
| Information leakage in errors and logs | Uniform error envelope, no stack traces, no file content, no absolute paths outside the data directory. Log values pass through the control-character stripper (log forging). | 18.5, 18.6 |
| Denial of service by deep path enumeration | Depth capped at 12, paths capped at 20, `statement_timeout` of 5 s on reads, anchored queries (F7), cycle filter (F5). | 7.2, 7.8 |
| Secrets in the repository | None are needed. CI runs a secret scan. | 18.8 |
| Supply chain | `uv.lock` and `package-lock.json` pinned; `relate-db==1.6.0`; `THIRD_PARTY_NOTICES` lists licenses. | 19.1, 21.6 |

Residual risks, accepted and documented: no authentication (use `--read-only` and loopback binding); the Store is not encrypted; advisory data is trusted once it is in the committed snapshot.

## Testing Strategy

PBT applies to this feature: the version evaluator, the lockfile parsers, the planner, the graph queries, the sanitizers, and the pure frontend transforms are pure functions or have clear input/output behavior over large input spaces. It does not apply to UI rendering and layout, repository content checks, documentation, CI configuration, or latency targets; those use example tests, smoke tests, integration tests, or the benchmark.

### Dual approach

- **Property tests** (Hypothesis for Python, fast-check for TypeScript): one test per property in the Correctness Properties section. Library choice: Hypothesis `>= 6` with `max_examples=100` minimum (`settings(max_examples=100)`; heavier store-backed properties use 100 with graphs capped at about 12 nodes), fast-check `numRuns: 100`. No property-based framework is written from scratch. Each test carries a comment in the form `# Feature: core-product, Property N: <property text>` (TypeScript: `// Feature: core-product, Property N: ...`). Each property is implemented by exactly one property-based test.
- **Unit tests** (pytest, Vitest): concrete examples and edge cases only: the 30+ npm and 30+ PyPI evaluator cases drawn from the OSV snapshot and the semver and PEP 440 specifications (Requirement 19.6), parser fixtures from real lockfiles, API status codes and boundary values (`max_depth` 0, 1, 12, 13; `limit` 0, 1, 50, 51; `q` length 1, 2, 200, 201), error envelope shape, CORS allow and deny, log format.
- **Integration tests** (pytest, real Relate in `tmp_path`, no mocks, Requirement 19.3 and 19.4): schema idempotence; four uniqueness constraints raise `relate.IntegrityError` on duplicates; idempotent re-import; each query of Requirements 7, 8, 9, and 11 against a small hand-built graph with known answers; hostile strings (quotes, `}`, `//`, Cypher fragments) stored and queried verbatim; read-only mode (403 and `OperationalError` path); second process gets `storage locked`; the SIGKILL test (spawn a writer process, commit, `kill -9`, reopen in a new process, assert the data) per Requirement 19.5; reseed twice yields identical canonical dumps (Requirement 13.7); reseed with sockets disabled; the committed Demo_Store passes the minimum-count checks (Requirement 13.4) and the documented judge queries run.
- **Smoke tests**: manifest sha256 values match files, licenses on seed projects are in the allowed set, `THIRD_PARTY_NOTICES` mentions OSV and CC-BY 4.0, README contains the required sections, `docs/data-model.md` lists every label and relationship type.
- **End-to-end** (P1, Playwright): open the UI on the Demo_Store, search for an advisory, select it, assert at least one Service node and one highlighted path, and that the service list is visible within 3 seconds (Requirement 15.10, 20.1). An `axe-core` pass checks contrast and focus (Requirement 16).

### Oracles for the graph properties

Property 11 and 12 use a Python breadth-first search over the generated edge list, restricted by `via`, as the oracle. The oracle is test code only; it is never used to answer API requests, so the Cypher-only constraint holds. The graph generator forces cycles (back edges), self-references of version nodes, shared package versions across services with different edge sets, and unreachable affected versions.

### Coverage targets for the 16-hour budget

| Area | Tests | When |
|---|---|---|
| Version evaluator (Properties 6, 7, unit cases) | highest value, written with the evaluator | hour 3 to 5 |
| Parsers (Properties 1 to 3) | with the parsers | hour 1 to 3 |
| Store-backed (Properties 4, 5, 8 to 12, 26) | after repo layer exists | hour 5 to 8 |
| Planner (Properties 14 to 19) | with the planner, pure | hour 8 to 10 |
| API and security (Properties 20, 23 to 25) | with routes | hour 10 to 12 |
| Frontend pure functions (Properties 21, 22) and Playwright smoke | with UI | hour 12 to 15 |

### CI (`.github/workflows/ci.yml`, Requirement 19.7)

Jobs on push and pull request: backend (`uv sync --frozen`, `ruff check`, `pytest`), frontend (`npm ci`, `npm run lint`, `npm run build`, `npm run test -- --run`). The backend job caches uv. The Playwright job runs after the build and is non-blocking until it is stable (P1).

## Benchmark Plan

`python -m blast_radius bench --store data/demo.rl --out docs/benchmark.md` (Requirement 20.2 to 20.4):

1. Open the Demo_Store read-only through `DbWorker`.
2. Pick 20 advisories with exposure, sorted by id (deterministic).
3. For each: 5 warm-up runs, 30 measured runs of the repository exposure call (Q-R1) with `perf_counter_ns`.
4. Report p50 and p95 per advisory and overall, the row count per advisory, `relate.__version__`, the Python version, OS, CPU model, and RAM.
5. Also time the fix plan (Q-R3 plus planner) over 30 runs after 5 warm-ups, and the service view.
6. Run the whole sequence twice and fail if any row count differs.
7. The Markdown output records the thresholds (exposure p95 under 1 s, fix plan p95 under 2 s) and a pass or fail line.

The same script is the performance check for Requirements 7.7 and 9.9. An early benchmark gate also runs at hour 3: import one real lockfile and time Q-R1 so the design is validated before the UI is built.

## Architecture Decision Records (summary)

| ADR | Decision | Alternatives rejected | Rationale |
|---|---|---|---|
| 1 | One `DbWorker` thread owns the Relate connection; routes await futures | Per-request connections; thread pool with several connections | Relate allows one writer and binds a connection to its thread (F1). One thread removes the whole class of lock and `WrongThread` errors. Throughput is sufficient: reads take milliseconds. |
| 2 | Derived unique `key` property for `Package` and `PackageVersion`; composite constraints kept for compliance | Composite MERGE keys only | Composite MERGE degraded to 25 s per 8,000 inserts (F3). |
| 3 | `via` property on `USES_VERSION` and `DEPENDS_ON` | Shared dependency edges between package versions | Different lockfiles resolve the same package version differently; shared edges would report exposure paths that do not exist. `via` also makes replace-on-reimport a plain delete. |
| 4 | Anchor path queries on bound Service and affected version; `shortestPath` plus predicate | Unanchored variable-length enumeration | 78 s versus 30 ms on the same synthetic graph (F7). |
| 5 | Depth-templated query dictionary | String formatting per request; large fixed depth with Python filtering | Parameters are not allowed in path bounds (F4); a fixed dictionary keeps Cypher text constant and bounds work. |
| 6 | Version evaluation in Python, results stored as `AFFECTS` edges | Version comparison in Cypher | Cypher has no semver or PEP 440 ordering. Matching once at import keeps queries simple. The evaluator is pure and property-tested. |
| 7 | Own semver comparator (about 60 lines), `packaging` for PEP 440 | Own PEP 440; third-party semver library at runtime | PEP 440 is large and `packaging` is the reference; semver precedence is small, and the `semver` package serves as a test oracle. |
| 8 | Fix plan is greedy over version bumps of affected packages | Exact set cover; parent-package upgrade inference | The Store does not contain candidate parent versions, so parent upgrades cannot be verified; exact solvers add effort without changing the demo result. |
| 9 | Raw-body upload with query parameters, no multipart | `multipart/form-data` | No file name enters the file system, no extra dependency (Requirement 18.1). |
| 10 | Vite + React + TypeScript + Cytoscape.js, served by FastAPI | Server-rendered templates; Next.js | Requirement 15 needs an interactive graph; a static bundle keeps one process and one port. |
| 11 | Reseed from committed data with a fixed clock | Committing only the `.rl` | Requirement 13.6 and 13.7 need a reproducible rebuild; the committed `.rl` is the artifact judges open. |
| 12 | `statement_timeout` of 5 s on reads | No timeout | A bad query would otherwise hang the single DB thread and all requests (F8). |

## Build Order and Risk Register

Order follows the priority legend: all P0 first, in the dependency order below. Times are from the requirements' budget.

1. Hour 0 to 1: scaffold (uv project, pytest, ruff, CI skeleton), `DbWorker`, `ensure_schema`, SIGKILL test.
2. Hour 1 to 3: parsers (npm, pip), `import_lockfile`, Properties 1 to 5.
3. Hour 3 to 5.5: OSV import and Version_Evaluator, Properties 6 to 10, snapshot download script (offline after).
4. Hour 5.5 to 8.5: Q-R1 to Q-R5, Properties 11 to 13, 20, benchmark gate.
5. Hour 8.5 to 9.5: planner and Properties 14 to 19.
6. Hour 9.5 to 10.5: seed projects, `reseed`, Demo_Store, judge queries.
7. Hour 10.5 to 13.5: frontend core (service list, search, graph, paths, inspect, fix plan panel).
8. Hour 13.5 to 15: security items, remaining tests, CI green, README, notices, AI disclosure.
9. Hour 15 to 16: demo video, final checks; then P1 in the order Cargo, crates.io, shared view, accessibility, import page, Playwright and benchmark report.

| Risk | Likelihood | Mitigation |
|---|---|---|
| Real npm graphs are denser than the synthetic ones, so shortest-path queries slow down | medium | Hour 3 benchmark gate on a real lockfile. Fallback: compute reachability per service from direct dependencies with `*0..N {via}` and `DISTINCT`, and cap seed projects at 1,500 package versions. |
| Seed lockfiles with few advisories | medium | Choose older seed projects (pinned lockfiles from older tags) that contain known vulnerable packages such as `lodash`, `minimist`, `jinja2`, and `urllib3`. Check the counts of Requirement 13.4 at hour 6, before the UI. |
| Relate behavior differs from the verified statements in rarely used forms (for example `MERGE` with `SET` list properties inside `UNWIND`) | low | Statements marked verified were run; the rest are covered by integration tests written first. |
| Time pressure on the frontend | medium | The graph and path highlight are P0; the keyboard list view, filters, and import page are P1 and are cut first. |
| Committed `.rl` file size or churn | low | Rebuild only at release; check size at hour 10. |

# Implementation Plan: Blast Radius (core-product)

## Overview

This plan builds the P0 scope of Blast Radius in about 16 hours, in the build order of `design.md`: database worker and schema, lockfile ingest, an early benchmark gate on a real lockfile at hour 3, Version_Evaluator, OSV import, exposure queries and API, fix planner, demo store, frontend, security and CI, documentation, and the submission package. Python 3.12 (uv, FastAPI, relate-db 1.6.0, Hypothesis) is used for the backend and TypeScript (Vite, React, Cytoscape.js, Vitest, fast-check) for the frontend, as fixed by the design.

P1 and P2 requirements (2, 3, 5, 10, 12, 16, 17, 20) are not scheduled in the 16 hours. They start only after task 16 and in the order given in `requirements.md`. Properties 22, 27, and 28 belong to those requirements and have no task here.

### GitHub workflow (applies to every top-level task group)

- Each group maps to one feature branch named in the group, created from an up-to-date `main` before the first sub-task of the group.
- Each group ends with a sub-task that pushes the branch and opens one pull request with `gh pr create`. The PR body lists the requirements covered and the verification commands run. CI must be green before merge.
- Merge with squash into `main`, then delete the branch. Commit messages follow Conventional Commits (`feat:`, `test:`, `docs:`, `chore:`, `ci:`).
- The time shown for each group is the budget, including its tests. Hours add up to 16.

### Time budget

| Task | Group | Branch | Hours | Cumulative |
|---|---|---|---|---|
| 1 | Bootstrap, steering, CI skeleton | `chore/bootstrap` | 0.5 | 0.5 |
| 2 | DbWorker, schema, repository skeleton | `feat/db-worker` | 0.75 | 1.25 |
| 3 | Lockfile parsers and import pipeline | `feat/ingest-lockfiles` | 1.25 | 2.5 |
| 4 | Seed lockfiles and benchmark gate | `feat/benchmark-gate` | 0.5 | 3.0 |
| 5 | Checkpoint: gate decision | none | 0 | 3.0 |
| 6 | Version_Evaluator | `feat/version-evaluator` | 1.25 | 4.25 |
| 7 | OSV snapshot, import, matching | `feat/osv-import` | 1.25 | 5.5 |
| 8 | Exposure queries, search, REST API | `feat/exposure-api` | 2.75 | 8.25 |
| 9 | Fix planner and endpoint | `feat/fix-planner` | 1.0 | 9.25 |
| 10 | Reseed and Demo_Store | `feat/demo-store` | 1.25 | 10.5 |
| 11 | Checkpoint: P0 backend complete | none | 0 | 10.5 |
| 12 | Frontend core | `feat/frontend-core` | 3.0 | 13.5 |
| 13 | Security, logging, upload route, full CI | `feat/security-ci` | 1.0 | 14.5 |
| 14 | Documentation and README | `docs/readme-and-docs` | 0.75 | 15.25 |
| 15 | Demo script and submission package | `chore/submission` | 0.75 | 16.0 |
| 16 | Final checkpoint | none | 0 | 16.0 |

## Tasks

- [x] 1. Bootstrap repository, steering files, and CI skeleton (0.5 h)
  - Branch: `chore/bootstrap`. Milestone: empty-but-green repository on GitHub.
  - [x] 1.1 Create the git repository and the public GitHub repository
    - Run `git init -b main` in the workspace root and add a `.gitignore` for Python, Node, `.venv`, `dist`, and scratch `.rl` files (the committed `data/demo.rl` is excepted).
    - Create the public repo with `gh repo create blast-radius --public --source=. --remote=origin` and set topics with `gh repo edit --add-topic relate --add-topic relate-neo4j-hackathon`.
    - Confirm with `date` that the first commit is dated on or after 2026-11-11. If the clock is earlier, stop and ask the user.
    - Make the first commit on `main` containing `.kiro/specs/core-product/` and `.gitignore`, and push it. Use feature branches and PRs for everything after this commit.
    - Verify: `gh repo view --json visibility,repositoryTopics` shows `PUBLIC` and both topics; `git log --format=%cI | tail -1` is on or after 2026-11-11.
    - _Requirements: 21.1_
  - [x] 1.2 Write the steering files under `.kiro/steering`
    - `product.md`: purpose, users, constraints (no LLM, no paid API, Cypher-only graph access, offline at runtime), priority legend, and the five approved deviations (fix plan bumps the affected package, `via` on edges, one lockfile per Service, severity from `database_specific.severity`, root and link entries skipped).
    - `tech.md`: Python 3.12 with uv, relate-db 1.6.0, FastAPI, Hypothesis, React, Vite, Cytoscape.js, Vitest, fast-check; the Relate findings F1 to F11 that change how code is written (single DB thread, `key` property for MERGE, no parameters in path bounds, cycle filter on all-paths queries, anchored path queries, statement timeouts).
    - `structure.md`: the package layout and module boundaries from the design (only `db/` imports `relate`; `versions/`, `fixplan.py`, parsers, and `services/` are pure).
    - `git-workflow.md`: branch names, PR rules, Conventional Commits, "CI green before merge", and the test conventions (`# Feature: core-product, Property N: ...` comment on each property test).
    - Verify: all four files exist with front matter `inclusion: always`, and each is under 120 lines.
    - _Requirements: 14.6, 21.11_
  - [x] 1.3 Scaffold the backend project
    - Create `backend/pyproject.toml` (Python 3.12, `relate-db==1.6.0`, `fastapi`, `uvicorn`, `pydantic`, `packaging`; dev: `pytest`, `hypothesis`, `httpx`, `ruff`, `semver`), `uv.lock`, the `src/blast_radius/` package with `__main__.py` (argparse subcommand stub that prints help), `config.py` (settings from environment: store path, CORS origins, read-only flag, log level), and `tests/{unit,integration,property}/` with one smoke test that imports the package and opens `relate.connect(":memory:")`.
    - Configure `ruff` and `pytest` in `pyproject.toml`; Hypothesis profile with `max_examples=100`.
    - Verify: `uv sync --frozen && uv run ruff check && uv run pytest -q` passes in `backend/`.
    - _Requirements: 19.1, 19.2_
  - [x] 1.4 Add the CI workflow skeleton, LICENSE, notices stub, and README skeleton
    - `.github/workflows/ci.yml` with a backend job (`uv sync --frozen`, `ruff check`, `pytest`) triggered on push and pull_request, uv cache enabled. The frontend job is added in task 12.
    - `LICENSE` (MIT), `THIRD_PARTY_NOTICES` header with the Python dependencies known so far, `README.md` skeleton with the headings of the hackathon template (Store mode, what the graph models, setup, where data lives, Relate capabilities used, Limitations, demo video), and `.github/pull_request_template.md` with a requirements and verification checklist.
    - Verify: the workflow passes on the PR for this branch; `head -1 LICENSE` shows the MIT header.
    - _Requirements: 19.7, 21.2, 21.7_
  - [x] 1.5 Push `chore/bootstrap` and open the PR
    - Commit with `chore:` messages, `git push -u origin chore/bootstrap`, `gh pr create`, wait for green CI, squash-merge.
    - Verify: `gh pr checks` is all green and `main` contains the scaffold.
    - _Requirements: 19.7_

- [x] 2. Implement DbWorker, schema, and repository skeleton (0.75 h)
  - Branch: `feat/db-worker`. Milestone: one-thread Relate access with an idempotent schema and proven durability.
  - [x] 2.1 Implement `db/worker.py` and `errors.py`
    - `DbWorker`: one thread that calls `relate.connect(path)` (or `read_only=True`), loops over a `queue.Queue` of jobs, resolves a `Future` per job, sets `statement_timeout` (5 s reads, 120 s imports), wraps write jobs in `autocommit = False` with commit or rollback, maps Relate exceptions to typed errors (`QueryTimeout`, `StoreLocked`, `ReadOnlyViolation`, `Conflict`), and closes the connection on its own thread in `shutdown()` with a 5 s join.
    - Add `ApiError` and the repository exception types in `errors.py`.
    - Verify: a unit test starts a worker on `:memory:`, runs a read and a failing write, and shows the thread still accepts jobs; `uv run pytest tests/unit -q` passes.
    - _Requirements: 14.1, 14.4, 14.5_
  - [x] 2.2 Implement `db/schema.py`, `db/cypher.py` (DDL part), and `db/dump.py`
    - Idempotent DDL exactly as in the design: `key` constraints created first, then the composite constraints and the two full-text indexes. Add the canonical dump queries that return sorted JSON lines without internal ids.
    - Verify: calling `ensure_schema` twice on a file store raises no error and `relate info -d <file>` lists all constraints and both indexes.
    - _Requirements: 6.1, 6.3, 6.5, 6.6_
  - [x] 2.3 Implement the `Repository` skeleton in `db/repo.py`
    - `run(fn)` bridging `asyncio.wrap_future`, `ensure_schema`, `counts`, `dump`, `reset_store_contents`, `close`. Cypher text is taken only from `db/cypher.py`; every value is a bound parameter.
    - Verify: an async integration test creates a file store in `tmp_path`, calls `ensure_schema` and `counts`, and gets zero nodes.
    - _Requirements: 6.7, 14.2, 14.3_
  - [x]* 2.4 Write property test for the database worker
    - **Property 26: The database worker serializes access and survives failures**
    - **Validates: Requirements 14.1, 14.5**
  - [x] 2.5 Write integration tests for schema, durability, locking, and read-only mode (real Relate, no mocks)
    - Idempotent schema setup; each of the four uniqueness constraints raises `relate.IntegrityError` on a duplicate; hostile strings (quotes, `}`, `//`, Cypher fragments) are stored and read back verbatim; a second process gets `storage locked`; a `read_only=True` store rejects writes.
    - SIGKILL test: spawn a writer subprocess, commit, `kill -9`, reopen in a new process, assert the data is present.
    - Verify: `uv run pytest tests/integration -q` passes.
    - _Requirements: 6.3, 6.6, 6.7, 19.3, 19.4, 19.5_
  - [x] 2.6 Push `feat/db-worker` and open the PR
    - Verify: CI green; PR description lists Requirements 6.1, 6.3, 6.5, 6.6, 14.1 to 14.5, 19.5.
    - _Requirements: 14.1, 14.5, 19.5_

- [x] 3. Implement lockfile parsers and the import pipeline (1.25 h)
  - Branch: `feat/ingest-lockfiles`. Milestone: a real `package-lock.json` or `requirements.txt` becomes a Service subgraph in Relate, replaceable and idempotent.
  - [x] 3.1 Implement `ingest/models.py` and `ingest/npm_lock.py`
    - Frozen dataclasses `ParsedLockfile`, `ParsedPackage`, `ParsedEdge`, `DirectRef`, and `ParseError(file_name, location, reason)`.
    - Parse `package-lock.json` v2 and v3 per the design: skip the root `""` entry and `link: true` or versionless entries, use `entry.name` for aliases, resolve dependencies with the Node resolution rule, take direct dependencies from the root entry, de-duplicate edges, drop self-edges, and guard against deep nesting.
    - Verify: a unit test parses a small fixture with nested `node_modules` copies at two versions and gets two distinct PackageVersions.
    - _Requirements: 1.1, 1.7, 1.9, 1.10_
  - [x] 3.2 Implement `ingest/pip_requirements.py`
    - Line continuation, comment and marker stripping, `--hash` removal, PEP 503 normalization, the pin regex from the design, rejection of any other non-blank line with `line N`, and rejection of duplicate pins with different versions.
    - Verify: a unit test parses a fixture with extras, markers, and hashes; a fixture with `-r other.txt` raises `ParseError` at the correct line.
    - _Requirements: 1.2, 1.3, 1.7_
  - [x]* 3.3 Write property test for npm parsing
    - **Property 1: npm lockfile parsing is faithful**
    - **Validates: Requirements 1.1, 1.3, 1.9**
  - [x]* 3.4 Write property test for requirements.txt round trip
    - **Property 2: requirements.txt render-parse round trip**
    - **Validates: Requirements 1.2, 1.3**
  - [x] 3.5 Implement `import_lockfile` in `db/repo.py`, `db/cypher.py`, and `ingest/pipeline.py`
    - Compute sha256 of the bytes, parse before opening a transaction, then run one write job: sha256 shortcut (`unchanged=True`) unless `force`, delete by `via` (Q-I1), upsert Service with provenance (Q-I2), batches of 500 for Q-I3, Q-I4, Q-I5, orphan cleanup (Q-I6), commit; any exception rolls back.
    - Verify: an integration test imports a fixture twice (with and without `force`) and counts are unchanged; importing a changed file replaces the edges of that Service only.
    - _Requirements: 1.3, 1.4, 1.5, 1.6, 6.4_
  - [x]* 3.6 Write property test for invalid lockfiles
    - **Property 3: Invalid lockfiles are rejected with a location and write nothing**
    - **Validates: Requirements 1.7**
  - [x] 3.7 Write parser fixture tests and import integration tests
    - Use fixtures cut from real lockfiles: nested versions, aliases, link entries, optional and peer dependencies, a cycle. Cover provenance fields, the `via` property on edges, and one-lockfile-per-Service behavior (two Services built from one npm and one pip file).
    - Verify: `uv run pytest tests/unit tests/integration -q` passes.
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 1.6, 1.9, 1.10_
  - [x] 3.8 Push `feat/ingest-lockfiles` and open the PR
    - Verify: CI green; PR lists Requirements 1.1 to 1.7, 1.9, 1.10.
    - _Requirements: 1.1, 1.2_

- [x] 4. Select seed projects and run the hour-3 benchmark gate (0.5 h)
  - Branch: `feat/benchmark-gate`. Milestone: measured proof that exposure queries are fast on a real lockfile before more code is built.
  - [x] 4.1 Select Seed_Projects and commit their lockfiles with provenance
    - Choose 4 to 6 MIT, Apache-2.0, BSD, or ISC projects (older tags that pin known vulnerable packages such as `lodash`, `minimist`, `jinja2`, `urllib3`). Commit lockfiles under `data/seeds/<project>/`, write `data/seeds/manifest.json` (project, URL, commit sha, license, retrieved date, sha256, fixed `imported_at` clock value) and `data/seeds/README.md` listing the same fields.
    - Verify: a smoke test checks each manifest sha256 against the file and each license against the allowed set; total package versions across seeds are at least 2,000 when counted by the parsers.
    - _Requirements: 13.2, 13.3, 13.4_
  - [x] 4.2 Implement Q-R1 (`exposure_for_advisory`) in `db/repo.py` and `db/cypher.py`
    - Exactly the verified query from the design: anchored `shortestPath` with the `via` predicate and a `maxlen` parameter, returning the path as a list of node maps.
    - Verify: an integration test on a hand-built graph returns the expected service, length, and path.
    - _Requirements: 7.1, 7.4_
  - [x] 4.3 Write the gate script and record the result
    - `backend/scripts/gate_exposure.py`: import the largest seed lockfile into a temp store, attach a test Advisory with `AFFECTS` edges to the five deepest package versions using repository helper calls, time Q-R1 over 5 warm-up and 30 measured runs, print p50 and p95, and write `docs/benchmark-gate.md` with the machine description.
    - Decision rule written into the doc: p95 below 0.25 s continues as designed; otherwise apply the risk-register fallback (reachability from direct dependencies with `*0..N {via}` and `DISTINCT`, and cap seeds at 1,500 package versions) before task 6.
    - Verify: `uv run python scripts/gate_exposure.py` exits 0 and `docs/benchmark-gate.md` contains the p95 and a pass or fallback line.
    - _Requirements: 7.7_
  - [x] 4.4 Push `feat/benchmark-gate` and open the PR
    - Verify: CI green; PR description pastes the gate result.
    - _Requirements: 7.7, 13.3_

- [x] 5. Checkpoint - hour-3 gate decision
  - Ensure all tests pass, ask the user if questions arise. Report the gate p95 and whether the fallback was applied before continuing.

- [x] 6. Implement the Version_Evaluator (1.25 h)
  - Branch: `feat/version-evaluator`. Milestone: deterministic, oracle-checked range evaluation for npm, crates.io, and PyPI.
  - [x] 6.1 Implement `versions/semver.py`
    - SemVer 2.0.0 parse with the official regex and precedence comparison (numeric identifiers lower than alphanumeric, shorter prerelease list lower on equal prefix, build metadata ignored). Raise `VersionParseError` on invalid input.
    - Verify: unit test of the semver.org precedence example chain `1.0.0-alpha < 1.0.0-alpha.1 < 1.0.0-alpha.beta < 1.0.0-beta < 1.0.0-beta.2 < 1.0.0-beta.11 < 1.0.0-rc.1 < 1.0.0`.
    - _Requirements: 4.4, 5.1_
  - [x] 6.2 Implement `versions/pep440.py`
    - Wrapper over `packaging.version.Version`; `InvalidVersion` becomes `VersionParseError`.
    - Verify: unit test compares epoch, pre, post, dev, and local forms.
    - _Requirements: 4.5_
  - [x] 6.3 Implement `versions/ranges.py`
    - `OsvRange`, `Event`, `Verdict`, `evaluate`, and `lowest_fixed_outside` following the interval algorithm in the design (event sort with `introduced` before `last_affected` before `fixed` at equal versions, `introduced: "0"` lowest, unbounded last interval, explicit `versions` list compared by parsed value, `UNMATCHED` for unparseable versions, skipped ranges with unparseable boundaries).
    - Verify: `uv run pytest tests/unit -q` passes for hand cases from three real OSV records.
    - _Requirements: 4.4, 4.5, 4.8, 9.2_
  - [x]* 6.4 Write property test for SemVer evaluation against an oracle
    - **Property 6: SemVer range evaluation agrees with an independent oracle**
    - **Validates: Requirements 4.4, 4.8, 5.1**
  - [x]* 6.5 Write property test for PEP 440 evaluation against an oracle
    - **Property 7: PEP 440 range evaluation agrees with an independent oracle**
    - **Validates: Requirements 4.5, 4.8**
  - [x] 6.6 Write the evaluator case table
    - At least 30 npm and 30 PyPI cases drawn from the OSV snapshot candidates and the semver and PEP 440 specifications, including boundaries (`introduced` equals version, `fixed` equals version, `last_affected` equals version), prereleases, epochs, and unparseable strings. Required by Requirement 19.6.
    - Verify: `uv run pytest tests/unit/test_evaluator_cases.py -q` reports at least 60 cases.
    - _Requirements: 19.6, 4.4, 4.5, 4.8_
  - [x] 6.7 Push `feat/version-evaluator` and open the PR
    - Verify: CI green; PR lists Requirements 4.4, 4.5, 4.8, 19.6.
    - _Requirements: 4.4, 4.5_

- [x] 7. Implement OSV snapshot, advisory import, and matching (1.25 h)
  - Branch: `feat/osv-import`. Milestone: real advisories matched by range to real package versions, repeatable offline.
  - [x] 7.1 Write the snapshot fetch script and commit the OSV snapshot
    - `backend/scripts/fetch_osv.py` (the only network code; used once, never at runtime) reads the package names from the seed lockfiles, downloads OSV records for npm and PyPI from the OSV API, writes `data/osv/<ecosystem>/<id>.json`, and writes `data/osv/manifest.json` with retrieval date, source URL, and sha256 per file.
    - Verify: a smoke test checks every manifest sha256 against its file and that the manifest has the retrieval date and source URL.
    - _Requirements: 4.1_
  - [x] 7.2 Implement `ingest/osv.py`
    - `validate_osv` requires `id`, `modified`, and a non-empty `affected` with `package.ecosystem` and `package.name`; skips unsupported ecosystems with a reason; reads Severity from `database_specific.severity` (default `UNKNOWN`); builds `ranges` (SEMVER and ECOSYSTEM only, GIT counted and ignored), `versions`, and sorted `fixed`; summary falls back to the first 200 characters of `details`. A bad file yields `{file, field, reason}`.
    - Verify: unit test with one valid, one missing-`id`, and one GIT-only record.
    - _Requirements: 4.2, 4.3, 4.7_
  - [x] 7.3 Implement `ingest/matcher.py`, `import_advisory`, and lockfile-side matching
    - `import_advisory` (Q-I8.1 to Q-I8b) in one transaction; `import_advisories(dir)` continues past bad files; `import_lockfile` calls Q-I7 and the evaluator for the new package keys, so import order does not change the result. Unmatched versions are reported with reasons and get no edge.
    - Verify: an integration test imports an advisory then a lockfile and the reverse; both orders give equal dumps.
    - _Requirements: 4.2, 4.3, 4.6, 4.8, 4.9, 6.4_
  - [x] 7.4 Add the `import-advisories` CLI command in `__main__.py`
    - `uv run python -m blast_radius import-advisories --store <file> --dir data/osv` prints a report: imported, skipped with field, unmatched.
    - Verify: running it twice on a scratch store prints identical counts and `counts()` is unchanged on the second run.
    - _Requirements: 4.2, 4.7, 4.9_
  - [x]* 7.5 Write property test for stored range round trip
    - **Property 8: Normalized ranges survive storage**
    - **Validates: Requirements 4.3**
  - [x]* 7.6 Write property test for matching
    - **Property 9: Advisory matching is complete and exact**
    - **Validates: Requirements 4.6, 4.8, 4.9**
  - [x]* 7.7 Write property test for OSV validation
    - **Property 10: OSV validation skips bad files and keeps good ones**
    - **Validates: Requirements 4.2, 4.7**
  - [x]* 7.8 Write property test for idempotent imports
    - **Property 4: Imports are idempotent**
    - **Validates: Requirements 1.5, 2.3, 4.9, 6.4**
  - [x]* 7.9 Write property test for replace semantics
    - **Property 5: Re-importing a changed lockfile equals a fresh import**
    - **Validates: Requirements 1.6**
  - [x] 7.10 Check seed coverage and write OSV notices
    - Import all seed lockfiles and the snapshot into a scratch store and assert at least 10 Advisories with an Exposure and at least 2 Advisories exposing 2 or more Services (Requirement 13.4, checked early at about hour 6). If short, add seed projects or older tags and refetch before moving on.
    - Add the OSV data source, CC-BY 4.0 for GitHub Advisory Database records, and attribution text to `THIRD_PARTY_NOTICES`; add a smoke test that greps for "OSV" and "CC-BY 4.0".
    - Verify: `uv run pytest tests/integration/test_seed_coverage.py -q` passes.
    - _Requirements: 4.10, 13.4_
  - [x] 7.11 Push `feat/osv-import` and open the PR
    - Verify: CI green; PR lists Requirements 4.1 to 4.3, 4.6 to 4.10.
    - _Requirements: 4.1, 4.2, 4.10_

- [x] 8. Implement exposure queries, search, and the REST API (2.75 h)
  - Branch: `feat/exposure-api`. Milestone: Requirements 7, 8, and 11 answered over HTTP with the error envelope.
  - [x] 8.1 Implement the application foundation
    - `app.py` with `create_app(settings)`, lifespan that starts `DbWorker` and closes it on shutdown, router auto-discovery of `api/routes_*.py` modules (so route tasks never edit `app.py`), `errors.py` handlers for the table in the design, `api/deps.py`, `api/models.py` with every Pydantic model from the design, `routes_health.py` (`/api/health`, `/api/stats` computed from the Store), and the `serve` CLI command with `--store`, `--read-only`, and default bind `127.0.0.1`.
    - Startup failures: missing or unreadable store exits 2 and prints the path and the reseed command; locked store exits 3.
    - Verify: `httpx` test client gets `/api/health` and `/api/stats`; a subprocess test starts `serve` on a missing path and sees exit status 2 and the reseed command in stderr.
    - _Requirements: 13.9, 14.2, 14.3, 14.4, 15.9, 18.7_
  - [x] 8.2 Implement the read queries in `db/repo.py` and `db/cypher.py`
    - Q-R2 `PATH_QUERIES` dictionary compiled once per integer depth 1 to 13 with the cycle filter, `all_paths`, Q-R3 `service_exposures`, Q-R4 package lookups, Q-R5 search statements, Q-R6 lists and counts, `list_advisories`, `list_services`, `get_service`, `get_advisory`.
    - Verify: a unit test asserts `PATH_QUERIES` has exactly the keys 1 to 13 and that no Cypher text is built from request values (grep-based check on `db/`).
    - _Requirements: 6.7, 7.2, 7.4, 7.8_
  - [x] 8.3 Implement `services/exposure.py` and the advisory and package routes
    - Pure transforms choose one row per service (minimum length, ties by path text), derive `scope` (`direct` when length is 1), and merge `paths=all` results with the shortest path de-duplicated. Routes: `GET /advisories`, `/advisories/{id}`, `/advisories/{id}/exposure`, `/packages/{ecosystem}/{name:path}/exposure`, with `max_depth` 1 to 12 (default 8), `max_paths_per_service` 1 to 20 (default 5), 404 codes, and 422 on out-of-range values.
    - Verify: API tests on a hand-built store return the expected services and paths, 404 `advisory_not_found`, and 422 on `max_depth=13`.
    - _Requirements: 7.1, 7.2, 7.3, 7.5, 7.6_
  - [x] 8.4 Implement the service routes and ordering
    - `services/service_view.py` sorts entries by `(severity rank, shortest path length, advisory id)`. Routes: `GET /services` (provenance and counts from Q-R6, exposure count from one Q-R3 call) and `GET /services/{name}/exposures` (404 `service_not_found`, empty list with 200 when no exposure).
    - Verify: API tests check ordering across two severities and equal lengths, 404, and the empty case.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_
  - [x] 8.5 Implement `services/search.py`, `repo.search`, and `GET /api/search`
    - Sanitize to tokens `[A-Za-z0-9._@/-]+`; empty token list returns 422 `validation_error`; run the advisory and package statements with the text as a parameter; merge by score descending then id; `limit` 1 to 50 (default 20); `q` 2 to 200 characters; map `ProgrammingError` to 422.
    - Verify: API tests with `"`, `(`, and a trailing `\` return 200 or 422; `q` of length 1 and 201 return 422.
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5_
  - [x] 8.6 Write integration tests for each query of Requirements 7, 8, and 11 (real Relate, no mocks)
    - A small hand-built graph with known answers, covering a cycle (terminates, acyclic paths), different resolutions of one package per service (no invented paths), `paths=all` bounds, scoped npm names with `/`, package exposure over several advisories, and the 503 `query_timeout` mapping. Required by Requirement 19.4.
    - Verify: `uv run pytest tests/integration -q` passes.
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.8, 8.1, 8.5, 11.1, 19.3, 19.4_
  - [x]* 8.7 Write property test for exposure against a graph-search oracle
    - **Property 11: Exposure equals a graph-search oracle**
    - **Validates: Requirements 7.1, 7.3, 8.1**
  - [x]* 8.8 Write property test for acyclic bounded paths
    - **Property 12: Returned paths are acyclic and within bounds**
    - **Validates: Requirements 7.2, 7.4, 7.8**
  - [x]* 8.9 Write property test for service view ordering
    - **Property 13: Service view ordering**
    - **Validates: Requirements 8.2**
  - [x]* 8.10 Write property test for search robustness
    - **Property 20: Search never fails with a server error and orders by score**
    - **Validates: Requirements 11.1, 11.2, 11.5**
  - [x] 8.11 Push `feat/exposure-api` and open the PR
    - Verify: CI green; PR lists Requirements 7.1 to 7.6, 7.8, 8.1 to 8.5, 11.1 to 11.5, 13.9, 14.2 to 14.4.
    - _Requirements: 7.1, 8.1, 11.1_

- [x] 9. Implement the fix planner and endpoint (1.0 h)
  - Branch: `feat/fix-planner`. Milestone: deterministic greedy plan over affected-package bumps with honest labels.
  - [x] 9.1 Implement `fixplan.py` (pure)
    - Atoms and pairs; target per affected version via `lowest_fixed_outside`; `unfixable` with reasons `no_fixed_version` and `no_compatible_target`; greedy loop choosing the maximum `(cleared, covered)` with ties by `(name, ecosystem, version)`; per-step `scope`, `removed_path`, `cleared_pairs`, `remaining_pairs`; canonical JSON (sorted keys, compact separators, no timestamp); the `disclaimer` text (no compatibility check, greedy and not provably minimal, covers only snapshot advisories).
    - Verify: a unit test on a hand-built example with a shared transitive package yields one step clearing both services.
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7_
  - [x] 9.2 Implement `routes_fixplan.py` and the repository wiring
    - `GET /api/fix-plan?service=&max_depth=` using Q-R3 atoms; 404 `service_not_found`; single-service mode; response serialized by the canonical function.
    - Verify: API test returns the same bytes on two calls and a 404 for an unknown service.
    - _Requirements: 9.1, 9.7, 9.8_
  - [x]* 9.3 Write property test for the greedy choice
    - **Property 14: Greedy choice is maximal with deterministic tie-break**
    - **Validates: Requirements 9.1**
  - [x]* 9.4 Write property test for the target version
    - **Property 15: Target version is the lowest fixed version outside every claimed range**
    - **Validates: Requirements 9.2**
  - [x]* 9.5 Write property test for plan accounting
    - **Property 16: Plan accounting**
    - **Validates: Requirements 9.4, 9.5**
  - [x]* 9.6 Write property test that the plan clears what it claims
    - **Property 17: Fix plan clears the advisories it claims**
    - **Validates: Requirements 9.1, 9.2, 9.3, 9.4**
  - [x]* 9.7 Write property test for determinism
    - **Property 18: Fix plan output is deterministic**
    - **Validates: Requirements 9.7**
  - [x]* 9.8 Write property test for single-service plans
    - **Property 19: A single-service plan equals the plan over that service's atoms**
    - **Validates: Requirements 9.8**
  - [x] 9.9 Write unit and integration tests for the planner and endpoint
    - Hand examples: shared transitive pin, direct upgrade, unfixable advisory with no fixed version, `no_compatible_target`, tie-break by name, disclaimer present, byte-identical repeat. Store-backed test through the HTTP route. Required by Requirement 19.2 and 19.4.
    - Verify: `uv run pytest -q` passes.
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.8, 19.2, 19.4_
  - [x] 9.10 Push `feat/fix-planner` and open the PR
    - Verify: CI green; PR lists Requirements 9.1 to 9.8.
    - _Requirements: 9.1, 9.7_

- [x] 10. Implement reseed tooling and build the Demo_Store (1.25 h)
  - Branch: `feat/demo-store`. Milestone: committed `data/demo.rl` rebuilt byte-for-byte equivalent by one command, offline.
  - [x] 10.1 Implement the `reset` and `reseed` CLI commands
    - `reset` deletes the store file and creates an initialized empty store. `reseed` runs `reset`, imports `data/osv/**/*.json` sorted by path, then `data/seeds/*` sorted by project name, using the fixed clock from `data/seeds/manifest.json` for `imported_at`, with no network access. Each seed Service is named from the manifest (for example `api-web`, `api-worker` when one project has two lockfiles).
    - Verify: `uv run python -m blast_radius reseed --store /tmp/x.rl` finishes in under 30 s and prints node and relationship counts.
    - _Requirements: 13.5, 13.6, 1.10_
  - [x] 10.2 Build and commit `data/demo.rl`
    - Run `reseed --store data/demo.rl`; check at least 2,000 PackageVersions, at least 10 Advisories with an Exposure, at least 2 Advisories exposing 2 or more Services, and file size well under the 100 MB GitHub limit. If a count is short, adjust the seed set (task 4.1 files) and repeat.
    - Verify: `relate info -d data/demo.rl` lists the labels and counts; `git ls-files data/demo.rl` shows the file tracked.
    - _Requirements: 13.1, 13.2, 13.4_
  - [x] 10.3 Write the Demo_Store integration tests
    - Reseed twice into two temp stores and compare canonical dumps and counts; run reseed with sockets disabled; assert the committed `data/demo.rl` meets the minimum counts; assert the p95 of the exposure call over the demo advisories is under 1 s and the fix plan p95 under 2 s (30 runs after 5 warm-ups); assert `serve` exits 2 on a missing store; check manifest sha256 and licenses.
    - Verify: `uv run pytest tests/integration/test_demo_store.py -q` passes.
    - _Requirements: 13.4, 13.5, 13.6, 13.7, 13.9, 7.7, 9.9_
  - [x] 10.4 Write `docs/judge-queries.md`
    - At least three Cypher queries a judge can run against `data/demo.rl` (services exposed to an advisory with the shortest path, packages shared by the most services, advisories by severity), each with the Relate command or Python snippet, and a note that `relate info -d data/demo.rl` works while the backend runs. A test executes each documented query against the Demo_Store.
    - Verify: `uv run pytest tests/integration/test_judge_queries.py -q` passes.
    - _Requirements: 13.8_
  - [x] 10.5 Push `feat/demo-store` and open the PR
    - Verify: CI green; PR lists Requirements 13.1 to 13.9 and states the demo store size.
    - _Requirements: 13.1, 13.7_

- [x] 11. Checkpoint - P0 backend complete
  - Ensure all tests pass, ask the user if questions arise. Confirm that every P0 backend requirement (1, 4, 6, 7, 8, 9, 11, 13, 14) has merged, and report the Demo_Store counts and measured p95 values.

- [x] 12. Implement the frontend core (3.0 h)
  - Branch: `feat/frontend-core`. Milestone: Demo_Mode UI with service list, search, graph, paths, inspect panel, and fix plan.
  - [x] 12.1 Scaffold the frontend and add the CI frontend job
    - `frontend/` with Vite, React 18, TypeScript, TanStack Query, `cytoscape`, `cytoscape-dagre`, ESLint, Vitest, Testing Library, fast-check, `package-lock.json` for Node 22, dev proxy to `/api`, `api/types.ts` mirroring the Pydantic models, and `api/client.ts`. Add the frontend job to `.github/workflows/ci.yml` (`npm ci`, `npm run lint`, `npm run build`, `npm run test -- --run`).
    - Verify: `npm ci && npm run lint && npm run build && npm run test -- --run` pass in `frontend/`.
    - _Requirements: 19.1, 19.7_
  - [x] 12.2 Implement the pure logic modules
    - `lib/buildElements.ts` (dedupe nodes by `ecosystem:name@version`, edges by endpoints and scope, text labels on all nodes), `lib/collapse.ts` (above 300 elements keep only the shortest path per service, `expand(service)`), `lib/paths.ts` (node and edge ids to highlight for a path or fix step).
    - Verify: modules compile under `tsc --noEmit` and are covered by task 12.3.
    - _Requirements: 15.2, 15.3, 15.7, 15.8_
  - [x] 12.3 Write Vitest unit tests for the pure modules
    - Examples for element de-duplication, collapse threshold at 300 and 301, path highlight sets, and a fix-step highlight. Required by Requirement 19.8.
    - Verify: `npm run test -- --run` passes.
    - _Requirements: 15.3, 15.7, 15.8, 19.8_
  - [x]* 12.4 Write property test for collapse
    - **Property 21: Frontend collapse keeps one shortest path per service above 300 elements**
    - **Validates: Requirements 15.7**
  - [x] 12.5 Implement the shell components
    - `StateViews` (loading, empty, error with `error.code`), `ServiceList`, `SearchBox`, `AdvisoryList`. Every count shown comes from `/api/stats` or the displayed response.
    - Verify: Testing Library tests render each state and the service list from a mocked fetch; the Service list renders within the 3 s target on the Demo_Store when checked manually with `curl -w %{time_total}` on `/api/services`.
    - _Requirements: 15.1, 15.6, 15.9, 15.10_
  - [x] 12.6 Implement `GraphView`, `graph/style.ts`, and `Legend`
    - Cytoscape canvas with the encoding table from the design (round rectangle Service, ellipse PackageVersion with red outline when affected, diamond Advisory, solid direct edges, dashed transitive edges), dagre layout, node labels, and a legend that maps shapes, colors, and edge styles.
    - Verify: a component test mounts `GraphView` with a fixture response and finds the expected node count; `npm run build` passes.
    - _Requirements: 15.2, 15.5, 15.7_
  - [x] 12.7 Implement `PathList` and `InspectPanel`
    - Selecting a path highlights its nodes and edges and fades the rest; selecting a node shows its label and properties, with provenance for Services and Advisories.
    - Verify: component tests select a path and a node and assert the highlight class set and the property list.
    - _Requirements: 15.3, 15.4_
  - [x] 12.8 Implement `FixPlanPanel` and the service exposure table
    - Fix plan steps list advisories cleared, services affected, scope, and removed paths, show the disclaimer, and highlight a step's paths on the graph when selected. The service view is a table ordered as the API returns it.
    - Verify: component tests render a fixture plan, select a step, and assert the highlighted ids.
    - _Requirements: 15.8, 8.2, 8.3_
  - [x] 12.9 Wire `App.tsx`, serve the bundle from FastAPI, and check the no-fake-metrics rule
    - Three-column layout (left list and search, centre graph and legend, right `Inspect`, `Paths`, `Fix plan` tabs). In `app.py` mount `frontend/dist` with `StaticFiles` and an `index.html` fallback when the directory exists. Add a test that greps `frontend/src` for numeric literals rendered in JSX outside the API data path.
    - Verify: `npm run build` then `uv run python -m blast_radius serve --store data/demo.rl` and `curl -s localhost:8000/ | grep -q '<div id="root"'` succeeds.
    - _Requirements: 15.1, 15.2, 15.9, 15.10_
  - [x] 12.10 Push `feat/frontend-core` and open the PR
    - Verify: CI green including the new frontend job; PR attaches a screenshot of the graph with a highlighted path.
    - _Requirements: 15.1, 15.2, 19.7_

- [x] 13. Implement security hardening, logging, upload route, and full CI (1.0 h)
  - Branch: `feat/security-ci`. Milestone: Requirement 18 and 19.7 verified in CI.
  - [x] 13.1 Implement the upload route, CORS, and loopback default
    - `POST /api/services/{name}/lockfile?format=npm|pip&filename=` with a raw body: `Content-Length` and streaming byte counter to 5 MiB (413 `file_too_large` before parsing), 403 `read_only` before parsing when started with `--read-only`, service name validated against `^[A-Za-z0-9._-]{1,64}$`, traversal fragments (`..`, leading `/`, `\`, NUL) rejected with 422, content type `application/octet-stream` required, import through `import_lockfile`. CORS allow-list from `BR_CORS_ORIGINS` with the two default origins. Filename values are display-only.
    - Verify: API tests for 413, 403, 422 on a bad name and on `filename=../x`, and a CORS preflight denied for an unlisted origin.
    - _Requirements: 1.8, 18.1, 18.2, 18.3, 18.7_
  - [x] 13.2 Implement `logging_setup.py` and response hygiene
    - JSON log lines with timestamp, level, event name, and request id (middleware assigns the id), a control-character stripper for every user-supplied logged value, and handlers that never include stack traces, file content, or absolute paths outside the data directory in responses.
    - Verify: a test captures one log line and parses it as JSON with the four fields; an error response body contains none of `Traceback`, `File "`, or the upload body.
    - _Requirements: 18.4, 18.5, 18.6_
  - [x]* 13.3 Write property test for service name validation
    - **Property 23: Service name validation accepts exactly the specified pattern**
    - **Validates: Requirements 17.4**
  - [x]* 13.4 Write property test for path traversal
    - **Property 24: Path-traversal inputs never reach the file system**
    - **Validates: Requirements 18.1, 18.2**
  - [x]* 13.5 Write property test for log sanitization
    - **Property 25: Log sanitization removes control characters and keeps everything else**
    - **Validates: Requirements 18.6**
  - [x] 13.6 Add the injection lint test, secret scan, and complete CI
    - A test that fails if any file under `db/` passes an f-string, `%`, `.format`, or `+` built string to `execute` (except the `PATH_QUERIES` constants). Add a secret scan step (gitleaks action) and a check that no `.env` or key material is tracked. Confirm `ci.yml` runs backend lint, backend tests, frontend lint, frontend build, and Vitest on push and pull_request and fails on any failure.
    - Verify: `uv run pytest tests/unit/test_no_cypher_concat.py -q` passes; a deliberate local break (reverted) makes it fail; the CI run shows all five steps.
    - _Requirements: 6.7, 18.8, 19.7_
  - [x] 13.7 Write API unit tests for boundary values and error shape
    - Boundaries: `max_depth` 0, 1, 12, 13; `limit` 0, 1, 50, 51; `q` length 1, 2, 200, 201; error envelope shape for every code in the design; `read_only` 403; the `/health` response.
    - Verify: `uv run pytest tests/unit -q` passes.
    - _Requirements: 7.6, 11.4, 17.4, 18.5, 19.2_
  - [x] 13.8 Push `feat/security-ci` and open the PR
    - Verify: CI green with the secret scan step; PR lists Requirements 1.8, 18.1 to 18.8, 19.7.
    - _Requirements: 18.1, 19.7_

- [x] 14. Write documentation and the README (0.75 h)
  - Branch: `docs/readme-and-docs`. Milestone: a judge can read, run, and verify every claim.
  - [x] 14.1 Generate `docs/data-model.md`
    - `backend/scripts/gen_data_model.py` renders every label, relationship type, property, and constraint from `db/schema.py` constants and the design tables, and appends the `relate info` output of `data/demo.rl`.
    - Verify: `uv run python scripts/gen_data_model.py` rewrites the file without diff on a second run.
    - _Requirements: 6.8_
  - [x] 14.2 Write `docs/architecture.md`
    - Single writer, thread affinity, the `DbWorker` and Repository_Layer design, findings F1 to F11 in short form, the `via` edge decision, and the approved deviations.
    - Verify: the file mentions "single writer", "DbWorker", and "thread".
    - _Requirements: 14.6_
  - [x] 14.3 Complete `README.md`
    - Follow the hackathon template: Store mode (single `.rl` file) and why, what the graph models, where data lives, setup from a clean Fedora checkout to a running Demo_Mode UI in at most 6 commands with `uv` and Node 22, the statement that no LLM and no paid API is required, the Relate capabilities used with file and function for each (Cypher, uniqueness constraints, full-text search, variable-length paths, single-file persistence), a Limitations section (greedy and not provably minimal, no version-range compatibility check, only snapshot advisories, parent upgrades not inferred), a claims-to-requirement-or-test table, links to `docs/`, and a placeholder line for the demo video link.
    - Verify: a test counts the setup commands in the README code block (at most 6) and checks the required headings.
    - _Requirements: 21.2, 21.3, 21.4, 21.8, 21.9, 21.11_
  - [x] 14.4 Write `docs/ai-disclosure.md` and finalize `THIRD_PARTY_NOTICES`
    - Name each AI tool used and the parts of the project it assisted (ask the user for the tool list if it is not known from the session). List every third-party library, dataset, and seed lockfile source with its license, using the manifests.
    - Verify: a smoke test checks that each dependency in `uv.lock` direct dependencies and `frontend/package.json` appears in `THIRD_PARTY_NOTICES`, and that every seed in `data/seeds/manifest.json` is listed.
    - _Requirements: 21.5, 21.6_
  - [x] 14.5 Write documentation smoke tests
    - Check that `docs/data-model.md` lists every label and relationship type, the README has all required sections, `LICENSE` is MIT, and `THIRD_PARTY_NOTICES` mentions OSV and CC-BY 4.0.
    - Verify: `uv run pytest tests/integration/test_docs.py -q` passes.
    - _Requirements: 6.8, 21.2, 21.6, 21.7_
  - [x] 14.6 Push `docs/readme-and-docs` and open the PR
    - Verify: CI green; PR lists Requirements 6.8, 14.6, 21.2 to 21.9, 21.11.
    - _Requirements: 21.2, 21.11_

- [x] 15. Prepare the demo script and the submission package (0.75 h)
  - Branch: `chore/submission`. Milestone: everything needed to submit, checked by a script.
  - [x] 15.1 Write `docs/demo-script.md`
    - A timed script of at most 2 minutes: 0:00 to 0:15 problem and Demo_Mode load (no import), 0:15 to 0:50 search a real advisory id from the Demo_Store and show an exposure path with several services, 0:50 to 1:25 select a path and the inspect panel with provenance, 1:25 to 1:50 Fix plan panel with a step that clears several services and the disclaimer, 1:50 to 2:00 one `relate info -d data/demo.rl` or judge-query shot and the closing line. Include the exact commands, the advisory ids and service names taken from the committed Demo_Store, the narration text, and a re-record checklist.
    - Verify: a test extracts the advisory ids named in the script and checks each exists in `data/demo.rl` and exposes at least one Service.
    - _Requirements: 21.10_
  - [x] 15.2 Write `docs/submission.md` and `scripts/check_submission.py`
    - Checklist mapped to the Devpost fields and to the Hackathon_Rules (https://relate.devpost.com/rules); deadline 2026-12-12 07:30 IST. The script verifies required files (`README.md`, `LICENSE`, `THIRD_PARTY_NOTICES`, `docs/ai-disclosure.md`, `docs/data-model.md`, `data/seeds/manifest.json`, `data/demo.rl`), `demo.rl` under 100 MB, no secrets, first commit date, and, when `gh` is available, public visibility and both topics; and that the README contains a demo video URL once one is added.
    - Verify: `uv run python scripts/check_submission.py` exits 0 except for the video link, which is reported as pending until the user records and links the video.
    - _Requirements: 21.1, 21.2, 21.5, 21.6, 21.7, 21.10_
  - [x] 15.3 Write the clean-checkout verification script
    - `scripts/verify_clean_checkout.sh` clones the repository into a temp directory, runs the README setup commands, runs `reseed` with network access disabled where the platform supports it (`unshare -n` fallback to a documented skip), compares the dump with the committed store, runs the backend and frontend test suites, starts `serve` and fetches `/api/services` and `/`.
    - Verify: the script exits 0 on a clean clone of the PR branch.
    - _Requirements: 13.6, 13.7, 21.3_
  - [x] 15.4 Push `chore/submission`, merge, and tag the release
    - Open the PR, wait for green CI, squash-merge, then `git tag v1.0.0 && git push origin v1.0.0`. After the user records the demo video from `docs/demo-script.md` and supplies the URL, add it to the README in a small `docs:` follow-up PR and rerun `check_submission.py`.
    - Verify: `gh release view v1.0.0` or `git ls-remote --tags origin` shows the tag; `check_submission.py` passes.
    - _Requirements: 21.1, 21.10_

- [x] 16. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise. Confirm the Definition of Done in `requirements.md`: full pytest and Vitest suites green locally and in GitHub Actions on `main`, reseed twice gives identical dumps, the Demo_Store answers the documented judge queries, and the repository is public with both topics. Remind the user that the video recording and Devpost form submission are manual steps.

## Notes

- Tasks marked with `*` are optional property tests and can be skipped for a faster MVP. Tests required by the requirements are not marked optional: the 60 evaluator cases (19.6), the SIGKILL and integration tests (19.3 to 19.5), the Vitest tests (19.8), the planner and query tests (19.2, 19.4), and the Demo_Store tests.
- Each property test carries the comment `# Feature: core-product, Property N: <property text>` (TypeScript uses `//`) and runs with at least 100 examples.
- Store-backed properties use `relate.connect(":memory:")` through a real `DbWorker`. File-backed behavior is covered by integration tests in `tmp_path`.
- If the hour-3 gate (task 4.3) fails the threshold, apply the documented fallback before task 6; this may cost up to 0.5 h that is taken from the frontend buffer.
- Cut order if time runs short: Properties with `*` first, then the structure of `docs/judge-queries.md` extras, then non-essential frontend polish. P0 requirements are never cut.
- Not scheduled: Requirements 2, 3, 5, 10, 12, 16, 17, 20 and Properties 22, 27, 28.
- The POST lockfile route (task 13.1) is built in the P0 window because Requirements 1.8 and 18 depend on it. The import page in the UI (Requirement 17) remains P1.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3"] },
    { "id": 2, "tasks": ["1.4"] },
    { "id": 3, "tasks": ["1.5"] },
    { "id": 4, "tasks": ["2.1"] },
    { "id": 5, "tasks": ["2.2"] },
    { "id": 6, "tasks": ["2.3"] },
    { "id": 7, "tasks": ["2.4", "2.5"] },
    { "id": 8, "tasks": ["2.6"] },
    { "id": 9, "tasks": ["3.1"] },
    { "id": 10, "tasks": ["3.2", "3.3"] },
    { "id": 11, "tasks": ["3.4", "3.5"] },
    { "id": 12, "tasks": ["3.6", "3.7"] },
    { "id": 13, "tasks": ["3.8"] },
    { "id": 14, "tasks": ["4.1", "4.2"] },
    { "id": 15, "tasks": ["4.3"] },
    { "id": 16, "tasks": ["4.4"] },
    { "id": 17, "tasks": ["5"] },
    { "id": 18, "tasks": ["6.1", "6.2"] },
    { "id": 19, "tasks": ["6.3"] },
    { "id": 20, "tasks": ["6.4", "6.5", "6.6"] },
    { "id": 21, "tasks": ["6.7"] },
    { "id": 22, "tasks": ["7.1", "7.2"] },
    { "id": 23, "tasks": ["7.3"] },
    { "id": 24, "tasks": ["7.4"] },
    { "id": 25, "tasks": ["7.5", "7.6", "7.7", "7.8", "7.9", "7.10"] },
    { "id": 26, "tasks": ["7.11"] },
    { "id": 27, "tasks": ["8.1", "8.2"] },
    { "id": 28, "tasks": ["8.3", "8.4", "8.5"] },
    { "id": 29, "tasks": ["8.6", "8.7", "8.8", "8.9", "8.10"] },
    { "id": 30, "tasks": ["8.11"] },
    { "id": 31, "tasks": ["9.1"] },
    { "id": 32, "tasks": ["9.2", "9.3", "9.4", "9.5", "9.6", "9.7", "9.8"] },
    { "id": 33, "tasks": ["9.9"] },
    { "id": 34, "tasks": ["9.10"] },
    { "id": 35, "tasks": ["10.1"] },
    { "id": 36, "tasks": ["10.2"] },
    { "id": 37, "tasks": ["10.3", "10.4"] },
    { "id": 38, "tasks": ["10.5"] },
    { "id": 39, "tasks": ["11"] },
    { "id": 40, "tasks": ["12.1"] },
    { "id": 41, "tasks": ["12.2", "12.5"] },
    { "id": 42, "tasks": ["12.3", "12.4", "12.6", "12.7", "12.8"] },
    { "id": 43, "tasks": ["12.9"] },
    { "id": 44, "tasks": ["12.10"] },
    { "id": 45, "tasks": ["13.1"] },
    { "id": 46, "tasks": ["13.2"] },
    { "id": 47, "tasks": ["13.3", "13.4", "13.5", "13.6", "13.7"] },
    { "id": 48, "tasks": ["13.8"] },
    { "id": 49, "tasks": ["14.1", "14.2", "14.4"] },
    { "id": 50, "tasks": ["14.3"] },
    { "id": 51, "tasks": ["14.5"] },
    { "id": 52, "tasks": ["14.6"] },
    { "id": 53, "tasks": ["15.1", "15.2", "15.3"] },
    { "id": 54, "tasks": ["15.4"] },
    { "id": 55, "tasks": ["16"] }
  ]
}
```

## Post-P0 work (after task 16)

- [x] 17. Implement the P1/P2 requirements
  - [x] 17.1 Cargo.lock, uv.lock and poetry.lock parsers in `ingest/toml_locks.py`, wired into the pipeline, upload route and UI
    - _Requirements: 2.1, 2.2, 2.3, 3.1, 3.2_
  - [x] 17.2 crates.io advisories: zola v0.12.0 seed, `fetch_osv.py --only crates.io` keeps existing records, store rebuilt
    - _Requirements: 5.1, 5.2_
  - [x] 17.3 `GET /api/shared-exposure` and the Shared exposure view
    - _Requirements: 10.1, 10.2, 10.3, 10.4_
  - [x] 17.4 `GET /api/compare` and the Compare services view
    - _Requirements: 12.1, 12.2, 12.3_
  - [x] 17.5 Property tests for Properties 2, 6, 16, 17, 18, 23
- [x] 18. Finish the remaining P1 work
  - [x] 18.1 Requirement 16: severity/ecosystem/scope filters, text labels for colour, keyboard node list, contrast test, 360 px check
  - [x] 18.2 Requirement 17.2: import result shows versions created, advisory matches and sha256
  - [x] 18.3 Requirement 20: `backend/scripts/benchmark.py` and `docs/benchmark.md`, reproducibility test
  - [x] 18.4 Remaining property tests (Properties 1, 3 to 5, 7 to 15, 19 to 22, 26 to 28); Property 5 found orphan Package nodes after a lockfile replace, fixed with Q-I6b

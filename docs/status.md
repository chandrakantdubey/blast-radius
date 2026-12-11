# Project status

Last updated 2026-12-11 (IST, late evening), release `v1.1.0`.

## Done and verified

| Area | Evidence |
|---|---|
| Relate integration (embedded, single file, one writer thread) | `tests/integration/test_store_durability.py` (constraints, locking, read-only, `kill -9`) |
| Lockfile import (npm v2/v3, pinned requirements.txt), idempotent | `test_import_lockfile.py`, `test_npm_lock.py`, `test_pip_requirements.py` |
| OSV import and SemVer / PEP 440 matching | `test_import_advisory.py`, `test_evaluator_cases.py` (101 spec-derived cases) |
| Exposure paths, service view, search, fix plan API | `test_exposure_*`, `test_service_routes.py`, `test_search_api.py`, `test_fixplan_api.py` |
| Demo store, offline reproducible reseed | `test_demo_store.py`; `scripts/verify_clean_checkout.sh` (dumps identical, run with network disabled) |
| Latency targets on the demo store (exposure p95 < 1 s, fix plan p95 < 2 s) | `test_demo_store.py` |
| Cargo.lock, uv.lock, poetry.lock import; crates.io advisories (zola seed) | `test_toml_locks.py`, `test_overlap_api.py` |
| Shared exposure and two-service comparison (API and UI) | `test_overlap_api.py`, Vitest, Playwright |
| Property tests for Properties 2, 6, 16, 17, 18, 23, 24, 25 | `tests/property/test_properties.py`, `tests/unit/test_security.py` |
| UI: search, graph, path highlight, inspect, service table, fix plan, import, shared, compare | Vitest (20), Playwright (2) on a copy of `data/demo.rl` |
| Security controls | `tests/unit/test_security.py`, gitleaks in CI |
| Docs match the store | `tests/integration/test_docs.py`, `test_judge_queries.py` |
| Submission checks | `backend/scripts/check_submission.py` (all pass; video pending) |

Totals: backend 348 tests, frontend 20 unit and component tests, 2 end-to-end tests.
CI runs backend, frontend, e2e and secret scan on every push and pull request.

## Remaining (needs the author)

- Record the 2-minute demo video from [demo-script.md](demo-script.md), upload it publicly or
  unlisted, and add the link to the README "Demo video" section.
- Submit on Devpost before 2026-12-12 07:30 IST using [submission.md](submission.md).

## Not done (out of scope for the deadline)

- Remaining optional property tests (Properties 1, 3 to 5, 7 to 15, 19 to 22) are covered by
  example-based tests instead. Properties 22, 27 and 28 have no task.
- Requirement 20 benchmark beyond the hour-3 gate and the demo-store latency test.

## Known limitations

See the README "Limitations" section: greedy fix plan without version-range compatibility checks,
snapshot-only advisories, installed-version exposure (not reachability), no authentication.

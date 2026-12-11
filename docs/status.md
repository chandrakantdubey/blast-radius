# Project status

Last updated 2026-12-12 (IST, early morning), release `v1.3.0`. Live demo: <https://13.232.35.33.sslip.io>.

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
| Property tests for all 28 design properties | `backend/tests/property/`, `tests/unit/test_security.py`, `frontend/src/lib/properties.test.ts` |
| Filters, keyboard use, contrast, 360 px layout (Req 16) | Playwright, `contrast.test.ts` |
| Benchmark (Req 20) | `backend/scripts/benchmark.py`, [benchmark.md](benchmark.md), `test_benchmark.py` |
| UI: search, graph, path highlight, inspect, service table, fix plan, import, shared, compare | Vitest (24), Playwright (6) on a copy of `data/demo.rl` |
| Security controls | `tests/unit/test_security.py`, gitleaks in CI |
| Docs match the store | `tests/integration/test_docs.py`, `test_judge_queries.py` |
| Submission checks | `backend/scripts/check_submission.py` (all pass; video pending) |

Totals: backend 368 tests, frontend 24 unit, component and property tests, 6 end-to-end tests.
CI runs backend, frontend, e2e and secret scan on every push and pull request.

## Remaining (needs the author)

- Done: video on YouTube (https://www.youtube.com/watch?v=1A-RNhI3bAE); submitted on Devpost
  (https://devpost.com/software/blast-radius-on-relate).
- Submit on Devpost before 2026-12-12 07:30 IST using [submission.md](submission.md).

## Not done

Every requirement in `.kiro/specs/core-product/requirements.md` (P0, P1, P2) is implemented.
Property 5 found a real bug (orphan `Package` nodes after a lockfile replace), now fixed.

## Known limitations

See the README "Limitations" section: greedy fix plan without version-range compatibility checks,
snapshot-only advisories, installed-version exposure (not reachability), no authentication.

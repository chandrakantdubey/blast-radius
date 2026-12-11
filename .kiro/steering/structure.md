---
inclusion: always
---

# Repository structure

```
backend/
  pyproject.toml, uv.lock
  src/blast_radius/
    __main__.py  config.py  logging_setup.py  errors.py  app.py
    api/        # deps, models, routes_* (health, services, advisories, packages, fixplan, search, shared, compare)
    db/         # worker.py, repo.py, cypher.py, schema.py, dump.py
    ingest/     # npm_lock, pip_requirements, cargo_lock (P1), poetry_uv_lock (P2), osv, matcher, pipeline, models
    versions/   # semver.py, pep440.py, ranges.py
    fixplan.py  # pure greedy planner
    services/   # exposure.py, search.py
    bench.py
  tests/{unit,integration,property}/
frontend/
  src/{main.tsx, App.tsx, api/, lib/, graph/, components/}
  tests/        # Vitest
  e2e/          # Playwright (P1)
data/
  demo.rl  seeds/<project>/  seeds/manifest.json  osv/<ecosystem>/<id>.json  osv/manifest.json
docs/           # data-model, architecture, ai-disclosure, benchmark
.github/workflows/ci.yml
README.md  LICENSE  THIRD_PARTY_NOTICES
```

## Module boundaries

- Only `db/` imports `relate`.
- `api/` never imports `relate`; it goes through the repository.
- `versions/`, `fixplan.py`, `ingest/` parsers, and `services/` are pure: no database imports, no I/O. This keeps them suitable for property tests.
- `ingest/pipeline.py` is the only place that combines parsers with the repository.
- Every Cypher string is a module constant in `db/cypher.py`.
- Frontend `lib/` holds pure logic (`buildElements`, `collapse`, `filters`, `paths`) tested with Vitest and fast-check.

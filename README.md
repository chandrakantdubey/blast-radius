# Blast Radius

When a vulnerability is published in a package, Blast Radius shows which of your services
install it, the exact dependency path from each service to the vulnerable version, and the
smallest set of upgrades that clears the most exposure across all services. The answers come
from Cypher on an embedded [Relate](https://relatedb.ai) graph. It needs no LLM and no paid API.

![Tracing GHSA-c6wh-w8c3-cv3g (glob) through three services, with one path highlighted](docs/images/advisory-trace.png)

![Fix step 21: one brace-expansion pin removes paths in three services](docs/images/fix-plan.png)

![Shared exposure: advisories ordered by how many services they reach](docs/images/shared-exposure.png)

**Live demo (read-only):** <https://13.232.35.33.sslip.io>. **Video:** <https://www.youtube.com/watch?v=1A-RNhI3bAE>. **Devpost:** <https://devpost.com/software/blast-radius-on-relate>. It serves the committed `data/demo.rl`
from an EC2 t3.micro in ap-south-1; imports are disabled there. Everything also runs locally with
the four commands under [Setup and run](#setup-and-run).

## Use case

A team with several services gets a new advisory such as "glob 7.x: ignore pattern bypass". The
first questions are:

1. **Are we exposed, and where?** Which services install an affected version, directly or deep
   in the tree?
2. **How does it get in?** Which dependency chain pulls it in, so we know whose code to change?
3. **What do we fix first?** Which upgrade clears the most advisories across the most services?
4. **What is systemic?** Which advisories reach many services at once, and how much do two
   services' dependency trees overlap?

Scanners usually answer the first question with a flat list per repository. The second and third
questions are graph questions: transitive paths, versions shared across services, and fixes that
cover many paths at once. That is the part Blast Radius is built for.

**Intended users:** engineers, platform teams and security teams who own more than one service,
and anyone who needs to explain *why* a service is exposed.

### Which relationships matter

`Service -USES_VERSION-> PackageVersion -DEPENDS_ON*-> PackageVersion <-AFFECTS- Advisory`.
A path from a service to an affected version is the exposure and its explanation. A package version
reached from several services is shared exposure, and one upgrade there removes several paths.

## How it uses Relate

- **Mode: single file** (`data/demo.rl`, about 8.2 MB).
- **Why this mode:** the whole graph is one file you can commit, copy, inspect with
  `relate info -d data/demo.rl`, and open read-only for a demo. Nothing has to run except the app.
  An in-memory store would lose the graph on exit, and a directory store adds many files without a
  benefit for one writer.
- **What the graph models:** 6 real services in three ecosystems (unmodified npm, PyPI and Cargo
  lockfiles from public projects), 3,200 installed package versions, 2,310 packages and 934 real OSV
  advisories: 6,450 nodes and 13,648 relationships. See [docs/data-model.md](docs/data-model.md).
- **Embedded, in process:** the `relate-db` Python package runs inside the FastAPI process. There
  is no database server.

| Relate capability | Where it is used |
|---|---|
| Cypher with parameters only | every statement in `backend/src/blast_radius/db/cypher.py`; an AST test rejects string-built Cypher (`tests/unit/test_security.py`) |
| Uniqueness constraints and MERGE (idempotent imports) | `SCHEMA_DDL` in `db/cypher.py`, `Repository.import_lockfile` / `import_advisory` in `db/repo.py` |
| `shortestPath` with a relationship predicate | `EXPOSURE_FOR_ADVISORY` and `SERVICE_EXPOSURES` (Q-R1, Q-R3) in `db/cypher.py` |
| Service-scoped edge scans for reachability (comparison) | `SERVICE_EDGES` (Q-R7) in `db/cypher.py`, `services/overlap.py` |
| Bounded variable-length paths with a cycle filter | `PATH_QUERIES` (Q-R2) in `db/cypher.py`, `Repository.all_paths` |
| Full-text index and `SEARCH` with BM25 score | `advisory_ft`, `package_ft`, `SEARCH_ADVISORIES` / `SEARCH_PACKAGES`, `Repository.search` |
| Transactions with rollback | `DbWorker` in `db/worker.py` (one transaction per import) |
| Statement timeouts | `DbWorker` (5 s reads, 120 s writes) mapped to HTTP 503 |
| Single-file persistence, crash recovery, read-only open | `data/demo.rl`; `serve --read-only`; `kill -9` test in `tests/integration/test_store_durability.py` |
| `relate` CLI for inspection | [docs/judge-queries.md](docs/judge-queries.md), checked by `tests/integration/test_judge_queries.py` |

## Setup and run

Prerequisites: Linux or macOS, [uv](https://docs.astral.sh/uv/) (it installs Python 3.12),
Node.js 22 with npm, and git. Tested on Fedora (x86-64, 8 GB RAM, no GPU).

```bash
git clone https://github.com/chandrakantdubey/blast-radius.git && cd blast-radius
cd backend && uv sync --frozen && cd ..
cd frontend && npm ci && npm run build && cd ..
cd backend && uv run python -m blast_radius serve --store ../data/demo.rl --read-only
```

Open <http://127.0.0.1:8000>. The demo store is already loaded, so no import step is needed.

**A first result:** click **Shared exposure** to see the advisories that reach several services.
Then type `glob` in the search box, press Enter and pick `GHSA-c6wh-w8c3-cv3g`. The
graph shows the three services it reaches. Open **Paths** and click a path to highlight it. Then
open **Fix plan** and click a step to see which paths that upgrade removes. Click a service on the
left for its exposures, most severe first.

`--read-only` leaves the committed file unchanged (imports return 403). To import your own
lockfiles, serve a copy instead, then use **Import a lockfile** under the service list, or the API:

```bash
cp ../data/demo.rl /tmp/mine.rl
uv run python -m blast_radius serve --store /tmp/mine.rl
curl -X POST -H 'Content-Type: application/octet-stream' --data-binary @package-lock.json \
  "http://127.0.0.1:8000/api/services/my-api/lockfile?format=npm&filename=package-lock.json"
```

`format` is `npm` (`package-lock.json` v2/v3), `pip` (pinned `requirements.txt`), `uv` (`uv.lock`),
`poetry` (`poetry.lock`) or `cargo` (`Cargo.lock`). The new
service appears in the service list.

### Rebuild the store from source data

```bash
cd backend
uv run python -m blast_radius reseed --store ../data/demo.rl   # offline, under 15 s
```

`reseed` imports the OSV snapshot and the seed lockfiles with a fixed timestamp. Two rebuilds give
the same canonical dump (tested). `reset --store <file>` creates an empty, initialized store.

### Deployment

The live demo runs on one Ubuntu EC2 instance: `deploy/ec2/setup.sh` installs uv and Caddy, clones
a tagged release, installs the locked backend dependencies, copies the UI built elsewhere, and
starts a hardened systemd unit (`deploy/ec2/blast-radius.service`) that serves the store
read-only on `127.0.0.1:8000`. Caddy (`deploy/ec2/Caddyfile`) terminates HTTPS with a Let's
Encrypt certificate for the `sslip.io` host name and adds HSTS, CSP and frame headers. The store
is never written, so no volume or backup is needed. Redeploy with:

```bash
(cd frontend && npm run build)
scp -r frontend/dist ubuntu@<host>:/tmp/blast-radius-dist && scp deploy/ec2/setup.sh ubuntu@<host>:/tmp/
ssh ubuntu@<host> 'BR_HOST=<ip>.sslip.io BR_REF=main bash /tmp/setup.sh'
```

Then check it: `PW_BASE_URL=https://<ip>.sslip.io npx playwright test` in `frontend/`.

### Configuration

Optional environment variables are listed in [.env.example](.env.example): `BR_STORE`,
`BR_CORS_ORIGINS`, `BR_READ_ONLY`, `BR_LOG_LEVEL`, `BR_STATIC_DIR`. No keys or secrets are needed.

## Where the data lives

| Path | What it is |
|---|---|
| `data/demo.rl` | The persistent Relate store (single file). Open it with `relate info -d data/demo.rl` or the queries in [docs/judge-queries.md](docs/judge-queries.md). Stop the server first; Relate allows one writer per store. |
| `data/osv/` | 934 OSV advisory records (npm, PyPI and crates.io), fetched from `api.osv.dev` on 2026-12-11 for the exact versions in the seeds. Provenance and sha256 per file in `data/osv/manifest.json`. |
| `data/seeds/` | 6 unmodified lockfiles from public projects (OWASP NodeGoat, Mozilla pdf.js, Apache CouchDB Fauxton, PyPI Warehouse, DefectDojo, zola) with commit sha, license and sha256 in `data/seeds/manifest.json`. |

All data is real public data. The services are open-source projects at older releases, chosen
so the demo has exposure to show. These are historical snapshots, not the projects' current state.

## API

| Method and path | Returns |
|---|---|
| `GET /api/advisories/{id}/exposure?paths=shortest\|all&max_depth=1..12&max_paths_per_service=1..20` | Exposed services, shortest path each (plus extra paths), fixed versions |
| `GET /api/packages/{ecosystem}/{name}/exposure` | The same for every advisory on a package |
| `GET /api/services`, `GET /api/services/{name}/exposures` | Services with provenance; one service's exposures ordered by severity, path length, advisory |
| `GET /api/fix-plan[?service=]` | Greedy upgrade plan with per-step services, removed paths and cleared advisories |
| `GET /api/search?q=&limit=1..50` | Full-text hits over advisories and packages |
| `GET /api/shared-exposure?min_services=1..` | Advisories ordered by how many services they reach, with each service's affected version |
| `GET /api/compare?a=&b=` | Package versions reachable from both, only the first, only the second; Jaccard similarity |
| `POST /api/services/{name}/lockfile?format=npm\|pip\|uv\|poetry\|cargo` | Import or replace a service's lockfile (raw body, at most 5 MiB) |
| `GET /api/health`, `GET /api/stats` | Version, store name, read-only flag; node and relationship counts |

Errors always have the shape `{"error": {"code", "message", "details"}}`.

## Architecture

One process: FastAPI serves the API and the built React UI. All database access goes through
`Repository` (`db/repo.py`), which hands jobs to one `DbWorker` thread that owns the Relate
connection, because Relate allows one writer per store and binds a connection to its thread.
Details and the Relate findings that shaped the design: [docs/architecture.md](docs/architecture.md).

Frontend: React 18, TypeScript, Vite, TanStack Query, Cytoscape.js with the dagre layout. Graphs
above 300 elements collapse to the shortest path per service; the full list stays in **Paths**.
Severity, ecosystem and scope filters narrow the graph, path list, service table and shared view.
Every control works from the keyboard, nodes are listed in **Inspect** for keyboard selection,
node labels carry the severity and "affected" in text, and text contrast is at least 4.5:1.

## Performance

Measured on the development laptop (Intel Core i5-10210U, 8 logical CPUs, 7.6 GiB RAM, Fedora,
Python 3.12, relate-db 1.6.0):

- [docs/benchmark.md](docs/benchmark.md) (`backend/scripts/benchmark.py`): the exposure query for the
  20 advisories with the most exposure rows, 5 warm-up and 30 measured runs each, on the full demo
  store: median p50 12.0 ms, worst p95 29.9 ms.

- Exposure query on the largest seed lockfile (pdf.js, 1,331 versions, depth 9): p95 0.111 s
  ([docs/benchmark-gate.md](docs/benchmark-gate.md), `backend/scripts/gate_exposure.py`).
- On the full demo store, `tests/integration/test_demo_store.py` asserts exposure p95 under 1 s and
  fix plan p95 under 2 s over 30 runs. The slowest advisory (`GHSA-c6wh-w8c3-cv3g`, 15 rows) takes
  about 0.02 s after an `EXISTS` pre-filter; it took 3.1 s without it.
- `reseed` of the full store: 6 to 12 s.

## Testing

```bash
cd backend && uv run ruff check && uv run pytest -q          # 368 tests incl. property tests, real Relate, about 2 min
cd frontend && npm run lint && npm run test -- --run         # Vitest unit and component tests
cd frontend && npm run build && npx playwright test          # 6 end-to-end tests on a copy of data/demo.rl
```

CI (`.github/workflows/ci.yml`) runs all of these, plus a gitleaks secret scan, on every push and
pull request. Integration tests use the real Relate engine; nothing mocks the database.

## Security

- Bound to `127.0.0.1` by default. There is **no authentication**: do not expose it on a network.
- All Cypher is constant text with `$parameters`. Depth bounds select one of 13 prebuilt statements.
- Uploads: 5 MiB cap checked before parsing, `application/octet-stream` only, service names match
  `^[A-Za-z0-9._-]{1,64}$`, and file names are display-only and reject `..`, `/`, `\` and NUL.
- `--read-only` rejects writes with 403 before they reach the database.
- CORS allow-list from `BR_CORS_ORIGINS`. JSON logs with request ids and control characters
  stripped. Error responses never contain stack traces, paths or uploaded content.
- Lockfiles and OSV records are parsed as data and never executed.

## Limitations

- The fix plan is **greedy and not provably minimal**. It bumps the affected package itself, as a
  direct upgrade or a pin/override for transitive packages. It does **not** check that the target
  version satisfies the ranges your manifests declare, and it does not infer which parent upgrade
  would drop a vulnerable child.
- Only advisories in the committed OSV snapshot are known. Nothing is fetched at run time.
- Exposure means "the affected version is installed". It does not check whether vulnerable code is
  reachable or called.
- `poetry.lock` does not record which packages the project asks for, so for Poetry services the
  roots of the dependency graph stand in for the direct dependencies.
- Yarn and pnpm lockfiles, `go.sum` and Maven are not supported.
- One writer per store: stop the server before opening `data/demo.rl` writable with another tool.

## Demo video

Demo video (1:52, captions burned in): <https://www.youtube.com/watch?v=1A-RNhI3bAE>
(MP4 download: <https://github.com/chandrakantdubey/blast-radius/releases/download/v1.3.0/blast-radius-demo.mp4>)
(captions file: [captions.srt](https://github.com/chandrakantdubey/blast-radius/releases/download/v1.3.0/captions.srt)).
Script and scene list: [docs/demo-script.md](docs/demo-script.md). The video is generated from this
repository ([docs/video/](docs/video/README.md)): Playwright records the live demo, Amazon Polly
reads the narration, ffmpeg assembles it.

## Claims and verification

| Claim | Verified by |
|---|---|
| Exposure paths follow only the service's own lockfile edges | `tests/integration/test_exposure_query.py`, `test_exposure_semantics.py` |
| Cycles terminate; paths are acyclic and bounded | `tests/integration/test_read_queries.py`, `test_exposure_semantics.py` |
| Imports are idempotent; a changed lockfile replaces only that service | `tests/integration/test_import_lockfile.py`, `test_import_advisory.py` |
| Version ranges follow SemVer 2.0.0 and PEP 440 | `tests/unit/test_evaluator_cases.py` (101 spec-derived cases), `test_ranges.py` |
| Fix plan output is deterministic and clears what it claims | `tests/unit/test_fixplan.py`, `tests/integration/test_fixplan_api.py` |
| The store survives `kill -9`; a second writer is refused | `tests/integration/test_store_durability.py` |
| `reseed` is offline and reproducible; demo store sizes and latency targets | `tests/integration/test_demo_store.py` |
| Judge queries in the docs return the recorded output | `tests/integration/test_judge_queries.py` |
| The UI workflow, including a lockfile import, works end to end on the demo store | `frontend/e2e/smoke.spec.ts` |
| Upload limits, traversal checks, CORS, error hygiene | `tests/unit/test_security.py` |
| Properties 1 to 28 of the design (Hypothesis, fast-check) | `backend/tests/property/`, `frontend/src/lib/properties.test.ts` |
| Keyboard use, no horizontal scroll at 360 and 1920 px, filters, contrast | `frontend/e2e/smoke.spec.ts`, `frontend/src/lib/contrast.test.ts` |
| Cargo.lock, uv.lock, poetry.lock parsing; shared exposure; comparison | `tests/unit/test_toml_locks.py`, `tests/integration/test_overlap_api.py` |

## Documentation

- [docs/data-model.md](docs/data-model.md): labels, relationships, constraints, counts
- [docs/architecture.md](docs/architecture.md): process model, Relate findings, decisions
- [docs/judge-queries.md](docs/judge-queries.md): Cypher to run against the store yourself
- [docs/benchmark-gate.md](docs/benchmark-gate.md): the early performance gate
- [docs/ai-disclosure.md](docs/ai-disclosure.md): AI tools used during development
- [docs/demo-script.md](docs/demo-script.md), [docs/submission.md](docs/submission.md), [docs/status.md](docs/status.md)
- `.kiro/specs/core-product/`: requirements, design and task plan this was built from

## License

MIT, see [LICENSE](LICENSE). Third-party libraries, the OSV data (CC-BY 4.0 for GitHub and PyPI
advisories) and seed lockfiles: [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES). Relate is Apache-2.0
and a Neo4j project; this project is not endorsed by Neo4j.

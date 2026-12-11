# Demo script (2 minutes)

Everything shown is the running app on the committed store. All ids and names below exist in
`data/demo.rl` (checked by `backend/tests/integration/test_docs.py`).

## Before recording

```bash
cd backend && uv run python -m blast_radius serve --store ../data/demo.rl --read-only
```

Browser at <http://127.0.0.1:8000>, window about 1440×900, zoom 100%. Second terminal open in the
repository root. Stop the server before the final shot if you run `relate` queries that open the
store; `relate info` works while it runs.

## Script

| Time | On screen | Say |
|---|---|---|
| 0:00–0:15 | The app as loaded: six services (npm, PyPI, Cargo) on the left with exposure counts. Click **Shared exposure**: advisories ordered by how many services they reach. | "A new advisory lands. You own six services in three languages. Which ones are exposed, how does the package get in, and what do you fix first? Blast Radius answers that from one Relate graph file: real lockfiles, 934 real OSV advisories, loaded already. Here are the advisories that hit three services at once." |
| 0:15–0:50 | Type `glob`, Enter, pick **GHSA-c6wh-w8c3-cv3g**. The graph shows `couchdb-fauxton`, `nodegoat` and `pdfjs` reaching `glob@7.1.7` / `glob@7.1.3` / `glob@7.2.0`. | "This glob advisory reaches three services, none of which list glob directly. Each line is a dependency path Relate found with a shortest-path query that only follows that service's own lockfile edges." |
| 0:50–1:25 | Open **Paths**, click the first `couchdb-fauxton` path (`couchdb-fauxton → grunt@1.5.3 → glob@7.1.7`); the rest fades. Click the `glob@7.1.7` node, then the service node: **Inspect** shows properties and the lockfile sha256 and import time. | "Click a path and it lights up: grunt pulls in glob. Every node carries provenance, here the exact lockfile hash, so the answer can be checked." |
| 1:25–1:50 | Click **defectdojo** on the left: the exposure table, most severe first. Open **Fix plan**, click **Shared exposure** again (so the plan covers all services) and scroll to step **21, brace-expansion 1.1.11 → 1.1.21**; click it. The graph shows the paths in `couchdb-fauxton`, `nodegoat` and `pdfjs` that this pin removes. Point at the disclaimer. | "The fix plan is greedy across all services. One pin of brace-expansion clears eight advisories in three services, and the graph shows exactly which paths it removes. It says plainly that it doesn't check version compatibility." |
| 1:50–2:00 | Terminal: `relate info -d data/demo.rl` (nodes, relationships, constraints). | "It's all one Relate file in the repo. Clone, run four commands, and you get this graph. No LLM, no API keys." |

## Re-record checklist

- [ ] Server started with `--read-only` on `data/demo.rl`; `git status` shows the file unchanged.
- [ ] Search for `glob` returns `GHSA-c6wh-w8c3-cv3g` and it shows three services.
- [ ] Fix plan step 21 is brace-expansion 1.1.11 → 1.1.21 and lists three services.
- [ ] No terminal shows tokens, home directory secrets or unrelated tabs.
- [ ] Video is at most 2:00, public or unlisted, and plays without a login.
- [ ] Link added to the README "Demo video" section and to Devpost.

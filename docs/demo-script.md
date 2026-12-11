# Demo video script (1:52)

The video is generated from this repository, so it shows the real app and can be rebuilt:
narration from `docs/video/scenes.json`, infographics from `docs/video/slides.html`, and the live
demo recorded with Playwright against the deployed read-only copy at
<https://13.232.35.33.sslip.io>. See [video/README.md](video/README.md) for the pipeline.

All ids, names and numbers below come from `data/demo.rl` (checked by
`backend/tests/integration/test_docs.py`): advisory GHSA-23c5-xmqv-rm74 (minimatch) reaches
couchdb-fauxton, nodegoat and pdfjs; fix step 21 pins brace-expansion 1.1.11 → 1.1.21.

| Time | On screen | Narration (also the burned-in captions) |
|---|---|---|
| 0:00.0–0:13.3 | Title infographic: the three questions | A vulnerability lands in a package you depend on. Three questions matter. Which of your services install it? How does it get in? And what should you upgrade first? Blast Radius answers all three from one Relate graph. |
| 0:13.3–0:32.6 | Infographic: graph model and real store counts | We load real lockfiles from six open-source services, in npm, PyPI and Cargo, plus 934 real OSV advisories, into a single Relate file. Services point to the versions they install, versions to their dependencies, and advisories to the versions they affect. |
| 0:32.6–0:38.2 | Live app: overview with store counts and data-driven starting points | The app opens on that store. These starting points are computed from the graph itself. |
| 0:38.2–0:54.1 | Open the most shared advisory (minimatch, 3 services); callout explains the Cypher; select the couchdb-fauxton path | Take this minimatch advisory. It reaches three services, and none of them lists minimatch directly. Each line is a shortest path that Relate finds over that service's own lockfile edges. Select one, and it lights up: grunt pulls in minimatch. |
| 0:54.1–1:01.2 | Inspect tab: pick couchdb-fauxton from the node list; provenance (sha256, import time) | Every node carries provenance, like the exact lockfile hash and import time, so each answer can be checked. |
| 1:01.2–1:09.7 | Shared exposure ranking; filter to CRITICAL and npm | Shared exposure ranks advisories by how many services they reach. Filters narrow it to critical npm issues, instantly. |
| 1:09.7–1:22.4 | Upgrade with the widest reach: fix step 21, brace-expansion 1.1.11 → 1.1.21, paths in 3 services; point at the disclaimer | The fix plan works across every service. One pin of brace-expansion clears eight advisories in three services, and the graph shows exactly which paths it removes. It also says plainly what it does not check. |
| 1:22.4–1:42.5 | Infographic: Relate capabilities, the real Q-R1 Cypher, benchmark numbers | Relate makes this practical. It is an embedded Cypher graph inside the Python process, with constraints for idempotent imports, shortest paths, cycle-safe traversals, and full-text search, all in one file you can open with the relate CLI. A typical exposure query takes about twelve milliseconds on a laptop. |
| 1:42.5–1:52.3 | Closing card: repository and live demo URLs | No LLM, and no API keys. Clone the repository and run four commands, or open the live demo. This is Blast Radius. |

Voice: Amazon Polly generative voice "Matthew" (synthetic). Captions: burned in, and
`captions.srt` for upload. No music or third-party footage.

## Re-record checklist

- [ ] The live demo answers `/api/health` and shows 6 services.
- [ ] `python docs/video/make_audio.py` (only re-synthesizes missing clips), then
      `NODE_PATH=frontend/node_modules node docs/video/record.cjs`, then `python docs/video/build_video.py`.
- [ ] Watch the result: no scene overruns its narration (record.cjs warns), captions stay readable.
- [ ] Video is at most 2:00, uploaded public or unlisted, plays without a login.
- [ ] Link added to the README "Demo video" section and to Devpost.

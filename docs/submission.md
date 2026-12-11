# Submission package

Deadline: **Friday 11 December 2026, 6:00 PM PST = Saturday 12 December 2026, 7:30 AM IST**
(official rules: <https://relate.devpost.com/rules>, Section 1).

Run `uv run python scripts/check_submission.py` from `backend/` before submitting.

## Devpost fields

**Project name:** Blast Radius

**Tagline:** Which services a vulnerable package reaches, by which path, and what to upgrade first.

**Short description:** Blast Radius loads your services' lockfiles and real OSV advisories into one
Relate graph file. Pick an advisory and see every exposed service with the exact dependency path;
pick a fix step and see which paths that upgrade removes across all services. Deterministic Cypher,
no LLM, no API keys.

**Repository:** <https://github.com/chandrakantdubey/blast-radius> (public, topics `relate`,
`relate-neo4j-hackathon`)

**Demo:** live read-only demo at <https://13.232.35.33.sslip.io>, video link (to be added), and a local run in four commands (README).

### Inspiration

Every time a widely used package gets an advisory, the same scramble starts: grep each repo,
read lockfiles, work out which dependency pulls the package in, and argue about what to bump.
Those are graph questions, and an embedded graph database that lives in one file makes it cheap to
answer them locally without standing up infrastructure.

### What it does

- Imports npm `package-lock.json` (v2/v3), pinned `requirements.txt`, `uv.lock`, `poetry.lock` and `Cargo.lock` as services, and OSV
  advisories with their affected ranges, matched to installed versions by a SemVer / PEP 440
  evaluator.
- For an advisory or a package: every exposed service, its shortest dependency path, and up to 20
  alternative acyclic paths, with fixed versions.
- For a service: its exposures ordered by severity, then path length.
- A greedy fix plan across services: each step names the upgrade or pin, the services and paths it
  removes, and the advisories it clears, with an honest disclaimer.
- Shared exposure: advisories ordered by how many services they reach, with the affected version in each.
- Compare two services: shared and unique package versions and their Jaccard similarity.
- Full-text search over advisories and packages.
- Import your own lockfile from the UI or the API; it joins the same graph immediately.
- A UI where the graph is the explanation: highlight a path, inspect any node's provenance, or
  click a fix step to see the paths it removes.

### How we built it

Python 3.12, FastAPI and the `relate-db` 1.6.0 package embedded in process; React, TypeScript, Vite
and Cytoscape.js for the UI. One `DbWorker` thread owns the Relate connection because Relate allows
one writer per store and binds connections to threads. All Cypher is constant, parameterized text.
We built it spec-first in Kiro (requirements, design, tasks), with one GitHub issue and pull request
per task group and CI on every PR.

### Why Relate matters here

The core answers are graph traversals: `shortestPath` from each service to each affected version,
restricted to that service's own edges; bounded, cycle-safe variable-length paths; shared
`PackageVersion` nodes that make cross-service exposure a single node; and a full-text index for
search. Relate runs these in process from an 8.2 MB file that ships in the repository, opens
read-only for the demo, and survives `kill -9`. Judges get the whole graph with the clone.

### Challenges

- Composite-key MERGE slowed down sharply with store size; a derived single `key` made imports
  about 100× faster.
- Variable-length paths can revisit nodes in cyclic npm graphs; every path query filters repeats.
- Two lockfiles can resolve the same version to different children, so shared edges would invent
  paths. Edges carry `via` (the owning service).
- The first exposure query took 3.1 s for one advisory; an `EXISTS` pre-filter took it to 0.02 s.

### Accomplishments

- Real data end to end: 6 public lockfiles in three ecosystems and 934 OSV records, reproducible offline.
- 368 backend tests on the real engine, including property tests for all 28 design properties; Vitest; six Playwright tests;, and a Playwright run of the judge workflow in CI.

### What we learned

Measure the embedded engine early. The plan changed several times after timing real queries, and
the docs record which facts came from which experiment.

### What's next

Yarn and pnpm lockfiles; parent-upgrade suggestions from registry metadata; reachability analysis of vulnerable code.

### Built with

relate (embedded, CLI), Cypher, Python, FastAPI, Pydantic, uvicorn, React, TypeScript, Vite,
TanStack Query, Cytoscape.js, dagre, pytest, Hypothesis, Vitest, Playwright, GitHub Actions, OSV.

### Relate capabilities, third-party tools and AI tools used

- Relate: embedded Python client, single-file store, Cypher, uniqueness constraints, MERGE,
  `shortestPath`, variable-length paths, full-text index and `SEARCH`, transactions, statement
  timeouts, read-only open, `relate info` and `relate query` CLI.
- Third-party: listed with licenses in `THIRD_PARTY_NOTICES`.
- AI: Kiro IDE agent (Claude models via Kiro's Auto selection) for most code, tests and docs;
  ChatGPT for the initial brief. Details: `docs/ai-disclosure.md`. The app uses no AI at runtime.

## Compliance checklist

| Rule | Source | Status |
|---|---|---|
| Project started on or after 2026-11-11 | Rules §1, §3 | First commit 2026-12-11 (`check_submission.py`) |
| New, original work; third-party material licensed | Rules §3 | `THIRD_PARTY_NOTICES`, manifests with licenses |
| Meaningful use of Relate | Rules §3 | Embedded Python client is the only database |
| Public GitHub repo tagged `relate` (plus `relate-neo4j-hackathon`) | Rules §3, §4 | Checked by `check_submission.py` via `gh` |
| Open-source license | Rules §3 (encouraged) | MIT |
| AI use described | Rules §3 | `docs/ai-disclosure.md` |
| Title, description, setup instructions | Rules §4 | README, this file |
| Demo video up to 2 minutes, no login | Rules §4 | Pending: record from `docs/demo-script.md` |
| Statement of Relate capabilities, third-party and AI tools | Rules §4 | Section above |
| No paid service or key needed | Rules §4 | No LLM or paid API is used |
| Persistent Relate store judges can inspect | Contest page checklist | `data/demo.rl` |
| README says which store mode and why | Contest page README template | README "How it uses Relate" |
| Relate logo and mascot not modified; no implied endorsement | Rules §8 | Neither is used; README states no endorsement |

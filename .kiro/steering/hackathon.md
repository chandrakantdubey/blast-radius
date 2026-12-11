---
inclusion: always
---
# Hackathon constraints (Relate by Neo4j Hackathon)

Authoritative source: <https://relate.devpost.com/rules>. When marketing pages differ, the rules win.

- Deadline: 2026-12-11 18:00 PST = 2026-12-12 07:30 IST. Judging criteria: Relate and connected
  context 30, functionality 25, usefulness 20, documentation and reproducibility 15, creativity 10.
- The repository stays public with the GitHub topic `relate` (also `relate-neo4j-hackathon`)
  through the winner announcement on 2026-12-17.
- A persistent Relate store judges can inspect is committed: `data/demo.rl`. Rebuild it only with
  `reseed`, and keep `docs/data-model.md` and `docs/judge-queries.md` in sync with it.
- The README must state the store mode and why, what the graph models, setup, and where data lives.
- Disclose AI use in `docs/ai-disclosure.md` and third-party material in `THIRD_PARTY_NOTICES`.
- No paid services or API keys. Judges must be able to run everything offline after install.
- Every claim in the docs is backed by a command or test in the repository. Do not quote numbers
  that were not measured.
- Do not modify the Relate logo or mascot or imply endorsement by Neo4j.
- Run `backend/scripts/check_submission.py` before any submission-related change is merged.

# AI-assisted development disclosure

The hackathon rules allow AI coding tools and ask entrants to describe significant use. This is
that description.

## Tools

| Tool | Used for |
|---|---|
| Kiro IDE agent (Kiro's "Auto" model selection, which routes to Anthropic Claude models) | Research of the rules and Relate docs, the Relate validation experiments, the spec (`.kiro/specs/core-product/`), steering files, most of the backend and frontend code, tests, CI, and these documents. Work was done task by task with one GitHub issue and pull request per task group. |
| Amazon Polly (generative voice "Matthew") | The synthetic narration voice in the demo video. The script was written for this project; see `docs/video/scenes.json`. |
| ChatGPT (OpenAI) | Drafting the initial project brief that was given to Kiro. It wrote no code in this repository. |

The application itself uses **no** AI model at runtime. There is no LLM call, no embedding, and no
API key. Every exposure, path and fix-plan step is computed by Cypher queries on the Relate store
and by deterministic Python code.

## What a human decided and checked

- The product direction (chosen from three researched candidates), the scope, and the five
  deviations from the first requirements.
- Approval of every remote GitHub operation (repository creation, visibility, topics).
- Review of the running application and of the demo.

## How AI output was checked

- Relate API usage was tested against the installed `relate-db 1.6.0` before it was used in code.
  Several first designs were wrong and were changed after measurement (see `docs/architecture.md`).
- Every feature has automated tests that use the real Relate engine (no mocks of the database).
- Version-range test cases (`tests/unit/test_evaluator_cases.py`) were derived from the SemVer 2.0.0
  and PEP 440 specifications rather than from the implementation's output.
- Numbers in the documentation (store size, counts, timings) come from commands that were run; the
  scripts that produce them are in the repository.

## Data

No AI-generated data is presented as real. The advisories are unmodified OSV records and the
lockfiles are unmodified files from public repositories, with provenance in
`data/osv/manifest.json` and `data/seeds/manifest.json`. Test fixtures under `backend/tests/` are
hand-written and synthetic.

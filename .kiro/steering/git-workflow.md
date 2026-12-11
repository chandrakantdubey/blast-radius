---
inclusion: always
---

# Git and test workflow

## Branches and pull requests

- Each top-level task group in `tasks.md` has one feature branch named in the group (for example `chore/bootstrap`, `feat/db-worker`, `feat/ingest-lockfiles`, `docs/readme-and-docs`). Create it from an up-to-date `main` before the group's first sub-task.
- Each group ends with a sub-task that pushes the branch and opens one pull request with `gh pr create`. The PR body lists the requirements covered and the verification commands run.
- CI must be green before merge. Merge with squash into `main`, then delete the branch.
- After the first commit on `main`, nothing is committed directly to `main`.

## Commits

Conventional Commits: `feat:`, `fix:`, `test:`, `docs:`, `chore:`, `ci:`. Commit messages are short and describe the change.

## Tests

- Run `uv run ruff check && uv run pytest -q` in `backend/`, and the Vitest suite in `frontend/`, before opening a PR.
- Property tests use Hypothesis (Python) or fast-check (TypeScript) with at least 100 examples (`max_examples=100`, `numRuns: 100`).
- Each property test has exactly one property and carries a comment: `# Feature: core-product, Property N: <property text>` (TypeScript: `// Feature: core-product, Property N: ...`). Optionally add `**Validates: Requirements X.Y**`.
- Tests do not mock the database. Integration tests use `relate.connect(":memory:")` through the `DbWorker`.

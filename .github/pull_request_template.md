## Summary

<!-- What changes and why. -->

## Requirements covered

<!-- List requirement numbers from .kiro/specs/core-product/requirements.md. -->

- [ ] Requirements: 

## Verification

<!-- Commands run and their result. -->

- [ ] `cd backend && uv sync --frozen`
- [ ] `cd backend && uv run ruff check`
- [ ] `cd backend && uv run pytest -q`
- [ ] Property tests carry a `# Feature: core-product, Property N: ...` comment
- [ ] Frontend checks (once the frontend exists): `npm ci`, `npm run lint`, `npm run build`, `npm run test -- --run`

## Checklist

- [ ] Commit messages follow Conventional Commits
- [ ] No secrets, no scratch `.rl` files committed
- [ ] Docs and `THIRD_PARTY_NOTICES` updated if dependencies or data changed
- [ ] CI is green

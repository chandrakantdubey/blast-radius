---
inclusion: always
---

# Product: Blast Radius

Blast Radius answers three questions for a team that owns several services: which services are exposed to a published advisory, through which transitive dependency path, and which smallest set of version bumps clears the most exposure.

## Users

Engineers and security leads who own several services and need to triage a published advisory (OSV) against their lockfiles.

## Constraints

- No LLM and no paid API is needed to build, run, or demo the product. AI features are out of scope for P0 and P1.
- All graph reads and writes are Cypher on Relate (`relate-db` 1.6.0). No NetworkX, SQLite, or other substitute graph engine.
- The product works offline at runtime. Advisories come from committed OSV snapshots under `data/osv/`.
- Build window is about 16 hours. Deadline is 2026-12-12 07:30 IST.
- Target environment: Fedora Linux, 8 GB RAM, no GPU, Python 3.12 via uv, Node 22.

## Priority legend

- P0: essential. The submission is not viable without it.
- P1: competitive. Built after all P0 items pass.
- P2: optional. Built only if time remains.

P0 formats: npm `package-lock.json` (v2, v3) and pinned `requirements.txt`. P0 advisory ecosystems: npm and PyPI. P1 and P2 requirements (2, 3, 5, 10, 12, 16, 17, 20) start only after task 16.

## Approved deviations from requirements.md

1. The fix plan bumps the affected PackageVersion itself (the node with an `AFFECTS` edge). Each step carries `scope: direct | transitive`. Upgrading a parent package is out of scope and is stated in the plan disclaimer.
2. `DEPENDS_ON` and `USES_VERSION` edges carry a `via` property holding the owning Service name.
3. One lockfile per Service name. An npm lockfile and a `requirements.txt` in one repo become two Services.
4. Severity comes from `database_specific.severity` of the OSV record. No CVSS is computed. Missing values become `UNKNOWN`.
5. In npm `packages`, the root entry `""` and `link: true` entries create no PackageVersion nodes. The root entry supplies the direct dependency list.

Source of truth: `.kiro/specs/core-product/requirements.md` and `design.md`.

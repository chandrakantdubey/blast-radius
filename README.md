# Blast Radius

Dependency blast-radius analysis on a Relate graph: given a security advisory, see which services are exposed, through which dependency paths, and what to bump to fix it. Requires no LLM and no paid API.

> Skeleton. Sections below are filled in by task 14 (documentation and README).

## Store mode

TODO: single `.rl` file Store and the reason for choosing it.

## What the graph models

TODO: node labels, relationship types, link to `docs/data-model.md`.

## Setup

TODO: clean Fedora checkout to a running Demo_Mode UI in at most 6 commands, using `uv` and Node 22.

## Where data lives

TODO: `data/demo.rl`, `data/osv/`, `data/seeds/`.

## Relate capabilities used

TODO: Cypher queries, uniqueness constraints, full-text search, variable-length paths, persistence in a single file, each with file and function.

## Limitations

TODO: the Fix_Plan is greedy and not provably minimal, does not check version-range compatibility, and covers only advisories in the OSV snapshot.

## Demo video

TODO: link to the demo video (2 minutes or less).

## Claims and verification

TODO: map each product claim to the requirement or test that verifies it.

## License

MIT, see [LICENSE](LICENSE). Third-party notices: [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES).

# Judge queries

Three Cypher queries to run against the demo store `data/demo.rl` with the
[Relate](https://relate.dev) CLI. Always pass `--read-only` and work on a copy
if the backend is running (`cp -r data/demo.rl /tmp/demo.rl`, then use
`-d /tmp/demo.rl`). `relate info -d data/demo.rl` also works while the backend
is running, because it reads store metadata without opening the database.

The output blocks below were captured by running each command. The test
`backend/tests/integration/test_judge_queries.py` reruns every command against a
copy of the store and compares the output.

## 1. Services exposed to an advisory, with the shortest path

Every service that reaches a version affected by `GHSA-c6wh-w8c3-cv3g`, with
the hop count of the shortest dependency path.

```bash
relate query -d data/demo.rl --read-only --markdown --param id=GHSA-c6wh-w8c3-cv3g 'MATCH (a:Advisory {id:$id})-[:AFFECTS]->(v:PackageVersion) MATCH (s:Service) MATCH p = shortestPath((s)-[:USES_VERSION|DEPENDS_ON*1..13]->(v)) RETURN s.name AS service, v.key AS version, length(p) AS hops ORDER BY hops, service LIMIT 5'
```

```text
| service           | version           | hops |
|-------------------|-------------------|------|
| "couchdb-fauxton" | "npm:glob@7.2.3"  | 2    |
| "couchdb-fauxton" | "npm:glob@7.1.7"  | 2    |
| "nodegoat"        | "npm:glob@7.1.3"  | 2    |
| "nodegoat"        | "npm:glob@7.0.6"  | 2    |
| "nodegoat"        | "npm:glob@3.2.11" | 2    |
```

## 2. Packages shared by the most services

```bash
relate query -d data/demo.rl --read-only --markdown 'MATCH (s:Service)-[:USES_VERSION|DEPENDS_ON*1..13]->(:PackageVersion)-[:RESOLVES_TO]->(p:Package) RETURN p.key AS package, count(DISTINCT s) AS services ORDER BY services DESC, package LIMIT 5'
```

```text
| package           | services |
|-------------------|----------|
| "npm:@types/node" | 3        |
| "npm:abbrev"      | 3        |
| "npm:ajv"         | 3        |
| "npm:ansi-align"  | 3        |
| "npm:ansi-regex"  | 3        |
```

## 3. Advisories by severity

```bash
relate query -d data/demo.rl --read-only --markdown 'MATCH (a:Advisory) RETURN a.severity AS severity, count(*) AS advisories ORDER BY advisories DESC'
```

```text
| severity   | advisories |
|------------|------------|
| "HIGH"     | 315        |
| "MEDIUM"   | 209        |
| "UNKNOWN"  | 199        |
| "LOW"      | 48         |
| "CRITICAL" | 41         |
```

## Store metadata

```bash
relate info -d data/demo.rl
```

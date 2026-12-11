"""Every Cypher statement used by the backend, as module constants.

Values are always bound parameters; no statement is built from request data.
"""

# --- Schema DDL (idempotent). Order matters: key constraints first (F3). ---
SCHEMA_DDL: tuple[str, ...] = (
    "CREATE CONSTRAINT service_name IF NOT EXISTS FOR (n:Service) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT advisory_id IF NOT EXISTS FOR (n:Advisory) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT package_key IF NOT EXISTS FOR (n:Package) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT pv_key IF NOT EXISTS FOR (n:PackageVersion) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT package_eco_name IF NOT EXISTS FOR (n:Package) "
    "REQUIRE (n.ecosystem, n.name) IS UNIQUE",
    "CREATE CONSTRAINT pv_eco_name_ver IF NOT EXISTS FOR (n:PackageVersion) "
    "REQUIRE (n.ecosystem, n.name, n.version) IS UNIQUE",
    "CREATE FULLTEXT INDEX advisory_ft IF NOT EXISTS FOR (n:Advisory) ON EACH [n.summary, n.id]",
    "CREATE FULLTEXT INDEX package_ft IF NOT EXISTS FOR (n:Package) ON EACH [n.name]",
)

# --- Canonical dump (no internal ids). Rows are rendered to sorted JSON lines. ---
DUMP_QUERIES: tuple[tuple[str, str], ...] = (
    (
        "Service",
        "MATCH (n:Service) RETURN n.name AS k, n.format AS a, n.ecosystem AS b, "
        "n.source_file AS c, n.sha256 AS d, n.imported_at AS e, n.pv_count AS f, "
        "n.direct_count AS g ORDER BY k",
    ),
    (
        "Package",
        "MATCH (n:Package) RETURN n.key AS k, n.ecosystem AS a, n.name AS b ORDER BY k",
    ),
    (
        "PackageVersion",
        "MATCH (n:PackageVersion) RETURN n.key AS k, n.version AS a ORDER BY k",
    ),
    (
        "Advisory",
        "MATCH (n:Advisory) RETURN n.id AS k, n.summary AS a, n.severity AS b, "
        "n.published AS c, n.modified AS d, n.sha256 AS e, n.imported_at AS f, "
        "n.aliases AS g ORDER BY k",
    ),
    (
        "REL",
        "MATCH (x)-[r]->(y) RETURN type(r) AS t, coalesce(x.key, x.name, x.id) AS f, "
        "coalesce(y.key, y.name, y.id) AS g, r.via AS via, r.scope AS scope, "
        "r.dev AS dev, r.fixed AS fixed, r.versions AS versions, r.ranges AS ranges "
        "ORDER BY t, f, g, via",
    ),
)

# --- Store counts and maintenance (Q-R6) ---
COUNT_NODES = (
    "MATCH (n) WHERE n:Service OR n:Package OR n:PackageVersion OR n:Advisory "
    "RETURN labels(n)[0] AS label, count(*) AS c ORDER BY label"
)
COUNT_RELATIONSHIPS = "MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS c ORDER BY t"
RESET_STORE = "MATCH (n) DETACH DELETE n"

# --- Lockfile import (Q-I1 to Q-I6). Run in one write transaction. ---
SERVICE_PROVENANCE = (
    "MATCH (s:Service {name:$svc}) "
    "RETURN s.sha256 AS sha256, s.format AS format, s.pv_count AS pv_count, "
    "s.direct_count AS direct_count"
)
DELETE_DEPENDS_ON = "MATCH ()-[r:DEPENDS_ON {via:$svc}]->() DELETE r"  # Q-I1
DELETE_USES_VERSION = "MATCH (:Service {name:$svc})-[r:USES_VERSION]->() DELETE r"  # Q-I1
UPSERT_SERVICE = (  # Q-I2
    "MERGE (s:Service {name:$svc}) "
    "SET s.format=$fmt, s.ecosystem=$eco, s.source_file=$file, s.sha256=$sha, "
    "s.imported_at=$ts, s.pv_count=$pv_count, s.direct_count=$direct_count"
)
EXISTING_PV_KEYS = "MATCH (v:PackageVersion) WHERE v.key IN $keys RETURN v.key AS key"
UPSERT_PACKAGE_VERSIONS = (  # Q-I3
    "UNWIND $rows AS r "
    "MERGE (p:Package {key:r.pkey}) SET p.ecosystem=r.eco, p.name=r.name "
    "MERGE (v:PackageVersion {key:r.vkey}) SET v.ecosystem=r.eco, v.name=r.name, v.version=r.ver "
    "MERGE (v)-[:RESOLVES_TO]->(p)"
)
UPSERT_DIRECT = (  # Q-I4
    "UNWIND $rows AS r "
    "MATCH (s:Service {name:$svc}) "
    "MATCH (v:PackageVersion {key:r.vkey}) "
    "MERGE (s)-[e:USES_VERSION {via:$svc}]->(v) SET e.scope='direct', e.dev=r.dev"
)
UPSERT_EDGES = (  # Q-I5
    "UNWIND $rows AS r "
    "MATCH (a:PackageVersion {key:r.from_key}) "
    "MATCH (b:PackageVersion {key:r.to_key}) "
    "MERGE (a)-[e:DEPENDS_ON {via:$svc}]->(b) SET e.scope='transitive'"
)
DELETE_ORPHAN_PVS = (  # Q-I6
    "MATCH (v:PackageVersion) WHERE NOT (v)<-[:USES_VERSION|DEPENDS_ON]-() DETACH DELETE v"
)
DELETE_ORPHAN_PACKAGES = (  # Q-I6b (found by Property 5): drop Packages a replaced lockfile left
    "MATCH (p:Package) WHERE NOT (p)<-[:RESOLVES_TO|AFFECTS]-() DETACH DELETE p"
)

# --- Advisory import and matching (Q-I7, Q-I8) ---
ADVISORIES_FOR_PACKAGES = (  # Q-I7
    "UNWIND $pkeys AS k "
    "MATCH (a:Advisory)-[e:AFFECTS]->(p:Package {key:k}) "
    "RETURN a.id AS id, p.key AS pkey, p.ecosystem AS eco, p.name AS name, "
    "e.ranges AS ranges, e.versions AS versions"
)
UPSERT_ADVISORY = (  # Q-I8.1
    "MERGE (a:Advisory {id:$id}) "
    "SET a.summary=$summary, a.severity=$severity, a.published=$published, "
    "a.modified=$modified, a.aliases=$aliases, a.source_file=$file, a.sha256=$sha, "
    "a.imported_at=$ts"
)
DELETE_ADVISORY_AFFECTS = "MATCH (a:Advisory {id:$id})-[r:AFFECTS]->() DELETE r"  # Q-I8.2
UPSERT_ADVISORY_PACKAGES = (  # Q-I8.3
    "UNWIND $rows AS r "
    "MATCH (a:Advisory {id:$id}) "
    "MERGE (p:Package {key:r.pkey}) SET p.ecosystem=r.eco, p.name=r.name "
    "MERGE (a)-[e:AFFECTS]->(p) SET e.ranges=r.ranges, e.versions=r.versions, e.fixed=r.fixed"
)
INSTALLED_VERSIONS = (  # Q-I8a
    "MATCH (p:Package {key:$pkey})<-[:RESOLVES_TO]-(v:PackageVersion) RETURN v.version AS version"
)
LINK_AFFECTED_VERSIONS = (  # Q-I8b, one advisory per row so lockfile import can batch
    "UNWIND $rows AS r "
    "MATCH (a:Advisory {id:r.id}), (v:PackageVersion {key:r.vkey}) "
    "MERGE (a)-[:AFFECTS]->(v)"
)

# --- Benchmark gate helper (test advisory, not part of the product import path) ---
UPSERT_GATE_ADVISORY = (
    "MERGE (a:Advisory {id:$id}) SET a.summary=$summary, a.severity='UNKNOWN' "
    "WITH a UNWIND $keys AS k "
    "MATCH (v:PackageVersion {key:k}) "
    "MERGE (a)-[:AFFECTS]->(v)"
)

# --- Read queries ---
EXPOSURE_FOR_ADVISORY = (  # Q-R1: shortest path per (service, affected version); F6, F7.
    # The EXISTS pre-filter skips services that never reach v (3.1 s -> 0.02 s on demo.rl).
    "MATCH (a:Advisory {id:$id})-[:AFFECTS]->(v:PackageVersion) "
    "MATCH (s:Service) "
    "WHERE EXISTS { MATCH ()-[r0:USES_VERSION|DEPENDS_ON]->(v) WHERE r0.via = s.name } "
    "MATCH p = shortestPath((s)-[:USES_VERSION|DEPENDS_ON*1..13]->(v)) "
    "WHERE all(r IN relationships(p) WHERE r.via = s.name) AND length(p) <= $maxlen "
    "RETURN s.name AS service, v.key AS vkey, v.ecosystem AS eco, v.name AS name, "
    "v.version AS version, length(p) AS len, "
    "[n IN nodes(p) | {label: labels(n)[0], name: n.name, version: n.version, "
    "ecosystem: n.ecosystem}] AS path "
    "ORDER BY service, len, name, version"
)
_NODE_MAP = (
    "[n IN nodes(p) | {label: labels(n)[0], name: n.name, version: n.version, "
    "ecosystem: n.ecosystem}]"
)
MAX_PATH_DEPTH = 13
_PATH_QUERY_TEMPLATE = (  # Q-R2: anchored on both ends, cycle filter (F4, F5, F6, F7)
    "MATCH (s:Service {name:$svc}), (v:PackageVersion {key:$vkey}) "
    "MATCH p = (s)-[:USES_VERSION|DEPENDS_ON*1..@D@ {via:$svc}]->(v) "
    "WHERE all(n IN nodes(p) WHERE single(m IN nodes(p) WHERE m = n)) "
    "RETURN length(p) AS len, @PATH@ AS path "
    "ORDER BY len, path LIMIT $lim"
)
# Bounds cannot be parameters (F4), so one statement is compiled per integer depth.
PATH_QUERIES: dict[int, str] = {
    d: _PATH_QUERY_TEMPLATE.replace("@D@", str(d)).replace("@PATH@", _NODE_MAP)
    for d in range(1, MAX_PATH_DEPTH + 1)
}
SERVICE_EXPOSURES = (  # Q-R3: $svc = null means all services
    "MATCH (s:Service) "
    "WHERE $svc IS NULL OR s.name = $svc "
    "MATCH (a:Advisory)-[:AFFECTS]->(v:PackageVersion) "
    "WHERE EXISTS { MATCH ()-[r0:USES_VERSION|DEPENDS_ON]->(v) WHERE r0.via = s.name } "
    "MATCH p = shortestPath((s)-[:USES_VERSION|DEPENDS_ON*1..13]->(v)) "
    "WHERE all(r IN relationships(p) WHERE r.via = s.name) "
    "MATCH (v)-[:RESOLVES_TO]->(:Package)<-[ap:AFFECTS]-(a) "
    "RETURN s.name AS service, a.id AS advisory, a.summary AS summary, "
    "a.severity AS severity, v.key AS vkey, v.ecosystem AS eco, v.name AS name, "
    "v.version AS version, ap.fixed AS fixed, ap.ranges AS ranges, "
    "ap.versions AS versions, length(p) AS len, " + _NODE_MAP + " AS path "
    "ORDER BY service, advisory, len, name, version"
)
PACKAGE_BY_KEY = "MATCH (p:Package {key:$pkey}) RETURN p.ecosystem AS eco, p.name AS name"  # Q-R4
ADVISORIES_FOR_PACKAGE = (  # Q-R4
    "MATCH (a:Advisory)-[:AFFECTS]->(p:Package {key:$pkey}) RETURN a.id AS id ORDER BY id"
)
SEARCH_ADVISORIES = (  # Q-R5
    "MATCH (n:Advisory) SEARCH n IN (FULLTEXT INDEX advisory_ft FOR $q LIMIT $lim) SCORE AS s "
    "RETURN n.id AS id, n.summary AS summary, s ORDER BY s DESC, id"
)
SEARCH_PACKAGES = (  # Q-R5
    "MATCH (n:Package) SEARCH n IN (FULLTEXT INDEX package_ft FOR $q LIMIT $lim) SCORE AS s "
    "RETURN n.ecosystem AS eco, n.name AS name, s ORDER BY s DESC, name"
)
_SERVICE_COLUMNS = (
    "s.name AS name, s.format AS format, s.ecosystem AS eco, s.source_file AS file, "
    "s.sha256 AS sha, s.imported_at AS ts, s.pv_count AS pv_count, "
    "s.direct_count AS direct_count"
)
LIST_SERVICES = f"MATCH (s:Service) RETURN {_SERVICE_COLUMNS} ORDER BY name"  # Q-R6
GET_SERVICE = f"MATCH (s:Service {{name:$svc}}) RETURN {_SERVICE_COLUMNS}"  # Q-R6
_ADVISORY_COLUMNS = (
    "a.id AS id, a.summary AS summary, a.severity AS severity, a.published AS published, "
    "a.modified AS modified, a.aliases AS aliases, a.source_file AS file, "
    "a.sha256 AS sha, a.imported_at AS ts"
)
LIST_ADVISORIES = (  # Q-R6
    f"MATCH (a:Advisory) RETURN {_ADVISORY_COLUMNS} ORDER BY id SKIP $offset LIMIT $lim"
)
GET_ADVISORY = f"MATCH (a:Advisory {{id:$id}}) RETURN {_ADVISORY_COLUMNS}"  # Q-R6
ADVISORY_FIXED_VERSIONS = (  # Q-R4: fixed versions per affected Package of one Advisory
    "MATCH (a:Advisory {id:$id})-[ap:AFFECTS]->(p:Package) "
    "RETURN p.ecosystem AS eco, p.name AS name, ap.fixed AS fixed ORDER BY eco, name"
)

SERVICE_EDGES = (  # Q-R7: a service's own dependency edges (Req 12); reachability in Python
    "MATCH (a)-[r:USES_VERSION|DEPENDS_ON {via:$svc}]->(v:PackageVersion) "
    "RETURN labels(a)[0] AS src_label, a.key AS src, v.key AS dst, v.ecosystem AS eco, "
    "v.name AS name, v.version AS version"
)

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

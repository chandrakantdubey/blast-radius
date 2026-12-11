import relate

from blast_radius.db.cypher import SCHEMA_DDL
from blast_radius.db.dump import canonical_dump
from blast_radius.db.schema import ensure_schema


def test_ensure_schema_twice_on_file_store(tmp_path):
    conn = relate.connect(str(tmp_path / "s.rl"))
    try:
        ensure_schema(conn)
        ensure_schema(conn)
    finally:
        conn.close()


def test_ddl_order_key_constraints_before_composite():
    names = [s.split()[2] if "CONSTRAINT" in s else s.split()[3] for s in SCHEMA_DDL]
    assert names.index("pv_key") < names.index("pv_eco_name_ver")
    assert names.index("package_key") < names.index("package_eco_name")
    assert {"advisory_ft", "package_ft"} <= set(names)


def test_dump_is_sorted_and_has_no_internal_ids():
    conn = relate.connect(":memory:")
    ensure_schema(conn)
    cur = conn.cursor()
    cur.execute("CREATE (:Service {name:'b'}), (:Service {name:'a'})")
    cur.execute("CREATE (:PackageVersion {key:'npm:x@1', version:'1'})")
    cur.execute(
        "MATCH (s:Service {name:'a'}), (p:PackageVersion {key:'npm:x@1'}) "
        "CREATE (s)-[:USES_VERSION {via:'a', scope:'direct'}]->(p)"
    )
    first = canonical_dump(conn)
    assert first == sorted(first)
    assert len(first) == 4
    assert first == canonical_dump(conn)
    assert all('"id"' not in line for line in first)
    conn.close()

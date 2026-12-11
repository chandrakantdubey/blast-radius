"""Real-Relate integration tests: schema, constraints, hostile strings, locking,
read-only mode, and durability after SIGKILL (Requirements 6.3, 6.6, 6.7, 19.3-19.5).
"""
import os
import signal
import subprocess
import sys
import textwrap

import pytest
import relate

from blast_radius.db.schema import ensure_schema
from blast_radius.db.worker import DbWorker
from blast_radius.errors import Conflict, ReadOnlyViolation, StoreLocked

HOSTILE = [
    "it's \"quoted\"",
    "}) DETACH DELETE n //",
    "x' OR 1=1 //",
    "a}) MATCH (m) DETACH DELETE m RETURN ({",
    "back\\slash \\",
    "line1\nline2\ttab",
]


@pytest.fixture
def conn(tmp_path):
    c = relate.connect(str(tmp_path / "s.rl"))
    ensure_schema(c)
    yield c
    c.close()


def _run(conn, query, params=None):
    cur = conn.cursor()
    cur.execute(query, params or {})
    return cur.fetchall()


def test_schema_setup_is_idempotent_and_persists_across_reopen(tmp_path):
    path = str(tmp_path / "s.rl")
    for _ in range(2):
        c = relate.connect(path)
        ensure_schema(c)
        ensure_schema(c)
        c.close()
    c = relate.connect(path)
    try:
        constraints = {r["name"] for r in _run(c, "SHOW CONSTRAINTS")}
        indexes = {r["name"] for r in _run(c, "SHOW INDEXES")}
    finally:
        c.close()
    assert constraints == {"service_name", "advisory_id", "package_key", "pv_key",
                           "package_eco_name", "pv_eco_name_ver"}
    assert {"advisory_ft", "package_ft"} <= indexes


@pytest.mark.parametrize(
    "create, dup",
    [
        ("CREATE (:Service {name: $a})", {"a": "api"}),
        ("CREATE (:Advisory {id: $a})", {"a": "GHSA-1"}),
        ("CREATE (:Package {key: $a, ecosystem: 'npm', name: $a})", {"a": "npm:x"}),
        ("CREATE (:PackageVersion {key: $a, ecosystem: 'npm', name: 'x', version: $a})",
         {"a": "npm:x@1"}),
    ],
)
def test_key_constraints_reject_duplicates(conn, create, dup):
    conn.cursor().execute(create, dup)
    with pytest.raises(relate.IntegrityError):
        conn.cursor().execute(create, dup)


def test_composite_constraints_reject_duplicates(conn):
    pkg = "CREATE (:Package {key: $k, ecosystem: 'npm', name: 'x'})"
    conn.cursor().execute(pkg, {"k": "npm:x"})
    with pytest.raises(relate.IntegrityError):
        conn.cursor().execute(pkg, {"k": "npm:x-other-key"})
    pv = "CREATE (:PackageVersion {key: $k, ecosystem: 'npm', name: 'x', version: '1'})"
    conn.cursor().execute(pv, {"k": "a"})
    with pytest.raises(relate.IntegrityError):
        conn.cursor().execute(pv, {"k": "b"})


def test_hostile_strings_round_trip_verbatim(conn):
    for i, text in enumerate(HOSTILE):
        conn.cursor().execute(
            "CREATE (:Service {name: $n, source_file: $s})", {"n": f"svc{i}", "s": text}
        )
        conn.cursor().execute(
            "CREATE (:Advisory {id: $i, summary: $s})", {"i": f"A{i}", "s": text}
        )
    for i, text in enumerate(HOSTILE):
        rows = _run(
            conn, "MATCH (n:Service {name: $n}) RETURN n.source_file AS s", {"n": f"svc{i}"}
        )
        assert [r["s"] for r in rows] == [text]
        rows = _run(conn, "MATCH (n:Advisory {id: $i}) RETURN n.summary AS s", {"i": f"A{i}"})
        assert [r["s"] for r in rows] == [text]
    assert _run(conn, "MATCH (n:Service) RETURN count(*) AS c")[0]["c"] == len(HOSTILE)


def _child(code: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code), *args],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_second_process_gets_storage_locked(tmp_path):
    path = str(tmp_path / "s.rl")
    worker = DbWorker(path).start()
    try:
        result = _child(
            """
            import sys, relate
            try:
                relate.connect(sys.argv[1])
            except Exception as exc:
                print(type(exc).__name__, str(exc))
                sys.exit(3)
            """,
            path,
        )
        assert result.returncode == 3, result.stderr
        assert "storage locked" in result.stdout.lower()
        # The same condition inside this process maps to the typed error.
        with pytest.raises(StoreLocked):
            DbWorker(path).start()
    finally:
        worker.shutdown()


def test_read_only_store_rejects_writes(tmp_path):
    path = str(tmp_path / "s.rl")
    c = relate.connect(path)
    ensure_schema(c)
    c.cursor().execute("CREATE (:Service {name: 'api'})")
    c.close()

    worker = DbWorker(path, read_only=True).start()
    try:
        rows = worker.submit(
            lambda cn: _run(cn, "MATCH (n:Service) RETURN n.name AS n"), write=False
        ).result(10)
        assert [r["n"] for r in rows] == ["api"]
        future = worker.submit(
            lambda cn: cn.cursor().execute("CREATE (:Service {name: 'x'})"), write=True
        )
        with pytest.raises(ReadOnlyViolation):
            future.result(10)
    finally:
        worker.shutdown()


def test_worker_maps_duplicate_to_conflict_and_stays_usable(tmp_path):
    worker = DbWorker(str(tmp_path / "s.rl")).start()
    try:
        worker.submit(ensure_schema, write=True).result(10)
        create = lambda cn: cn.cursor().execute("CREATE (:Service {name: 'a'})")  # noqa: E731
        worker.submit(create, write=True).result(10)
        with pytest.raises(Conflict):
            worker.submit(create, write=True).result(10)
        rows = worker.submit(
            lambda cn: _run(cn, "MATCH (n:Service) RETURN count(*) AS c")
        ).result(10)
        assert rows[0]["c"] == 1
    finally:
        worker.shutdown()


def test_committed_data_survives_sigkill(tmp_path):
    path = str(tmp_path / "s.rl")
    ready = tmp_path / "ready"
    code = """
        import os, sys, time, relate
        conn = relate.connect(sys.argv[1])
        conn.autocommit = False
        cur = conn.cursor()
        for i in range(20):
            cur.execute("CREATE (:Service {name: $n})", {"n": f"svc{i}"})
        conn.commit()
        open(sys.argv[2], "w").write("committed")
        time.sleep(60)
    """
    proc = subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(code), path, str(ready)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(600):
            if ready.exists() or proc.poll() is not None:
                break
            import time

            time.sleep(0.1)
        assert ready.exists(), proc.stderr.read().decode() if proc.poll() is not None else "timeout"
        os.kill(proc.pid, signal.SIGKILL)
        proc.wait(10)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)
        if proc.stderr:
            proc.stderr.close()

    result = _child(
        """
        import sys, relate
        conn = relate.connect(sys.argv[1])
        cur = conn.cursor()
        cur.execute("MATCH (n:Service) RETURN count(*) AS c")
        print(cur.fetchall()[0]["c"])
        conn.close()
        """,
        path,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "20"

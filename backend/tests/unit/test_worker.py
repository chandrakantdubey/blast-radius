import threading

import pytest
import relate

from blast_radius.db.worker import DbWorker
from blast_radius.errors import Conflict, QueryTimeout, ReadOnlyViolation, StoreLocked


@pytest.fixture
def worker():
    w = DbWorker(":memory:").start()
    yield w
    w.shutdown()


def _rows(conn, query):
    cur = conn.cursor()
    cur.execute(query)
    return cur.fetchall()


def test_read_runs_on_worker_thread_only(worker):
    ident = worker.submit(lambda c: threading.get_ident()).result(5)
    assert ident == worker.thread.ident
    assert worker.submit(lambda c: _rows(c, "RETURN 1 AS x")).result(5)


def test_failed_write_rolls_back_and_worker_survives(worker):
    def bad_write(conn):
        conn.cursor().execute("CREATE (:T {k: 1})")
        raise ValueError("boom")

    with pytest.raises(ValueError):
        worker.submit(bad_write, write=True).result(5)
    assert worker.thread.is_alive()
    assert worker.submit(lambda c: _rows(c, "MATCH (n:T) RETURN n")).result(5) == []

    def good_write(conn):
        conn.cursor().execute("CREATE (:T {k: 2})")

    worker.submit(good_write, write=True).result(5)
    assert len(worker.submit(lambda c: _rows(c, "MATCH (n:T) RETURN n")).result(5)) == 1


def test_integrity_error_maps_to_conflict(worker):
    def ddl(conn):
        conn.cursor().execute("CREATE CONSTRAINT FOR (n:U) REQUIRE n.k IS UNIQUE")

    worker.submit(ddl, write=True).result(5)

    def dup(conn):
        cur = conn.cursor()
        cur.execute("CREATE (:U {k: 1})")
        cur.execute("CREATE (:U {k: 1})")

    with pytest.raises(Conflict):
        worker.submit(dup, write=True).result(5)
    assert worker.submit(lambda c: _rows(c, "RETURN 1 AS x")).result(5)


def test_timeout_maps_to_query_timeout_and_connection_stays_usable(worker):
    def slow(conn):
        cur = conn.cursor()
        cur.execute("UNWIND range(1, 100000) AS a UNWIND range(1, 100000) AS b RETURN count(*)")
        cur.fetchall()

    with pytest.raises(QueryTimeout):
        worker.submit(slow, timeout=0.2).result(30)
    assert worker.submit(lambda c: _rows(c, "RETURN 1 AS x")).result(5)


def test_read_only_store_rejects_writes(tmp_path):
    path = str(tmp_path / "s.rl")
    relate.connect(path).close()
    w = DbWorker(path, read_only=True).start()
    try:
        with pytest.raises(ReadOnlyViolation):
            w.submit(lambda c: None, write=True).result(5)
        assert w.submit(lambda c: _rows(c, "RETURN 1 AS x")).result(5)
    finally:
        w.shutdown()


def test_second_worker_on_locked_store_raises_store_locked(tmp_path):
    path = str(tmp_path / "s.rl")
    first = DbWorker(path).start()
    try:
        with pytest.raises(StoreLocked):
            DbWorker(path).start()
    finally:
        first.shutdown()


def test_shutdown_closes_connection_and_rejects_new_jobs():
    w = DbWorker(":memory:").start()
    w.shutdown()
    assert not w.thread.is_alive()
    with pytest.raises(Exception, match="closed"):
        w.submit(lambda c: 1).result(1)
    w.shutdown()

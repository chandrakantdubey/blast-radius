"""Single-thread owner of the Relate connection (findings F1, F8, F11)."""

import logging
import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

import relate

from blast_radius.errors import (
    Conflict,
    QueryTimeout,
    ReadOnlyViolation,
    RepositoryError,
    StoreLocked,
    StoreUnavailable,
)

log = logging.getLogger(__name__)

READ_TIMEOUT_S = 5
IMPORT_TIMEOUT_S = 120
JOIN_TIMEOUT_S = 5

_STOP = object()


def map_exception(exc: BaseException) -> BaseException:
    """Translate Relate exceptions to typed repository errors; leave others unchanged."""
    if isinstance(exc, RepositoryError):
        return exc
    if isinstance(exc, relate.IntegrityError):
        mapped: BaseException = Conflict(str(exc))
    elif isinstance(exc, relate.OperationalError):
        text = str(exc).lower()
        if "timed out" in text:
            mapped = QueryTimeout(str(exc))
        elif "storage locked" in text:
            mapped = StoreLocked(str(exc))
        elif "read-only" in text or "readonly" in text or "read only" in text:
            mapped = ReadOnlyViolation(str(exc))
        else:
            mapped = StoreUnavailable(str(exc))
    else:
        return exc
    mapped.__cause__ = exc
    return mapped


class DbWorker:
    """Runs every database job on one thread that owns the connection.

    A job is a callable that receives the connection. ``submit`` returns a
    ``concurrent.futures.Future`` resolved with the job result or a typed error.
    """

    def __init__(self, path: str, *, read_only: bool = False) -> None:
        self._path = path
        self._read_only = read_only
        self._queue: queue.Queue[Any] = queue.Queue()
        self._ready = threading.Event()
        self._start_error: BaseException | None = None
        self._closed = False
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="db-worker", daemon=True)

    def start(self) -> "DbWorker":
        """Start the thread and wait until the store is open. Raises a typed error on failure."""
        self._thread.start()
        self._ready.wait()
        if self._start_error is not None:
            self._thread.join(JOIN_TIMEOUT_S)
            raise self._start_error
        return self

    @property
    def read_only(self) -> bool:
        return self._read_only

    @property
    def thread(self) -> threading.Thread:
        return self._thread

    def submit(
        self,
        job: Callable[[Any], Any],
        *,
        write: bool = False,
        timeout: float | None = None,
    ) -> "Future[Any]":
        """Queue a job. Write jobs run in one transaction; timeout defaults by job kind."""
        future: Future[Any] = Future()
        with self._lock:
            if self._closed:
                future.set_exception(StoreUnavailable("database worker is closed"))
                return future
            if write and self._read_only:
                future.set_exception(ReadOnlyViolation("store is open read-only"))
                return future
            if timeout is None:
                timeout = IMPORT_TIMEOUT_S if write else READ_TIMEOUT_S
            self._queue.put((job, write, timeout, future))
        return future

    def shutdown(self) -> None:
        """Stop accepting jobs, drain the queue, and close the connection on the worker thread."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._queue.put(_STOP)
        if self._thread.is_alive():
            self._thread.join(JOIN_TIMEOUT_S)
            if self._thread.is_alive():
                log.error("db worker did not stop within %s s", JOIN_TIMEOUT_S)

    def _run(self) -> None:
        try:
            conn = relate.connect(self._path, read_only=self._read_only)
        except BaseException as exc:  # noqa: BLE001 - reported to start()
            self._start_error = map_exception(exc)
            self._ready.set()
            return
        self._ready.set()
        try:
            while True:
                item = self._queue.get()
                if item is _STOP:
                    break
                job, write, timeout, future = item
                if not future.set_running_or_notify_cancel():
                    continue
                self._execute(conn, job, write, timeout, future)
        finally:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                log.exception("error closing relate connection")

    def _execute(
        self,
        conn: Any,
        job: Callable[[Any], Any],
        write: bool,
        timeout: float,
        future: "Future[Any]",
    ) -> None:
        try:
            conn.statement_timeout = timeout
            conn.autocommit = not write
            result = job(conn)
            if write:
                conn.commit()
        except BaseException as exc:  # noqa: BLE001 - the thread must survive any job failure
            if write:
                try:
                    conn.rollback()
                except Exception:  # noqa: BLE001
                    log.exception("rollback failed")
            future.set_exception(map_exception(exc))
        else:
            future.set_result(result)
        finally:
            try:
                conn.autocommit = True
            except Exception:  # noqa: BLE001
                log.exception("could not restore autocommit")

from __future__ import annotations

import threading
from concurrent.futures import Future, ThreadPoolExecutor

from .journal import TaskJournal, TERMINAL


class CoordinatorExecutionService:
    """Bounded background executor with startup recovery from the durable journal."""

    def __init__(self, journal: TaskJournal, runtime, *, max_workers: int = 4):
        if isinstance(max_workers, bool) or not isinstance(max_workers, int) or not 1 <= max_workers <= 32:
            raise ValueError("max_workers must be in [1, 32]")
        self.journal = journal
        self.runtime = runtime
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="pke-coordinator")
        self._lock = threading.Lock()
        self._inflight: set[str] = set()
        self._closed = False

    def submit(self, task_id: str, payload: dict) -> bool:
        """Schedule one durable task; duplicate submissions coalesce while in flight."""
        if not isinstance(task_id, str) or not isinstance(payload, dict):
            raise ValueError("invalid task submission")
        with self._lock:
            if self._closed:
                raise RuntimeError("execution service is closed")
            record = self.journal.get(task_id)
            if record is None:
                raise KeyError(task_id)
            if record.state in TERMINAL or task_id in self._inflight:
                return False
            self._inflight.add(task_id)
            try:
                future = self._pool.submit(self.runtime.execute, task_id, payload)
            except Exception:
                self._inflight.discard(task_id)
                raise
        # Register outside the lock: an already-completed Future invokes its
        # callback synchronously from add_done_callback().
        future.add_done_callback(lambda completed, key=task_id: self._finished(key, completed))
        return True

    def _finished(self, task_id: str, future: Future) -> None:
        # runtime.execute records RECOVERY_REQUIRED before propagating a failure.
        # Consume the exception here so the worker thread does not leak an unhandled
        # Future; the durable journal remains the source of truth for recovery.
        try:
            future.result()
        except Exception:
            pass
        finally:
            with self._lock:
                self._inflight.discard(task_id)

    def recover(self, *, limit: int = 1000) -> int:
        """Requeue every nonterminal task after service startup."""
        count = 0
        for record in self.journal.recoverable(limit=limit):
            if self.submit(record.task_id, record.payload):
                count += 1
        return count

    def close(self, *, wait: bool = True) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._pool.shutdown(wait=wait, cancel_futures=False)

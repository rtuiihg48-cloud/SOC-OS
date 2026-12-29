import threading
import time

from coordinator_worker.execution import CoordinatorExecutionService
from coordinator_worker.journal import TaskJournal, TaskState


class FakeRuntime:
    def __init__(self, journal, *, gate=None):
        self.journal = journal
        self.gate = gate
        self.calls = []
        self.finished = threading.Event()

    def execute(self, task_id, payload):
        self.calls.append((task_id, payload))
        if self.gate is not None:
            self.gate.wait(timeout=3)
        record = self.journal.get(task_id)
        if record.state == TaskState.RECEIVED:
            return self.journal.transition(
                task_id, record.version, TaskState.VALIDATED, 61003,
                detail={"fake_runtime": True},
            )
        return record


def test_startup_recovery_schedules_nonterminal_tasks(tmp_path):
    journal = TaskJournal(tmp_path / "tasks.sqlite")
    journal.submit("recover-1", {"value": 1}, 61003)
    journal.submit("recover-2", {"value": 2}, 61003)
    runtime = FakeRuntime(journal)
    service = CoordinatorExecutionService(journal, runtime, max_workers=2)
    try:
        assert service.recover() == 2
        deadline = time.monotonic() + 3
        while len(runtime.calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert {item[0] for item in runtime.calls} == {"recover-1", "recover-2"}
    finally:
        service.close()


def test_duplicate_submission_coalesces_while_inflight(tmp_path):
    journal = TaskJournal(tmp_path / "tasks.sqlite")
    record, _ = journal.submit("inflight-1", {"value": 1}, 61003)
    gate = threading.Event()
    runtime = FakeRuntime(journal, gate=gate)
    service = CoordinatorExecutionService(journal, runtime, max_workers=1)
    try:
        assert service.submit(record.task_id, record.payload)
        assert not service.submit(record.task_id, record.payload)
        gate.set()
        deadline = time.monotonic() + 3
        while service._inflight and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(runtime.calls) == 1
    finally:
        gate.set()
        service.close()


def test_terminal_tasks_are_not_requeued(tmp_path):
    journal = TaskJournal(tmp_path / "tasks.sqlite")
    record, _ = journal.submit("terminal-1", {"value": 1}, 61003)
    record = journal.transition(record.task_id, record.version, TaskState.VALIDATED, 61003)
    record = journal.transition(record.task_id, record.version, TaskState.QUEUED, 61003)
    record = journal.transition(record.task_id, record.version, TaskState.DISPATCHED, 61003)
    record = journal.transition(record.task_id, record.version, TaskState.EXECUTING, 61003)
    record = journal.transition(record.task_id, record.version, TaskState.EVIDENCE_PENDING, 61003)
    record = journal.transition(record.task_id, record.version, TaskState.MERGING, 61003)
    record = journal.transition(record.task_id, record.version, TaskState.PUBLISHING, 61003)
    journal.transition(record.task_id, record.version, TaskState.VERIFIED, 61003)
    runtime = FakeRuntime(journal)
    service = CoordinatorExecutionService(journal, runtime)
    try:
        assert service.recover() == 0
        assert not service.submit("terminal-1", {"value": 1})
        assert runtime.calls == []
    finally:
        service.close()

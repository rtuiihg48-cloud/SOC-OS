import pytest
from coordinator_worker.journal import TaskJournal, TaskState, TaskConflict


def _task(journal):
    record, created = journal.submit(
        "operation-task", {"payload": {"stable": True}}, actor_uid=61003
    )
    assert created and record.state == TaskState.RECEIVED


def test_operation_receipt_is_durable_and_result_is_immutable(tmp_path):
    journal = TaskJournal(tmp_path / "journal.sqlite")
    _task(journal)
    receipt, created = journal.begin_operation(
        "operation-task", "op-1", "candidate:create", {"artifact_id": "a", "version": 1}
    )
    assert created and receipt["status"] == "PENDING"
    result = {"artifact_id": "a", "version": 1}
    assert journal.complete_operation("operation-task", "op-1", result) == result

    reopened = TaskJournal(tmp_path / "journal.sqlite")
    restored = reopened.get_operation("operation-task", "op-1")
    assert restored["status"] == "COMPLETED"
    assert restored["result"] == result
    assert reopened.complete_operation("operation-task", "op-1", result) == result
    with pytest.raises(TaskConflict):
        reopened.complete_operation("operation-task", "op-1", {"artifact_id": "a", "version": 2})


def test_operation_id_is_bound_to_request_hash(tmp_path):
    journal = TaskJournal(tmp_path / "journal.sqlite")
    _task(journal)
    journal.begin_operation("operation-task", "op-2", "candidate:create", {"artifact_id": "a"})
    with pytest.raises(TaskConflict):
        journal.begin_operation("operation-task", "op-2", "candidate:create", {"artifact_id": "b"})


def test_every_journal_connection_uses_full_synchronous_mode(tmp_path):
    journal = TaskJournal(tmp_path / "journal.sqlite")
    with journal._db() as db:
        assert db.execute("PRAGMA synchronous").fetchone()[0] == 2

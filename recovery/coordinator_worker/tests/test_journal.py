import pytest
from coordinator_worker.journal import TaskJournal,TaskState,TaskConflict,InvalidTransition

def advance(j,r,s): return j.transition(r.task_id,r.version,s,61003)

def test_idempotency_and_payload_binding(tmp_path):
    j=TaskJournal(tmp_path/"db.sqlite"); a,new=j.submit("t1",{"a":1},61001); b,again=j.submit("t1",{"a":1},61002)
    assert new and not again and a.version==b.version
    with pytest.raises(TaskConflict): j.submit("t1",{"a":2},61001)

def test_lifecycle_and_version_guard(tmp_path):
    j=TaskJournal(tmp_path/"db.sqlite"); r,_=j.submit("t2",{},61001)
    with pytest.raises(InvalidTransition): advance(j,r,TaskState.VERIFIED)
    r=advance(j,r,TaskState.VALIDATED)
    with pytest.raises(TaskConflict): j.transition("t2",1,TaskState.QUEUED,61003)
    for s in [TaskState.QUEUED,TaskState.DISPATCHED,TaskState.EXECUTING,TaskState.EVIDENCE_PENDING,TaskState.MERGING,TaskState.PUBLISHING,TaskState.VERIFIED]: r=advance(j,r,s)
    assert r.state==TaskState.VERIFIED

def test_nonterminal_tasks_survive_recovery_scan(tmp_path):
    j=TaskJournal(tmp_path/"db.sqlite"); r,_=j.submit("t3",{"x":1},61001)
    r=advance(j,r,TaskState.VALIDATED); advance(j,r,TaskState.QUEUED)
    assert [x.task_id for x in j.recoverable()]==["t3"]

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "library-imports" / "PKE_STEP7" / "adapters"))
import pytest
from registered_worker_directory import RegisteredWorkerDirectory,NodeBoundScheduler,WorkerIdentityError

class Task:
    task_id="task-1"; tenant_id="tenant-x"
class Result:
    def __init__(self,task_id,node_id): self.task_id=task_id; self.node_id=node_id
class FakeScheduler:
    def execute(self,task,allowed_node_ids=None):
        assert allowed_node_ids and len(allowed_node_ids)==1
        return Result(task.task_id,next(iter(allowed_node_ids)))

def register(directory,worker,kernel,secret):
    directory.register(worker,kernel,"tenant-x",secret,
        directory.registration_proof(worker,kernel,"tenant-x",secret))

def test_two_kernel_workers_are_distinct_and_node_bound(tmp_path):
    d=RegisteredWorkerDirectory(tmp_path/"workers.db"); a=b"a"*32; b=b"b"*32
    register(d,"worker-a","kernel-a",a); register(d,"worker-b","kernel-b",b)
    s=NodeBoundScheduler(FakeScheduler(),d)
    ra=s.execute_for_kernel(Task(),kernel_id="kernel-a",worker_id="worker-a",worker_secret=a,
        proof=d.execution_proof("worker-a","kernel-a","tenant-x","task-1",a))
    rb=s.execute_for_kernel(Task(),kernel_id="kernel-b",worker_id="worker-b",worker_secret=b,
        proof=d.execution_proof("worker-b","kernel-b","tenant-x","task-1",b))
    s.assert_independent_results(ra,rb)
    assert ra.node_id!=rb.node_id

def test_wrong_binding_and_forged_proof_are_rejected(tmp_path):
    d=RegisteredWorkerDirectory(tmp_path/"workers.db"); key=b"k"*32
    register(d,"worker-a","kernel-a",key)
    with pytest.raises(WorkerIdentityError):
        d.verify("worker-a","kernel-b","tenant-x","task-1",key,"invalid")
    with pytest.raises(WorkerIdentityError):
        d.verify("worker-a","kernel-a","tenant-y","task-1",key,"invalid")
    with pytest.raises(WorkerIdentityError):
        d.verify("worker-a","kernel-a","tenant-x","task-1",key,"invalid")

def test_revocation_fails_closed_and_cannot_be_reversed(tmp_path):
    d=RegisteredWorkerDirectory(tmp_path/"workers.db"); key=b"r"*32
    register(d,"worker-a","kernel-a",key); assert d.revoke("worker-a")
    proof=d.execution_proof("worker-a","kernel-a","tenant-x","task-1",key)
    with pytest.raises(WorkerIdentityError):
        d.verify("worker-a","kernel-a","tenant-x","task-1",key,proof)
    with pytest.raises(WorkerIdentityError):
        register(d,"worker-a","kernel-a",key)

def test_same_worker_cannot_satisfy_kernel_independence():
    with pytest.raises(WorkerIdentityError):
        NodeBoundScheduler.assert_independent_results(Result("a","worker-1"),Result("b","worker-1"))

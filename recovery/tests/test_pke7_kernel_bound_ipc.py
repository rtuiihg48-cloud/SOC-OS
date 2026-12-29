import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "library-imports" / "PKE_STEP7" / "adapters"))
from registered_worker_directory import RegisteredWorkerDirectory, WorkerIdentityError
from kernel_bound_ipc import KernelBoundIPCAdapter, WorkerCredential


class FakeARS:
    def __init__(self):
        self.seen = []
    def execute(self, task, allowed_node_ids=None):
        assert allowed_node_ids and len(allowed_node_ids) == 1
        worker = next(iter(allowed_node_ids))
        self.seen.append(worker)
        return SimpleNamespace(task_id=task.task_id, node_id=worker)


class FakeIPC:
    def __init__(self, scheduler):
        self.scheduler = scheduler
    def authorize_and_dispatch(self, token, task, context, now=None):
        result = self.scheduler.execute(task)
        return {"result": result, "verification": SimpleNamespace(accepted=True)}


class Task:
    task_id = "task-1"
    tenant_id = "tenant-1"


def setup(tmp_path):
    directory = RegisteredWorkerDirectory(tmp_path / "workers.sqlite")
    key_a, key_b = b"a" * 32, b"b" * 32
    for worker, kernel, key in (("node-a", "kernel-a", key_a), ("node-b", "kernel-b", key_b)):
        proof = directory.registration_proof(worker, kernel, "tenant-1", key)
        directory.register(worker, kernel, "tenant-1", key, proof)
    ars = FakeARS()
    ipc = FakeIPC(ars)
    adapter = KernelBoundIPCAdapter(ipc, directory, {
        "kernel-a": WorkerCredential("node-a", key_a),
        "kernel-b": WorkerCredential("node-b", key_b),
    })
    return directory, ars, adapter


def test_ipc_routes_each_kernel_to_its_registered_worker(tmp_path):
    _, ars, adapter = setup(tmp_path)
    a = adapter.authorize_and_dispatch("token", Task(), SimpleNamespace(subject_id="kernel-a"))["result"]
    b = adapter.authorize_and_dispatch("token", Task(), SimpleNamespace(subject_id="kernel-b"))["result"]
    adapter.assert_kernel_independence(a, b)
    assert ars.seen == ["node-a", "node-b"]


def test_unknown_kernel_is_rejected_before_ars(tmp_path):
    _, ars, adapter = setup(tmp_path)
    with pytest.raises(WorkerIdentityError):
        adapter.authorize_and_dispatch("token", Task(), SimpleNamespace(subject_id="kernel-c"))
    assert ars.seen == []


def test_revoked_worker_is_rejected_before_ars(tmp_path):
    directory, ars, adapter = setup(tmp_path)
    assert directory.revoke("node-a")
    with pytest.raises(WorkerIdentityError):
        adapter.authorize_and_dispatch("token", Task(), SimpleNamespace(subject_id="kernel-a"))
    assert ars.seen == []


def test_same_worker_cannot_count_as_independent_kernels():
    with pytest.raises(WorkerIdentityError):
        KernelBoundIPCAdapter.assert_kernel_independence(
            SimpleNamespace(node_id="node-a"), SimpleNamespace(node_id="node-a"))


def test_unbound_ars_dispatch_fails_closed(tmp_path):
    _, _, adapter = setup(tmp_path)
    with pytest.raises(WorkerIdentityError):
        adapter._bound_scheduler.execute(Task())

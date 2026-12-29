import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1] / "library-imports" / "PKE_STEP7"
sys.path.insert(0, str(ROOT))
from adapters.worker_attestation import (  # noqa: E402
    WorkerAttestationDirectory, WorkerAttestedRuntime, public_key_bytes,
)
from adapters.same_task_quorum import SameTaskQuorumVerifier  # noqa: E402


class TaskSpec:
    def __init__(self, task_id, task_type, payload, tenant_id):
        self.task_id, self.task_type = task_id, task_type
        self.payload, self.tenant_id = payload, tenant_id


class WorkerRuntime:
    def __init__(self, node_id, handlers):
        self.node_id, self.handlers, self.enabled = node_id, handlers, True

    def execute(self, task):
        output = self.handlers[task.task_type](dict(task.payload))
        raw = json.dumps(output, sort_keys=True, separators=(",", ":")).encode()
        return SimpleNamespace(task_id=task.task_id, node_id=self.node_id,
            status="completed", output=output, output_hash=hashlib.sha256(raw).hexdigest(),
            elapsed_ms=1)


class HashAgreementVerifier:
    """Test double for the original VerifiedComputeLayer contract."""
    def verify(self, results):
        hashes = {r.output_hash for r in results}
        valid = all(hashlib.sha256(json.dumps(r.output, sort_keys=True,
            separators=(",", ":")).encode()).hexdigest() == r.output_hash for r in results)
        accepted = valid and len(hashes) == 1 and len({r.node_id for r in results}) >= 2
        return SimpleNamespace(accepted=accepted, votes=len(results) if accepted else 0,
            distinct_workers=len({r.node_id for r in results}),
            agreed_hash=next(iter(hashes)) if len(hashes) == 1 else None,
            reason="hash agreement" if accepted else "no result hash reached quorum")


def make(tmp_path, output_b=None):
    directory = WorkerAttestationDirectory(tmp_path / "registry.sqlite")
    keys = [Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()]
    workers = []
    for i, key in enumerate(keys):
        node = f"worker-{i}"
        directory.register(node, "kernel-a", "tenant-a", public_key_bytes(key))
        runtime = WorkerRuntime(node, {"compute": lambda p: dict(p["output"])})
        workers.append(WorkerAttestedRuntime(runtime, key))
    task = TaskSpec("same-task-001", "compute", {"output": {"answer": 42}}, "tenant-a")
    results = [worker.execute(task) for worker in workers]
    if output_b is not None:
        divergent = TaskSpec(task.task_id, "compute", {"output": output_b}, task.tenant_id)
        results[1] = workers[1].execute(divergent)
    verifier = SameTaskQuorumVerifier(directory, HashAgreementVerifier(), required_workers=2)
    return directory, task, results, verifier


def test_two_registered_workers_reach_same_task_quorum(tmp_path):
    _, task, results, verifier = make(tmp_path)
    report = verifier.verify(results, task_id=task.task_id, tenant_id=task.tenant_id,
                             kernel_id="kernel-a")
    assert report.accepted and report.distinct_workers == 2 and report.agreed_hash


def test_same_task_output_disagreement_rejected(tmp_path):
    _, task, results, verifier = make(tmp_path, output_b={"answer": 43})
    report = verifier.verify(results, task_id=task.task_id, tenant_id=task.tenant_id,
                             kernel_id="kernel-a")
    assert not report.accepted


def test_duplicate_worker_cannot_cast_two_votes(tmp_path):
    _, task, results, verifier = make(tmp_path)
    report = verifier.verify([results[0], results[0]], task_id=task.task_id,
                             tenant_id=task.tenant_id, kernel_id="kernel-a")
    assert not report.accepted and "duplicate" in report.reason


def test_revoked_worker_invalidates_quorum(tmp_path):
    directory, task, results, verifier = make(tmp_path)
    directory.revoke("worker-1")
    report = verifier.verify(results, task_id=task.task_id, tenant_id=task.tenant_id,
                             kernel_id="kernel-a")
    assert not report.accepted and "attestation rejected" in report.reason


def test_wrong_task_id_rejected(tmp_path):
    _, task, results, verifier = make(tmp_path)
    report = verifier.verify(results, task_id="different-task", tenant_id=task.tenant_id,
                             kernel_id="kernel-a")
    assert not report.accepted and "mismatched" in report.reason


def test_single_vote_policy_is_not_quorum(tmp_path):
    _, task, results, verifier = make(tmp_path)
    report = verifier.verify(results[:1], task_id=task.task_id, tenant_id=task.tenant_id,
                             kernel_id="kernel-a")
    assert not report.accepted

"""Same-task Ed25519 quorum gate for the local PKE_STEP7 prototype.

Combines registered worker-key verification with the supplied hash-agreement
verifier. It does not prove physical-host independence or semantic correctness.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .worker_attestation import WorkerAttestationDirectory


@dataclass(frozen=True)
class SameTaskQuorumReport:
    accepted: bool
    task_id: str
    tenant_id: str
    kernel_id: str
    distinct_workers: int
    agreed_hash: str | None
    reason: str


class SameTaskQuorumVerifier:
    """Require N distinct, active Ed25519 workers to agree on one task output."""

    def __init__(self, directory: WorkerAttestationDirectory, verified_compute,
                 *, required_workers: int = 2):
        if required_workers < 2:
            raise ValueError("same-task quorum requires at least two workers")
        self.directory = directory
        self.verified_compute = verified_compute
        self.required_workers = required_workers

    def verify(self, results: Iterable[object], *, task_id: str,
               tenant_id: str, kernel_id: str) -> SameTaskQuorumReport:
        items = list(results)
        if not task_id or not tenant_id or not kernel_id:
            raise ValueError("task, tenant and kernel identities are required")
        worker_ids = [getattr(item, "node_id", None) for item in items]
        distinct = len(set(worker_ids))
        if len(items) < self.required_workers:
            return SameTaskQuorumReport(False, task_id, tenant_id, kernel_id,
                                         distinct, None, "insufficient worker results")
        if any(getattr(item, "task_id", None) != task_id for item in items):
            return SameTaskQuorumReport(False, task_id, tenant_id, kernel_id, 0,
                                         None, "mixed or mismatched task IDs")
        if None in worker_ids or distinct != len(worker_ids):
            return SameTaskQuorumReport(False, task_id, tenant_id, kernel_id,
                                         distinct, None,
                                         "duplicate or missing worker identity")
        # Every submitted vote must authenticate; a majority cannot hide a bad vote.
        try:
            for result in items:
                self.directory.verify_result(result, kernel_id, tenant_id)
        except (PermissionError, ValueError, TypeError, AttributeError) as exc:
            return SameTaskQuorumReport(False, task_id, tenant_id, kernel_id,
                                         distinct, None,
                                         f"worker attestation rejected: {exc}")
        report = self.verified_compute.verify(items)
        if not report.accepted or report.votes < self.required_workers:
            return SameTaskQuorumReport(False, task_id, tenant_id, kernel_id,
                                         report.distinct_workers, report.agreed_hash,
                                         report.reason)
        if report.votes != len(items):
            return SameTaskQuorumReport(False, task_id, tenant_id, kernel_id,
                                         report.distinct_workers, report.agreed_hash,
                                         "not all authenticated workers agreed")
        return SameTaskQuorumReport(True, task_id, tenant_id, kernel_id,
                                     report.distinct_workers, report.agreed_hash,
                                     "same-task attested hash quorum reached")

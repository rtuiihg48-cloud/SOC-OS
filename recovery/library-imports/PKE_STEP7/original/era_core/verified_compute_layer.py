"""Integrity and independent-result agreement checks; quorum is not proof of truth."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Iterable
from collections import Counter
import hashlib
from .distributed_swarm_compute import TaskResult, canonical_json

@dataclass(frozen=True)
class VerificationReport:
    task_id: str
    accepted: bool
    agreed_hash: str | None
    votes: int
    required_votes: int
    distinct_workers: int
    reason: str

class VerifiedComputeLayer:
    def __init__(self, min_distinct_workers: int = 2, quorum_fraction: float = 2 / 3):
        if min_distinct_workers < 1 or not 0.5 < quorum_fraction <= 1:
            raise ValueError("invalid verification policy")
        self.min_distinct_workers = min_distinct_workers
        self.quorum_fraction = quorum_fraction

    @staticmethod
    def result_hash(result: TaskResult) -> str:
        return hashlib.sha256(canonical_json(result.output)).hexdigest()

    def verify(self, results: Iterable[TaskResult]) -> VerificationReport:
        items = list(results)
        if not items:
            return VerificationReport("", False, None, 0, self.min_distinct_workers, 0, "no results")
        task_ids = {r.task_id for r in items}
        if len(task_ids) != 1:
            return VerificationReport("", False, None, 0, self.min_distinct_workers, 0, "mixed task IDs")
        task_id = items[0].task_id
        # Only one vote per worker; conflicting duplicate submissions invalidate that worker's vote.
        worker_hashes: dict[str, set[str]] = {}
        for r in items:
            computed = self.result_hash(r)
            if computed != r.output_hash: continue
            worker_hashes.setdefault(r.node_id, set()).add(computed)
        votes = [next(iter(v)) for v in worker_hashes.values() if len(v) == 1]
        counts = Counter(votes)
        distinct = len(votes)
        import math
        required = max(self.min_distinct_workers, math.ceil(distinct * self.quorum_fraction - 1e-12))
        if distinct < self.min_distinct_workers:
            return VerificationReport(task_id, False, None, 0, self.min_distinct_workers, distinct, "insufficient independent workers")
        digest, count = counts.most_common(1)[0]
        if count < required:
            return VerificationReport(task_id, False, digest, count, required, distinct, "no result hash reached quorum")
        return VerificationReport(task_id, True, digest, count, required, distinct,
                                  "hash agreement reached; semantic correctness still depends on trusted validation")

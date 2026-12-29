from __future__ import annotations

import hashlib
import sys
from dataclasses import replace
from pathlib import Path

import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1] / "library-imports"
sys.path.insert(0, str(MODULE_ROOT))

from META_CUBE_HYDRA_CITADEL.distributed_swarm_compute import (
    NodeProfile, TaskResult, TaskSpec, WorkerRuntime, canonical_json,
)
from META_CUBE_HYDRA_CITADEL.verified_gossip_mesh import (
    Ed25519Identity, GossipCodec, GossipDeduplicator,
)
from META_CUBE_HYDRA_CITADEL.adaptive_resource_scheduler import AdaptiveResourceScheduler
from META_CUBE_HYDRA_CITADEL.verified_compute_layer import VerifiedComputeLayer
from META_CUBE_HYDRA_CITADEL.persistent_intelligence_memory import PersistentIntelligenceMemory


def test_worker_executes_only_registered_handler_and_hashes_output():
    worker = WorkerRuntime("node-a", {"sum": lambda p: {"value": sum(p["items"])}})
    task = TaskSpec.create("sum", {"items": [1, 2, 3]})
    result = worker.execute(task)
    assert result.status == "completed"
    assert result.output == {"value": 6}
    assert result.output_hash == hashlib.sha256(canonical_json(result.output)).hexdigest()
    with pytest.raises(ValueError, match="unregistered"):
        worker.execute(TaskSpec.create("shell", {"cmd": "echo unsafe"}))


def test_scheduler_uses_eligible_registered_worker():
    scheduler = AdaptiveResourceScheduler()
    worker = WorkerRuntime("node-a", {"echo": lambda p: p})
    scheduler.register(NodeProfile("node-a", memory_available_mb=1024), worker)
    result = scheduler.execute(TaskSpec.create("echo", {"ok": True}))
    assert result.node_id == "node-a"
    assert result.output == {"ok": True}
    assert scheduler.metrics()["completed_tasks"] == 1


def test_verified_compute_requires_distinct_workers_and_matching_hashes():
    output = {"answer": 42}
    digest = hashlib.sha256(canonical_json(output)).hexdigest()
    results = [
        TaskResult("task-1", "node-a", "completed", output, digest, 1.0),
        TaskResult("task-1", "node-b", "completed", output, digest, 1.1),
    ]
    report = VerifiedComputeLayer(min_distinct_workers=2).verify(results)
    assert report.accepted is True
    assert report.distinct_workers == 2
    assert report.agreed_hash == digest


def test_verified_compute_rejects_single_worker():
    output = {"answer": 42}
    digest = hashlib.sha256(canonical_json(output)).hexdigest()
    report = VerifiedComputeLayer(min_distinct_workers=2).verify([
        TaskResult("task-1", "node-a", "completed", output, digest, 1.0)
    ])
    assert report.accepted is False
    assert report.reason == "insufficient independent workers"


def test_gossip_signature_expiry_and_deduplication():
    identity = Ed25519Identity()
    envelope = GossipCodec.create(identity, "node-a", "events", {"n": 1}, ttl_s=30)
    assert GossipCodec.verify(envelope)
    assert not GossipCodec.verify(replace(envelope, payload={"n": 2}))
    assert not GossipCodec.verify(envelope, now=envelope.expires_at + 1)
    dedup = GossipDeduplicator()
    assert dedup.accept(envelope)
    assert not dedup.accept(envelope)


def test_sqlite_memory_is_idempotent_and_checks_result_hash(tmp_path):
    memory = PersistentIntelligenceMemory(tmp_path / "memory.sqlite3")
    assert memory.append_event("e1", "tenant-a", "created", {"x": 1})
    assert not memory.append_event("e1", "tenant-a", "created", {"x": 1})
    output = {"answer": 42}
    digest = hashlib.sha256(canonical_json(output)).hexdigest()
    memory.save_verified_result("task-1", "tenant-a", digest, output)
    memory.save_verified_result("task-1", "tenant-a", digest, output)
    assert memory.get_verified_result("task-1")["result"] == output
    with pytest.raises(ValueError, match="hash mismatch"):
        memory.save_verified_result("task-2", "tenant-a", "0" * 64, output)

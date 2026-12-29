"""Resource-aware, fair task placement for opt-in worker nodes."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable
import threading
from .distributed_swarm_compute import NodeProfile, TaskSpec, WorkerRuntime, TaskResult

@dataclass
class _NodeState:
    profile: NodeProfile
    worker: WorkerRuntime
    active: int = 0
    completed: int = 0
    failed: int = 0

class AdaptiveResourceScheduler:
    def __init__(self, stale_after_s: float = 90.0):
        if stale_after_s <= 0: raise ValueError("stale_after_s must be positive")
        self.stale_after_s = stale_after_s
        self.nodes: dict[str, _NodeState] = {}
        self._tenant_last: dict[str, int] = {}
        self._lock = threading.RLock()

    def register(self, profile: NodeProfile, worker: WorkerRuntime) -> None:
        if profile.node_id != worker.node_id: raise ValueError("profile/worker node_id mismatch")
        with self._lock:
            self.nodes[profile.node_id] = _NodeState(profile, worker)

    def update_profile(self, profile: NodeProfile) -> None:
        with self._lock:
            state = self.nodes.get(profile.node_id)
            if state is None: raise KeyError(profile.node_id)
            state.profile = profile

    def eligible(self, task: TaskSpec, now: datetime | None = None, allowed_node_ids: set[str] | None = None) -> list[_NodeState]:
        now = now or datetime.now(timezone.utc)
        with self._lock:
            result = []
            for state in self.nodes.values():
                p = state.profile
                if allowed_node_ids is not None and p.node_id not in allowed_node_ids: continue
                if not p.enabled or not state.worker.enabled or state.active >= p.max_concurrent: continue
                if (now - p.last_seen).total_seconds() > self.stale_after_s: continue
                if p.memory_available_mb < int(task.payload.get("memory_required_mb", 0)): continue
                if task.task_type not in state.worker.handlers: continue
                result.append(state)
            return result

    @staticmethod
    def _score(state: _NodeState) -> float:
        p = state.profile
        reliability = (state.completed + 1) / (state.completed + state.failed + 2)
        return (p.cpu_capacity * 0.45 + p.network_score * 0.15 +
                min(p.memory_available_mb / 4096, 1.0) * 0.15 + reliability * 0.25) / (1 + state.active)

    def choose(self, task: TaskSpec, now: datetime | None = None, allowed_node_ids: set[str] | None = None) -> NodeProfile:
        with self._lock:
            candidates = self.eligible(task, now, allowed_node_ids)
            if not candidates: raise RuntimeError("no eligible worker for task")
            # Tenant-aware tie-breaker provides a stable, simple fairness signal.
            candidates.sort(key=lambda s: (self._score(s), -self._tenant_last.get(task.tenant_id, 0), s.profile.node_id), reverse=True)
            chosen = candidates[0]
            self._tenant_last[task.tenant_id] = self._tenant_last.get(task.tenant_id, 0) + 1
            return chosen.profile

    def execute(self, task: TaskSpec, now: datetime | None = None, allowed_node_ids: set[str] | None = None) -> TaskResult:
        # Select and reserve atomically so concurrent callers cannot exceed max_concurrent.
        with self._lock:
            candidates = self.eligible(task, now, allowed_node_ids)
            if not candidates: raise RuntimeError("no eligible worker for task")
            candidates.sort(key=lambda s: (self._score(s), -self._tenant_last.get(task.tenant_id, 0), s.profile.node_id), reverse=True)
            state = candidates[0]
            self._tenant_last[task.tenant_id] = self._tenant_last.get(task.tenant_id, 0) + 1
            state.active += 1
        try:
            result = state.worker.execute(task)
            with self._lock: state.completed += 1
            return result
        except Exception:
            with self._lock: state.failed += 1
            raise
        finally:
            with self._lock: state.active -= 1

    def metrics(self) -> dict[str, int]:
        with self._lock:
            return {"registered_nodes": len(self.nodes),
                    "enabled_nodes": sum(s.profile.enabled and s.worker.enabled for s in self.nodes.values()),
                    "active_tasks": sum(s.active for s in self.nodes.values()),
                    "completed_tasks": sum(s.completed for s in self.nodes.values()),
                    "failed_tasks": sum(s.failed for s in self.nodes.values())}

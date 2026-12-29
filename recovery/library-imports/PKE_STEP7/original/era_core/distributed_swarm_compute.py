"""Safe, opt-in local worker runtime for ERA/ASCF Core (Python 3.10+)."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
import hashlib, json, time, uuid


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

@dataclass(frozen=True)
class TaskSpec:
    """Versioned task ABI. Payload is data only; it is never evaluated as code."""
    task_id: str
    task_type: str
    payload: dict[str, Any]
    tenant_id: str = "default"
    priority: int = 1
    timeout_s: float = 30.0
    abi_version: int = 1
    created_at: datetime = field(default_factory=utc_now)

    @classmethod
    def create(cls, task_type: str, payload: dict[str, Any], **kwargs: Any) -> "TaskSpec":
        return cls(task_id=str(uuid.uuid4()), task_type=task_type, payload=payload, **kwargs)

    def __post_init__(self) -> None:
        if not self.task_id or not self.task_type or not self.tenant_id:
            raise ValueError("task_id, task_type and tenant_id are required")
        if self.abi_version != 1:
            raise ValueError("unsupported task ABI version")
        if self.priority < 0 or self.timeout_s <= 0:
            raise ValueError("priority must be >= 0 and timeout_s > 0")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        # Enforce JSON-only payload at the boundary.
        canonical_json(self.payload)

@dataclass(frozen=True)
class NodeProfile:
    node_id: str
    cpu_capacity: float = 1.0       # normalized available CPU units
    memory_available_mb: int = 512
    network_score: float = 1.0      # 0..1
    max_concurrent: int = 1
    enabled: bool = True
    last_seen: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if not self.node_id or self.cpu_capacity < 0 or self.memory_available_mb < 0:
            raise ValueError("invalid node profile")
        if not 0 <= self.network_score <= 1 or self.max_concurrent < 1:
            raise ValueError("invalid network_score or max_concurrent")

@dataclass(frozen=True)
class TaskResult:
    task_id: str
    node_id: str
    status: str
    output: dict[str, Any]
    output_hash: str
    elapsed_ms: float

class WorkerRuntime:
    """Executes only explicitly registered handlers; no arbitrary code or shell."""
    def __init__(self, node_id: str, handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] | None = None):
        self.node_id = node_id
        self.handlers = dict(handlers or {})
        self.enabled = True

    def register(self, task_type: str, handler: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        if not task_type or task_type in self.handlers:
            raise ValueError("task type must be new and non-empty")
        self.handlers[task_type] = handler

    def execute(self, task: TaskSpec) -> TaskResult:
        if not self.enabled:
            raise PermissionError("worker is disabled")
        handler = self.handlers.get(task.task_type)
        if handler is None:
            raise ValueError(f"unregistered task type: {task.task_type}")
        started = time.perf_counter()
        output = handler(dict(task.payload))
        if not isinstance(output, dict):
            raise TypeError("task handler must return a dict")
        raw = canonical_json(output)
        return TaskResult(task.task_id, self.node_id, "completed", output,
                          hashlib.sha256(raw).hexdigest(), (time.perf_counter()-started)*1000)


def builtin_handlers() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    # HCK-CYCLE is an allowlisted compute handler; ARS remains the only
    # placement scheduler. Import lazily to keep the base ABI lightweight.
    from .hck_adapter import hck_cycle_handlers
    return {
        **hck_cycle_handlers(),
        "event_features": lambda p: {"event_count": len(p.get("events", [])),
            "severity_sum": sum(int(e.get("severity", 0)) for e in p.get("events", []))},
        "hash_payload": lambda p: {"sha256": hashlib.sha256(canonical_json(p)).hexdigest()},
        "graph_degree": lambda p: {"node": p.get("node"), "degree": sum(
            1 for edge in p.get("edges", []) if p.get("node") in edge)},
        "pke_kernel": _pke_kernel_handler,
    }


def _pke_kernel_handler(payload: dict[str, Any]) -> dict[str, Any]:
    """Allowlisted, data-only PKE compute task used by secure A/B execution."""
    required = {"content", "provenance", "confidence", "nodes", "edges"}
    if not required.issubset(payload):
        raise ValueError(f"pke_kernel missing fields: {sorted(required-set(payload))}")
    if not isinstance(payload["content"], dict) or not isinstance(payload["provenance"], dict):
        raise ValueError("pke_kernel content and provenance must be objects")
    if not isinstance(payload["confidence"], (int, float)) or not 0 <= payload["confidence"] <= 1:
        raise ValueError("pke_kernel confidence must be between 0 and 1")
    if not isinstance(payload["nodes"], list) or not isinstance(payload["edges"], list):
        raise ValueError("pke_kernel nodes and edges must be arrays")
    contradictions = payload.get("contradictions", [])
    if not isinstance(contradictions, list):
        raise ValueError("pke_kernel contradictions must be an array")
    return {"content": payload["content"], "provenance": payload["provenance"],
            "confidence": float(payload["confidence"]), "nodes": payload["nodes"],
            "edges": payload["edges"], "contradictions": contradictions}

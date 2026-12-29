from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class NodeStatus(str, Enum):
    ACTIVE = "active"
    DRAINING = "draining"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass
class ImmutableDoppelgangerNode:
    """State-replicating node; snapshots are versioned, not undeletable."""
    node_id: str
    peers: set[str]
    state_payload: dict[str, Any] = field(default_factory=dict)
    status: NodeStatus = NodeStatus.ACTIVE
    version: int = 0
    integrity_hash: str = field(init=False)

    def __post_init__(self) -> None:
        if not self.node_id:
            raise ValueError("node_id must not be empty")
        self.peers.discard(self.node_id)
        self._refresh_hash()

    def _canonical_state(self) -> bytes:
        body = {"node_id": self.node_id, "peers": sorted(self.peers),
                "state_payload": self.state_payload, "version": self.version}
        return json.dumps(body, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False).encode("utf-8")

    def _refresh_hash(self) -> None:
        self.integrity_hash = hashlib.sha256(self._canonical_state()).hexdigest()

    def update_state(self, payload: dict[str, Any]) -> None:
        if self.status is not NodeStatus.ACTIVE:
            raise RuntimeError(f"node {self.node_id} is not active")
        self.state_payload = dict(payload)
        self.version += 1
        self._refresh_hash()

    def export_snapshot(self) -> dict[str, Any]:
        return {"node_id": self.node_id, "peers": sorted(self.peers),
                "state_payload": dict(self.state_payload), "version": self.version,
                "integrity_hash": self.integrity_hash}

    def import_snapshot(self, snapshot: dict[str, Any]) -> None:
        required = {"node_id", "peers", "state_payload", "version", "integrity_hash"}
        if not required.issubset(snapshot):
            raise ValueError("snapshot is missing required fields")
        old = (self.state_payload, self.version, self.peers.copy(), self.integrity_hash)
        self.state_payload = dict(snapshot["state_payload"])
        self.version = int(snapshot["version"])
        self.peers = set(snapshot["peers"]) - {self.node_id}
        self._refresh_hash()
        if self.integrity_hash != snapshot["integrity_hash"]:
            self.state_payload, self.version, self.peers, self.integrity_hash = old
            raise ValueError("snapshot integrity check failed")
        self.status = NodeStatus.ACTIVE

    def stop(self) -> None:
        self.status = NodeStatus.STOPPED

    def mark_failed(self) -> None:
        self.status = NodeStatus.FAILED

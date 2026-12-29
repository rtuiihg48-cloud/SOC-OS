from __future__ import annotations

from typing import Any
from .node import ImmutableDoppelgangerNode, NodeStatus
from .sentinel import CitadelSentinel
from .storage import SnapshotStore


class UnkillableSwarmManager:
    """Single-process quorum reference, not a distributed consensus protocol."""
    def __init__(self, node_ids: list[str], base_payload: str = "citadel_core_v1",
                 store: SnapshotStore | None = None,
                 sentinel: CitadelSentinel | None = None) -> None:
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("node_ids must be unique")
        if not node_ids:
            raise ValueError("at least one node is required")
        self.nodes: dict[str, ImmutableDoppelgangerNode] = {}
        self.store, self.sentinel = store, sentinel
        for node_id in node_ids:
            peers = set(node_ids) - {node_id}
            node = ImmutableDoppelgangerNode(node_id, peers, {"payload": f"{base_payload}_{node_id}"})
            self.nodes[node_id] = node
            self._persist(node)

    def _persist(self, node: ImmutableDoppelgangerNode) -> None:
        if self.store is not None:
            snapshot: dict[str, Any] = node.export_snapshot()
            if self.sentinel is not None:
                snapshot = self.sentinel.sign_snapshot(snapshot)
            self.store.save(snapshot)

    def get_active_count(self) -> int:
        return sum(n.status is NodeStatus.ACTIVE for n in self.nodes.values())

    def quorum_size(self) -> int:
        return len(self.nodes) // 2 + 1

    def update_state(self, node_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        node = self._require_node(node_id)
        node.update_state(payload)
        self._persist(node)
        acknowledgements = 1
        for peer_id in node.peers:
            peer = self.nodes.get(peer_id)
            if peer and peer.status is NodeStatus.ACTIVE:
                peer.state_payload = dict(payload)
                peer.version = node.version
                peer._refresh_hash()
                self._persist(peer)
                acknowledgements += 1
        if acknowledgements < self.quorum_size():
            raise RuntimeError("write did not reach quorum; state may be present on a minority")
        return {"version": node.version, "acknowledgements": acknowledgements,
                "quorum": self.quorum_size(), "integrity_hash": node.integrity_hash}

    def attempt_termination(self, node_id: str, *, authorized: bool = False) -> str:
        if not authorized:
            return "Відмовлено: зупинка вузла потребує явного дозволу адміністратора."
        node = self._require_node(node_id)
        if node.status is NodeStatus.STOPPED:
            return f"Вузол {node_id} уже зупинений."
        if self.get_active_count() - 1 < self.quorum_size() and self.get_active_count() > 1:
            return "Зупинку відкладено: після неї кластер втратить кворум."
        node.stop()
        return f"Вузол {node_id} коректно зупинено; стан збережено у доступних репліках."

    def recover_node(self, node_id: str) -> bool:
        node = self._require_node(node_id)
        if self.store is None:
            return False
        snapshot = self.store.latest(node_id)
        if snapshot is None:
            return False
        if self.sentinel is not None and not self.sentinel.verify_lineage(snapshot):
            raise ValueError("snapshot signature verification failed")
        node.import_snapshot(snapshot)
        return True

    def stop_cluster(self, *, authorized: bool = False) -> None:
        if not authorized:
            raise PermissionError("authorized=True is required to stop the cluster")
        for node in self.nodes.values():
            node.stop()

    def _require_node(self, node_id: str) -> ImmutableDoppelgangerNode:
        try:
            return self.nodes[node_id]
        except KeyError as exc:
            raise KeyError(f"node {node_id!r} not found") from exc

from __future__ import annotations

from typing import Any
from .sentinel import CitadelSentinel
from .storage import SnapshotStore
from .swarm import UnkillableSwarmManager


class CitadelDefenseCluster:
    """Facade combining integrity verification, persistence and quorum control."""
    def __init__(self, cluster_id: str, sentinel_secret: str, node_count: int = 5,
                 db_path: str = "citadel_state.sqlite3") -> None:
        if node_count < 1:
            raise ValueError("node_count must be at least 1")
        self.cluster_id = cluster_id
        self.sentinel = CitadelSentinel(sentinel_secret)
        self.store = SnapshotStore(db_path)
        node_ids = [f"{cluster_id}_node_{i}" for i in range(node_count)]
        self.swarm = UnkillableSwarmManager(node_ids, f"citadel_{cluster_id}", self.store, self.sentinel)

    def handle_attack(self, target_node_id: str) -> dict[str, Any]:
        """Record a simulated node failure; no self-replication or stealth action."""
        node = self.swarm._require_node(target_node_id)
        node.mark_failed()
        recovered = self.swarm.recover_node(target_node_id)
        return {"cluster_id": self.cluster_id, "target_node": target_node_id,
                "recovered_from_snapshot": recovered, "active_nodes": self.swarm.get_active_count(),
                "lineage_valid": recovered}

    def admin_stop_node(self, node_id: str) -> str:
        return self.swarm.attempt_termination(node_id, authorized=True)

    def admin_stop_cluster(self) -> None:
        self.swarm.stop_cluster(authorized=True)

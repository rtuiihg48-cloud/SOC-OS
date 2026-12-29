import sys
import tempfile
import unittest
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parents[1] / "library-imports"
sys.path.insert(0, str(MODULE_ROOT))

from CITADEL_RESILIENCE.meta_cube.citadel import (
    CitadelDefenseCluster, CitadelSentinel, SnapshotStore, UnkillableSwarmManager,
)


class CitadelResilienceTests(unittest.TestCase):
    def test_initial_nodes_and_unique_ids(self):
        swarm = UnkillableSwarmManager(["a", "b", "c"])
        self.assertEqual(swarm.get_active_count(), 3)
        with self.assertRaises(ValueError):
            UnkillableSwarmManager(["a", "a"])

    def test_admin_gate_and_quorum(self):
        swarm = UnkillableSwarmManager(["a", "b", "c"])
        self.assertIn("Відмовлено", swarm.attempt_termination("a"))
        self.assertIn("коректно зупинено", swarm.attempt_termination("a", authorized=True))
        self.assertEqual(swarm.get_active_count(), 2)
        self.assertIn("втратить кворум", swarm.attempt_termination("b", authorized=True))

    def test_snapshot_signature_and_tamper_detection(self):
        sentinel = CitadelSentinel("a sufficiently long test secret")
        snapshot = {"node_id": "n1", "version": 1, "state_payload": {"x": 1}}
        signed = sentinel.sign_snapshot(snapshot)
        self.assertTrue(sentinel.verify_snapshot(signed))
        signed["state_payload"]["x"] = 2
        self.assertFalse(sentinel.verify_snapshot(signed))

    def test_persistence_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SnapshotStore(Path(tmp) / "state.db")
            sentinel = CitadelSentinel("a sufficiently long test secret")
            swarm = UnkillableSwarmManager(["n1", "n2", "n3"], store=store, sentinel=sentinel)
            swarm.update_state("n1", {"counter": 42})
            swarm.nodes["n1"].mark_failed()
            self.assertTrue(swarm.recover_node("n1"))
            self.assertEqual(swarm.nodes["n1"].state_payload, {"counter": 42})

    def test_cluster_facade(self):
        with tempfile.TemporaryDirectory() as tmp:
            cluster = CitadelDefenseCluster("test", "a sufficiently long test secret", 3,
                                            str(Path(tmp) / "cluster.db"))
            report = cluster.handle_attack("test_node_0")
            self.assertTrue(report["recovered_from_snapshot"])
            self.assertEqual(report["active_nodes"], 3)
            cluster.admin_stop_cluster()
            self.assertEqual(cluster.swarm.get_active_count(), 0)

    def test_missing_node(self):
        swarm = UnkillableSwarmManager(["n1"])
        with self.assertRaises(KeyError):
            swarm.recover_node("missing")

import concurrent.futures
import sqlite3
import hashlib
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEP7 = ROOT / "step7_original"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(STEP7))
if "era_core" not in sys.modules:
    pkg = types.ModuleType("era_core")
    pkg.__path__ = [str(STEP7 / "era_core")]
    sys.modules["era_core"] = pkg

from era_core.persistent_knowledge_evolution import PersistentKnowledgeEvolution
from era_core.pke_evidence import EvidenceVerifier
from pke_idempotent_repository import PKEIdempotentRepositoryFacade
from pke_repository_service import RepositoryBoundaryError


class IdempotentRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = int(time.time())
        self.store = PersistentKnowledgeEvolution(Path(self.tmp.name) / "candidates.sqlite")
        self.keys = {"kernel-a": b"A" * 32, "kernel-b": b"B" * 32}
        self.facade = PKEIdempotentRepositoryFacade(
            self.store, EvidenceVerifier(self.keys, max_age_s=3600)
        )

    def tearDown(self):
        self.tmp.cleanup()

    def create(self, kernel, operation_id):
        content, provenance = {"claim": "stable fact"}, {"origin": kernel}
        digest = hashlib.sha256(json.dumps(
            content, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()).hexdigest()
        evidence = EvidenceVerifier.sign(
            evidence_id=f"{kernel}-evidence", issuer=kernel, subject_hash=digest,
            issued_at=self.now,
            payload={
                "schema": "pke.candidate.attestation.v1",
                "task_id": f"{kernel}-evidence", "confidence": 0.95,
                "provenance_hash": hashlib.sha256(json.dumps(
                    provenance, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                ).encode()).hexdigest(),
            },
            secret=self.keys[kernel],
        )
        return self.facade.create_verified_candidate({
            "operation_id": operation_id, "artifact_id": "fact",
            "kernel_id": kernel, "contour_id": f"c-{kernel}",
            "content": content, "provenance": provenance, "evidence": [evidence],
            "confidence": 0.95, "contradictions": [], "now": self.now,
        })

    def merge_payload(self, operation_id, a, b):
        return {
            "operation_id": operation_id,
            "sources": [
                {"artifact_id": "fact", "version": a["version"]},
                {"artifact_id": "fact", "version": b["version"]},
            ],
            "merged_kernel_id": "kernel-ab", "contour_id": "c-ab",
            "min_confidence": 0.8, "now": self.now,
        }

    def test_create_retry_returns_exact_original_result(self):
        first = self.create("kernel-a", "task-1:candidate-a")
        self.assertEqual(first, self.create("kernel-a", "task-1:candidate-a"))
        self.assertEqual(len(self.store.history("fact")), 1)

    def test_operation_receipts_are_append_only(self):
        self.create("kernel-a", "append-only:candidate-a")
        with sqlite3.connect(self.store.path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "UPDATE pke_operation_receipts SET response_json='{}' WHERE operation_id=?",
                    ("append-only:candidate-a",),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "DELETE FROM pke_operation_receipts WHERE operation_id=?",
                    ("append-only:candidate-a",),
                )

    def test_create_retry_accepts_fresh_signature_for_same_operation(self):
        first = self.create("kernel-a", "task-fresh-signature:candidate-a")
        content, provenance = {"claim": "stable fact"}, {"origin": "kernel-a"}
        digest = hashlib.sha256(json.dumps(
            content, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()).hexdigest()
        issued = self.now + 1
        evidence = EvidenceVerifier.sign(
            evidence_id="kernel-a-evidence", issuer="kernel-a", subject_hash=digest,
            issued_at=issued,
            payload={
                "schema": "pke.candidate.attestation.v1",
                "task_id": "kernel-a-evidence", "confidence": 0.95,
                "provenance_hash": hashlib.sha256(json.dumps(
                    provenance, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                ).encode()).hexdigest(),
            },
            secret=self.keys["kernel-a"],
        )
        replay = self.facade.create_verified_candidate({
            "operation_id": "task-fresh-signature:candidate-a",
            "artifact_id": "fact", "kernel_id": "kernel-a", "contour_id": "c-kernel-a",
            "content": content, "provenance": provenance, "evidence": [evidence],
            "confidence": 0.95, "contradictions": [], "now": issued,
        })
        self.assertEqual(first, replay)
        self.assertEqual(len(self.store.history("fact")), 1)

    def test_operation_id_payload_collision_fails_closed(self):
        self.create("kernel-a", "task-1:candidate-a")
        with self.assertRaises(RepositoryBoundaryError):
            self.create("kernel-b", "task-1:candidate-a")

    def test_merge_retry_returns_exact_original_version(self):
        a = self.create("kernel-a", "task-2:candidate-a")
        b = self.create("kernel-b", "task-2:candidate-b")
        payload = self.merge_payload("task-2:merge", a, b)
        first = self.facade.merge_verified_candidates(payload)
        self.assertEqual(first, self.facade.merge_verified_candidates(payload))
        self.assertEqual(first["version"], 3)
        self.assertEqual(len(self.store.history("fact")), 3)

    def test_concurrent_duplicate_merge_commits_one_version(self):
        a = self.create("kernel-a", "task-3:candidate-a")
        b = self.create("kernel-b", "task-3:candidate-b")
        payload = self.merge_payload("task-3:merge", a, b)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(
                lambda _: self.facade.merge_verified_candidates(payload), range(8)
            ))
        self.assertEqual({item["version"] for item in results}, {3})
        self.assertEqual(len(self.store.history("fact")), 3)

    def test_merge_receipt_survives_repository_reopen(self):
        a = self.create("kernel-a", "task-reopen:candidate-a")
        b = self.create("kernel-b", "task-reopen:candidate-b")
        payload = self.merge_payload("task-reopen:merge", a, b)
        first = self.facade.merge_verified_candidates(payload)
        reopened_store = PersistentKnowledgeEvolution(
            Path(self.tmp.name) / "candidates.sqlite"
        )
        reopened = PKEIdempotentRepositoryFacade(
            reopened_store, EvidenceVerifier(self.keys, max_age_s=3600)
        )
        self.assertEqual(first, reopened.merge_verified_candidates(payload))
        self.assertEqual(len(reopened_store.history("fact")), 3)

    def test_receipt_insert_failure_rolls_back_candidate_and_merge(self):
        with sqlite3.connect(self.store.path) as db:
            db.execute("""
                CREATE TRIGGER fail_create_receipt
                BEFORE INSERT ON pke_operation_receipts
                WHEN NEW.operation='create_verified_candidate'
                BEGIN SELECT RAISE(ABORT,'injected receipt failure'); END
            """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.create("kernel-a", "atomic-create")
        self.assertEqual(self.store.history("fact"), [])
        with sqlite3.connect(self.store.path) as db:
            db.execute("DROP TRIGGER fail_create_receipt")

        a = self.create("kernel-a", "atomic-create")
        b = self.create("kernel-b", "atomic-create-b")
        payload = self.merge_payload("atomic-merge", a, b)
        with sqlite3.connect(self.store.path) as db:
            db.execute("""
                CREATE TRIGGER fail_merge_receipt
                BEFORE INSERT ON pke_operation_receipts
                WHEN NEW.operation='merge_verified_candidates'
                BEGIN SELECT RAISE(ABORT,'injected receipt failure'); END
            """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.facade.merge_verified_candidates(payload)
        self.assertEqual(len(self.store.history("fact")), 2)
        with sqlite3.connect(self.store.path) as db:
            db.execute("DROP TRIGGER fail_merge_receipt")
        self.assertEqual(self.facade.merge_verified_candidates(payload)["version"], 3)

    def test_merge_rejects_source_content_hash_mismatch(self):
        a = self.create("kernel-a", "tamper:candidate-a")
        b = self.create("kernel-b", "tamper:candidate-b")
        with sqlite3.connect(self.store.path) as db:
            db.execute("DROP TRIGGER pke_versions_no_update")
            db.execute(
                "UPDATE knowledge_versions SET content_json=? WHERE artifact_id=? AND version=?",
                ('{"claim":"tampered"}', "fact", a["version"]),
            )
        with self.assertRaises(RepositoryBoundaryError):
            self.facade.merge_verified_candidates(
                self.merge_payload("tamper:merge", a, b)
            )
        with sqlite3.connect(self.store.path) as db:
            assert db.execute("SELECT COUNT(*) FROM knowledge_versions WHERE artifact_id='fact'").fetchone()[0] == 2

    def test_new_operation_id_is_a_distinct_intent(self):
        a = self.create("kernel-a", "task-4:candidate-a")
        b = self.create("kernel-b", "task-4:candidate-b")
        first = self.facade.merge_verified_candidates(
            self.merge_payload("task-4:merge", a, b)
        )
        second = self.facade.merge_verified_candidates(
            self.merge_payload("task-4:separate-intent", a, b)
        )
        self.assertEqual((first["version"], second["version"]), (3, 4))


if __name__ == "__main__":
    unittest.main()

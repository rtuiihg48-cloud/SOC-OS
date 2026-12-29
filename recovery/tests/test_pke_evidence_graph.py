from __future__ import annotations
import hashlib
import sqlite3
from pathlib import Path
import sys
import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1] / "library-imports" / "PKE_STEP4"
sys.path.insert(0, str(MODULE_ROOT))

from era_core import EvidenceVerifier, EvidenceVerificationError, VersionedKnowledgeGraph, KnowledgeGraphError, canonical_json


def _fixture():
    secret = b"e" * 32
    content = {"concept": "alpha", "value": 42}
    digest = hashlib.sha256(canonical_json(content).encode()).hexdigest()
    now = 2_000_000_000
    verifier = EvidenceVerifier({"kernel-a": secret}, max_age_s=3600)
    evidence = EvidenceVerifier.sign(evidence_id="ev-1", issuer="kernel-a",
        subject_hash=digest, issued_at=now, payload={"method": "test", "result": "observed"}, secret=secret)
    return verifier, evidence, digest, now


def test_evidence_signature_and_content_binding():
    verifier, evidence, digest, now = _fixture()
    verified = verifier.verify(evidence, expected_subject_hash=digest, now=now)
    assert verified.evidence_id == "ev-1"
    tampered = dict(evidence)
    tampered["payload"] = {"method": "test", "result": "changed"}
    with pytest.raises(EvidenceVerificationError, match="signature"):
        verifier.verify(tampered, expected_subject_hash=digest, now=now)


def test_evidence_rejects_expired_untrusted_and_wrong_subject():
    verifier, evidence, digest, now = _fixture()
    with pytest.raises(EvidenceVerificationError, match="expired"):
        verifier.verify(evidence, expected_subject_hash=digest, now=now + 4000)
    with pytest.raises(EvidenceVerificationError, match="subject"):
        verifier.verify(evidence, expected_subject_hash="0" * 64, now=now)
    untrusted = dict(evidence, issuer="unknown")
    with pytest.raises(EvidenceVerificationError, match="untrusted"):
        verifier.verify(untrusted, expected_subject_hash=digest, now=now)


def test_graph_appends_versions_and_validates_evidence(tmp_path):
    verifier, evidence, digest, now = _fixture()
    verified = verifier.verify(evidence, expected_subject_hash=digest, now=now)
    graph = VersionedKnowledgeGraph(tmp_path / "graph.sqlite3")
    nodes = [{"id":"n1","type":"concept","properties":{"name":"alpha"},"evidence_ids":["ev-1"]},
             {"id":"n2","type":"value","properties":{"value":42},"evidence_ids":["ev-1"]}]
    edges = [{"source":"n1","target":"n2","relation":"has_value","evidence_ids":["ev-1"]}]
    first = graph.append_snapshot("g", nodes, edges, {"kernel":"A"}, [verified])
    second = graph.append_snapshot("g", nodes, edges, {"kernel":"B"}, [verified])
    assert (first["version"], second["version"]) == (1, 2)
    assert len(graph.history("g")) == 2
    with pytest.raises(KnowledgeGraphError, match="endpoint"):
        graph.append_snapshot("bad", nodes, [{"source":"n1","target":"missing","relation":"x","evidence_ids":["ev-1"]}], {"kernel":"A"}, [verified])


def test_graph_history_rejects_update_and_delete(tmp_path):
    verifier, evidence, digest, now = _fixture()
    verified = verifier.verify(evidence, expected_subject_hash=digest, now=now)
    path = tmp_path / "graph.sqlite3"
    graph = VersionedKnowledgeGraph(path)
    graph.append_snapshot("g", [{"id":"n","type":"concept","properties":{},"evidence_ids":["ev-1"]}], [], {"source":"A"}, [verified])
    db = sqlite3.connect(path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("DELETE FROM graph_versions WHERE graph_id='g'")
        db.rollback()
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE graph_versions SET version=2 WHERE graph_id='g'")
        db.rollback()
    finally:
        db.close()

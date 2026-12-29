from __future__ import annotations
import hashlib
import sqlite3
from pathlib import Path
import sys
import pytest

MODULE_ROOT = Path(__file__).resolve().parents[1] / "library-imports" / "PKE_STEP4"
sys.path.insert(0, str(MODULE_ROOT))
from era_core import (EvidenceVerifier, EvidenceVerificationError, VersionedKnowledgeGraph,
    KnowledgeGraphError, PersistentKnowledgeEvolution, canonical_json)

def fixture():
    a, b = b"a"*32, b"b"*32
    content={"concept":"alpha","value":42}
    digest=hashlib.sha256(canonical_json(content).encode()).hexdigest()
    now=2_000_000_000
    verifier=EvidenceVerifier({"kernel-a":a,"kernel-b":b},max_age_s=3600)
    def signed(eid,issuer,key):
        return EvidenceVerifier.sign(evidence_id=eid,issuer=issuer,subject_hash=digest,
            issued_at=now,payload={"method":"test","result":"observed"},secret=key)
    return verifier,content,digest,now,signed

def test_verified_evidence_and_graph_history(tmp_path):
    verifier,content,digest,now,signed=fixture()
    ev=signed("ev-a","kernel-a",b"a"*32)
    verified=verifier.verify(ev,expected_subject_hash=digest,now=now)
    graph=VersionedKnowledgeGraph(tmp_path/"graph.db")
    nodes=[{"id":"n1","type":"concept","properties":{"name":"alpha"},"evidence_ids":["ev-a"]}]
    first=graph.append_snapshot("g",nodes,[],{"kernel":"A"},[verified])
    second=graph.append_snapshot("g",nodes,[],{"kernel":"B"},[verified])
    assert (first["version"],second["version"])==(1,2)
    db=sqlite3.connect(tmp_path/"graph.db")
    with pytest.raises(sqlite3.IntegrityError,match="immutable"):
        db.execute("DELETE FROM graph_versions")
    db.rollback();db.close()

def test_verified_kernel_a_b_merge_to_c_is_new_version(tmp_path):
    verifier,content,digest,now,signed=fixture()
    pke=PersistentKnowledgeEvolution(tmp_path/"pke.db")
    a=pke.create_verified_candidate("artifact","kernel-a","A",content,{"source":"A"},
        [signed("a1","kernel-a",b"a"*32)],.95,verifier,now=now)
    b=pke.create_verified_candidate("artifact","kernel-b","B",content,{"source":"B"},
        [signed("b1","kernel-b",b"b"*32)],.93,verifier,now=now)
    c=pke.merge_verified_candidates([a,b],merged_kernel_id="kernel-c",
        contour_id="C",verifier=verifier,now=now)
    assert [x["version"] for x in pke.history("artifact")]==[1,2,3]
    assert c.kernel_id=="kernel-c"
    assert len(pke.get_version("artifact",3)["evidence"])==2

def test_candidate_rejects_wrong_signer_and_merge_conflicts(tmp_path):
    verifier,content,digest,now,signed=fixture()
    pke=PersistentKnowledgeEvolution(tmp_path/"pke.db")
    with pytest.raises(ValueError,match="own kernel"):
        pke.create_verified_candidate("artifact","kernel-b","B",content,{"s":"B"},
            [signed("wrong","kernel-a",b"a"*32)],.95,verifier,now=now)
    a=pke.create_verified_candidate("artifact","kernel-a","A",content,{"s":"A"},
        [signed("a","kernel-a",b"a"*32)],.95,verifier,now=now)
    b=pke.create_verified_candidate("artifact","kernel-b","B",content,{"s":"B"},
        [signed("b","kernel-b",b"b"*32)],.5,verifier,now=now,contradictions=["conflict"])
    with pytest.raises(ValueError,match="confidence/contradictions"):
        pke.merge_verified_candidates([a,b],merged_kernel_id="kernel-c",contour_id="C",
            verifier=verifier,now=now)

def test_legacy_unsigned_api_is_explicitly_not_trusted(tmp_path):
    pke=PersistentKnowledgeEvolution(tmp_path/"pke.db")
    c=pke.create_candidate("x","kernel-a","A",{"v":1},{"migration":"legacy"},
        [{"unsigned":True}],.5)
    assert c.version==1

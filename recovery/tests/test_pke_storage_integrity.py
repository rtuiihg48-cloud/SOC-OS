"""Persistence invariants: append-only versions and rollback-safe SQLite writes."""
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]/"library-imports"/"PKE_STEP4"
sys.path.insert(0,str(ROOT))
from era_core import (PersistentKnowledgeEvolution, VersionedKnowledgeGraph,
    PersistentIntelligenceMemory, VerifiedEvidence)

def test_knowledge_versions_reject_update_and_delete(tmp_path):
    store=PersistentKnowledgeEvolution(tmp_path/"knowledge.db")
    candidate=store.create_candidate("a","kernel-a","contour-a",{"v":1},{"source":"test"},
        [{"unsigned":"migration-only"}],.9)
    with store._connect() as db:
        with pytest.raises(Exception,match="immutable"):
            db.execute("UPDATE knowledge_versions SET confidence=0 WHERE artifact_id='a' AND version=1")
        with pytest.raises(Exception,match="immutable"):
            db.execute("DELETE FROM knowledge_versions WHERE artifact_id='a' AND version=1")
    assert store.get_version("a",candidate.version)["content"]=={"v":1}
    assert len(store.history("a"))==1

def test_graph_versions_reject_update_and_delete(tmp_path):
    graph=VersionedKnowledgeGraph(tmp_path/"graph.db")
    evidence=VerifiedEvidence("ev-1","kernel-a","a"*64,2_000_000_000,{"ok":True},"b"*64)
    snap=graph.append_snapshot("g",[{"id":"n1","type":"fact","properties":{"v":1},
        "evidence_ids":["ev-1"]}],[],{"source":"test"},[evidence])
    with graph._connect() as db:
        with pytest.raises(Exception,match="immutable"):
            db.execute("UPDATE graph_versions SET content_hash='bad' WHERE graph_id='g' AND version=1")
        with pytest.raises(Exception,match="immutable"):
            db.execute("DELETE FROM graph_versions WHERE graph_id='g' AND version=1")
    assert graph.get_version("g",1)["content_hash"]==snap["content_hash"]
    assert len(graph.history("g"))==1

def test_interrupted_knowledge_write_rolls_back_cleanly(tmp_path):
    path=tmp_path/"knowledge.db"
    store=PersistentKnowledgeEvolution(path)
    db=store._connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO knowledge_versions
          (artifact_id,version,kernel_id,contour_id,content_json,content_hash,
           provenance_json,evidence_json,confidence,contradictions_json,merged_from_json)
          VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
          ("interrupted",1,"kernel-a","c","{}","invalid","{}","[]",.9,"[]","[]"))
        db.rollback()
    finally:
        db.close()
    assert store.history("interrupted")==[]
    saved=store.create_candidate("interrupted","kernel-a","c",{"ok":True},{"source":"retry"},
        [{"unsigned":"migration-only"}],.9)
    assert saved.version==1
    assert store.get_version("interrupted",1)["content"]=={"ok":True}

def test_interrupted_graph_write_rolls_back_cleanly(tmp_path):
    path=tmp_path/"graph.db"
    graph=VersionedKnowledgeGraph(path)
    db=graph._connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO graph_versions
          (graph_id,version,nodes_json,edges_json,provenance_json,evidence_ids_json,content_hash)
          VALUES(?,?,?,?,?,?,?)""",("g",1,"[]","[]","{}","[]","invalid"))
        db.rollback()
    finally:
        db.close()
    assert graph.history("g")==[]
    evidence=VerifiedEvidence("ev","kernel-a","a"*64,2_000_000_000,{"ok":True},"b"*64)
    graph.append_snapshot("g",[{"id":"n","type":"fact","properties":{},"evidence_ids":["ev"]}],
        [],{"retry":True},[evidence])
    assert graph.get_version("g",1) is not None

def test_interrupted_memory_write_rolls_back_and_allows_retry(tmp_path):
    memory=PersistentIntelligenceMemory(tmp_path/"memory.db")
    db=memory._connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO memory_events VALUES(?,?,?,?,?,?)",
            ("event-1","tenant-a","candidate",'{"v":1}',"bad-hash","2026-12-29T00:00:00+00:00"))
        db.rollback()
    finally:
        db.close()
    assert memory.recent_events("tenant-a")==[]
    assert memory.append_event("event-1","tenant-a","candidate",{"v":1})
    assert len(memory.recent_events("tenant-a"))==1

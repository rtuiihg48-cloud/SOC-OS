import hashlib
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]/"library-imports"/"PKE_STEP4"
sys.path.insert(0,str(ROOT))
from era_core import EvidenceVerifier, PersistentKnowledgeEvolution, VersionedKnowledgeGraph
from era_core.pke_orchestrator import KernelABCOrchestrator

def setup(tmp_path):
    secrets={"kernel-a":b"a"*32,"kernel-b":b"b"*32}
    verifier=EvidenceVerifier(secrets,max_age_s=600)
    store=PersistentKnowledgeEvolution(tmp_path/"pke.db")
    graph=VersionedKnowledgeGraph(tmp_path/"graph.db")
    orch=KernelABCOrchestrator(store,verifier,graph,kernel_secrets=secrets)
    return orch,store

def output(value=7,confidence=.95,contradictions=None,nodes=None):
    ids=["artifact:kernel-a:contour-a","artifact:kernel-b:contour-b"]
    return {"content":{"answer":value},"provenance":{"method":"independent-sim"},
      "confidence":confidence,"contradictions":contradictions or [],
      "nodes":nodes if nodes is not None else [{"id":"answer","type":"fact",
        "properties":{"value":value},"evidence_ids":ids}],"edges":[]}

def run(orch,a=None,b=None):
    return orch.run_cycle(artifact_id="artifact",graph_id="graph",contour_a="contour-a",
      contour_b="contour-b",runner_a=lambda:a or output(),runner_b=lambda:b or output(),now=2_000_000_000)

def test_agreement_merges_and_writes_versioned_graph(tmp_path):
    orch,store=setup(tmp_path); result=run(orch)
    assert result.status=="MERGED"
    assert result.merged_candidate.version==3
    assert result.graph_snapshot["version"]==1
    assert len(result.graph_snapshot["evidence_ids"])==2

def test_disagreement_and_low_confidence_are_quarantined(tmp_path):
    orch,store=setup(tmp_path)
    assert run(orch,output(1),output(2)).status=="QUARANTINED_DISAGREEMENT"
    assert len(store.history("artifact"))==2
    orch,store=setup(tmp_path/"second")
    assert run(orch,output(confidence=.5),output()).status=="QUARANTINED_LOW_CONFIDENCE"

def test_graph_disagreement_blocks_merge(tmp_path):
    orch,store=setup(tmp_path)
    b=output(nodes=[{"id":"different","type":"fact","properties":{},
      "evidence_ids":["artifact:kernel-a:contour-a","artifact:kernel-b:contour-b"]}])
    result=run(orch,output(),b)
    assert result.status=="QUARANTINED_GRAPH_DISAGREEMENT"
    assert len(store.history("artifact"))==2

def test_bad_kernel_output_fails_closed(tmp_path):
    orch,_=setup(tmp_path)
    with pytest.raises(RuntimeError,match="missing"):
        run(orch,{},{})

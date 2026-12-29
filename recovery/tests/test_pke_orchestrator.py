import hashlib
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]/"library-imports"/"PKE_STEP4"
sys.path.insert(0,str(ROOT))
from era_core import EvidenceVerifier, PersistentKnowledgeEvolution, VersionedKnowledgeGraph, PersistentIntelligenceMemory, canonical_json
from era_core.pke_orchestrator import KernelABCOrchestrator

def setup(tmp_path):
    tmp_path.mkdir(parents=True,exist_ok=True)
    secrets={"kernel-a":b"a"*32,"kernel-b":b"b"*32}
    verifier=EvidenceVerifier(secrets,max_age_s=600)
    store=PersistentKnowledgeEvolution(tmp_path/"pke.db")
    graph=VersionedKnowledgeGraph(tmp_path/"graph.db")
    return KernelABCOrchestrator(store,verifier,graph,kernel_secrets=secrets),store

def output(value=7,confidence=.95,contradictions=None,nodes=None):
    ids=["artifact:kernel-a:contour-a","artifact:kernel-b:contour-b"]
    return {"content":{"answer":value},"provenance":{"method":"independent-sim"},
      "confidence":confidence,"contradictions":contradictions or [],
      "nodes":nodes if nodes is not None else [{"id":"answer","type":"fact",
        "properties":{"value":value},"evidence_ids":ids}],"edges":[]}

def run(orch,a=None,b=None):
    return orch.run_cycle(artifact_id="artifact",graph_id="graph",contour_a="contour-a",
      contour_b="contour-b",runner_a=lambda:output() if a is None else a,
      runner_b=lambda:output() if b is None else b,now=2_000_000_000)

def test_agreement_merges_and_writes_versioned_graph(tmp_path):
    orch,store=setup(tmp_path); result=run(orch)
    assert result.status=="MERGED"
    assert result.merged_candidate.version==3
    assert result.graph_snapshot["version"]==1
    assert len(result.graph_snapshot["evidence_ids"])==2

def test_disagreement_and_low_confidence_are_quarantined(tmp_path):
    orch,store=setup(tmp_path/"first")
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
        orch.run_cycle(artifact_id="x",graph_id="g",contour_a="a",contour_b="b",
          runner_a=lambda:{},runner_b=lambda:output(),now=2_000_000_000)

def test_memory_storage_is_idempotent_and_tenant_scoped(tmp_path):
    memory=PersistentIntelligenceMemory(tmp_path/"memory.db")
    assert memory.append_event("e1","tenant-a","candidate",{"v":1})
    assert not memory.append_event("e1","tenant-a","candidate",{"v":1})
    with pytest.raises(ValueError,match="conflicts"):
        memory.append_event("e1","tenant-b","candidate",{"v":2})
    result={"accepted":True}
    digest=hashlib.sha256(canonical_json(result).encode()).hexdigest()
    memory.save_verified_result("task-1","tenant-a",digest,result)
    assert memory.get_verified_result("task-1",tenant_id="tenant-a")["result"]==result
    with pytest.raises(PermissionError):
        memory.get_verified_result("task-1",tenant_id="tenant-b")

def test_secure_runner_requires_both_kernel_identities(tmp_path):
    from era_core import SecureKernelTaskRunner
    orch,_=setup(tmp_path)
    with pytest.raises(ValueError,match="both kernel"):
        SecureKernelTaskRunner(orch,object(),{"kernel-a":"token"},tenant_id="tenant-a")
    with pytest.raises(ValueError,match="positive"):
        SecureKernelTaskRunner(orch,object(),{"kernel-a":"a","kernel-b":"b"},
            tenant_id="tenant-a",task_timeout_s=0)

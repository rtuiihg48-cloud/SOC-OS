"""Reconstructed local Kernel A/B/C PKE orchestration adapter.

The original STEP7 archive was independently verified. This repository module
is a reviewed adaptation, not a byte-identical source import. Callbacks execute
in-process; they do not prove physical or administrative independence.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
from typing import Any, Callable
from .pke_evidence import EvidenceVerifier
from .persistent_knowledge_evolution import PersistentKnowledgeEvolution, KnowledgeCandidate
from .pke_knowledge_graph import VersionedKnowledgeGraph

@dataclass(frozen=True)
class KernelRun:
    kernel_id: str
    contour_id: str
    candidate: KnowledgeCandidate

@dataclass(frozen=True)
class PKECycleResult:
    status: str
    runs: tuple[KernelRun, ...]
    merged_candidate: KnowledgeCandidate | None
    graph_snapshot: dict[str, Any] | None
    reason: str | None = None

class PKEOrchestrationError(RuntimeError):
    pass

class KernelABCOrchestrator:
    def __init__(self, store: PersistentKnowledgeEvolution, verifier: EvidenceVerifier,
                 graph: VersionedKnowledgeGraph, *, kernel_secrets: dict[str, bytes],
                 merged_kernel_id: str = "kernel-c", min_confidence: float = .8):
        if len(kernel_secrets) < 2 or not all(kernel_secrets):
            raise ValueError("at least two named kernel secrets are required")
        if not 0 <= min_confidence <= 1:
            raise ValueError("min_confidence must be between 0 and 1")
        self.store, self.verifier, self.graph = store, verifier, graph
        self.kernel_secrets = dict(kernel_secrets)
        self.merged_kernel_id, self.min_confidence = merged_kernel_id, min_confidence

    def run_cycle(self, *, artifact_id: str, graph_id: str, contour_a: str, contour_b: str,
                  runner_a: Callable[[], dict[str, Any]], runner_b: Callable[[], dict[str, Any]],
                  now: int, merge_contour: str = "contour-c") -> PKECycleResult:
        if not all((artifact_id, graph_id, contour_a, contour_b)) or contour_a == contour_b:
            raise ValueError("artifact, graph and distinct contour IDs are required")
        runs=[]
        for kid, contour, runner in (("kernel-a",contour_a,runner_a),("kernel-b",contour_b,runner_b)):
            secret=self.kernel_secrets.get(kid)
            if secret is None: raise PKEOrchestrationError(f"missing signing key for {kid}")
            output=runner()
            required={"content","provenance","confidence","nodes","edges"}
            if not isinstance(output,dict) or not required.issubset(output):
                raise PKEOrchestrationError(f"{kid} output missing required fields")
            content=output["content"]
            if not isinstance(content,dict): raise PKEOrchestrationError("kernel content must be an object")
            content_hash=hashlib.sha256(json.dumps(content,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
            graph_material={"nodes":output["nodes"],"edges":output["edges"]}
            graph_hash=hashlib.sha256(json.dumps(graph_material,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
            evidence=EvidenceVerifier.sign(evidence_id=f"{artifact_id}:{kid}:{contour}",issuer=kid,
                subject_hash=content_hash,issued_at=now,payload={"graph_hash":graph_hash,"contour_id":contour},
                secret=secret)
            provenance=dict(output["provenance"],graph_nodes=output["nodes"],graph_edges=output["edges"])
            candidate=self.store.create_verified_candidate(artifact_id,kid,contour,content,provenance,
                [evidence],float(output["confidence"]),self.verifier,now=now,
                contradictions=list(output.get("contradictions",[])))
            runs.append(KernelRun(kid,contour,candidate))
        pair=tuple(runs)
        if pair[0].candidate.content_hash != pair[1].candidate.content_hash:
            return PKECycleResult("QUARANTINED_DISAGREEMENT",pair,None,None,"Kernel A/B content hashes differ")
        if any(r.candidate.contradictions for r in pair):
            return PKECycleResult("QUARANTINED_CONTRADICTION",pair,None,None,"Kernel contradiction reported")
        if any(r.candidate.confidence < self.min_confidence for r in pair):
            return PKECycleResult("QUARANTINED_LOW_CONFIDENCE",pair,None,None,"Confidence below threshold")
        records=[self.store.get_version(artifact_id,r.candidate.version) for r in pair]
        proposals=[{"nodes":x["provenance"]["graph_nodes"],"edges":x["provenance"]["graph_edges"]} for x in records]
        canonical=[json.dumps(x,sort_keys=True,separators=(",",":")) for x in proposals]
        if canonical[0] != canonical[1]:
            return PKECycleResult("QUARANTINED_GRAPH_DISAGREEMENT",pair,None,None,"Kernel graph proposals differ")
        graph_hash=hashlib.sha256(canonical[0].encode()).hexdigest()
        verified=[]
        for run,record in zip(pair,records):
            items=[self.verifier.verify(e,expected_subject_hash=run.candidate.content_hash,now=now) for e in record["evidence"]]
            if not any(e.issuer==run.kernel_id and e.payload.get("graph_hash")==graph_hash for e in items):
                return PKECycleResult("QUARANTINED_GRAPH_EVIDENCE",pair,None,None,"Evidence does not bind graph")
            verified.extend(items)
        merged=self.store.merge_verified_candidates([r.candidate for r in pair],
            merged_kernel_id=self.merged_kernel_id,contour_id=merge_contour,
            verifier=self.verifier,min_confidence=self.min_confidence,now=now)
        snapshot=self.graph.append_snapshot(graph_id,proposals[0]["nodes"],proposals[0]["edges"],
            {"merge":"kernel-a-b-agreement","merged_candidate_version":merged.version,
             "source_kernels":[r.kernel_id for r in pair]},verified)
        return PKECycleResult("MERGED",pair,merged,snapshot)

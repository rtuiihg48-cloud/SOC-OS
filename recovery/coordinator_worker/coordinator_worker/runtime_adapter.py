from __future__ import annotations
import json, math, re, uuid
from typing import Any, Callable
from .journal import TaskJournal, TaskRecord, TaskState

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")
MAX_TASK_BYTES = 48 * 1024
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED = {"artifact_id", "content", "provenance", "confidence", "kernel_a_contour_id",
             "kernel_b_contour_id", "merged_contour_id", "min_confidence", "graph_id", "nodes", "edges"}

class CoordinatorRuntimeError(RuntimeError): pass

class PKECoordinatorRuntime:
    """Orchestrate dual-kernel candidate signing, verified merge, graph attestation and saga publication.

    Production transports use the existing pke_runtime.kernel_worker and pke_data_service clients.
    The transports are injectable so orchestration can be tested without weakening process ACLs.
    """
    def __init__(self, journal: TaskJournal, *, actor_uid: int, data_socket: str,
                 kernel_a_socket: str, kernel_b_socket: str,
                 worker_submit: Callable | None = None, data_call: Callable | None = None):
        paths=(data_socket,kernel_a_socket,kernel_b_socket)
        if not all(isinstance(x,str) and x.startswith("/") for x in paths):
            raise ValueError("all runtime socket paths must be absolute")
        if len(set(paths)) != 3: raise ValueError("runtime sockets must be distinct")
        if isinstance(actor_uid,bool) or not isinstance(actor_uid,int) or actor_uid<0:
            raise ValueError("actor_uid must be a non-negative integer")
        if worker_submit is None:
            from pke_runtime.kernel_worker import submit_task
            worker_submit=submit_task
        if data_call is None:
            from pke_data_service import call_service
            data_call=lambda path,op,payload,request_id: call_service(path,op,payload,request_id=request_id)
        self.journal,self.actor_uid=journal,actor_uid
        self.data_socket=data_socket
        self.kernel_sockets={"kernel-a":kernel_a_socket,"kernel-b":kernel_b_socket}
        self.worker_submit,self.data_call=worker_submit,data_call

    @staticmethod
    def _validate(task_id: str,p: dict[str,Any]):
        if not isinstance(task_id,str) or not _ID.fullmatch(task_id) or len(task_id)>48:
            raise ValueError("task_id must be a safe identifier of at most 48 characters")
        if not isinstance(p,dict) or set(p)!=_REQUIRED: raise ValueError("invalid PKE workflow fields")
        for k in ("artifact_id","kernel_a_contour_id","kernel_b_contour_id","merged_contour_id","graph_id"):
            if not isinstance(p[k],str) or not _ID.fullmatch(p[k]): raise ValueError(f"invalid {k}")
        for k in ("content","provenance"):
            if not isinstance(p[k],dict) or not p[k]: raise ValueError(f"{k} must be a non-empty object")
        for k in ("confidence","min_confidence"):
            v=p[k]
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1:
                raise ValueError(f"{k} must be finite and in [0,1]")
        if p["confidence"]<p["min_confidence"]: raise ValueError("confidence is below merge threshold")
        if not isinstance(p["nodes"],list) or not isinstance(p["edges"],list): raise ValueError("nodes and edges must be arrays")
        encoded=json.dumps(p,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")
        if len(encoded)>MAX_TASK_BYTES: raise ValueError("task payload exceeds the 48 KiB Coordinator ingress budget")

    def _advance(self,rec,state,detail=None):
        return self.journal.transition(rec.task_id,rec.version,state,self.actor_uid,detail=detail)
    def _data(self,task_id,op,payload,suffix):
        return self.data_call(self.data_socket,op,payload,f"coord-{task_id}-{suffix}-{uuid.uuid4().hex}")
    def _worker(self,kernel,task):
        return self.worker_submit(self.kernel_sockets[kernel],task)

    def _operation(self, task_id, operation_id, operation, request, invoke):
        receipt, _created = self.journal.begin_operation(
            task_id, operation_id, operation, request
        )
        if receipt["status"] == "COMPLETED":
            return receipt["result"]
        result = invoke()
        return self.journal.complete_operation(task_id, operation_id, result)

    def execute(self,task_id,payload):
        try:
            self._validate(task_id,payload)
        except Exception as exc:
            # Ingress persists the task before handing it to the executor. If
            # validation fails, make that durable record terminal instead of
            # leaving a RECEIVED task to be retried on every service restart.
            try:
                existing = self.journal.get(task_id) if isinstance(task_id, str) else None
                if existing is not None and existing.state == TaskState.RECEIVED:
                    self.journal.transition(
                        task_id, existing.version, TaskState.REJECTED, self.actor_uid,
                        detail={"reason": "input_validation_failed",
                                "exception_type": type(exc).__name__},
                        error="input_validation_failed",
                    )
            except Exception:
                pass
            raise
        rec,created=self.journal.submit(task_id,payload,self.actor_uid)
        if rec.state in {TaskState.VERIFIED,TaskState.REJECTED,TaskState.FAILED,TaskState.CANCELLED}: return rec
        if not created:
            if rec.state in {TaskState.RECEIVED,TaskState.VALIDATED}:
                if rec.state==TaskState.RECEIVED: rec=self._advance(rec,TaskState.VALIDATED)
                rec=self._advance(rec,TaskState.QUEUED,{"resume":True})
            else:
                if rec.state!=TaskState.RECOVERY_REQUIRED:
                    rec=self._advance(rec,TaskState.RECOVERY_REQUIRED,{"resume_requested":True})
                rec=self._advance(rec,TaskState.QUEUED,{"resume":True})
        try:
            if rec.state==TaskState.RECEIVED: rec=self._advance(rec,TaskState.VALIDATED)
            if rec.state==TaskState.VALIDATED: rec=self._advance(rec,TaskState.QUEUED)
            rec=self._advance(rec,TaskState.DISPATCHED)
            rec=self._advance(rec,TaskState.EXECUTING)
            candidates={}
            for kernel,short,contour in (("kernel-a","ka",payload["kernel_a_contour_id"]),("kernel-b","kb",payload["kernel_b_contour_id"])):
                worker_task={"task_id":f"{task_id}.{short}.candidate","operation":"create_candidate",
                    "artifact_id":payload["artifact_id"],"contour_id":contour,"content":payload["content"],
                    "provenance":payload["provenance"],"confidence":payload["confidence"]}
                result=self._operation(task_id,f"pke-candidate:{worker_task['task_id']}",
                    "kernel:create_candidate",worker_task,lambda:self._worker(kernel,worker_task))
                candidate=result.get("candidate") if isinstance(result,dict) else None
                if (not isinstance(candidate,dict) or candidate.get("kernel_id")!=kernel
                        or candidate.get("artifact_id")!=payload["artifact_id"]
                        or isinstance(candidate.get("version"),bool)
                        or not isinstance(candidate.get("version"),int) or candidate["version"]<1):
                    raise CoordinatorRuntimeError(f"{kernel} returned an invalid candidate response")
                candidates[kernel]=candidate
            rec=self._advance(rec,TaskState.EVIDENCE_PENDING,{"candidate_versions":{k:v["version"] for k,v in candidates.items()}})
            rec=self._advance(rec,TaskState.MERGING)
            merge_payload={"operation_id":f"pke-merge:{task_id}","sources":[
                {"artifact_id":payload["artifact_id"],"version":candidates["kernel-a"]["version"]},
                {"artifact_id":payload["artifact_id"],"version":candidates["kernel-b"]["version"]}],
                "merged_kernel_id":"kernel-ab","contour_id":payload["merged_contour_id"],"min_confidence":payload["min_confidence"]}
            merged=self._operation(task_id,merge_payload["operation_id"],"data:merge_verified_candidates",
                merge_payload,lambda:self._data(task_id,"merge_verified_candidates",merge_payload,"merge"))
            if (not isinstance(merged,dict) or merged.get("artifact_id")!=payload["artifact_id"]
                    or isinstance(merged.get("version"),bool) or not isinstance(merged.get("version"),int)
                    or merged["version"]<1):
                raise CoordinatorRuntimeError("Data Service returned an invalid merged-candidate reference")
            ref={"artifact_id":payload["artifact_id"],"version":merged["version"]}
            stored=self._operation(task_id,f"pke-read-merged:{task_id}","data:read_candidate",ref,
                lambda:self._data(task_id,"read_candidate",ref,"read-merged"))
            candidate_hash=stored.get("content_hash") if isinstance(stored,dict) else None
            if (not isinstance(stored,dict) or stored.get("artifact_id")!=payload["artifact_id"]
                    or stored.get("version")!=ref["version"] or not isinstance(candidate_hash,str)
                    or not _SHA256.fullmatch(candidate_hash)):
                raise CoordinatorRuntimeError("merged candidate has no valid content hash")
            provenance={"candidate_ref":ref,"candidate_content_hash":candidate_hash,"method":"dual-kernel-confirmation"}
            operation_id=f"pke-{task_id}"
            evidence_ids={"kernel-a":f"graph-{task_id}-a","kernel-b":f"graph-{task_id}-b"}
            attestations=[]; subject_hash=None
            for kernel,short in (("kernel-a","ka"),("kernel-b","kb")):
                worker_task={"task_id":f"{task_id}.{short}.attest","operation":"attest_graph",
                    "operation_id":operation_id,"candidate_ref":ref,"candidate_content_hash":candidate_hash,
                    "graph_id":payload["graph_id"],"nodes":payload["nodes"],"edges":payload["edges"],
                    "provenance":provenance,"evidence_ids":evidence_ids}
                att=self._operation(task_id,f"pke-attest:{task_id}:{kernel}","kernel:attest_graph",
                    worker_task,lambda:self._worker(kernel,worker_task))
                evidence=att.get("evidence") if isinstance(att,dict) else None
                if (not isinstance(evidence,dict) or evidence.get("issuer")!=kernel
                        or evidence.get("evidence_id")!=evidence_ids[kernel]
                        or not isinstance(att.get("subject_hash"),str)
                        or not _SHA256.fullmatch(att["subject_hash"])):
                    raise CoordinatorRuntimeError(f"{kernel} returned an invalid graph attestation")
                if subject_hash is not None and att["subject_hash"]!=subject_hash:
                    raise CoordinatorRuntimeError("kernel graph attestations do not bind the same subject")
                subject_hash=att["subject_hash"]; attestations.append(att["evidence"])
            rec=self._advance(rec,TaskState.PUBLISHING,{"candidate_ref":ref,"graph_subject_hash":subject_hash})
            publish_payload={"candidate_ref":ref,"graph_payload":{
                "operation_id":operation_id,"graph_id":payload["graph_id"],"nodes":payload["nodes"],
                "edges":payload["edges"],"provenance":provenance,"evidence":attestations}}
            published=self._operation(task_id,f"pke-publish:{task_id}","data:publish_candidate_graph",
                publish_payload,lambda:self._data(task_id,"publish_candidate_graph",publish_payload,"publish"))
            return self.journal.transition(task_id,rec.version,TaskState.VERIFIED,self.actor_uid,
                detail={"published":True,"graph_id":payload["graph_id"]},result=published)
        except Exception as exc:
            current=self.journal.get(task_id)
            if current and current.state not in {TaskState.VERIFIED,TaskState.REJECTED,TaskState.FAILED,TaskState.CANCELLED,TaskState.RECOVERY_REQUIRED}:
                try:
                    self.journal.transition(task_id,current.version,TaskState.RECOVERY_REQUIRED,self.actor_uid,
                        detail={"reason":"runtime_step_failed","exception_type":type(exc).__name__},error=type(exc).__name__)
                except Exception: pass
            raise

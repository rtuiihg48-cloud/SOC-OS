from coordinator_worker.journal import TaskJournal,TaskState
from coordinator_worker.runtime_adapter import PKECoordinatorRuntime
import pytest

PAYLOAD={"artifact_id":"fact-1","content":{"claim":"shared"},"provenance":{"source":"test"},"confidence":0.95,
"kernel_a_contour_id":"a-contour","kernel_b_contour_id":"b-contour","merged_contour_id":"ab-contour","min_confidence":0.8,
"graph_id":"graph-1","nodes":[{"id":"n1","type":"claim","properties":{"text":"shared"},"evidence_ids":["graph-task-1-a","graph-task-1-b"]}],"edges":[]}

def test_full_runtime_orchestration_and_idempotent_replay(tmp_path):
    calls=[]
    def worker(sock,task):
        calls.append((sock,task["operation"]))
        if task["operation"]=="create_candidate":
            kernel="kernel-a" if sock=="/run/a.sock" else "kernel-b"
            return {"candidate":{"artifact_id":"fact-1","version":1 if kernel=="kernel-a" else 2,"kernel_id":kernel}}
        return {"evidence":{"evidence_id":task["evidence_ids"]["kernel-a" if sock.endswith("a.sock") else "kernel-b"],"issuer":"kernel-a" if sock=="/run/a.sock" else "kernel-b"},"subject_hash":"a"*64}
    def data(sock,op,payload,rid):
        calls.append((sock,op,rid,payload))
        if op=="merge_verified_candidates": return {"artifact_id":"fact-1","version":3}
        if op=="read_candidate": return {"artifact_id":"fact-1","version":3,"content_hash":"b"*64}
        if op=="publish_candidate_graph": return {"graph_id":"graph-1","version":1}
        raise AssertionError(op)
    journal=TaskJournal(tmp_path/"journal.sqlite")
    runtime=PKECoordinatorRuntime(journal,actor_uid=61003,data_socket="/run/data.sock",kernel_a_socket="/run/a.sock",
        kernel_b_socket="/run/b.sock",worker_submit=worker,data_call=data)
    rec=runtime.execute("task-1",PAYLOAD)
    assert rec.state==TaskState.VERIFIED and rec.result=={"graph_id":"graph-1","version":1}
    assert len([x for x in calls if len(x)>1 and x[1] in {"create_candidate","attest_graph"}])==4
    merge_call=next(x for x in calls if len(x)>1 and x[1]=="merge_verified_candidates")
    assert merge_call[2].startswith("coord-task-1-merge-")
    assert merge_call[3]["operation_id"] == "pke-merge:task-1"
    assert merge_call[0] == "/run/data.sock"
    assert any(x[0] == "/run/data.sock" and x[1] == "merge_verified_candidates" for x in calls)
    assert runtime.execute("task-1",PAYLOAD).version==rec.version

def test_mismatched_graph_subject_fails_closed(tmp_path):
    count={"n":0}
    def worker(sock,task):
        if task["operation"]=="create_candidate":
            return {"candidate":{"artifact_id":"fact-1","version":1 if sock.endswith("a.sock") else 2,
                "kernel_id":"kernel-a" if sock.endswith("a.sock") else "kernel-b"}}
        count["n"]+=1
        return {"evidence":{"issuer":"kernel-a" if sock.endswith("a.sock") else "kernel-b"},
            "subject_hash":("a" if count["n"]==1 else "c")*64}
    def data(sock,op,payload,rid):
        if op=="merge_verified_candidates": return {"artifact_id":"fact-1","version":3}
        if op=="read_candidate": return {"artifact_id":"fact-1","version":3,"content_hash":"b"*64}
        raise AssertionError("publication must not happen")
    journal=TaskJournal(tmp_path/"journal.sqlite")
    runtime=PKECoordinatorRuntime(journal,actor_uid=61003,data_socket="/run/data.sock",kernel_a_socket="/run/a.sock",
        kernel_b_socket="/run/b.sock",worker_submit=worker,data_call=data)
    with pytest.raises(Exception): runtime.execute("task-2",PAYLOAD)
    assert journal.get("task-2").state==TaskState.RECOVERY_REQUIRED


def test_recovery_reuses_completed_candidate_receipts(tmp_path):
    counts={"candidate":0,"attest":0,"merge":0}
    def worker(sock,task):
        if task["operation"]=="create_candidate":
            counts["candidate"]+=1
            kernel="kernel-a" if sock.endswith("a.sock") else "kernel-b"
            return {"candidate":{"artifact_id":"fact-1","version":1 if kernel=="kernel-a" else 2,"kernel_id":kernel}}
        counts["attest"]+=1
        return {"evidence":{"evidence_id":task["evidence_ids"]["kernel-a" if sock.endswith("a.sock") else "kernel-b"],"issuer":"kernel-a" if sock.endswith("a.sock") else "kernel-b"},"subject_hash":"a"*64}
    def data(sock,op,payload,rid):
        if op=="merge_verified_candidates":
            counts["merge"]+=1
            if counts["merge"]==1:
                raise TimeoutError("simulated response loss after Candidate Store commit")
            return {"artifact_id":"fact-1","version":3}
        if op=="read_candidate": return {"artifact_id":"fact-1","version":3,"content_hash":"b"*64}
        if op=="publish_candidate_graph": return {"graph_id":"graph-1","version":1}
        raise AssertionError(op)
    journal=TaskJournal(tmp_path/"recovery.sqlite")
    runtime=PKECoordinatorRuntime(journal,actor_uid=61003,data_socket="/run/data.sock",
        kernel_a_socket="/run/a.sock",kernel_b_socket="/run/b.sock",
        worker_submit=worker,data_call=data)
    with pytest.raises(TimeoutError):
        runtime.execute("task-recovery",PAYLOAD)
    assert journal.get_operation("task-recovery","pke-candidate:task-recovery.ka.candidate")["status"]=="COMPLETED"
    assert journal.get_operation("task-recovery","pke-merge:task-recovery")["status"]=="PENDING"
    result=runtime.execute("task-recovery",PAYLOAD)
    assert result.state==TaskState.VERIFIED
    assert counts=={"candidate":2,"attest":2,"merge":2}
    assert journal.get_operation("task-recovery","pke-merge:task-recovery")["status"]=="COMPLETED"


def test_invalid_persisted_ingress_task_is_terminally_rejected(tmp_path):
    journal = TaskJournal(tmp_path / "journal.sqlite")
    journal.submit("invalid-task", {"unexpected": True}, 61003)
    runtime = PKECoordinatorRuntime(
        journal, actor_uid=61003, data_socket="/run/data.sock",
        kernel_a_socket="/run/a.sock", kernel_b_socket="/run/b.sock",
        worker_submit=lambda *_: {}, data_call=lambda *_: {},
    )
    with pytest.raises(ValueError):
        runtime.execute("invalid-task", {"unexpected": True})
    assert journal.get("invalid-task").state == TaskState.REJECTED


@pytest.mark.parametrize("bad_candidate", [
    {"artifact_id":"fact-1","version":True,"kernel_id":"kernel-a"},
    {"artifact_id":"fact-1","version":0,"kernel_id":"kernel-a"},
    {"artifact_id":"fact-1","version":1,"kernel_id":"kernel-b"},
])
def test_invalid_kernel_candidate_response_is_rejected(tmp_path,bad_candidate):
    def worker(sock,task):
        if task["operation"]=="create_candidate":
            if sock.endswith("a.sock"):
                return {"candidate":bad_candidate}
            return {"candidate":{"artifact_id":"fact-1","version":2,"kernel_id":"kernel-b"}}
        raise AssertionError("attestation must not run")
    journal=TaskJournal(tmp_path/"journal.sqlite")
    runtime=PKECoordinatorRuntime(journal,actor_uid=61003,data_socket="/run/data.sock",
        kernel_a_socket="/run/a.sock",kernel_b_socket="/run/b.sock",
        worker_submit=worker,data_call=lambda *_: {})
    with pytest.raises(Exception):
        runtime.execute("bad-candidate",PAYLOAD)
    assert journal.get("bad-candidate").state==TaskState.RECOVERY_REQUIRED


def test_invalid_attestation_identity_is_rejected_before_publication(tmp_path):
    def worker(sock,task):
        kernel="kernel-a" if sock.endswith("a.sock") else "kernel-b"
        if task["operation"]=="create_candidate":
            return {"candidate":{"artifact_id":"fact-1","version":1 if kernel=="kernel-a" else 2,"kernel_id":kernel}}
        return {"evidence":{"evidence_id":"wrong-id","issuer":kernel},"subject_hash":"a"*64}
    def data(sock,op,payload,rid):
        if op=="merge_verified_candidates": return {"artifact_id":"fact-1","version":3}
        if op=="read_candidate": return {"artifact_id":"fact-1","version":3,"content_hash":"b"*64}
        raise AssertionError("publication must not run")
    journal=TaskJournal(tmp_path/"journal.sqlite")
    runtime=PKECoordinatorRuntime(journal,actor_uid=61003,data_socket="/run/data.sock",
        kernel_a_socket="/run/a.sock",kernel_b_socket="/run/b.sock",
        worker_submit=worker,data_call=data)
    with pytest.raises(Exception):
        runtime.execute("bad-attestation",PAYLOAD)
    assert journal.get("bad-attestation").state==TaskState.RECOVERY_REQUIRED


def test_task_payload_size_is_bounded_before_dispatch(tmp_path):
    payload={**PAYLOAD,"content":{"oversized":"x"*(50*1024)}}
    journal=TaskJournal(tmp_path/"journal.sqlite")
    runtime=PKECoordinatorRuntime(journal,actor_uid=61003,data_socket="/run/data.sock",
        kernel_a_socket="/run/a.sock",kernel_b_socket="/run/b.sock",
        worker_submit=lambda *_: (_ for _ in ()).throw(AssertionError("must not dispatch")),
        data_call=lambda *_: {})
    with pytest.raises(ValueError,match="48 KiB"):
        runtime.execute("oversized-task",payload)

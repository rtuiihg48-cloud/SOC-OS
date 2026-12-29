from coordinator_worker.journal import TaskJournal, TaskState
from coordinator_worker.runtime_adapter import PKECoordinatorRuntime

PAYLOAD = {
    "artifact_id": "fault-fact",
    "content": {"claim": "fault-injection"},
    "provenance": {"source": "controlled-test"},
    "confidence": 0.95,
    "kernel_a_contour_id": "contour-a",
    "kernel_b_contour_id": "contour-b",
    "merged_contour_id": "contour-ab",
    "min_confidence": 0.8,
    "graph_id": "fault-graph",
    "nodes": [{"id": "n1", "type": "claim", "properties": {"text": "fault-injection"},
               "evidence_ids": ["graph-fault-a", "graph-fault-b"]}],
    "edges": [],
}


def _runtime(tmp_path, data_call, counters):
    def worker(sock, task):
        if task["operation"] == "create_candidate":
            counters["candidate_creates"] += 1
            kernel = "kernel-a" if sock.endswith("a.sock") else "kernel-b"
            version = counters["candidate_creates"]
            return {"candidate": {"artifact_id": "fault-fact", "version": version, "kernel_id": kernel}}
        return {
            "evidence": {"evidence_id": "e-" + sock, "issuer": "kernel-a" if sock.endswith("a.sock") else "kernel-b"},
            "subject_hash": "a" * 64,
        }

    journal = TaskJournal(tmp_path / "journal.sqlite")
    return PKECoordinatorRuntime(
        journal, actor_uid=61003, data_socket="/run/data.sock",
        kernel_a_socket="/run/a.sock", kernel_b_socket="/run/b.sock",
        worker_submit=worker, data_call=data_call,
    ), journal


def test_lost_merge_response_replay_repeats_committed_side_effect(tmp_path):
    """Reproduces the current gap: store commit succeeds, response is lost, retry merges again."""
    counters = {"candidate_creates": 0, "merges": 0, "lost_once": True}

    def data_call(sock, op, payload, request_id):
        if op == "merge_verified_candidates":
            counters["merges"] += 1  # stand-in for durable Candidate Store commit
            if counters["lost_once"]:
                counters["lost_once"] = False
                raise TimeoutError("simulated response loss after store commit")
            return {"artifact_id": "fault-fact", "version": counters["merges"]}
        if op == "read_candidate":
            return {"content_hash": "b" * 64}
        if op == "publish_candidate_graph":
            return {"graph_id": "fault-graph", "version": 1}
        raise AssertionError(op)

    runtime, journal = _runtime(tmp_path, data_call, counters)
    try:
        runtime.execute("fault-merge-response", PAYLOAD)
    except TimeoutError:
        pass
    assert journal.get("fault-merge-response").state == TaskState.RECOVERY_REQUIRED

    result = runtime.execute("fault-merge-response", PAYLOAD)
    assert result.state == TaskState.VERIFIED
    # This passing assertion documents the defect, not desired production behavior.
    assert counters["merges"] == 2
    assert counters["candidate_creates"] == 4


def test_merge_response_before_coordinator_progress_commit_is_replayed(tmp_path):
    """Reproduces duplicate merge when response arrives but next Coordinator step fails."""
    counters = {"candidate_creates": 0, "merges": 0, "fail_read_once": True}

    def data_call(sock, op, payload, request_id):
        if op == "merge_verified_candidates":
            counters["merges"] += 1
            return {"artifact_id": "fault-fact", "version": counters["merges"]}
        if op == "read_candidate":
            if counters["fail_read_once"]:
                counters["fail_read_once"] = False
                raise OSError("simulated Coordinator interruption after merge response")
            return {"content_hash": "b" * 64}
        if op == "publish_candidate_graph":
            return {"graph_id": "fault-graph", "version": 1}
        raise AssertionError(op)

    runtime, journal = _runtime(tmp_path, data_call, counters)
    try:
        runtime.execute("fault-after-response", PAYLOAD)
    except OSError:
        pass
    assert journal.get("fault-after-response").state == TaskState.RECOVERY_REQUIRED

    result = runtime.execute("fault-after-response", PAYLOAD)
    assert result.state == TaskState.VERIFIED
    assert counters["merges"] == 2
    assert counters["candidate_creates"] == 4

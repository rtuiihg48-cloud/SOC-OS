import time
import base64
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from meta_cube.api import create_app
from meta_cube.store import FileStore
from meta_cube.models import EventRequest, ExecutionStatus, StepSpec
from test_worker import InitiallyDownStream


def headers(capability: str, idempotency_key: str | None = None, tenant_id: int = 1) -> dict[str, str]:
    context = {"tenantId": tenant_id, "principalType": "USER", "principalId": "test",
               "capability": capability, "correlationId": "test", "idempotencyKey": idempotency_key}
    encoded = base64.urlsafe_b64encode(json.dumps(context, separators=(",", ":")).encode()).decode().rstrip("=")
    return {"x-meta-cube-context": encoded,
            "x-meta-cube-signature": hmac.new(b"test-internal-secret", encoded.encode(), hashlib.sha256).hexdigest()}


def test_direct_requests_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("META_CUBE_INTERNAL_SECRET", "test-internal-secret")
    with TestClient(create_app(tmp_path / "state.json")) as client:
        assert client.get("/v1/executions").status_code == 401


def test_production_requires_explicit_postgres_storage(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_ENV", "production")
    monkeypatch.delenv("META_CUBE_STORAGE", raising=False)
    with pytest.raises(RuntimeError, match="META_CUBE_STORAGE=postgres"):
        create_app()


def test_production_rejects_file_storage_even_with_test_path(tmp_path, monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_ENV", "production")
    monkeypatch.setenv("META_CUBE_STORAGE", "file")
    with pytest.raises(RuntimeError, match="META_CUBE_STORAGE=postgres"):
        create_app(tmp_path / "state.json")


def test_production_postgres_requires_database_url(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_ENV", "production")
    monkeypatch.setenv("META_CUBE_STORAGE", "postgres")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app()


def test_development_allows_file_storage_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_ENV", "development")
    monkeypatch.delenv("META_CUBE_STORAGE", raising=False)
    app = create_app(tmp_path / "state.json")
    assert isinstance(app.state.engine.store, FileStore)


def test_tenant_filter_and_submit_idempotency_conflict(tmp_path, monkeypatch):
    monkeypatch.setenv("META_CUBE_INTERNAL_SECRET", "test-internal-secret")
    body = {"name": "one", "payload": {"x": 1}, "steps": ["first"], "idempotencyKey": "key"}
    with TestClient(create_app(tmp_path / "state.json")) as client:
        assert client.post("/v1/events", json=body, headers=headers("execution:submit", "key")).status_code == 202
        changed = {**body, "payload": {"x": 2}}
        assert client.post("/v1/events", json=changed, headers=headers("execution:submit", "key")).status_code == 409
        other = headers("execution:read")
        raw = json.loads(base64.urlsafe_b64decode(other["x-meta-cube-context"] + "=="))
        raw["tenantId"] = 2
        encoded = base64.urlsafe_b64encode(json.dumps(raw, separators=(",", ":")).encode()).decode().rstrip("=")
        other["x-meta-cube-context"] = encoded
        other["x-meta-cube-signature"] = hmac.new(b"test-internal-secret", encoded.encode(), hashlib.sha256).hexdigest()
        assert client.get("/v1/executions", headers=other).json() == []


def test_checkpoint_projection_is_per_completed_step(tmp_path, monkeypatch):
    monkeypatch.setenv("META_CUBE_INTERNAL_SECRET", "test-internal-secret")
    with TestClient(create_app(tmp_path / "state.json")) as client:
        accepted = client.post("/v1/events", json={
            "name": "linear", "payload": {"x": 1}, "steps": ["first", "second"], "maxRetries": 0,
            "idempotencyKey": "checkpoint",
        }, headers=headers("execution:submit", "checkpoint"))
        assert accepted.status_code == 202
        execution_id = accepted.json()["id"]
        for _ in range(20):
            if client.get(f"/v1/executions/{execution_id}", headers=headers("execution:read")).json()["status"] == "succeeded":
                break
            time.sleep(0.01)
        rows = client.get("/v1/checkpoints", params={"executionId": execution_id}, headers=headers("execution:read")).json()
        assert len(rows) == 2
        assert rows[0]["executionId"] == execution_id
        assert rows[0]["completedSteps"] == ["first"]
        assert rows[0]["state"]["output"] == {"payload": {"x": 1}, "dependencies": {}}


def test_dlq_listing_pushes_tenant_status_and_limit_into_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("META_CUBE_INTERNAL_SECRET", "test-internal-secret")
    with TestClient(create_app(tmp_path / "state.json")) as client:
        engine = client.app.state.engine
        for tenant_id, suffix in ((1, "one"), (1, "two"), (2, "other")):
            engine.submit(EventRequest(
                name=f"failed-{suffix}", tenant_id=tenant_id,
                steps=[StepSpec(id="broken", action="fail")], max_attempts=1,
            ))
        calls = []
        original_list = engine.list

        def tracked_list(*args, **kwargs):
            calls.append(kwargs.copy())
            return original_list(*args, **kwargs)

        engine.list = tracked_list
        response = client.get("/v1/dlq", params={"limit": 1},
                              headers=headers("execution:dlq:operate"))
        assert response.status_code == 200
        assert len(response.json()) == 1
        assert calls == [{"tenant_id": 1, "status": ExecutionStatus.DEAD_LETTER, "limit": 1}]


def test_global_checkpoint_listing_is_tenant_scoped_with_one_store_read(tmp_path, monkeypatch):
    monkeypatch.setenv("META_CUBE_INTERNAL_SECRET", "test-internal-secret")
    with TestClient(create_app(tmp_path / "state.json")) as client:
        body = {"name": "checkpoint", "payload": {}, "steps": ["one"],
                "maxRetries": 0, "idempotencyKey": "tenant-one"}
        first = client.post("/v1/events", json=body,
                            headers=headers("execution:submit", "tenant-one", tenant_id=1))
        second_body = {**body, "idempotencyKey": "tenant-two"}
        second = client.post("/v1/events", json=second_body,
                             headers=headers("execution:submit", "tenant-two", tenant_id=2))
        assert first.status_code == second.status_code == 202
        first_id, second_id = first.json()["id"], second.json()["id"]
        for execution_id in (first_id, second_id):
            for _ in range(50):
                if client.app.state.engine.get(execution_id).status.value == "completed":
                    break
                time.sleep(0.01)
            assert client.app.state.engine.get(execution_id).status.value == "completed"

        store = client.app.state.engine.store
        original_read = store.read
        reads = []

        def tracked_read():
            reads.append(True)
            return original_read()

        store.read = tracked_read
        response = client.get("/v1/checkpoints", headers=headers("execution:read", tenant_id=1))
        assert response.status_code == 200
        assert {row["executionId"] for row in response.json()} == {first_id}
        assert len(reads) == 1


def test_health_keeps_local_authority_and_exposes_worker_state(tmp_path, monkeypatch):
    monkeypatch.setenv("META_CUBE_INTERNAL_SECRET", "test-internal-secret")
    with TestClient(create_app(tmp_path / "state.json")) as client:
        client.app.state.redis.url = "redis://configured-but-down"
        client.app.state.worker.transport_degraded = True
        health = client.get("/healthz", headers=headers("execution:health")).json()
        assert health["persistence"] == "file"
        assert health["status"] == "degraded"
        assert health["worker"] == "idle"


def test_health_is_degraded_then_ok_for_recovering_redis_transport(tmp_path, monkeypatch):
    monkeypatch.setenv("META_CUBE_INTERNAL_SECRET", "test-internal-secret")
    stream = InitiallyDownStream()
    with TestClient(create_app(tmp_path / "state.json", redis_adapter=stream)) as client:
        accepted = client.post("/v1/events", json={
            "name": "fallback", "payload": {}, "steps": ["one"], "maxRetries": 0, "idempotencyKey": "fallback",
        }, headers=headers("execution:submit", "fallback"))
        execution_id = accepted.json()["id"]
        time.sleep(0.08)
        assert client.get(f"/v1/executions/{execution_id}", headers=headers("execution:read")).json()["status"] == "succeeded"
        assert client.get("/healthz", headers=headers("execution:health")).json()["status"] == "degraded"
        stream.up = True
        time.sleep(0.12)
        assert client.get("/healthz", headers=headers("execution:health")).json()["status"] == "ok"
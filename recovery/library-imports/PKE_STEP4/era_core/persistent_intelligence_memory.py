"""Tenant-scoped, idempotent SQLite event and verified-result storage.

Local persistence prototype. Filesystem/database administrators can still
modify the SQLite file; use an external append-only/WORM store for stronger
tamper resistance and deploy only behind authenticated tenant boundaries.
"""
from __future__ import annotations
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import hashlib
import json
import sqlite3

def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

class PersistentIntelligenceMemory:
    def __init__(self, path: str | Path = "era_memory.sqlite3"):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS memory_events (
              event_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, event_type TEXT NOT NULL,
              payload_json TEXT NOT NULL, payload_hash TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_memory_tenant_time
              ON memory_events(tenant_id, created_at);
            CREATE TABLE IF NOT EXISTS verified_results (
              task_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, result_hash TEXT NOT NULL,
              result_json TEXT NOT NULL, verified_at TEXT NOT NULL);
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def append_event(self, event_id: str, tenant_id: str, event_type: str,
                     payload: dict[str, Any]) -> bool:
        if not all((event_id, tenant_id, event_type)) or not isinstance(payload, dict):
            raise ValueError("event identity and object payload are required")
        raw = _canonical(payload)
        digest = hashlib.sha256(raw.encode()).hexdigest()
        with closing(self._connect()) as db, db:
            cur = db.execute("INSERT OR IGNORE INTO memory_events VALUES(?,?,?,?,?,?)",
                (event_id, tenant_id, event_type, raw, digest, self._now()))
            if cur.rowcount == 0:
                existing = db.execute("SELECT tenant_id,payload_hash FROM memory_events WHERE event_id=?",
                                      (event_id,)).fetchone()
                if existing and (existing[0] != tenant_id or existing[1] != digest):
                    raise ValueError("event_id replay conflicts with existing tenant or payload")
            return cur.rowcount == 1

    def save_verified_result(self, task_id: str, tenant_id: str, result_hash: str,
                             result: dict[str, Any]) -> None:
        if not task_id or not tenant_id or not isinstance(result, dict):
            raise ValueError("task_id, tenant_id and object result are required")
        raw = _canonical(result)
        actual = hashlib.sha256(raw.encode()).hexdigest()
        if actual != result_hash:
            raise ValueError("result hash mismatch")
        with closing(self._connect()) as db, db:
            existing = db.execute("SELECT tenant_id,result_hash FROM verified_results WHERE task_id=?",
                                  (task_id,)).fetchone()
            if existing:
                if existing[0] != tenant_id:
                    raise PermissionError("task_id is owned by another tenant")
                if existing[1] != result_hash:
                    raise ValueError("conflicting result for existing task_id")
                return
            db.execute("INSERT INTO verified_results VALUES(?,?,?,?,?)",
                       (task_id, tenant_id, result_hash, raw, self._now()))

    def recent_events(self, tenant_id: str, limit: int = 100) -> list[dict[str, Any]]:
        if not tenant_id or not 1 <= limit <= 1000:
            raise ValueError("tenant_id required and limit must be 1..1000")
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT event_id,event_type,payload_json,payload_hash,created_at
                FROM memory_events WHERE tenant_id=?
                ORDER BY created_at DESC,event_id DESC LIMIT ?""", (tenant_id, limit)).fetchall()
        return [{"event_id":r[0],"event_type":r[1],"payload":json.loads(r[2]),
                 "payload_hash":r[3],"created_at":r[4]} for r in rows]

    def get_verified_result(self, task_id: str, *, tenant_id: str | None = None):
        with closing(self._connect()) as db:
            row = db.execute("""SELECT tenant_id,result_hash,result_json,verified_at
                FROM verified_results WHERE task_id=?""", (task_id,)).fetchone()
        if row is None:
            return None
        if tenant_id is not None and row[0] != tenant_id:
            raise PermissionError("result belongs to another tenant")
        return {"tenant_id":row[0],"result_hash":row[1],
                "result":json.loads(row[2]),"verified_at":row[3]}

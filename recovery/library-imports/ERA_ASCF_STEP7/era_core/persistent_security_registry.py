"""SQLite-backed security metadata registry for local META-CUBE deployments.

Stores key fingerprints and consumed request IDs, never raw signing keys or tokens.
SQLite provides single-host durability, not a distributed consensus guarantee.
"""
from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path


class PersistentSecurityRegistry:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS security_keys (
              key_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
              active INTEGER NOT NULL CHECK(active IN (0,1)), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
              revoked_at TEXT);
            CREATE TABLE IF NOT EXISTS consumed_requests (
              request_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,
              subject_id TEXT NOT NULL, consumed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE INDEX IF NOT EXISTS idx_consumed_tenant ON consumed_requests(tenant_id, consumed_at);
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    @staticmethod
    def fingerprint(secret: bytes) -> str:
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("key material must contain at least 32 bytes")
        return hashlib.sha256(secret).hexdigest()

    def register_key(self, key_id: str, secret: bytes) -> str:
        if not key_id:
            raise ValueError("key_id is required")
        fp = self.fingerprint(secret)
        with closing(self._connect()) as db, db:
            row = db.execute("SELECT fingerprint FROM security_keys WHERE key_id=?", (key_id,)).fetchone()
            if row and row[0] != fp:
                raise ValueError("key_id is already bound to different key material")
            db.execute("INSERT OR IGNORE INTO security_keys(key_id,fingerprint,active) VALUES(?,?,1)",
                       (key_id, fp))
        return fp

    def revoke_key(self, key_id: str) -> bool:
        with closing(self._connect()) as db, db:
            cur = db.execute("UPDATE security_keys SET active=0,revoked_at=CURRENT_TIMESTAMP WHERE key_id=? AND active=1",
                             (key_id,))
            return cur.rowcount == 1

    def is_key_active(self, key_id: str, secret: bytes | None = None) -> bool:
        with closing(self._connect()) as db:
            row = db.execute("SELECT fingerprint,active FROM security_keys WHERE key_id=?", (key_id,)).fetchone()
        if not row or row[1] != 1:
            return False
        return secret is None or row[0] == self.fingerprint(secret)

    def claim_request(self, request_id: str, tenant_id: str, subject_id: str) -> bool:
        if not all((request_id, tenant_id, subject_id)):
            raise ValueError("request_id, tenant_id and subject_id are required")
        with closing(self._connect()) as db, db:
            cur = db.execute("INSERT OR IGNORE INTO consumed_requests(request_id,tenant_id,subject_id) VALUES(?,?,?)",
                             (request_id, tenant_id, subject_id))
            return cur.rowcount == 1

"""Fail-closed worker identity binding for the PKE_STEP7 local prototype.

Binds worker IDs to tenant/kernel identities and key fingerprints. This does not
attest physical hosts or provide distributed consensus.
"""
from __future__ import annotations
import hashlib, hmac, json, sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

class WorkerIdentityError(PermissionError):
    pass

class RegisteredWorkerDirectory:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS registered_workers (
              worker_id TEXT PRIMARY KEY, kernel_id TEXT NOT NULL,
              tenant_id TEXT NOT NULL, key_fingerprint TEXT NOT NULL,
              active INTEGER NOT NULL CHECK(active IN (0,1)),
              registered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
              revoked_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_workers_tenant_kernel
              ON registered_workers(tenant_id,kernel_id,active);
            """)

    def _connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    @staticmethod
    def fingerprint(secret: bytes) -> str:
        if not isinstance(secret,bytes) or len(secret)<32:
            raise ValueError("worker key must contain at least 32 bytes")
        return hashlib.sha256(secret).hexdigest()

    @staticmethod
    def registration_proof(worker_id,kernel_id,tenant_id,secret: bytes) -> str:
        body=_canonical({"worker_id":worker_id,"kernel_id":kernel_id,"tenant_id":tenant_id})
        return hmac.new(secret,b"PKE7-REGISTER\x00"+body,hashlib.sha256).hexdigest()

    @staticmethod
    def execution_proof(worker_id,kernel_id,tenant_id,task_id,secret: bytes) -> str:
        body=_canonical({"worker_id":worker_id,"kernel_id":kernel_id,
                         "tenant_id":tenant_id,"task_id":task_id})
        return hmac.new(secret,b"PKE7-EXECUTE\x00"+body,hashlib.sha256).hexdigest()

    def register(self,worker_id,kernel_id,tenant_id,secret: bytes,proof: str) -> None:
        if not all((worker_id,kernel_id,tenant_id)):
            raise ValueError("worker, kernel and tenant IDs are required")
        fp=self.fingerprint(secret)
        if not hmac.compare_digest(self.registration_proof(worker_id,kernel_id,tenant_id,secret),str(proof)):
            raise WorkerIdentityError("worker registration proof invalid")
        with closing(self._connect()) as db, db:
            row=db.execute("SELECT kernel_id,tenant_id,key_fingerprint,active FROM registered_workers WHERE worker_id=?",(worker_id,)).fetchone()
            if row:
                if row[:3]!=(kernel_id,tenant_id,fp):
                    raise WorkerIdentityError("worker identity binding conflict")
                if row[3]!=1:
                    raise WorkerIdentityError("revoked worker cannot be reactivated")
                return
            db.execute("INSERT INTO registered_workers(worker_id,kernel_id,tenant_id,key_fingerprint,active) VALUES(?,?,?,?,1)",
                       (worker_id,kernel_id,tenant_id,fp))

    def revoke(self,worker_id: str) -> bool:
        with closing(self._connect()) as db, db:
            cur=db.execute("UPDATE registered_workers SET active=0,revoked_at=CURRENT_TIMESTAMP WHERE worker_id=? AND active=1",(worker_id,))
            return cur.rowcount==1

    def verify(self,worker_id,kernel_id,tenant_id,task_id,secret: bytes,proof: str) -> bool:
        fp=self.fingerprint(secret)
        with closing(self._connect()) as db:
            row=db.execute("SELECT kernel_id,tenant_id,key_fingerprint,active FROM registered_workers WHERE worker_id=?",(worker_id,)).fetchone()
        if not row or row!=(kernel_id,tenant_id,fp,1):
            raise WorkerIdentityError("worker is unknown, revoked, or bound to another kernel/tenant")
        expected=self.execution_proof(worker_id,kernel_id,tenant_id,task_id,secret)
        if not hmac.compare_digest(expected,str(proof)):
            raise WorkerIdentityError("worker execution proof invalid")
        return True

    def active_worker_ids(self,tenant_id,kernel_id) -> set[str]:
        with closing(self._connect()) as db:
            rows=db.execute("SELECT worker_id FROM registered_workers WHERE tenant_id=? AND kernel_id=? AND active=1",(tenant_id,kernel_id)).fetchall()
        return {r[0] for r in rows}

class NodeBoundScheduler:
    """Routes only to registered, kernel-bound workers through the existing ARS."""
    def __init__(self,scheduler,directory: RegisteredWorkerDirectory):
        self.scheduler=scheduler
        self.directory=directory

    def execute_for_kernel(self,task,*,kernel_id,worker_id,worker_secret: bytes,proof: str):
        self.directory.verify(worker_id,kernel_id,task.tenant_id,task.task_id,worker_secret,proof)
        allowed=self.directory.active_worker_ids(task.tenant_id,kernel_id)
        if worker_id not in allowed:
            raise WorkerIdentityError("worker is not eligible for this kernel")
        result=self.scheduler.execute(task,allowed_node_ids={worker_id})
        if result.node_id!=worker_id:
            raise WorkerIdentityError("scheduler returned a result from an unexpected worker")
        return result

    @staticmethod
    def assert_independent_results(result_a,result_b) -> None:
        if result_a.node_id==result_b.node_id:
            raise WorkerIdentityError("Kernel A and B executed on the same worker")

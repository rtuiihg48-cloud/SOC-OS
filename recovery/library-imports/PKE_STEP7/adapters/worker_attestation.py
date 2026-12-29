"""Ed25519 worker attestation for PKE_STEP7's local ARS prototype.

Public keys are stored centrally; private keys stay with worker runtimes. This
authenticates a registered signing identity, not a physical host or hardware.
"""
from __future__ import annotations
import hashlib, json, sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives import serialization


def _payload(task_id, node_id, status, output_hash):
    return json.dumps({"task_id":task_id,"node_id":node_id,"status":status,
                       "output_hash":output_hash},sort_keys=True,separators=(",",":")).encode()


def public_key_bytes(private_key: Ed25519PrivateKey) -> bytes:
    return private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)


@dataclass(frozen=True)
class AttestedTaskResult:
    task_id: str
    node_id: str
    status: str
    output: dict
    output_hash: str
    elapsed_ms: float
    attestation_signature: bytes


class WorkerAttestedRuntime:
    """Wrap an allowlisted WorkerRuntime; private key never leaves this wrapper."""
    def __init__(self, worker, private_key: Ed25519PrivateKey):
        self.worker=worker
        self.node_id=worker.node_id
        self.handlers=worker.handlers
        self.enabled=worker.enabled
        self.private_key=private_key

    def execute(self, task):
        if not self.enabled or not self.worker.enabled:
            raise PermissionError("attested worker is disabled")
        result=self.worker.execute(task)
        signature=self.private_key.sign(_payload(
            result.task_id,result.node_id,result.status,result.output_hash))
        return AttestedTaskResult(result.task_id,result.node_id,result.status,
                                  result.output,result.output_hash,result.elapsed_ms,signature)


class WorkerAttestationDirectory:
    def __init__(self,path: str | Path):
        self.path=str(path)
        with closing(self._connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS worker_attestations(
              worker_id TEXT PRIMARY KEY,kernel_id TEXT NOT NULL,tenant_id TEXT NOT NULL,
              public_key BLOB NOT NULL,key_fingerprint TEXT NOT NULL,
              active INTEGER NOT NULL CHECK(active IN (0,1)),
              registered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,revoked_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_attestation_binding
              ON worker_attestations(tenant_id,kernel_id,active);
            """)

    def _connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def register(self,worker_id,kernel_id,tenant_id,public_key: bytes):
        if not all((worker_id,kernel_id,tenant_id)) or len(public_key)!=32:
            raise ValueError("valid worker/kernel/tenant IDs and 32-byte Ed25519 public key required")
        fp=hashlib.sha256(public_key).hexdigest()
        with closing(self._connect()) as db, db:
            row=db.execute("SELECT kernel_id,tenant_id,key_fingerprint,active FROM worker_attestations WHERE worker_id=?",(worker_id,)).fetchone()
            if row:
                if row!=(kernel_id,tenant_id,fp,1):
                    raise PermissionError("worker binding conflict or revoked identity")
                return
            db.execute("INSERT INTO worker_attestations(worker_id,kernel_id,tenant_id,public_key,key_fingerprint,active) VALUES(?,?,?,?,?,1)",
                       (worker_id,kernel_id,tenant_id,public_key,fp))

    def revoke(self,worker_id):
        with closing(self._connect()) as db, db:
            cur=db.execute("UPDATE worker_attestations SET active=0,revoked_at=CURRENT_TIMESTAMP WHERE worker_id=? AND active=1",(worker_id,))
            return cur.rowcount==1

    def assert_active(self,worker_id,kernel_id,tenant_id):
        with closing(self._connect()) as db:
            row=db.execute("SELECT kernel_id,tenant_id,active FROM worker_attestations WHERE worker_id=?",(worker_id,)).fetchone()
        if row!=(kernel_id,tenant_id,1):
            raise PermissionError("worker is unknown, revoked, or bound to another kernel/tenant")

    def verify_result(self,result,kernel_id,tenant_id):
        with closing(self._connect()) as db:
            row=db.execute("SELECT kernel_id,tenant_id,public_key,active FROM worker_attestations WHERE worker_id=?",(result.node_id,)).fetchone()
        if not row or row[0]!=kernel_id or row[1]!=tenant_id or row[3]!=1:
            raise PermissionError("result worker identity is not active for this kernel/tenant")
        signature=getattr(result,"attestation_signature",None)
        if not isinstance(signature,bytes):
            raise PermissionError("worker result has no Ed25519 attestation")
        try:
            Ed25519PublicKey.from_public_bytes(row[2]).verify(
                signature,_payload(result.task_id,result.node_id,result.status,result.output_hash))
        except (InvalidSignature,ValueError) as exc:
            raise PermissionError("worker result attestation invalid") from exc
        return True

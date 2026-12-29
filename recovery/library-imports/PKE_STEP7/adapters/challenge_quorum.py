"""Challenge-bound Ed25519 quorum dispatch adapter for the original local ARS."""
from __future__ import annotations
import hashlib, json, secrets, sqlite3, time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives import serialization

ABI = "pke-step7-attestation-v2"
_CHALLENGE: ContextVar[dict | None] = ContextVar("pke7_execution_challenge", default=None)

def canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()

def task_input_hash(task) -> str:
    return hashlib.sha256(canonical({"task_type": task.task_type, "payload": task.payload, "task_abi_version": task.abi_version})).hexdigest()

def pub_bytes(key):
    return key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)

@dataclass(frozen=True)
class Challenge:
    challenge_id: str
    nonce: str
    worker_id: str
    tenant_id: str
    kernel_id: str
    task_id: str
    task_type: str
    input_hash: str
    task_abi_version: int
    abi_version: str = ABI
    issued_at: int = 0

@dataclass(frozen=True)
class AttestedResult:
    task_id: str
    node_id: str
    status: str
    output: dict
    output_hash: str
    elapsed_ms: float
    challenge_id: str
    nonce: str
    tenant_id: str
    kernel_id: str
    task_type: str
    input_hash: str
    task_abi_version: int
    abi_version: str
    signature: bytes

@dataclass(frozen=True)
class QuorumReport:
    accepted: bool
    task_id: str
    votes: int
    distinct_workers: int
    agreed_hash: str | None
    reason: str

@dataclass(frozen=True)
class QuorumTaskResult:
    task_id: str
    node_id: str
    status: str
    output: dict
    output_hash: str
    elapsed_ms: float
    quorum_report: QuorumReport
    worker_results: tuple[AttestedResult, ...]

class ChallengeDirectory:
    """SQLite-backed worker registry and one-time execution challenge ledger."""
    def __init__(self, path):
        self.path = str(path)
        with sqlite3.connect(self.path) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS workers(
              worker_id TEXT PRIMARY KEY, kernel_id TEXT NOT NULL, tenant_id TEXT NOT NULL,
              pub BLOB NOT NULL, fp TEXT NOT NULL, active INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS challenges(
              challenge_id TEXT PRIMARY KEY, nonce TEXT UNIQUE NOT NULL, worker_id TEXT NOT NULL,
              tenant_id TEXT NOT NULL, kernel_id TEXT NOT NULL, task_id TEXT NOT NULL,
              task_type TEXT NOT NULL, input_hash TEXT NOT NULL, task_abi INTEGER NOT NULL,
              issued_at INTEGER NOT NULL, consumed INTEGER NOT NULL DEFAULT 0);
            """)
    def register(self, worker, kernel, tenant, pub, proof):
        if len(pub) != 32:
            raise ValueError("Ed25519 public key must be 32 bytes")
        message = b"PKE_STEP7_REGISTER:" + worker.encode() + b":" + kernel.encode() + b":" + tenant.encode()
        try:
            Ed25519PublicKey.from_public_bytes(pub).verify(proof, message)
        except (InvalidSignature, ValueError) as exc:
            raise PermissionError("worker registration proof-of-possession failed") from exc
        fp = hashlib.sha256(pub).hexdigest()
        with sqlite3.connect(self.path) as db:
            old = db.execute("SELECT kernel_id,tenant_id,fp,active FROM workers WHERE worker_id=?", (worker,)).fetchone()
            if old:
                if old != (kernel, tenant, fp, 1):
                    raise PermissionError("worker identity conflict or revoked")
                return
            db.execute("INSERT INTO workers VALUES(?,?,?,?,?,1)", (worker, kernel, tenant, pub, fp))
    def revoke(self, worker):
        with sqlite3.connect(self.path) as db:
            return db.execute("UPDATE workers SET active=0 WHERE worker_id=? AND active=1", (worker,)).rowcount == 1
    def active_workers(self, kernel, tenant):
        with sqlite3.connect(self.path) as db:
            return [r[0] for r in db.execute(
                "SELECT worker_id FROM workers WHERE kernel_id=? AND tenant_id=? AND active=1 ORDER BY worker_id",
                (kernel, tenant))]
    def issue(self, worker, kernel, tenant, task, now=None):
        now = int(time.time() if now is None else now)
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT kernel_id,tenant_id,active FROM workers WHERE worker_id=?", (worker,)).fetchone()
            if row != (kernel, tenant, 1):
                raise PermissionError("worker not registered for kernel/tenant")
            c = Challenge(secrets.token_hex(16), secrets.token_urlsafe(32), worker, tenant, kernel,
                          task.task_id, task.task_type, task_input_hash(task), task.abi_version, issued_at=now)
            db.execute("""INSERT INTO challenges
              (challenge_id,nonce,worker_id,tenant_id,kernel_id,task_id,task_type,input_hash,task_abi,issued_at)
              VALUES(?,?,?,?,?,?,?,?,?,?)""",
              (c.challenge_id,c.nonce,worker,tenant,kernel,task.task_id,task.task_type,c.input_hash,task.abi_version,now))
            return c
    def verify_consume(self, result, now=None, max_age=300):
        now = int(time.time() if now is None else now)
        signed = {k: getattr(result, k) for k in (
            "challenge_id","nonce","node_id","tenant_id","kernel_id","task_id","task_type",
            "input_hash","task_abi_version","abi_version","status","output_hash")}
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT c.nonce,c.worker_id,c.tenant_id,c.kernel_id,c.task_id,c.task_type,
              c.input_hash,c.task_abi,c.issued_at,c.consumed,w.pub,w.active,w.kernel_id,w.tenant_id
              FROM challenges c JOIN workers w ON w.worker_id=c.worker_id WHERE c.challenge_id=?""",
              (result.challenge_id,)).fetchone()
            if not row:
                raise PermissionError("unknown challenge")
            nonce,wid,tenant,kernel,tid,ttype,ih,abi,issued,consumed,pub,active,wkernel,wtenant = row
            expected = (result.nonce,result.node_id,result.tenant_id,result.kernel_id,result.task_id,
                        result.task_type,result.input_hash,result.task_abi_version)
            if (consumed or now-issued > max_age or issued > now or result.status != "completed" or
                expected != (nonce,wid,tenant,kernel,tid,ttype,ih,abi) or not active or
                (wkernel,wtenant) != (kernel,tenant) or result.abi_version != ABI):
                raise PermissionError("challenge replay, expiry, identity or context mismatch")
            try:
                Ed25519PublicKey.from_public_bytes(pub).verify(result.signature, canonical(signed))
            except (InvalidSignature, ValueError) as exc:
                raise PermissionError("invalid worker signature") from exc
            changed = db.execute("UPDATE challenges SET consumed=1 WHERE challenge_id=? AND consumed=0",
                                 (result.challenge_id,)).rowcount
            if changed != 1:
                raise PermissionError("challenge already consumed")
            db.commit()
        return True

class ChallengeAttestedWorker:
    """Worker wrapper; challenge is passed via a context-local binding by the scheduler."""
    def __init__(self, worker, private_key):
        self.worker, self.node_id, self.private_key = worker, worker.node_id, private_key
    @property
    def enabled(self):
        return self.worker.enabled
    @property
    def handlers(self):
        return self.worker.handlers
    def execute(self, task):
        raw = _CHALLENGE.get()
        if raw is None:
            raise PermissionError("ARS execution missing bound challenge")
        c = Challenge(**raw)
        if (c.worker_id,c.task_id,c.task_type,c.input_hash,c.task_abi_version) != (
            self.node_id,task.task_id,task.task_type,task_input_hash(task),task.abi_version):
            raise PermissionError("challenge does not match task/worker")
        result = self.worker.execute(task)
        if result.node_id != self.node_id:
            raise PermissionError("worker identity substitution")
        fields = {"challenge_id":c.challenge_id,"nonce":c.nonce,"node_id":result.node_id,
            "tenant_id":c.tenant_id,"kernel_id":c.kernel_id,"task_id":result.task_id,
            "task_type":c.task_type,"input_hash":c.input_hash,"task_abi_version":c.task_abi_version,
            "abi_version":ABI,"status":result.status,"output_hash":result.output_hash}
        signature = self.private_key.sign(canonical(fields))
        return AttestedResult(result.task_id,result.node_id,result.status,result.output,result.output_hash,
            result.elapsed_ms,c.challenge_id,c.nonce,c.tenant_id,c.kernel_id,c.task_type,c.input_hash,
            c.task_abi_version,ABI,signature)

class ChallengeAwareQuorumScheduler:
    """Dispatch one identical task through original ARS to all eligible registered workers."""
    def __init__(self, ars, directory, *, kernel_id, required_workers=2, clock=None):
        if required_workers < 2:
            raise ValueError("quorum must require at least two workers")
        self.ars,self.directory,self.kernel_id,self.required_workers = ars,directory,kernel_id,required_workers
        self.clock = clock or (lambda: int(time.time()))
    def execute(self, task):
        tenant = task.tenant_id
        registered = set(self.directory.active_workers(self.kernel_id,tenant))
        eligible = {s.profile.node_id for s in self.ars.eligible(task)
                    if s.profile.node_id in registered and s.worker.enabled}
        if len(eligible) < self.required_workers:
            raise RuntimeError("insufficient eligible registered workers for quorum")
        results = []
        for worker_id in sorted(eligible):
            challenge = self.directory.issue(worker_id,self.kernel_id,tenant,task,now=self.clock())
            token = _CHALLENGE.set(challenge.__dict__)
            try:
                result = self.ars.execute(task,allowed_node_ids={worker_id})
            finally:
                _CHALLENGE.reset(token)
            self.directory.verify_consume(result,now=self.clock())
            results.append(result)
        hashes = {r.output_hash for r in results}
        if len(hashes) != 1 or any(hashlib.sha256(canonical(r.output)).hexdigest() != r.output_hash for r in results):
            raise PermissionError("same-task worker outputs disagree or hash mismatch")
        if len({r.node_id for r in results}) < self.required_workers:
            raise PermissionError("distinct worker quorum not reached")
        report = QuorumReport(True,task.task_id,len(results),len({r.node_id for r in results}),
                              results[0].output_hash,"challenge-bound Ed25519 same-task hash quorum reached")
        first = results[0]
        return QuorumTaskResult(first.task_id,first.node_id,first.status,first.output,first.output_hash,
                                max(r.elapsed_ms for r in results),report,tuple(results))

_KERNEL_BINDING: ContextVar[str | None] = ContextVar("pke7_authenticated_kernel",default=None)
class _KernelDispatchMux:
    def __init__(self,dispatchers):
        self.dispatchers = dispatchers
    def execute(self,task):
        kernel = _KERNEL_BINDING.get()
        if kernel not in self.dispatchers:
            raise PermissionError("IPC dispatch has no authenticated kernel binding")
        return self.dispatchers[kernel].execute(task)

class ChallengeBoundIPCAdapter:
    """Preserve original IPC auth/policy/audit path while selecting the authenticated kernel quorum."""
    def __init__(self,ipc_gateway,dispatchers):
        if not {"kernel-a","kernel-b"}.issubset(dispatchers):
            raise ValueError("both kernel dispatchers required")
        self.ipc,self.dispatchers = ipc_gateway,dict(dispatchers)
        ipc_gateway.scheduler = _KernelDispatchMux(self.dispatchers)
    def authorize_and_dispatch(self,bearer_token,task,context,*,now=None):
        kernel = context.subject_id
        if kernel not in self.dispatchers:
            raise PermissionError("unknown authenticated kernel")
        token = _KERNEL_BINDING.set(kernel)
        try:
            return self.ipc.authorize_and_dispatch(bearer_token,task,context,now=now)
        finally:
            _KERNEL_BINDING.reset(token)

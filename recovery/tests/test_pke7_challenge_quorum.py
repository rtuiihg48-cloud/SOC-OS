import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1] / "library-imports" / "PKE_STEP7"
sys.path.insert(0, str(ROOT))
from adapters.challenge_quorum import (
    ChallengeDirectory, ChallengeAttestedWorker, ChallengeAwareQuorumScheduler,
    pub_bytes, _CHALLENGE,
)

class Task:
    def __init__(self, task_id="task-1", payload=None, tenant_id="tenant-1"):
        self.task_id=task_id; self.task_type="compute"; self.payload=payload or {"x":21}
        self.tenant_id=tenant_id; self.abi_version=1

class Runtime:
    def __init__(self,node_id,handler=None,status="completed"):
        self.node_id=node_id; self.enabled=True; self.status=status
        self.handlers={"compute":handler or (lambda p:{"answer":p["x"]*2})}
    def execute(self,task):
        output=self.handlers[task.task_type](dict(task.payload))
        raw=json.dumps(output,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
        return SimpleNamespace(task_id=task.task_id,node_id=self.node_id,status=self.status,output=output,
            output_hash=hashlib.sha256(raw).hexdigest(),elapsed_ms=1.0)

class FakeARS:
    def __init__(self): self.nodes={}; self.completed=0
    def register(self,node_id,worker):
        self.nodes[node_id]=SimpleNamespace(profile=SimpleNamespace(node_id=node_id),worker=worker)
    def eligible(self,task): return list(self.nodes.values())
    def execute(self,task,allowed_node_ids=None):
        ids=sorted(set(allowed_node_ids or self.nodes)&set(self.nodes))
        if len(ids)!=1: raise RuntimeError("expected one selected worker")
        self.completed+=1
        return self.nodes[ids[0]].worker.execute(task)

def setup(tmp_path,count=2,handlers=None,statuses=None):
    directory=ChallengeDirectory(tmp_path/"registry.db"); ars=FakeARS(); keys={}
    for i in range(count):
        wid=f"w{i}"; key=Ed25519PrivateKey.generate(); keys[wid]=key
        pub=pub_bytes(key); proof=key.sign(b"PKE_STEP7_REGISTER:"+wid.encode()+b":kernel-a:tenant-1")
        directory.register(wid,"kernel-a","tenant-1",pub,proof)
        ars.register(wid,ChallengeAttestedWorker(Runtime(wid,(handlers or {}).get(wid),(statuses or {}).get(wid,"completed")),key))
    return directory,ars,keys

def test_two_worker_same_task_quorum(tmp_path):
    d,a,_=setup(tmp_path); result=ChallengeAwareQuorumScheduler(a,d,kernel_id="kernel-a").execute(Task())
    assert result.quorum_report.accepted and result.quorum_report.votes==2
    assert result.output=={"answer":42} and a.completed==2

def test_single_worker_fails_closed(tmp_path):
    d,a,_=setup(tmp_path,1)
    with pytest.raises(RuntimeError,match="insufficient"):
        ChallengeAwareQuorumScheduler(a,d,kernel_id="kernel-a").execute(Task())

def test_revoked_worker_breaks_quorum(tmp_path):
    d,a,_=setup(tmp_path); d.revoke("w1")
    with pytest.raises(RuntimeError,match="insufficient"):
        ChallengeAwareQuorumScheduler(a,d,kernel_id="kernel-a").execute(Task())

def test_disagreeing_worker_outputs_rejected(tmp_path):
    d,a,_=setup(tmp_path,handlers={"w1":lambda p:{"answer":43}})
    with pytest.raises(PermissionError,match="disagree"):
        ChallengeAwareQuorumScheduler(a,d,kernel_id="kernel-a").execute(Task())

def test_challenge_is_single_use(tmp_path):
    d,a,_=setup(tmp_path); task=Task(); c=d.issue("w0","kernel-a","tenant-1",task)
    token=_CHALLENGE.set(c.__dict__)
    try: result=a.nodes["w0"].worker.execute(task)
    finally: _CHALLENGE.reset(token)
    d.verify_consume(result)
    with pytest.raises(PermissionError,match="replay"): d.verify_consume(result)

def test_challenge_cannot_be_reused_for_other_input(tmp_path):
    d,a,_=setup(tmp_path); task=Task(); c=d.issue("w0","kernel-a","tenant-1",task)
    token=_CHALLENGE.set(c.__dict__)
    try:
        with pytest.raises(PermissionError,match="does not match"):
            a.nodes["w0"].worker.execute(Task(payload={"x":22}))
    finally: _CHALLENGE.reset(token)

def test_expired_challenge_rejected(tmp_path):
    d,a,_=setup(tmp_path); task=Task(); c=d.issue("w0","kernel-a","tenant-1",task,now=100)
    token=_CHALLENGE.set(c.__dict__)
    try: result=a.nodes["w0"].worker.execute(task)
    finally: _CHALLENGE.reset(token)
    with pytest.raises(PermissionError,match="expiry"): d.verify_consume(result,now=401,max_age=300)

def test_signature_tampering_rejected(tmp_path):
    d,a,_=setup(tmp_path); task=Task(); c=d.issue("w0","kernel-a","tenant-1",task)
    token=_CHALLENGE.set(c.__dict__)
    try: result=a.nodes["w0"].worker.execute(task)
    finally: _CHALLENGE.reset(token)
    with pytest.raises(PermissionError,match="invalid worker signature"):
        d.verify_consume(replace(result,output_hash="0"*64))

def test_worker_exception_prevents_quorum(tmp_path):
    def broken(_payload):
        raise RuntimeError("simulated worker failure")
    d,a,_=setup(tmp_path,handlers={"w1":broken})
    with pytest.raises(RuntimeError,match="simulated worker failure"):
        ChallengeAwareQuorumScheduler(a,d,kernel_id="kernel-a").execute(Task())

def test_registration_requires_proof_of_possession(tmp_path):
    d=ChallengeDirectory(tmp_path/"registry.db")
    key=Ed25519PrivateKey.generate(); pub=pub_bytes(key)
    with pytest.raises(PermissionError,match="proof-of-possession"):
        d.register("w0","kernel-a","tenant-1",pub,b"not-a-valid-proof")


def test_non_completed_worker_result_rejected(tmp_path):
    d,a,_=setup(tmp_path,statuses={"w1":"failed"})
    with pytest.raises(PermissionError,match="identity or context mismatch"):
        ChallengeAwareQuorumScheduler(a,d,kernel_id="kernel-a").execute(Task())

def test_disabled_worker_is_not_counted_toward_quorum(tmp_path):
    d,a,_=setup(tmp_path)
    a.nodes["w1"].worker.worker.enabled=False
    with pytest.raises(RuntimeError,match="insufficient"):
        ChallengeAwareQuorumScheduler(a,d,kernel_id="kernel-a").execute(Task())

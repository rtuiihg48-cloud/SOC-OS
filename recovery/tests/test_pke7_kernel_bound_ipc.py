import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"library-imports"/"PKE_STEP7"))
from adapters.worker_attestation import WorkerAttestationDirectory,WorkerAttestedRuntime,public_key_bytes
from adapters.kernel_bound_ipc import KernelBoundIPCAdapter,WorkerCredential


class FakeARS:
    def __init__(self): self.nodes={}
    def execute(self,task,allowed_node_ids=None):
        assert allowed_node_ids and len(allowed_node_ids)==1
        node=next(iter(allowed_node_ids))
        return self.nodes[node].execute(task)

class FakeIPC:
    def __init__(self,scheduler): self.scheduler=scheduler
    def authorize_and_dispatch(self,token,task,context,now=None):
        result=self.scheduler.execute(task)
        return {"result":result,"verification":SimpleNamespace(accepted=True)}

class Task:
    task_id="task-1"; tenant_id="tenant-1"

def setup(tmp_path):
    directory=WorkerAttestationDirectory(tmp_path/"attest.sqlite")
    key_a,key_b=Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
    for worker,kernel,key in (("node-a","kernel-a",key_a),("node-b","kernel-b",key_b)):
        directory.register(worker,kernel,"tenant-1",public_key_bytes(key))
    ars=FakeARS()
    from hashlib import sha256
    import json
    def worker(node,key):
        class Runtime:
            node_id=node; enabled=True; handlers={"test":lambda p:p}
            def execute(self,task):
                out={"worker":node}
                raw=json.dumps(out,sort_keys=True,separators=(",",":")).encode()
                digest=sha256(raw).hexdigest()
                payload=json.dumps({"task_id":task.task_id,"node_id":node,"status":"completed","output_hash":digest},sort_keys=True,separators=(",",":")).encode()
                return SimpleNamespace(task_id=task.task_id,node_id=node,status="completed",output=out,output_hash=digest,elapsed_ms=1,attestation_signature=key.sign(payload))
        return Runtime()
    ars.nodes={"node-a":worker("node-a",key_a),"node-b":worker("node-b",key_b)}
    adapter=KernelBoundIPCAdapter(FakeIPC(ars),directory,{"kernel-a":WorkerCredential("node-a"),"kernel-b":WorkerCredential("node-b")})
    return directory,ars,adapter

def test_kernel_calls_are_routed_and_attested(tmp_path):
    _,ars,adapter=setup(tmp_path)
    a=adapter.authorize_and_dispatch("t",Task(),SimpleNamespace(subject_id="kernel-a"))["result"]
    b=adapter.authorize_and_dispatch("t",Task(),SimpleNamespace(subject_id="kernel-b"))["result"]
    adapter.assert_kernel_independence(a,b)
    assert a.node_id=="node-a" and b.node_id=="node-b"

def test_revoked_worker_fails_before_execution(tmp_path):
    directory,ars,adapter=setup(tmp_path); directory.revoke("node-a")
    with pytest.raises(PermissionError):
        adapter.authorize_and_dispatch("t",Task(),SimpleNamespace(subject_id="kernel-a"))

def test_tampered_result_signature_is_rejected(tmp_path):
    directory,ars,adapter=setup(tmp_path)
    original=ars.nodes["node-a"]
    class Tamper:
        def execute(self,task):
            result=original.execute(task)
            return SimpleNamespace(**{**result.__dict__,"output_hash":"0"*64})
    ars.nodes["node-a"]=Tamper()
    with pytest.raises(PermissionError):
        adapter.authorize_and_dispatch("t",Task(),SimpleNamespace(subject_id="kernel-a"))

def test_same_worker_cannot_count_twice():
    with pytest.raises(PermissionError):
        KernelBoundIPCAdapter.assert_kernel_independence(SimpleNamespace(node_id="same"),SimpleNamespace(node_id="same"))

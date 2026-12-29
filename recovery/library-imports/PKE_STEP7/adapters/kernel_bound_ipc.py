"""Bind authenticated PKE kernel IPC calls to Ed25519-attested ARS workers."""
from __future__ import annotations
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Mapping
from .worker_attestation import WorkerAttestationDirectory


@dataclass(frozen=True)
class WorkerCredential:
    worker_id: str


class _BoundScheduler:
    def __init__(self,scheduler):
        self._scheduler=scheduler
        self._worker=ContextVar("pke7_bound_worker",default=None)
    def execute(self,task,*args,**kwargs):
        worker_id=self._worker.get()
        if not worker_id:
            raise PermissionError("ARS dispatch without authenticated kernel-worker binding")
        if "allowed_node_ids" in kwargs:
            raise PermissionError("caller cannot override worker placement")
        return self._scheduler.execute(task,*args,allowed_node_ids={worker_id},**kwargs)
    def bind(self,worker_id): return self._worker.set(worker_id)
    def reset(self,token): self._worker.reset(token)


class KernelBoundIPCAdapter:
    """Bind context.subject_id to a registered worker and verify its signed result."""
    def __init__(self,ipc_gateway,directory:WorkerAttestationDirectory,
                 credentials:Mapping[str,WorkerCredential]):
        if not {"kernel-a","kernel-b"}.issubset(credentials):
            raise ValueError("credentials for kernel-a and kernel-b are required")
        self.ipc_gateway=ipc_gateway
        self.directory=directory
        self.credentials=dict(credentials)
        self._bound_scheduler=_BoundScheduler(ipc_gateway.scheduler)
        ipc_gateway.scheduler=self._bound_scheduler

    def authorize_and_dispatch(self,bearer_token,task,context,*,now=None):
        kernel_id=context.subject_id
        credential=self.credentials.get(kernel_id)
        if credential is None:
            raise PermissionError("unknown kernel identity")
        self.directory.assert_active(credential.worker_id,kernel_id,task.tenant_id)
        token=self._bound_scheduler.bind(credential.worker_id)
        try:
            response=self.ipc_gateway.authorize_and_dispatch(
                bearer_token,task,context,now=now)
        finally:
            self._bound_scheduler.reset(token)
        result=response.get("result")
        if result is None:
            raise PermissionError("IPC returned no worker result")
        self.directory.verify_result(result,kernel_id,task.tenant_id)
        return response

    @staticmethod
    def assert_kernel_independence(result_a,result_b):
        if result_a.node_id==result_b.node_id:
            raise PermissionError("Kernel A and Kernel B executed on the same worker")

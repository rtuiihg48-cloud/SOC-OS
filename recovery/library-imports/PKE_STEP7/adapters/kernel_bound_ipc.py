"""Bind authenticated PKE kernel IPC calls to registered ARS worker identities.

The original IPC gateway and ARS remain unchanged. A ContextVar carries the
worker binding through the synchronous IPC dispatch call, including concurrent
Kernel A/B calls. This proves configured key possession, not physical isolation.
"""
from __future__ import annotations
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Mapping

from .registered_worker_directory import RegisteredWorkerDirectory, WorkerIdentityError


@dataclass(frozen=True)
class WorkerCredential:
    worker_id: str
    secret: bytes


class _BoundScheduler:
    def __init__(self, scheduler):
        self._scheduler = scheduler
        self._worker = ContextVar("pke7_bound_worker", default=None)

    def execute(self, task, *args, **kwargs):
        worker_id = self._worker.get()
        if not worker_id:
            raise WorkerIdentityError("ARS dispatch without authenticated kernel-worker binding")
        if "allowed_node_ids" in kwargs:
            raise WorkerIdentityError("caller cannot override worker placement")
        return self._scheduler.execute(task, *args, allowed_node_ids={worker_id}, **kwargs)

    def bind(self, worker_id):
        return self._worker.set(worker_id)

    def reset(self, token):
        self._worker.reset(token)


class KernelBoundIPCAdapter:
    """Bind context.subject_id (kernel ID) to one registered worker per IPC call."""
    def __init__(self, ipc_gateway, directory: RegisteredWorkerDirectory,
                 credentials: Mapping[str, WorkerCredential]):
        if not {"kernel-a", "kernel-b"}.issubset(credentials):
            raise ValueError("credentials for kernel-a and kernel-b are required")
        self.ipc_gateway = ipc_gateway
        self.directory = directory
        self.credentials = dict(credentials)
        self._bound_scheduler = _BoundScheduler(ipc_gateway.scheduler)
        # IPCEnforcementGateway calls scheduler.execute(task) and drops context.
        # This wrapper restores the binding within the call's ContextVar scope.
        ipc_gateway.scheduler = self._bound_scheduler

    def authorize_and_dispatch(self, bearer_token, task, context, *, now=None):
        kernel_id = context.subject_id
        credential = self.credentials.get(kernel_id)
        if credential is None:
            raise WorkerIdentityError("unknown kernel identity")
        proof = self.directory.execution_proof(
            credential.worker_id, kernel_id, task.tenant_id, task.task_id,
            credential.secret)
        self.directory.verify(
            credential.worker_id, kernel_id, task.tenant_id, task.task_id,
            credential.secret, proof)
        token = self._bound_scheduler.bind(credential.worker_id)
        try:
            response = self.ipc_gateway.authorize_and_dispatch(
                bearer_token, task, context, now=now)
        finally:
            self._bound_scheduler.reset(token)
        result = response.get("result")
        if result is None or result.node_id != credential.worker_id:
            raise WorkerIdentityError("IPC result did not originate from kernel-bound worker")
        return response

    @staticmethod
    def assert_kernel_independence(result_a, result_b):
        if result_a.node_id == result_b.node_id:
            raise WorkerIdentityError("Kernel A and Kernel B executed on the same worker")

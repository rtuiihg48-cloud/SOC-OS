# PKE_STEP7 worker binding and attestation adapter

The adapter layer is separate from the original STEP4 and STEP7 source modules.

- `WorkerAttestationDirectory` binds worker ID, kernel ID and tenant ID to an Ed25519 public key.
- `WorkerAttestedRuntime` signs task result metadata with a private key held by the worker runtime.
- `KernelBoundIPCAdapter` uses a context-local placement constraint so the original IPC gateway's `scheduler.execute(task)` call is routed only to the worker assigned to the authenticated kernel. It verifies the worker's Ed25519 result signature after IPC dispatch.
- Revocation is persistent and fail-closed. Kernel A/B must resolve to different worker IDs.

The original IPC gateway and ARS implementation are not modified.

## Security boundary

This proves possession of a registered signing key by the worker runtime and binds the result to task ID, worker ID, status and output hash. It does **not** prove a distinct physical host, secure boot, hypervisor isolation, or hardware-backed key custody. Two worker processes can still run on one machine. Production requires device-bound keys, remote attestation, revocation distribution, independent-host evidence and a multi-host failure/quorum test.

The original IPC gateway verifies one result per dispatch. Its verifier must be configured for one-worker integrity checking in this topology; cross-kernel independence is checked separately by PKE. This is not a two-vote quorum for the same task.

# Coordinator / PKE runtime integration gap audit — 2026-12-29

## Verified source baseline

Reviewed the user's archived `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip` (170,462 bytes). ZIP CRC validation passed. The following targeted tests passed in the isolated review environment:

```
python -m pytest -q test_pke_coordinator_service.py test_pke_coordinator_real_integration.py test_pke_recovery_coordinator.py test_pke_data_service.py test_pke_data_service_runtime.py
32 passed in 18.58s
```

The Coordinator adapter tests added in this branch also pass in GitHub Actions. Those tests inject worker and Data Service transports; they validate orchestration logic, not the blocked cross-UID socket path. The monolithic test discovery attempt hit a pytest module-name collision between the root and nested `test_pke_process_boundary.py`; a separate broad run exceeded the execution time budget. Neither is reported as a product test failure.

## Blocking integration defect: Coordinator cannot reach kernel task sockets

The archived runtime's `pke_runtime.kernel_worker.serve_tasks`:
- chmods the socket to `0600`;
- accepts only a peer whose UID equals the worker's own effective UID;
- runs below kernel-specific `0700` systemd runtime directories;
- while Coordinator has a distinct UID (61003).

Therefore Coordinator cannot traverse the kernel runtime directories or connect to either worker socket. The real integration test proves the Data Service / candidate repository / merge / saga / graph-writer RPC path, but not Coordinator-to-worker dispatch through production sockets.

### Required fix — narrow Coordinator-to-worker IPC

1. Create a dedicated `pke-coordinator-clients` group during a reviewed installer update. Coordinator is a member. Kernel worker identities are members only so their processes can assign the socket group. Do not reuse the broad Data Service client group.
2. Set each kernel unit's `RuntimeDirectoryGroup=pke-coordinator-clients` and `RuntimeDirectoryMode=0750`. Keep each socket in its own kernel-specific directory.
3. Add root-provisioned `coordinator_uid` and `socket_gid` parameters to worker launch configuration. Validate non-negative integer values and reject UID equality with either kernel identity.
4. Keep the socket owned by its kernel UID, set its group to the dedicated Coordinator-client GID, and set mode `0660`.
5. In `SO_PEERCRED`, allow exactly the worker's own UID (if self-calls are needed) or the configured Coordinator UID. Reject every other UID, even if it is a member of the socket group.
6. Keep strict request/response bounds, duplicate-key rejection and operation-specific schemas. Never let Coordinator choose a kernel identity or access a worker private key.
7. Add adversarial tests proving Coordinator UID succeeds; Kernel A cannot call Kernel B; Kernel B cannot call Kernel A; Data Service UID is denied; an unrelated same-group UID is denied; world access is denied; stale-socket replacement is owner/inode checked.
8. Add installer/preflight handling for the dedicated group and Coordinator unit. Coordinator must not receive kernel private-key credentials or direct database paths.

The group provides DAC traversal/connect permission only. `SO_PEERCRED` remains the authoritative caller identity check. MAC enforcement (AppArmor/SELinux) is a separate deployment gate.

## Blocking durability issue: cross-database exactly-once semantics

The Coordinator task journal, Data Service request journal, Candidate Store, and recovery-saga journal are separate persistence domains. The Data Service documentation explicitly says its request journal fails closed on an indeterminate pending request and does not make arbitrary handler side effects atomic. Therefore a Coordinator crash after a candidate merge or other DB side effect but before the RPC response is durably recorded can leave an ambiguous outcome. Blindly replaying the same request ID may fail closed; replaying with a new ID may duplicate a merge/version.

Before production, add operation-level idempotency/reconciliation for candidate creation and merge (stable operation IDs persisted atomically with the corresponding store transaction), and a tested recovery protocol that reconciles Coordinator task state with Data Service and saga state after process death, power loss and response loss. The current adapter's journal records intent and supports controlled re-entry, but it does not yet prove cross-database exactly-once completion.

## Additional functional boundary

The current kernel worker signs the supplied candidate content and metadata; it does not independently derive or validate the knowledge claim. The automated workflow orchestrates candidate submission, dual attestation, merge and saga publication. It is not autonomous knowledge reasoning or source-quality scoring.

## Status

The orchestration adapter is present and its injected-transport tests pass. The actual Coordinator-to-Kernel socket bridge, runtime package staging into this repository, cross-database reconciliation, host UID/GID/filesystem/virtualenv preflight, and enforcing MAC policy remain outstanding. No socket permissions were weakened, no service was installed or started, and no target host was modified.

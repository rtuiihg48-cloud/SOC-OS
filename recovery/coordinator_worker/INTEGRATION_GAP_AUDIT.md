# Coordinator / PKE runtime integration gap audit — 2026-12-29

## Verified source baseline

Reviewed the user's archived `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip` (170,462 bytes). ZIP CRC validation passed. The original targeted integration set passed 32 tests.

The Coordinator adapter tests in this branch use injected worker and Data Service transports. They validate orchestration logic, not the real cross-UID socket path. The monolithic test discovery attempt hit a pytest module-name collision between root and nested `test_pke_process_boundary.py`; a separate broad run exceeded the execution time budget. Neither is reported as a product test failure.

## Coordinator-to-Kernel IPC defect and prepared patch

The archived runtime's `pke_runtime.kernel_worker.serve_tasks` originally:
- set task sockets to `0600`;
- accepted only a peer whose UID equaled the worker's effective UID;
- ran below kernel-specific `0700` systemd runtime directories;
- while Coordinator has a distinct UID (61003).

Therefore the Coordinator could not traverse the kernel runtime directories or connect to either worker socket. The real integration test proved the Data Service / candidate repository / merge / saga / graph-writer RPC path, but not Coordinator-to-worker dispatch through production sockets.

A reviewable patch is now stored under:
- `patches/0001-kernel-worker-coordinator-ipc.patch`
- `patches/0002-kernel-worker-coordinator-ipc-tests.patch`

The patch proposes:
1. A dedicated `pke-coordinator-clients` group (GID 61011), separate from the broad Data Service client group.
2. Kernel services use that group as their primary group so systemd creates each kernel runtime directory with that group; `RuntimeDirectoryMode=0750` permits group traversal. This avoids `RuntimeDirectoryGroup`, which the available systemd version does not recognize.
3. Worker sockets remain owned by the kernel UID, use the dedicated group and mode `0660`.
4. Worker `SO_PEERCRED` checks allow only the worker's own UID and the exact configured Coordinator UID. Membership in the group alone does not authorize a peer.
5. Root-provisioned launch arguments set Coordinator UID 61003 and socket GID 61011. The installer checks GID conflicts before creating the dedicated group.
6. With no Coordinator parameters, the worker retains its original same-UID-only `0600` behavior.

Local validation against the extracted archive:
- `test_pke_kernel_worker.py`: 10 passed, including a root-container cross-UID test where Coordinator UID 65534 is accepted and unrelated UID 65533 is rejected.
- `test_pke_coordinator_service.py test_pke_recovery_coordinator.py test_pke_data_service.py test_pke_data_service_runtime.py`: 31 passed.
- `test_pke_coordinator_real_integration.py`: 1 passed.
- `systemd-analyze verify` for both kernel units: passed.
- `bash -n deploy/install_pke_isolation.sh`: passed.

Important: these patch files are review artifacts, not yet applied to a runtime package tracked in this repository. The isolated tests ran against a locally patched extraction of the user's ZIP. The repository still needs the runtime package staged additively, then CI must run the actual source and cross-UID tests. The current test patch does not yet contain the full negative-identity matrix and has not passed applicability validation. The main IPC source patch was regenerated against the archived runtime and passes git apply --check on a clean extraction. Peer-kernel, Data Service, Coordinator-primary and unrelated same-group UID denials, world-access denial, stale-socket races, parent-directory traversal and end-to-end Kernel A/B mutual isolation remain open.

The primary group is used only for socket directory/socket DAC permissions. `SO_PEERCRED` remains the authoritative caller identity check. MAC enforcement (AppArmor/SELinux) is a separate deployment gate.

## Blocking durability issue: cross-database exactly-once semantics

The Coordinator task journal, Data Service request journal, Candidate Store, and recovery-saga journal are separate persistence domains. The Data Service request journal fails closed on an indeterminate pending request and does not make arbitrary handler side effects atomic. A Coordinator crash after candidate merge but before the RPC response is durably recorded can leave an ambiguous outcome. Replaying the same request ID may fail closed; replaying with a new ID may duplicate a merge/version.

Before production, add operation-level idempotency/reconciliation for candidate creation and merge (stable operation IDs persisted atomically with the corresponding store transaction), plus a tested recovery protocol reconciling Coordinator task state with Data Service and saga state after process death, power loss and response loss. The current adapter journal records intent and supports controlled re-entry, but does not prove cross-database exactly-once completion.

## Additional functional boundary

The current kernel worker signs supplied candidate content and metadata; it does not independently derive or validate the knowledge claim. The automated workflow orchestrates candidate submission, dual attestation, merge and saga publication. It is not autonomous knowledge reasoning or source-quality scoring.

## Status

The orchestration adapter is present and its injected-transport tests pass in CI. A cross-UID IPC patch and isolated adversarial tests are prepared and locally validated, but are not yet integrated into the tracked runtime package. Runtime package staging, CI validation of the applied bridge, broader cross-kernel ACL tests, cross-database reconciliation, target-host UID/GID/filesystem/virtualenv preflight, and enforcing MAC policy remain outstanding. No socket permissions were changed on a target host, no service was installed or started, and no target device was modified.

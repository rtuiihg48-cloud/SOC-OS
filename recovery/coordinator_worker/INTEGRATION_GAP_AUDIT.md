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
- `0001-kernel-worker-coordinator-ipc.patch` passes `git apply --check` against a clean extraction; the bind now creates the socket with the intended restrictive mode via a temporary umask before the path becomes visible.
- Corrected `0002-kernel-worker-coordinator-ipc-tests.patch` was regenerated from a clean Git diff and passes `git apply --check`.
- Applied IPC bridge plus tests: 10 Kernel Worker tests passed, including a real cross-UID socket test where Coordinator UID 65534 is accepted and unrelated UID 65533 is rejected.
- Coordinator/recovery tests: 11 passed; Data Service runtime test: 1 passed. The standalone Data Service unit test file had 18 passes and one test-only timing race: its socket-mode assertion reads the pathname immediately after bind, before the service's subsequent chmod. The deployed Data Service unit sets `UMask=0077`, so the transient socket is owner-only; the test should poll for the final mode.
- `systemd-analyze verify` for both kernel units: passed.
- `bash -n deploy/install_pke_isolation.sh`: passed.

Important: these patch files are review artifacts, not yet applied to a runtime package tracked in this repository. The isolated tests ran against a locally patched extraction of the user's ZIP. The repository still needs the runtime package staged additively, then CI must run the actual source and cross-UID tests. The corrected test patch is applicable and runs, but the adversarial matrix still needs explicit peer-kernel, Data Service, Coordinator-primary and unrelated same-group UID denials. The main IPC source patch was regenerated against the archived runtime and passes git apply --check on a clean extraction. Peer-kernel, Data Service, Coordinator-primary and unrelated same-group UID denials, world-access denial, stale-socket races, parent-directory traversal and end-to-end Kernel A/B mutual isolation remain open.

The primary group is used only for socket directory/socket DAC permissions. `SO_PEERCRED` remains the authoritative caller identity check. MAC enforcement (AppArmor/SELinux) is a separate deployment gate.

## Blocking durability issue: cross-database exactly-once semantics

The Coordinator task journal, Data Service request journal, Candidate Store, and recovery-saga journal are separate persistence domains. The Data Service request journal fails closed on an indeterminate pending request and does not make arbitrary handler side effects atomic. A Coordinator crash after candidate merge but before the RPC response is durably recorded can leave an ambiguous outcome. Replaying the same request ID may fail closed; replaying with a new ID may duplicate a merge/version.

Before production, add operation-level idempotency/reconciliation for candidate creation and merge (stable operation IDs persisted atomically with the corresponding store transaction), plus a tested recovery protocol reconciling Coordinator task state with Data Service and saga state after process death, power loss and response loss. The current adapter journal records intent and supports controlled re-entry, but does not prove cross-database exactly-once completion.

## Additional functional boundary

The current kernel worker signs supplied candidate content and metadata; it does not independently derive or validate the knowledge claim. The automated workflow orchestrates candidate submission, dual attestation, merge and saga publication. It is not autonomous knowledge reasoning or source-quality scoring.

## Status

The Coordinator ingress is now connected to a bounded background execution service. Startup requeues durable nonterminal tasks; duplicate submissions coalesce while a task is in flight; the entrypoint constructs the runtime adapter with the Data Service and Kernel A/B sockets. Invalid persisted ingress tasks are moved to REJECTED instead of remaining stuck in RECEIVED and retrying on every restart. The adapter remains transport-injected in CI; the worker bridge itself is still only a patch artifact. A cross-UID IPC patch and isolated adversarial tests are prepared and locally validated, but are not yet integrated into the tracked runtime package. Runtime package staging, CI validation of the applied bridge, broader cross-kernel ACL tests, target-host UID/GID/filesystem/virtualenv preflight, and enforcing MAC policy remain outstanding. The Candidate Store atomic receipt overlay is separately implemented and locally tested, but is not yet wired into the archived Data Service package tracked by this branch. No socket permissions were changed on a target host, no service was installed or started, and no target device was modified.

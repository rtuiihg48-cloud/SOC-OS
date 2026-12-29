# Coordinator IPC patch status

The Coordinator orchestration adapter is implemented, but the archived runtime still blocks dispatch: worker sockets are mode 0600, accept only their own effective UID, and live below kernel-specific 0700 runtime directories.

Two review artifacts are included:
- `0001-kernel-worker-coordinator-ipc.patch`: worker, systemd, installer and root-owned launch-config changes.
- `0002-kernel-worker-coordinator-ipc-tests.patch`: adversarial cross-UID socket tests.
- `0003-data-service-socket-mode-race.patch`: makes the Data Service socket-mode test wait for the final group/mode state rather than observing the secure pre-chmod window.
- `0004-wire-atomic-operation-receipts.patch`: wires the separate idempotent Candidate Store overlay into the runtime Data Service and stable operation IDs into worker/Coordinator clients.

The proposed bridge uses a dedicated `pke-coordinator-clients` group (GID 61011), distinct from the Data Service client group. Kernel units use it as their primary group so systemd creates runtime directories with group traversal mode 0750; Coordinator receives it as a supplementary group. Worker sockets remain owned by the worker UID, use the dedicated group and mode 0660. SO_PEERCRED still authorizes only the worker's own UID or the exact Coordinator UID (61003). Group membership alone does not authorize a peer. With no explicit Coordinator parameters, the original same-UID-only 0600 behavior remains.

Local validation against an extracted copy of the archived runtime:
- `0001-kernel-worker-coordinator-ipc.patch` passes `git apply --check` against a clean extraction.
- `0003-data-service-socket-mode-race.patch` applies cleanly and the corrected Data Service test file passes 19/19 tests.
- Corrected `0002-kernel-worker-coordinator-ipc-tests.patch` was regenerated from a clean Git diff and passes `git apply --check`.
- Applied IPC bridge plus tests: 10 Kernel Worker tests passed, including a real two-UID socket test (Coordinator accepted; unrelated UID rejected).
- The first archive test pass exposed a timing race in the Data Service socket-mode assertion (the test observed the socket between `bind()` and `chmod()`). The Data Service systemd unit uses `UMask=0077`, so the transient socket remains owner-only; the test itself should wait for final mode before asserting.
- Both kernel systemd units passed `systemd-analyze verify`.
- Installer passed `bash -n`.

These are isolated local results, not CI results for tracked runtime source. The patches are review artifacts and have not yet been applied to the runtime package in this repository. The runtime package itself is not yet staged. CI must run the applied source before the bridge can be considered integrated.

The corrected test patch is now executable and applies cleanly. Its helper test denies UIDs distinct from the worker and Coordinator; the actual two-UID test proves the exact Coordinator UID is accepted and another UID is rejected. It does not yet independently instantiate the full production role matrix (peer Kernel, Data Service, Coordinator primary identity and unrelated same-group identity). The bridge is therefore a strong narrow-UID check, not the final adversarial matrix. Remaining adversarial coverage includes same-group UID denials, world-access denial, stale-socket races, parent-directory traversal boundaries and end-to-end Kernel A/B mutual isolation. Cross-database idempotency/reconciliation, target-host UID/GID/filesystem/virtualenv preflight and enforcing MAC policy also remain production gates.

No target host was modified; no installer apply, service installation, enablement or startup occurred.

Atomic receipt patch status:
- `0004-wire-atomic-operation-receipts.patch` and `runtime_overlay/pke_idempotent_repository.py` remain separate review artifacts; neither is integrated into the archived runtime source in this branch.
- The overlay's focused tests passed locally in isolated groups, but this does not establish process-kill crash consistency or tracked CI coverage. Revalidate patch applicability against a clean archive extraction before applying it, then run the full fault-injection matrix.

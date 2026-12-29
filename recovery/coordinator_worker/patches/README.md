# Coordinator IPC patch status

The Coordinator orchestration adapter is implemented, but the archived runtime still blocks dispatch: worker sockets are mode 0600, accept only their own effective UID, and live below kernel-specific 0700 runtime directories.

Two review artifacts are included:
- `0001-kernel-worker-coordinator-ipc.patch`: worker, systemd, installer and root-owned launch-config changes.
- `0002-kernel-worker-coordinator-ipc-tests.patch`: adversarial cross-UID socket tests.

The proposed bridge uses a dedicated `pke-coordinator-clients` group (GID 61011), distinct from the Data Service client group. Kernel units use it as their primary group so systemd creates runtime directories with group traversal mode 0750; Coordinator receives it as a supplementary group. Worker sockets remain owned by the worker UID, use the dedicated group and mode 0660. SO_PEERCRED still authorizes only the worker's own UID or the exact Coordinator UID (61003). Group membership alone does not authorize a peer. With no explicit Coordinator parameters, the original same-UID-only 0600 behavior remains.

Local validation against an extracted copy of the user's archive:
- Kernel Worker tests: 10 passed, including a real two-UID socket test (Coordinator accepted; unrelated UID rejected).
- Coordinator/recovery/Data Service tests: 31 passed.
- Real integration test: 1 passed.
- Both kernel systemd units passed `systemd-analyze verify`.
- Installer passed `bash -n`.

These are isolated local results, not CI results for tracked runtime source. The patches are review artifacts and have not yet been applied to the runtime package in this repository. The runtime package itself is not yet staged. CI must run the applied source before the bridge can be considered integrated.

An expanded negative-identity matrix has now been added to the review test patch: peer-kernel UID, Coordinator primary UID, Data Service UID and an unrelated same-group UID are explicitly denied even when the test client is granted the socket GID. This expanded patch artifact has not yet been applied or rerun. Remaining adversarial coverage includes world-access denial, stale-socket races, parent-directory traversal boundaries and end-to-end Kernel A/B mutual isolation. Cross-database idempotency/reconciliation, target-host UID/GID/filesystem/virtualenv preflight and enforcing MAC policy also remain production gates.

No target host was modified; no installer apply, service installation, enablement or startup occurred.
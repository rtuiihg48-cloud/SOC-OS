# PKE Coordinator Worker — additive lifecycle and orchestration scaffold

Adds a durable task-ingress boundary without modifying STEP7 or existing recovery imports.

## Implemented in this branch

- SQLite WAL task journal with `synchronous=FULL` set on every opened connection, immutable payload hash, idempotent task IDs, optimistic state-version checks and append-only event audit. An additive per-operation ledger now records each external operation's request hash, PENDING/COMPLETED state and exact response before the workflow advances.
- Explicit lifecycle transitions, nonterminal recovery enumeration and bounded Linux Unix-socket ingress authenticated with `SO_PEERCRED`.
- `PKECoordinatorRuntime`: orchestration adapter for the existing PKE worker and Data Service client APIs. It sequences dual candidate submission, verified merge, merged-candidate readback, dual graph attestations, same-subject verification and saga publication.
- Adapter tests with injected transports, including a fail-closed test for mismatched graph attestation subjects.
- Dedicated systemd unit template. Its environment file and identity allowlists are intentionally host-provisioned.

Lifecycle: RECEIVED → VALIDATED → QUEUED → DISPATCHED → EXECUTING → EVIDENCE_PENDING → MERGING → PUBLISHING → VERIFIED. Rejected, failed, cancelled and recovery-required states are explicit.

## Blocking integration issue — worker IPC

The orchestration adapter is implemented, but it cannot yet be deployed against the archived runtime: current Kernel Worker sockets are mode `0600`, accept only their own effective UID, and live below `0700` kernel-specific runtime directories. The Coordinator has a distinct UID. The adapter therefore has no authorized path to dispatch work to Kernel A/B.

See [INTEGRATION_GAP_AUDIT.md](INTEGRATION_GAP_AUDIT.md) for the source-backed finding and the required narrow DAC + `SO_PEERCRED` bridge. Do not weaken the peer-UID check or make worker sockets world-accessible. The bridge must allow exactly the Coordinator UID and the local worker UID, while denying the peer kernel, Data Service and unrelated UIDs.

The exact `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip` was located in the user's Library and its ZIP CRC was validated. Its targeted Coordinator / Saga / Data Service / real-integration suite passed 32 tests in the isolated review environment. However, that source package has not yet been staged into this GitHub branch, and the new adapter's default imports require it at the reviewed application path.

## Functional boundary

The existing worker signs the content and metadata supplied to it. It does not independently derive or truth-check the knowledge claim. This adapter automates the signed candidate/merge/attestation/publication workflow; it does not yet implement autonomous knowledge reasoning or source-quality scoring.

## Cross-database crash recovery

The real archived Candidate Store / Data Service crash-window reproduction is documented in [CANDIDATE_STORE_CRASH_WINDOW_AUDIT.md](CANDIDATE_STORE_CRASH_WINDOW_AUDIT.md). A direct repeated merge created versions 3 and 4. A forced Data Service process kill after the real merge commit left version 3 durable; retrying the same request ID failed closed, while retrying with a new request ID created version 4. This confirms the cross-database reconciliation gap.


Deterministic defect reproductions for lost merge responses and post-response Coordinator interruption are documented in [CRASH_RECOVERY_REPRODUCTION.md](CRASH_RECOVERY_REPRODUCTION.md) and implemented in `tests/test_crash_recovery_gaps.py`. These tests intentionally assert duplicate side effects to expose the current unsafe replay behavior; they are not a passing safety guarantee.


The Coordinator now checkpoints external operation intent and exact results in its own `task_operations` journal table, so a retry reuses completed candidate, merge, readback, attestation and publication results rather than re-dispatching them blindly. An additive implementation of atomic Candidate Store receipts is now prepared in [runtime_overlay](runtime_overlay/README.md). It writes the receipt and immutable candidate version in one SQLite `BEGIN IMMEDIATE` transaction, uses stable operation IDs for worker candidate creation and Coordinator merge, and uses fresh transport request IDs for retry. The wiring is maintained as a separately applicable patch because the archived runtime source has not yet been imported into this repository. The overlay has passed 50 targeted local tests against a patched archive extraction; these are not yet a CI result for the tracked overlay and do not establish target-host readiness. The original design and full fault-injection matrix remain in [CROSS_DATABASE_IDEMPOTENCY_DESIGN.md](CROSS_DATABASE_IDEMPOTENCY_DESIGN.md).

## Host and deployment boundary

The systemd template is not a deployment approval. `/etc/pke/coordinator.env`, UID/GID values, package/virtualenv paths, socket ACLs, filesystem semantics and MAC policy must be validated on the actual Linux host. No target-host identity, service, file or permission has been changed. No service has been installed, enabled or started.

## Local validation

Run from repository root:
```bash
PYTHONPATH=recovery/coordinator_worker python -m pytest -q recovery/coordinator_worker/tests
PYTHONPATH=recovery/coordinator_worker python -m compileall -q recovery/coordinator_worker
systemd-analyze verify recovery/coordinator_worker/deploy/systemd/pke-coordinator.service
```

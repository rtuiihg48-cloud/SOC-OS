# PKE Coordinator Worker — additive lifecycle and orchestration scaffold

Adds a durable task-ingress boundary without modifying STEP7 or existing recovery imports.

## Implemented in this branch

- SQLite WAL task journal with `synchronous=FULL` set on every opened connection, immutable payload hash, idempotent task IDs, optimistic state-version checks and append-only event audit. An additive per-operation ledger now records each external operation's request hash, PENDING/COMPLETED state and exact response before the workflow advances.
- Explicit lifecycle transitions, nonterminal recovery enumeration and bounded Linux Unix-socket ingress authenticated with `SO_PEERCRED`.
- `CoordinatorExecutionService`: bounded background execution queue, duplicate in-flight coalescing and startup requeue of all nonterminal tasks from the durable journal.
- IPC submit requests now schedule the workflow after the task is committed to the journal; the service entrypoint constructs the runtime adapter and connects the Coordinator ingress to Kernel A/B and Data Service socket clients.
- Coordinator ingress socket permissions are applied before it becomes externally visible; shutdown unlinks only the exact socket inode created by that service instance.
- `PKECoordinatorRuntime`: orchestration adapter for the existing PKE worker and Data Service client APIs. It sequences dual candidate submission, verified merge, merged-candidate readback, dual graph attestations, same-subject verification and saga publication.
- Adapter tests with injected transports, including a fail-closed test for mismatched graph attestation subjects.
- Dedicated systemd unit template. Its environment file and identity allowlists are intentionally host-provisioned.

Lifecycle: RECEIVED → VALIDATED → QUEUED → DISPATCHED → EXECUTING → EVIDENCE_PENDING → MERGING → PUBLISHING → VERIFIED. Rejected, failed, cancelled and recovery-required states are explicit.

## Archived runtime provenance

The source ZIP has been re-verified and its 72 extracted regular files now have a per-file SHA-256 manifest in [`runtime_import/`](runtime_import/ARCHIVE_IMPORT_MANIFEST.md), plus `verify_manifest.py` for checking a fresh extraction. The embedded STEP7 archive hash matches its manifest; the per-file manifest was checked against a fresh extraction with `sha256sum -c` (72/72 OK). This is a provenance catalog only: the runtime source itself is not yet staged as executable files in this branch. After extraction, run `python recovery/coordinator_worker/runtime_import/verify_manifest.py /path/to/PKE_PROCESS_BOUNDARY` from the repository root.

## Blocking integration issue — worker IPC and runtime import

The Coordinator entrypoint now runs the orchestration adapter and recovers nonterminal tasks at startup. However, it cannot yet be deployed against the archived runtime: current Kernel Worker sockets are mode `0600`, accept only their own effective UID, and live below `0700` kernel-specific runtime directories. The Coordinator has a distinct UID. The exact-UID bridge exists only as a reviewed patch artifact and has not yet been applied to the archived runtime source or exercised by tracked CI.

See [INTEGRATION_GAP_AUDIT.md](INTEGRATION_GAP_AUDIT.md) for the source-backed finding and the required narrow DAC + `SO_PEERCRED` bridge. Do not weaken the peer-UID check or make worker sockets world-accessible. The bridge must allow exactly the Coordinator UID and the local worker UID, while denying the peer kernel, Data Service and unrelated UIDs.

The exact `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip` was re-materialized and re-verified in the current working session: SHA-256 `d7b68236e5733036c8de8069eb07900c0d05228194da15855b4ddd8f9b0ca9d0`, 170,462 bytes, ZIP CRC PASS. The embedded STEP7 archive hash remains `20b5926144a8fb24bac363a9cfb3643ae990ac680cac7f093d11baebb2e6af42` and matches its adjacent manifest. The runtime source has still not been staged into this GitHub branch.

## Functional boundary

The existing worker signs the content and metadata supplied to it. It does not independently derive or truth-check the knowledge claim. This adapter automates the signed candidate/merge/attestation/publication workflow; it does not yet implement autonomous knowledge reasoning or source-quality scoring.

## Cross-database crash recovery

The real archived Candidate Store / Data Service crash-window reproduction is documented in [CANDIDATE_STORE_CRASH_WINDOW_AUDIT.md](CANDIDATE_STORE_CRASH_WINDOW_AUDIT.md). A direct repeated merge created versions 3 and 4. A forced Data Service process kill after the real merge commit left version 3 durable; retrying the same request ID failed closed, while retrying with a new request ID created version 4. This confirms the cross-database reconciliation gap.


Deterministic defect reproductions for lost merge responses and post-response Coordinator interruption are documented in [CRASH_RECOVERY_REPRODUCTION.md](CRASH_RECOVERY_REPRODUCTION.md) and implemented in `tests/test_crash_recovery_gaps.py`. These tests intentionally assert duplicate side effects to expose the current unsafe replay behavior; they are not a passing safety guarantee.


The Coordinator now checkpoints external operation intent and exact results in its own `task_operations` journal table, so a retry reuses completed candidate, merge, readback, attestation and publication results rather than re-dispatching them blindly. An additive implementation of atomic Candidate Store receipts is now prepared in [runtime_overlay](runtime_overlay/README.md). It writes the receipt and immutable candidate version in one SQLite `BEGIN IMMEDIATE` transaction, uses stable operation IDs for worker candidate creation and Coordinator merge, and uses fresh transport request IDs for retry. The wiring is maintained as a separately applicable patch because the archived runtime source has not yet been imported into this repository. The overlay has passed 54 focused local tests against a patched archive extraction; these are not yet a CI result for the tracked overlay and do not establish target-host readiness. The original design and full fault-injection matrix remain in [CROSS_DATABASE_IDEMPOTENCY_DESIGN.md](CROSS_DATABASE_IDEMPOTENCY_DESIGN.md).

## Host and deployment boundary

The systemd template is not a deployment approval. `/etc/pke/coordinator.env`, UID/GID values, package/virtualenv paths, socket ACLs, filesystem semantics and MAC policy must be validated on the actual Linux host. No target-host identity, service, file or permission has been changed. No service has been installed, enabled or started.

## Current CI and local validation

GitHub Actions run #212 (ID `52634654434`) passed on branch head `b3df2f907e92a6fccf2952aeddc2c8285eb76748`: 60 recovered HYDRA/PKE tests passed; 22 Coordinator Worker tests passed and 5 were skipped; Python compilation, Coordinator systemd verification and META-CUBE service tests passed. This CI covers the tracked Coordinator package, not the archived runtime, runtime patch artifacts, or real Coordinator-to-kernel socket dispatch.


Run from repository root:
```bash
PYTHONPATH=recovery/coordinator_worker python -m pytest -q recovery/coordinator_worker/tests
PYTHONPATH=recovery/coordinator_worker python -m compileall -q recovery/coordinator_worker
systemd-analyze verify recovery/coordinator_worker/deploy/systemd/pke-coordinator.service
```

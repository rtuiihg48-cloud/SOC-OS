# PKE Coordinator Worker — additive lifecycle scaffold

Adds a durable task-ingress boundary without modifying STEP7 or existing recovery imports.

Implemented: SQLite WAL/FULL task journal, immutable payload hash, idempotent task IDs, optimistic state-version checks, append-only event triggers, explicit lifecycle transitions, nonterminal recovery enumeration, Linux Unix socket with SO_PEERCRED UID allowlists, bounded request size, safe stale-socket handling, and a hardened systemd service template.

Lifecycle: RECEIVED → VALIDATED → QUEUED → DISPATCHED → EXECUTING → EVIDENCE_PENDING → MERGING → PUBLISHING → VERIFIED. Rejected, failed, cancelled and recovery-required states are explicit.

## Integration boundary

This is not yet the fully integrated PKE Coordinator runtime. It does not invoke PKERecoveryCoordinator, dispatch Kernel A/B, collect attestations, merge candidates or publish graph snapshots. Those interfaces must be wired against the exact PKE_WORKING_RUNTIME_INTEGRATION source package and tested end-to-end. That ZIP was not present in the GitHub recovery tree, and the connected Replit search returned no accessible apps during this work.

The socket exposes submit/status only. Lifecycle transitions remain an internal trusted API; do not grant worker UIDs direct state-transition authority. UID allowlists and socket GID are mandatory EnvironmentFile values and must be derived from host-specific identity preflight, not guessed.

## Local validation

Run from repository root:
```bash
python -m pytest -q recovery/coordinator_worker/tests
python -m compileall -q recovery/coordinator_worker
systemd-analyze verify recovery/coordinator_worker/deploy/systemd/pke-coordinator.service
```

Not installed. Do not enable this unit until the PKE runtime adapter, host UID/GID, filesystem, venv/package path and enforcing MAC policy have been validated.

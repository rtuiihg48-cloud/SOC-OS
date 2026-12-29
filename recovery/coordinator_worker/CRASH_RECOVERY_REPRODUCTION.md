# PKE Coordinator crash-recovery reproduction

Date: 2026-12-29  
Status: deterministic fault-injection tests committed; CI execution pending.

## Finding

The current `PKECoordinatorRuntime.execute()` does not persist per-operation progress or reconcile operation receipts before replay. For a nonterminal task, it transitions through `RECOVERY_REQUIRED -> QUEUED` and restarts the workflow from the beginning.

The current adapter uses deterministic Data Service request IDs such as `coord-<task>-merge`, but a transport request ID is not a candidate-store transaction receipt. The Data Service request journal and Candidate Store commit separately. A lost response after a Candidate Store commit can therefore leave the effect committed while the Coordinator has no durable result.

## Reproductions added

File: `tests/test_crash_recovery_gaps.py`

1. **Lost merge response after store commit** — the fake Candidate Store commits the merge, then the transport raises a timeout. The Coordinator enters `RECOVERY_REQUIRED`. Retrying the same task replays both candidate creation calls and merge. The test asserts two merge side effects and four candidate-create side effects across the two attempts.
2. **Merge response received, Coordinator fails before progress update** — merge returns successfully, then the following readback fails. Retrying replays the merge and both candidate creations. The test asserts the duplicate side effects.

These are intentionally *defect-reproduction* tests: passing means the unsafe behavior was reproduced, not that recovery is safe. The fake transport makes the failure window deterministic; it does not emulate SQLite process-kill durability or prove real Candidate Store behavior.

## Required fix before safe automatic recovery

- Add an operation ledger in the Coordinator Journal with deterministic operation IDs, canonical request hashes, operation kind, dispatch state and result reference.
- Add authoritative operation receipts in the same SQLite database and transaction as each candidate create/merge side effect.
- On retry, query/replay by the same operation ID; never allocate a new version if a matching receipt already exists.
- Persist candidate references and merged candidate content hash before advancing the Coordinator lifecycle.
- Add reconciliation for ambiguous in-flight operations: matching receipt => consume stored result; no receipt => safely retry same operation ID; hash mismatch => quarantine; unavailable/ambiguous state => remain `RECOVERY_REQUIRED`.
- Extend fault injection to process termination before/after transaction commit, after response delivery, and after Coordinator journal commit; test concurrent duplicate submissions.

## Safety boundary

No STEP7 original was edited. No target-host files, identities, permissions or services were changed. These tests use injected transports and are not end-to-end tests against the archived runtime. PKE remains non-production until the receipt protocol, real runtime integration, target-host preflight and MAC policy are independently verified.

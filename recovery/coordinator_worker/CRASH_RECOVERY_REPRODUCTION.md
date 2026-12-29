# PKE Coordinator crash-recovery reproduction

Date: 2026-12-29  
Status: deterministic injected-transport tests committed; CI execution pending. Actual archived Data Service process-kill behavior is separately recorded in CANDIDATE_STORE_CRASH_WINDOW_AUDIT.md.

## Finding

The initial adapter revision did not persist per-operation progress. The current branch now has a Coordinator `task_operations` ledger that stores operation intent and exact completed results. On recovery it still re-enters the orchestration sequence, but completed worker and Data Service steps are served from the local ledger rather than re-dispatched. A PENDING operation is retried with the same stable operation ID.

The adapter now uses fresh Data Service transport request IDs per attempt and stable repository operation IDs. The Coordinator journal stores a PENDING operation before dispatch and the exact response after it returns. If the response is lost, the Coordinator operation remains PENDING and is retried with the same operation ID; the Candidate Store receipt must return the already-committed result.

## Reproductions added

File: `tests/test_crash_recovery_gaps.py`

1. **Lost merge response after store commit** — the injected transport simulates a Candidate Store commit and then raises a timeout without a repository receipt. The Coordinator enters `RECOVERY_REQUIRED`. Candidate-create results are already checkpointed, so retry does not repeat those writes; the still-PENDING merge is dispatched again. The test asserts two merge side effects and only two candidate-create side effects. The real runtime overlay's atomic Candidate Store receipt is designed to collapse those two merge dispatches to one committed version.
2. **Merge response received, Coordinator fails before the next workflow transition** — merge returns successfully and its exact result is checkpointed, then the following readback fails. Retrying reuses the completed merge and candidate receipts; it does not re-run those writes.

These injected tests deliberately omit the Candidate Store receipt facade. They exercise the Coordinator operation ledger's PENDING versus COMPLETED recovery behavior. The real archived Data Service same-request-ID path fails closed after an ambiguous request; a new transport request ID plus the stable Candidate Store operation receipt is the intended recovery path. See CANDIDATE_STORE_CRASH_WINDOW_AUDIT.md for the process-kill reproduction and runtime overlay.

## Required fix before safe automatic recovery

- Add an operation ledger in the Coordinator Journal with deterministic operation IDs, canonical request hashes, operation kind, dispatch state and result reference.
- Add authoritative operation receipts in the same SQLite database and transaction as each candidate create/merge side effect.
- On retry, query/replay by the same operation ID; never allocate a new version if a matching receipt already exists.
- Persist candidate references and merged candidate content hash before advancing the Coordinator lifecycle.
- Add reconciliation for ambiguous in-flight operations: matching receipt => consume stored result; no receipt => safely retry same operation ID; hash mismatch => quarantine; unavailable/ambiguous state => remain `RECOVERY_REQUIRED`.
- Extend fault injection to process termination before/after transaction commit, after response delivery, and after Coordinator journal commit; test concurrent duplicate submissions.

## Safety boundary

No STEP7 original was edited. No target-host files, identities, permissions or services were changed. These tests use injected transports and are not end-to-end tests against the archived runtime. PKE remains non-production until the receipt protocol, real runtime integration, target-host preflight and MAC policy are independently verified.

# Atomic Candidate Store operation receipts — runtime overlay

This overlay adds operation-level idempotency without editing STEP7.

## Files

- `pke_idempotent_repository.py`: additive repository facade. It stores operation receipts in the same SQLite file and transaction as immutable candidate rows.
- `../patches/0004-wire-atomic-operation-receipts.patch`: wires the facade into the archived Data Service, supplies stable operation IDs from Kernel Worker and Coordinator, rotates transport request IDs on retry, and adds an end-to-end duplicate-merge regression to the three-UID integration test.

## Apply to a disposable archive extraction

1. Extract `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip` into a fresh working directory.
2. Copy this directory's `pke_idempotent_repository.py` into the archive root.
3. Copy `tests/test_idempotent_repository.py` to the archive root as `test_pke_idempotent_repository.py`.
4. From the archive root, run `git apply --check /path/to/0004-wire-atomic-operation-receipts.patch` and then `git apply /path/to/0004-wire-atomic-operation-receipts.patch`.
5. Run:
   ```bash
   PYTHONPATH=. python -m pytest -q test_pke_idempotent_repository.py test_pke_kernel_worker.py test_pke_data_service_runtime.py
   ```
6. Run the broader targeted set documented in `CANDIDATE_STORE_CRASH_WINDOW_AUDIT.md`.

The patch is intended for the exact archive provenance recorded in `ARCHIVE_PROVENANCE.md`. Do not apply it to STEP7 originals or a production host without independent review.

## Semantics

- Candidate create and merge use stable operation IDs derived from the Coordinator task.
- The canonical request hash excludes the trusted server timestamp and operation ID, but includes all semantic input fields. For signed evidence it binds the stable evidence ID, issuer, subject hash and signed payload while excluding `issued_at` and the signature bytes, because a restarted worker legitimately re-signs the same task at a new timestamp.
- Same operation ID + same request hash returns the exact stored response.
- Same operation ID + changed operation or request hash fails closed.
- A fresh transport request ID is used on retry so the Data Service's transport journal does not block repository-level receipt reconciliation.
- Candidate version and receipt insertions are committed together under `BEGIN IMMEDIATE`; each receipt transaction explicitly sets SQLite `synchronous=FULL` on the write connection.

This closes the Candidate Store / transport response-loss window for candidate create and merge when the retry retains the original operation ID and semantic payload. Coordinator/worker clients use fresh transport request IDs on retry so a stale Data Service `pending` row does not prevent the repository receipt from being consulted. It does not make the entire multi-service workflow exactly-once, nor does it establish target-host durability, MAC confinement, or production readiness. Local overlay validation covers atomic replay, payload collision, fresh evidence signatures, concurrent duplicates, repository reopen, injected receipt-insert rollback for both create and merge, and the three-UID end-to-end retry. The 52 focused tests passed across isolated invocations.

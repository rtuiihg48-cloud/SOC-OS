# Candidate Store / Data Service / Coordinator crash-window audit

Date: 2026-12-29  
Source: `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip`  
Archive size: 170,462 bytes  
Archive SHA-256: `d7b68236e5733036c8de8069eb07900c0d05228194da15855b4ddd8f9b0ca9d0`  
ZIP CRC: PASS; 83 entries.

## Executed baseline

The archived runtime's targeted Coordinator, recovery, Data Service, Data Service runtime, real integration and secure graph-writer tests were run from a clean extraction:

```
48 passed in 16.66s
```

This is an isolated archive test, not a GitHub CI run or target-host test.

## Reproduced failure windows against the real archived components

### 1. Candidate Store merge is not idempotent by operation

Using the archive's actual `PKERepositoryFacade` and STEP7 `PersistentKnowledgeEvolution` SQLite store:

- create Kernel A candidate => version 1;
- create Kernel B candidate => version 2;
- merge the same two source references once => merged version 3;
- invoke the same merge again with identical source references and parameters => merged version 4.

Observed output:

```
candidate_merge_versions 3 4
```

The merge facade accepts no stable operation ID and persists no operation receipt in the candidate database. A second invocation with a new transport request ID can therefore allocate a second immutable merged version.

### 2. Forced Data Service process death after Candidate Store commit

A separate-process fault injection used the real archived Data Service, repository facade and STEP7 SQLite store:

1. Data Service accepted a merge RPC with request ID `same-merge-op`.
2. Its handler committed merged candidate version 3 to the Candidate Store.
3. The Data Service process was forcibly terminated with `os._exit(71)` before `_journal_complete` could commit the RPC response.
4. After restart, version 3 was still present in the Candidate Store.
5. Retrying with the **same** request ID was rejected by the pending request journal (the public client surfaced a response-binding error because the server's generic error envelope uses a null request ID). No version 4 was created.
6. Retrying with a **new** request ID succeeded and created version 4.

Observed output:

```
first_rpc_after_forced_kill: DataServiceError invalid service response
crashed_service_exit: 71
candidate_version_3_after_crash: True
retry_same_request: DataServiceError response binding mismatch
candidate_version_4_after_same_id_retry: False
retry_new_request_id_result: ... version 4
candidate_version_4_after_new_id_retry: True
```

This is a real process-kill reproduction against the archived components in an isolated container. It demonstrates the correct nuance: the request journal fails closed for the same ID, preventing blind duplicate execution, but it cannot resolve the already-committed Candidate Store operation. A new request ID bypasses transport-level deduplication and duplicates the merge.

### 3. Coordinator recovery does not reconcile per-operation results

In tracked branch code, `PKECoordinatorRuntime.execute()` re-enters a nonterminal task from `RECOVERY_REQUIRED` by returning it to `QUEUED`, then runs candidate creation, merge, attestations and publication from the beginning. It does not first query authoritative operation receipts or restore persisted candidate references.

Two deterministic injected-transport tests are committed in `tests/test_crash_recovery_gaps.py`. They intentionally omit Data Service request journaling to demonstrate that Coordinator state alone cannot make handler side effects idempotent. They are not evidence that the actual same-request-ID Data Service path duplicates the merge.

## Conclusion

The current behavior is **fail-closed but not self-reconciling**:

| Layer | Durable fact | Gap |
|---|---|---|
| Candidate Store | Immutable candidate versions | No operation receipt for create/merge; a new request ID can repeat the side effect |
| Data Service | Request ID, request hash, pending/completed state, cached response | Same-ID pending replay blocks, but cannot query Candidate Store to discover committed result |
| Coordinator Journal | Task state and append-only transitions | Does not persist/reconcile per-operation results before restarting workflow |

The actual process-kill test proves that a merge may commit while the Data Service request remains pending. Same-ID retry is safely blocked but the Coordinator cannot make progress automatically. Using a new request ID can create a duplicate version. Therefore there is no safe automatic recovery protocol across these stores.

## Required implementation

1. Add a narrow candidate repository extension that accepts stable operation IDs for create and merge.
2. Persist `(operation_id, operation, canonical_request_hash, exact_response_json)` in the **same Candidate Store SQLite transaction** as the immutable candidate version.
3. Matching operation ID + same hash returns the stored exact response; matching ID + different hash fails closed.
4. Coordinator persists deterministic operation IDs and operation intent before dispatch; after restart it queries the Candidate Store receipt and consumes the exact recorded result.
5. Data Service pending request rows remain transport-level deduplication only. Provide a reconciliation endpoint/query that resolves operation IDs against Candidate Store receipts; never blindly clear pending rows or generate a new request ID to bypass ambiguity.
6. Add process-kill fault injection at before transaction, after candidate insert, after receipt insert, after commit/before RPC response, after RPC response/before Coordinator checkpoint, and during concurrent duplicate submissions.
7. Verify SQLite WAL, `synchronous=FULL`, filesystem and storage semantics on the actual target host before relying on durability.

## Safety / provenance

The archive was only extracted into an isolated temporary directory. The embedded STEP7 originals and source checksum manifest were not edited. No GitHub `main`, recovery base, STEP7 original, user host, service, or device was changed. The runtime archive remains unstaged as executable source in the branch. PKE remains non-production.


## Additive recovery implementation — local overlay validation

An additive facade is now implemented under `runtime_overlay/pke_idempotent_repository.py`. It creates `pke_operation_receipts` in the existing Candidate Store database and commits each receipt in the same `BEGIN IMMEDIATE` transaction as its immutable candidate version. STEP7 files and schema are not edited.

The corresponding wiring patch supplies stable operation IDs:
- Kernel Worker candidate creation: `pke-candidate:<worker-task-id>`;
- Coordinator merge: `pke-merge:<coordinator-task-id>` (or an explicit persisted operation ID).

Worker and Coordinator RPC calls use fresh transport request IDs on each attempt. This matters because a stale Data Service request-journal row correctly blocks replay of the same transport request ID before it can reach the repository. The stable repository operation ID is the authoritative deduplication key.

The create-operation hash includes all semantic fields and stable evidence claims (`evidence_id`, `issuer`, `subject_hash`, `payload`), but excludes the trusted server timestamp and volatile evidence `issued_at` / `signature` fields. This allows a restarted worker to re-sign the same task without changing its logical operation identity. The first attempt must pass full signature verification before the candidate and receipt commit.

Local validation against a clean archive extraction, with the overlay applied:

```
54 focused tests passed across isolated groups (10 + 12 + 19 + 1 + 12); the three-UID runtime integration/retry test passed in 18.26s.
```

The focused overlay tests additionally cover concurrent duplicate merge submissions, operation-ID payload collisions, fresh-signature retry, receipt persistence after reopening the repository database, rollback of both candidate insert and merge insert when receipt insertion is fault-injected to fail, rejection of a source whose stored content no longer matches its content hash, and append-only enforcement for Candidate Store operation receipts. Receipt write connections explicitly set `PRAGMA synchronous=FULL`. The three-UID runtime integration test retries the same merge operation under a new transport/task request and confirms the same version 3 is returned rather than creating version 4.

This is a locally validated additive overlay and patch, not yet a tracked executable copy of the complete archived runtime package. A regenerated combined patch was checked with `git apply --check` against a clean extraction of the exact archive, then applied and tested: 14 focused tests passed in 24.91s. The 54 focused tests passed across separate invocations after the synchronous-FULL and source-hash validation adjustments; the three-UID Data Service integration test passed independently. These local results still require CI execution against the exact archived source and independent review before production use.

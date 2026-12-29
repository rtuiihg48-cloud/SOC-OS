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

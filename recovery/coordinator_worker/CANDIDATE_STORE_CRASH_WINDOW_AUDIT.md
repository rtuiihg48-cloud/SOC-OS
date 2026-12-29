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

### 1. Candidate Store commit is not idempotent

Using the archive's actual `PKERepositoryFacade` and STEP7 `PersistentKnowledgeEvolution` SQLite store:

- create Kernel A candidate => version 1;
- create Kernel B candidate => version 2;
- merge the same two source references once => merged version 3;
- invoke the same merge again with identical source references and parameters => merged version 4.

Observed output:

```
candidate_merge_versions 3 4
```

The merge facade accepts no stable operation ID and persists no operation receipt in the candidate database. A retry after a lost response can therefore allocate a second immutable merged version.

### 2. Data Service request journal fails closed after an ambiguous outcome

Using the real archived `PKEDataService` journal methods:

- first `_journal_begin(uid, request)` inserts a durable `pending` request row;
- after simulating the handler side effect, but before `_journal_complete`, replaying the same UID/request ID/hash returns:

```
request outcome is indeterminate; reconciliation required
```

This is intentional fail-closed behavior. It prevents blind replay of a request whose side effect may already have committed, but it cannot determine whether the Candidate Store transaction committed. The request journal and candidate DB are separate SQLite databases.

### 3. Coordinator retry replays the whole workflow

In tracked branch code, `PKECoordinatorRuntime.execute()` re-enters a nonterminal task from `RECOVERY_REQUIRED` by returning it to `QUEUED`, then runs candidate creation, merge, attestations and publication from the beginning. It does not first reconcile per-operation receipts or restore persisted candidate references.

Two deterministic injected-transport reproductions were committed in `tests/test_crash_recovery_gaps.py`:
- committed merge followed by lost RPC response;
- merge response received followed by failure before Coordinator progress is checkpointed.

Both tests assert duplicate candidate-create and merge effects across retry. They are defect-reproduction tests, not desired behavior tests. GitHub Actions has not yet executed them.

## Conclusion

The three persistence domains do not currently share a recoverable operation identity:

| Layer | Durable fact | Gap |
|---|---|---|
| Candidate Store | Immutable candidate versions | No atomic operation receipt for create/merge |
| Data Service | Request ID, request hash, pending/completed state, cached response | Pending replay fails closed but cannot reconcile Candidate Store commit |
| Coordinator Journal | Task state and append-only transitions | Does not persist/reconcile per-operation results before restarting workflow |

Therefore the current system has neither cross-database exactly-once semantics nor safe automatic replay of candidate creation/merge. It can stop safely in an indeterminate state, but requires operator/manual reconciliation; automatic retry is unsafe until fixed.

## Required implementation

1. Add a narrow candidate repository extension that accepts stable operation IDs for create and merge.
2. Persist `(operation_id, operation, canonical_request_hash, exact_response_json)` in the **same Candidate Store SQLite transaction** as the immutable candidate version.
3. Matching operation ID + same hash returns the stored exact response; matching ID + different hash fails closed.
4. Coordinator persists deterministic operation IDs and operation intent before dispatch; after restart it queries the Candidate Store receipt and consumes the exact recorded result.
5. Data Service pending request rows remain transport-level deduplication only. Provide a reconciliation endpoint/query that resolves operation IDs against Candidate Store receipts; never blindly clear pending rows.
6. Add process-kill fault injection at before transaction, after candidate insert, after receipt insert, after commit/before RPC response, after RPC response/before Coordinator checkpoint, and during concurrent duplicate submissions.
7. Verify SQLite WAL, `synchronous=FULL`, filesystem and storage semantics on the actual target host before relying on durability.

## Safety / provenance

The archive was only extracted into an isolated temporary directory. The embedded STEP7 originals and source checksum manifest were not edited. No GitHub `main`, recovery base, STEP7 original, user host, service, or device was changed. The runtime archive remains unstaged as executable source in the branch. PKE remains non-production.

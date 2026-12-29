# PKE operation idempotency and crash reconciliation design

Status: design proposal only. No candidate-store schema or STEP7 source has been modified.

## Problem

The Data Service request journal and candidate store commit independently. A process can commit a candidate create/merge and terminate before recording the RPC response. The request journal then correctly refuses automatic replay as indeterminate, but the caller cannot tell whether the candidate version exists. Retrying with a new request ID can create a duplicate version.

The graph publication saga already has a durable operation ID and graph-writer idempotency receipt. That protection begins after the candidate version exists; it does not make candidate creation or merge idempotent.

## Required invariant

For every mutating repository operation, the operation receipt and candidate-version side effect MUST commit in the same SQLite transaction and database file. A request-journal row is not an operation receipt because it lives in a separate transaction domain.

For a given operation ID:
- same operation and canonical request hash returns the original result;
- same ID with a different operation or hash fails closed;
- at most one side effect commits;
- a crash before commit leaves neither receipt nor candidate version;
- a crash after commit leaves both, so retry returns the stored result.

## Additive schema proposal

Create this table in the existing candidate-store database (not in STEP7 source):

```sql
CREATE TABLE IF NOT EXISTS pke_operation_receipts (
  operation_id TEXT PRIMARY KEY,
  operation TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  response_json TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

The candidate version table remains append-only and unchanged. The receipt table is additive operational metadata.

## Transaction algorithm

Perform validation, canonical serialization, signature verification and source-reference shape checks before the write transaction. Re-read authoritative source versions after BEGIN IMMEDIATE to avoid TOCTOU races.

For candidate creation:
1. Require a stable operation ID derived from Coordinator task ID and operation name.
2. Hash all semantically relevant inputs: artifact/kernel/contour IDs, content, provenance, evidence, confidence and contradictions. Exclude transport request IDs and mutable wall-clock fields unless they change the persisted result.
3. Open the candidate DB and issue BEGIN IMMEDIATE.
4. Look up the receipt. Return the stored result for a matching receipt; reject a mismatch.
5. Allocate the next version and insert the immutable candidate row.
6. Insert the receipt containing the exact serialized result in the same transaction.
7. Commit once, then return.

For candidate merge:
1. Require a stable operation ID derived from Coordinator task ID and operation name.
2. Hash ordered source references, merged kernel ID, contour and threshold.
3. Open the same candidate DB and issue BEGIN IMMEDIATE.
4. Resolve a matching receipt or reject an ID collision.
5. Re-read every source version inside the transaction; verify hashes, evidence, confidence, contradictions and independent kernel identities.
6. Allocate and insert the merged immutable version.
7. Insert the receipt in the same transaction and commit once.

A future implementation may centralize this in a new additive repository extension. It must not edit, replace or rewrite STEP7 originals. It must use the same candidate DB file, not a second idempotency database.

## Cross-service recovery protocol

Persist deterministic operation IDs in the Coordinator journal before dispatch:
- task_id:candidate:kernel-a
- task_id:candidate:kernel-b
- task_id:merge
- task_id:publish

After timeout or restart:
- matching receipt exists: consume its recorded result and advance;
- receipt absent: safely submit the same operation ID;
- receipt exists with a different hash: quarantine as integrity conflict;
- merge receipt exists but task state is earlier: read the exact merged candidate and resume;
- saga is prepared or graph_committed: invoke saga recovery with the same publish operation ID;
- state cannot be established: remain RECOVERY_REQUIRED; never invent a new operation ID to bypass ambiguity.

The Data Service request journal remains useful for transport replay caching, but repository operation receipts are authoritative for mutating effects.

## Fault-injection acceptance tests

For each fault, restart Data Service and Coordinator, then replay the same operation ID and payload:
1. terminate before candidate transaction begins;
2. terminate after candidate insert but before receipt insert (both must roll back);
3. terminate after receipt insert but before commit (both must roll back);
4. terminate immediately after commit but before Data Service response;
5. terminate after response but before Coordinator journal update;
6. terminate after merge commit but before Coordinator transition;
7. terminate after saga intent commit but before graph writer call;
8. terminate after graph writer commit but before saga state update.

Assert: no duplicate candidate versions, no duplicate merge versions, stable response for matching operation ID, collision rejection for changed payload, and eventual saga verification without duplicate graph snapshots.

## Rollout gates

- Implement only in an additive recovery/runtime module.
- Add schema migration tests against a copy of the archive DB; preserve original files/checksums.
- Test concurrent duplicate requests from separate processes.
- Test process kill and power-loss-equivalent transaction interruption.
- Verify database file path and mount semantics on the target host.
- Keep production blocked until the complete fault-injection matrix passes.

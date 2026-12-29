# PKE / Kernel A-B-C — STEP5–STEP7 source audit

Date: 2026-12-29  
Mode: read-only archive verification, isolated tests, and recovery-package review. Original ZIPs remain unchanged.

## Verified source archives

| Archive | Size | SHA-256 | ZIP entries | ZIP CRC |
|---|---:|---|---:|---|
| STEP5 — KERNEL_ABC | 213,161 | `96176538d0e6b55f55335deab4f9cb4d93e7f71fbc92cf0a390b1ecc923e8f74` | 213 | PASS |
| STEP6 — SECURE_KERNEL_AB | 396,873 | `ce6f3d42f17b76dc0d2055f37846f96252548de4c6478e90ba65e7eee9dc56ae` | 264 | PASS |
| STEP7 — PARALLEL_KERNEL_SECURITY_REGISTRY | 409,598 | `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519` | 269 | PASS |

## Full archive test results

| Archive | Tests | Result |
|---|---:|---|
| STEP5 | 79 | PASS |
| STEP6 | 85 | PASS |
| STEP7 | 93 | PASS |

Each archive was extracted separately and its complete `step5/tests` suite run with `PYTHONPATH=. python -m unittest discover -s tests -v`. These are local Linux/Python results, not Windows validation, repository CI for the complete archives, security certification or production-readiness evidence.

## Recovery package status

The current `PKE_STEP4/era_core` directory contains reviewed adaptations/reconstructions, not byte-identical STEP7 imports. It provides evidence verification, versioned graph snapshots, candidate evolution, tenant-scoped memory and a local A/B/C orchestration adapter.

Repository recovery tests cover:
- Evidence subject/signature validation and A/B-to-C versioned merge.
- Quarantine on content, graph, confidence and contradiction disagreement.
- Tenant-scoped idempotent event/result storage.
- SQLite append-only triggers for knowledge and graph versions.
- Rollback and retry behavior for interrupted SQLite transactions.

## Latest GitHub Actions result

Run [#52570127001](https://github.com/rtuiihg48-cloud/SOC-OS/actions/runs/52570127001), commit `27a017c8daf5c224461c9ca83af45aad95119ec1`, completed SUCCESS:
- Recovery/PKE/HYDRA test suite: **34 passed**.
- META-CUBE service suite: **22 passed, 2 skipped** (PostgreSQL integration tests skipped without a configured database).
- Both workflow jobs passed.
The subsequent `b61771c` commit changes documentation and adds push-triggered CI for future recovery-branch commits; the test result above validates the source and tests at `27a017c`, not the documentation-only follow-up commit.

## Secure execution integration — NOT COMPLETE

The reconstructed `SecureKernelTaskRunner` currently imports relative modules `.distributed_swarm_compute` and `.security_enforcement` from `PKE_STEP4/era_core`. Those modules are **not present** in that package. The original STEP7 ZIP does contain corresponding support modules under `step5/era_core/`, but they have not yet been imported into the recovery package. Therefore:
- The constructor/precondition tests do not prove the secure runner can dispatch a task.
- Do not treat the current `SecureKernelTaskRunner.run_cycle()` as executable or integrated.
- Do not claim Identity Trust → MC-SPE → IPC → ARS → Verified Compute has passed end-to-end tests in this recovery package.
- Next import must preserve STEP7 as a separate versioned package and include its complete dependency set, not mix incompatible files into STEP4.

Even in the original archive test fixture, `VerifiedComputeLayer(min_distinct_workers=1)` is used with a single local worker. This demonstrates integrity/flow handling, not independent multi-worker quorum or physical node independence.

## Security findings and boundaries

1. HMAC is a shared-secret prototype. A holder of a kernel key can forge that issuer's evidence. Production needs asymmetric identity/KMS/HSM, key rotation/revocation and signed key-to-node binding.
2. Evidence authenticity is not factual truth.
3. `create_candidate` accepts unsigned evidence dictionaries. Treat it as migration-only; trusted paths must use `create_verified_candidate`.
4. Use `merge_verified_candidates` for trust-sensitive merges, not the compatibility merge path.
5. Kernel A/B orchestration uses local callbacks/threads. Separate task identities do not prove independent hosts, hypervisors, physical nodes or operators.
6. Confidence is runner-supplied, not a calibrated probability.
7. SQLite triggers and hashes are application-level controls; a privileged administrator can replace the database/schema.
8. Task timeout needs explicit scheduler enforcement tests before it can be treated as a hard deadline.
9. Kernel IDs and secrets must be bound to authenticated BRC registrations before production use.
10. Knowledge merge and graph snapshot are committed to separate SQLite databases; a failure between these writes can leave an orphan merged candidate. A durable outbox/reconciliation or transactional storage design is required before treating the two writes as atomic.

## Integration boundary

- BRC remains authoritative for node registration and identity.
- Keep one ARS scheduler; HCK remains adapter/baseline, not a competing scheduler.
- Execution route: Identity Trust → MC-SPE → IPC → ARS → Verified Compute.
- Require independently authenticated registered workers before counting quorum.
- Preserve version history, provenance, evidence and contradiction/quarantine records.
- No network discovery, deployment or production scheduling from these local prototypes.

## Current status

Archive-wide STEP5/STEP6/STEP7 tests are green as recorded above. Recovery PKE evolution, memory, orchestration and storage-integrity tests are green in the latest test-bearing commit. Secure execution remains incomplete pending versioned import of STEP7 dependencies and multi-worker identity/quorum hardening.

# PKE / Kernel A-B-C — STEP5–STEP7 source audit

Date: 2026-12-29  
Mode: read-only archive verification and isolated test execution. Original ZIPs remain unchanged.

## Verified source archives

| Archive | Size | SHA-256 | ZIP entries | ZIP CRC |
|---|---:|---|---:|---|
| STEP5 — KERNEL_ABC | 213,161 | `96176538d0e6b55f55335deab4f9cb4d93e7f71fbc92cf0a390b1ecc923e8f74` | 213 | PASS |
| STEP6 — SECURE_KERNEL_AB | 396,873 | `ce6f3d42f17b76dc0d2055f37846f96252548de4c6478e90ba65e7eee9dc56ae` | 264 | PASS |
| STEP7 — PARALLEL_KERNEL_SECURITY_REGISTRY | 409,598 | `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519` | 269 | PASS |

## Full archive test results

Each archive was extracted separately; its complete `step5/tests` suite was run with Python unittest.

| Archive | Tests | Result |
|---|---:|---|
| STEP5 | 79 | PASS |
| STEP6 | 85 | PASS |
| STEP7 | 93 | PASS |

Command: `PYTHONPATH=. python -m unittest discover -s tests -v`.

These are local Linux/Python results, not Windows validation, repository CI for the full archives, security certification or production-readiness evidence.

## Source selection and recovery import status

STEP7 contains the upstream modules:
- `step5/era_core/pke_evidence.py`
- `step5/era_core/pke_knowledge_graph.py`
- `step5/era_core/persistent_knowledge_evolution.py`
- `step5/era_core/persistent_intelligence_memory.py`
- `step5/era_core/pke_orchestrator.py`
- `step5/tests/test_pke_orchestrator.py`
- `step5/tests/test_pke_secure_execution.py`

The archive was re-materialized read-only and its entry list confirmed. **The files currently in `recovery/library-imports/PKE_STEP4/era_core/` are reviewed adaptations/reconstructions, not byte-identical imports of the STEP7 source.** This distinction is also stated in that directory's README. Original archives are not modified.

Current recovery tree includes evidence verification, versioned graph snapshots, candidate evolution, persistent memory, and an A/B/C orchestration adapter. Repository tests cover evidence binding, immutable versions, verified A/B-to-C merge, quarantine on disagreement/low confidence, graph agreement, and tenant-scoped memory behavior.

## Security findings and boundaries

1. HMAC is a shared-secret prototype. A holder of a kernel key can forge that issuer's evidence. Production needs asymmetric identity/KMS/HSM, key rotation/revocation and signed key-to-node binding.
2. Evidence authenticity is not factual truth.
3. `create_candidate` accepts unsigned evidence dictionaries. Treat it as migration-only; trusted paths must use `create_verified_candidate`.
4. Use `merge_verified_candidates` for trust-sensitive merges, not the compatibility merge path.
5. Kernel A/B orchestration uses local callbacks/threads. Separate task identities do not prove independent hosts, hypervisors, physical nodes or operators.
6. The original secure-execution fixture uses `VerifiedComputeLayer(min_distinct_workers=1)`; this proves integrity handling, not independent multi-worker quorum.
7. Confidence is runner-supplied, not a calibrated probability.
8. SQLite triggers and hashes are application-level controls; a privileged administrator can replace the database/schema.
9. Task timeout needs explicit scheduler enforcement tests before it can be treated as a hard deadline.
10. Kernel IDs and secrets must be bound to authenticated BRC registrations before production use.

## Integration boundary

- BRC remains authoritative for node registration and identity.
- Keep one ARS scheduler; HCK remains adapter/baseline, not a competing scheduler.
- Execution route: Identity Trust → MC-SPE → IPC → ARS → Verified Compute.
- Require independently authenticated registered workers before counting quorum.
- Preserve version history, provenance, evidence and contradiction/quarantine records.
- No network discovery, deployment or production scheduling from these local prototypes.

## Current status

The STEP5–STEP7 archives pass their recorded local test suites. The recovery repository now contains adapted PKE evolution, memory and orchestration modules with tests. GitHub Actions status for the latest recovery commits must be checked separately; do not infer CI success from the archive test totals.

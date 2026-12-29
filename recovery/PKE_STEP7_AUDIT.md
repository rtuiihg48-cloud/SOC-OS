# PKE / Kernel A-B-C — STEP5–STEP7 source audit

Date: 2026-12-29  
Mode: read-only extraction and test execution in isolated temporary directories. Library ZIPs remain unchanged.

## Verified source archives

| Archive | Size | SHA-256 | ZIP entries | ZIP CRC |
|---|---:|---|---:|---|
| STEP5 — KERNEL_ABC | 213,161 | `96176538d0e6b55f55335deab4f9cb4d93e7f71fbc92cf0a390b1ecc923e8f74` | 213 | PASS |
| STEP6 — SECURE_KERNEL_AB | 396,873 | `ce6f3d42f17b76dc0d2055f37846f96252548de4c6478e90ba65e7eee9dc56ae` | 264 | PASS |
| STEP7 — PARALLEL_KERNEL_SECURITY_REGISTRY | 409,598 | `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519` | 269 | PASS |

## Full test results

Each archive was extracted separately and its complete `step5/tests` suite executed with Python unittest. No source files were edited.

| Archive | Tests | Result |
|---|---:|---|
| STEP5 | 79 | <badge color="success">79/79 PASS</badge> |
| STEP6 | 85 | <badge color="success">85/85 PASS</badge> |
| STEP7 | 93 | <badge color="success">93/93 PASS</badge> |

Commands used:
```sh
PYTHONPATH=. python -m unittest discover -s tests -v
```

These are local Linux/Python archive tests. They are not Windows tests, hosted GitHub Actions runs for the full archives, security certification, or production-readiness evidence.

## PKE source selected for controlled import

- `step5/era_core/pke_evidence.py` — HMAC-signed evidence envelopes and freshness/subject checks.
- `step5/era_core/pke_knowledge_graph.py` — append-only versioned SQLite graph snapshots.
- `step5/era_core/persistent_knowledge_evolution.py` — immutable candidate versions, evidence-gated merge, A/B contour metadata.
- `step5/era_core/pke_orchestrator.py` — Kernel A/B candidate execution, disagreement/contradiction/confidence quarantine, graph agreement, Kernel C merge, and optional SecureKernelTaskRunner.
- Related tests: `test_pke_evidence_graph.py`, `test_pke_orchestrator.py`, and `test_pke_secure_execution.py`.

Evidence and graph modules are byte-identical in STEP5, STEP6, and STEP7. Orchestrator variants differ; STEP7 is the source of record for the next import. Do not merge files by filename alone.

## Security and architecture findings

1. **HMAC is a prototype trust primitive.** The verifier uses shared symmetric secrets. A holder of a kernel secret can forge that kernel's evidence. Production needs registered asymmetric identities or a KMS/HSM-backed signing service, key rotation/revocation, and a signed key-to-node binding.
2. **Evidence authenticity is not factual truth.** A valid signature proves the configured issuer signed the payload; it does not prove the payload's claim is correct or independently observed.
3. **Legacy unsigned candidate API remains exposed.** `create_candidate` accepts evidence dictionaries without verifying them. Security-sensitive callers must use `create_verified_candidate`; API-level policy should eventually make the unsigned path migration-only or remove it in a separately reviewed version.
4. **Verified merge is stronger than ordinary merge.** `merge_verified_candidates` re-verifies evidence and requires a candidate's own kernel signer. Do not call `merge_candidates` directly for trust-sensitive merges.
5. **A/B execution is not hardware independence.** `KernelABCOrchestrator` accepts local callbacks. `SecureKernelTaskRunner` uses a local thread pool and routes through an injected IPC/ARS gateway, but separate task identities/threads do not prove separate hosts, hypervisors, physical nodes, or independent operators.
6. **Quorum is not established by one worker.** The secure-execution test fixture uses `VerifiedComputeLayer(min_distinct_workers=1)`; it proves integrity handling, not independent multi-worker quorum. Production wiring must enforce at least two authenticated, independently registered workers.
7. **Confidence is an input value.** The 0–1 confidence field is supplied by the runner. It is not a calibrated probability or a statistically validated confidence estimate.
8. **SQLite immutability is application-level.** UPDATE/DELETE triggers and content hashes detect ordinary mutation, but a privileged filesystem/database administrator can replace the DB or schema. This is not tamper-proof storage or distributed consensus.
9. **Task timeout needs enforcement proof.** The runner puts a timeout value into the TaskSpec; the scheduler's actual enforcement must be separately tested before treating it as a hard execution deadline.
10. **Kernel IDs are fixed in the orchestrator.** The A/B path expects `kernel-a` and `kernel-b`; secrets must match these identities, and they must be bound to authenticated BRC registrations before production use.

## Integration boundary

- Keep BRC as the authoritative node identity/registration source.
- Keep one ARS scheduler; HCK remains an adapter/baseline, not a competing scheduler.
- Route execution through Identity Trust → MC-SPE → IPC → ARS → Verified Compute.
- Require independently authenticated and registered worker identities before counting a quorum.
- PKE must preserve candidate versions, provenance, evidence, and conflict/quarantine records.
- Do not enable network discovery or production scheduling from these local prototypes.

## Status

STEP5–STEP7 archives are verified and their full test suites pass. PKE source is audited but **not yet imported into the GitHub recovery source tree**. Next code change should import the exact STEP7 source modules and selected tests additively, then wire them into CI. Original archives and existing repository files remain untouched.

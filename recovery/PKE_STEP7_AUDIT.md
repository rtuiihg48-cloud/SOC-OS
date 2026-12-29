# PKE / Kernel A-B-C — STEP7 source audit

Date: 2026-12-29  
Source: `ERA_ASCF_Core_v0.7.2_MetaVM_Integrated_PARALLEL_KERNEL_SECURITY_REGISTRY_STEP7.zip`  
Archive SHA-256: `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519`  
Mode: read-only extraction and test execution in an isolated temporary directory. The Library ZIP remains unchanged.

## Source selected for controlled import

- `step5/era_core/pke_evidence.py` — HMAC-signed evidence envelopes and freshness/subject checks.
- `step5/era_core/pke_knowledge_graph.py` — append-only versioned SQLite graph snapshots.
- `step5/era_core/persistent_knowledge_evolution.py` — immutable candidate versions, evidence-gated merge, A/B contour metadata.
- `step5/era_core/pke_orchestrator.py` — Kernel A/B candidate execution, disagreement/contradiction/confidence quarantine, graph agreement, Kernel C merge, and optional SecureKernelTaskRunner.
- `step5/tests/test_pke_evidence_graph.py`
- `step5/tests/test_pke_orchestrator.py`

The four source files are byte-identical in STEP5, STEP6, and STEP7 for the evidence and graph modules. STEP7 contains the newest orchestrator variant among these archives and is the source of record for the next import. STEP5 and STEP6 orchestrator hashes differ; do not merge files by filename alone.

## Local verification

The six selected source/test files were extracted without modifying the source archive. A minimal package initializer exposed only the four selected modules; this avoids accidentally importing unrelated subsystems.

Command:
```sh
PYTHONPATH=. python -m unittest discover -s tests -v
```

Result: **12/12 tests passed**.

Coverage includes:
- HMAC evidence signature, issuer trust, timestamp age/skew and content-hash binding.
- Rejection of tampered, stale, untrusted, and subject-mismatched evidence.
- Verified candidate creation and source-kernel signer enforcement.
- Append-only graph history and validation of node/edge evidence references.
- A/B agreement and C merge, including graph snapshot creation.
- Quarantine on content disagreement, graph disagreement, contradictions, low confidence, and malformed runner output.

This test run is a local extraction check, not yet the GitHub Actions result for this source set.

## Security and architecture findings

1. **HMAC is a prototype trust primitive.** The verifier uses shared symmetric secrets. A holder of a kernel secret can forge that kernel's evidence. Production needs registered asymmetric identities or a KMS/HSM-backed signing service, key rotation/revocation, and a signed key-to-node binding.
2. **Evidence authenticity is not factual truth.** A valid signature proves the configured issuer signed the payload; it does not prove the payload's claim is correct or independently observed.
3. **Legacy unsigned candidate API remains exposed.** `create_candidate` accepts evidence dictionaries without verifying them. Security-sensitive callers must use `create_verified_candidate`; API-level policy should eventually make the unsigned path migration-only or remove it in a separately reviewed version.
4. **Verified merge is stronger than ordinary merge.** `merge_verified_candidates` re-verifies evidence and requires a candidate's own kernel signer. Do not call `merge_candidates` directly for trust-sensitive merges.
5. **A/B execution is not hardware independence.** `KernelABCOrchestrator` accepts local callbacks. `SecureKernelTaskRunner` uses a local thread pool and routes through an injected IPC/ARS gateway, but separate task identities/threads do not prove separate hosts, hypervisors, physical nodes, or independent operators.
6. **Quorum is not established by one worker.** The existing secure-execution test fixture uses `VerifiedComputeLayer(min_distinct_workers=1)`; it proves integrity handling, not independent multi-worker quorum.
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

The selected PKE source is audited and locally tested, but **not yet imported into the GitHub recovery source tree** in this commit. This report deliberately records the test evidence and risks before the source import. Original archives and existing repository files remain untouched.

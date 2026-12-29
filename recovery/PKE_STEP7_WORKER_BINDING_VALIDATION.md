# PKE_STEP7 worker-bound secure execution validation

Date: 2026-12-29

## Source provenance

The validation used the original STEP7 archive:

- File: `ERA_ASCF_Core_v0.7.2_MetaVM_Integrated_PARALLEL_KERNEL_SECURITY_REGISTRY_STEP7.zip`
- Size: 409,598 bytes
- SHA-256: `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519`
- ZIP entries: 269; CRC validation passed.

The original source archive was extracted to an isolated temporary package for this local integration run. Original STEP7 source files were not edited.

## Adapter added to recovery branch

- `recovery/library-imports/PKE_STEP7/adapters/worker_attestation.py`
- `recovery/library-imports/PKE_STEP7/adapters/kernel_bound_ipc.py`

The Ed25519 worker attestation directory stores public keys only. A worker runtime signs task ID, worker ID, status and output hash. The IPC adapter binds the authenticated kernel subject to a registered worker using a ContextVar placement constraint, then verifies the returned signature. The original IPC gateway and ARS source modules are unchanged.

## Local end-to-end result

Using the original STEP7 Identity Trust, MC-SPE, IPC Enforcement Gateway, ARS, Verified Compute, PKE Orchestrator, Evidence Verifier, Persistent Knowledge Evolution and Versioned Knowledge Graph:

| Scenario | Result |
|---|---|
| Kernel A routed to registered worker-a | PASS |
| Kernel B routed to registered worker-b | PASS |
| Ed25519 worker result attestations | PASS |
| Identity Trust token authentication | PASS |
| MC-SPE allow decision | PASS |
| IPC dispatch and request audit | PASS |
| ARS node-constrained execution | PASS |
| Verified Compute output hash check | PASS |
| Independent A/B evidence verification | PASS |
| PKE merge into Kernel C | PASS |
| Versioned graph snapshot creation | PASS |
| Revoked worker rejected before ARS dispatch | PASS |

Observed result: `MERGED`; graph snapshot version `1`; two ARS tasks completed; no active task reservations remained.

The full local execution was performed with two separate worker runtime objects in one Python process. It proves routing and Ed25519 key-possession verification in the prototype, not physical host independence.

## Important quorum distinction

The original `IPCEnforcementGateway` verifies one result per dispatch. For this topology, its per-dispatch `VerifiedComputeLayer` uses `min_distinct_workers=1` to validate the individual worker's output hash. Independence is enforced separately by mapping Kernel A and Kernel B to distinct registered worker identities and verifying each Ed25519 signature.

This is **not** a two-vote quorum for the same task. A same-task quorum protocol, with the same task identity independently executed by multiple registered devices, remains a separate engineering task.

## Remaining production blockers

1. No remote attestation or proof of distinct physical hosts.
2. No hardware-backed key custody or secure boot measurement binding.
3. Revocation state is local SQLite; no distributed revocation propagation/consensus.
4. No cross-host partition, replay-under-concurrency, or crash-recovery campaign.
5. Existing scheduler timeout metadata is not proof of enforced cancellation.
6. Semantic correctness is not established by output hashes or signature validity.

## CI

GitHub Actions run `52573302919` passed on commit `7f78dc413c159eb73599953ca7472a0f6b6c3510`:

- Recovery tests: 42 passed.
- META-CUBE service tests: 22 passed, 2 skipped (PostgreSQL unavailable in this workflow).

This CI validates the committed recovery test suite. The full original-archive integration described above was run locally against the hash-identified STEP7 source archive and is not yet a CI job because the full original source package has not been vendored into the repository.

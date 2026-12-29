# PKE STEP4/STEP7 controlled recovery import

This directory is a **reviewed reconstruction/adaptation**, not a byte-identical
copy of the original ZIP source. The original archives remain unchanged in the
ChatGPT Library and are identified by SHA-256 below.

## Source archive provenance

- STEP4 PKE evidence graph ZIP: `ERA_ASCF_Core_v0.7.2_MetaVM_Integrated_PKE_EVIDENCE_GRAPH_STEP4.zip`
  - SHA-256: `99ec44268da2e0f8dbe569889ad9be83a6d3295286f42617c491ae382b991ca8`
- STEP7 parallel kernel/security registry ZIP:
  `ERA_ASCF_Core_v0.7.2_MetaVM_Integrated_PARALLEL_KERNEL_SECURITY_REGISTRY_STEP7.zip`
  - SHA-256: `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519`

The STEP7 archive was re-materialized read-only and its ZIP entries were inspected.
It contains the upstream modules `step5/era_core/pke_orchestrator.py`,
`persistent_knowledge_evolution.py`, `persistent_intelligence_memory.py`,
and tests `test_pke_orchestrator.py` / `test_pke_secure_execution.py`.
The current recovery modules are adaptations; do not claim byte identity.

## Included recovery modules

- `pke_evidence.py`: HMAC evidence-envelope prototype, freshness and subject binding.
- `pke_knowledge_graph.py`: append-only versioned SQLite graph snapshots.
- `persistent_knowledge_evolution.py`: versioned candidates, signed evidence gate,
  A/B-to-C merge and conflict quarantine.
- `persistent_intelligence_memory.py`: tenant-scoped idempotent event/result store.
- `pke_orchestrator.py`: local A/B candidate execution, signed graph agreement,
  C merge and explicit quarantine outcomes.

## Trust and runtime limits

- HMAC is a shared-secret prototype, not asymmetric node identity or KMS/HSM.
- A valid signature authenticates an issuer's statement; it does not prove factual truth.
- The legacy `create_candidate` method is migration-only and does not authenticate
  evidence. Security-sensitive callers must use `create_verified_candidate`.
- The orchestrator invokes injected in-process callbacks. It does not establish
  independent hosts, hypervisors, operators or physical hardware.
- SQLite triggers and hashes are application-level controls, not WORM storage,
  tamper-proof persistence or distributed consensus.
- Secure execution must be integrated through registered Identity Trust → MC-SPE
  → IPC → the single ARS scheduler → Verified Compute path. Do not enable network
  discovery or production scheduling from this prototype.

## Validation

The repository CI workflow runs `recovery/tests`. Archive-wide STEP5/STEP6/STEP7
results recorded in `recovery/PKE_STEP7_AUDIT.md` are separate local test runs.
A green repository CI run is not production certification.

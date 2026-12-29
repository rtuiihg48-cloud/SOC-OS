# PKE STEP4 recovery implementation

This directory is a **reviewed reconstruction/adaptation**, not a byte-identical copy of the original ZIP source. Original STEP4/STEP7 archives remain unchanged in the ChatGPT Library.

## Source archive provenance

- STEP4 PKE evidence graph ZIP: `ERA_ASCF_Core_v0.7.2_MetaVM_Integrated_PKE_EVIDENCE_GRAPH_STEP4.zip`
  - SHA-256: `99ec44268da2e0f8fbe569889ad9be83a6d3295286f42617c491ae382b991ca8`
- STEP7 parallel kernel/security registry ZIP:
  `ERA_ASCF_Core_v0.7.2_MetaVM_Integrated_PARALLEL_KERNEL_SECURITY_REGISTRY_STEP7.zip`
  - SHA-256: `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519`

STEP7 was re-materialized read-only and its entry list inspected. It contains the upstream PKE orchestrator and secure-execution tests, plus support modules such as `distributed_swarm_compute.py` and `security_enforcement.py`. Those support modules have not yet been imported into this PKE_STEP4 package.

## Included recovery modules

- `pke_evidence.py`: HMAC evidence-envelope prototype, freshness and subject binding.
- `pke_knowledge_graph.py`: append-only versioned SQLite graph snapshots.
- `persistent_knowledge_evolution.py`: versioned candidates, signed evidence gate,
  A/B-to-C merge and conflict quarantine.
- `persistent_intelligence_memory.py`: tenant-scoped idempotent event/result store.
- `pke_orchestrator.py`: local A/B candidate execution, signed graph agreement,
  C merge and explicit quarantine outcomes.

## Important execution limitation

`SecureKernelTaskRunner` is currently a placeholder adaptation: its `run_cycle()`
imports relative `distributed_swarm_compute` and `security_enforcement` modules
that are not present in this package. Constructor checks are tested, but end-to-end
secure dispatch is **not** validated or currently executable from this package.
Do not use it for production or claim the Identity Trust → MC-SPE → IPC → ARS →
Verified Compute path is integrated. The missing STEP7 dependency set must be
imported and tested under a separate `PKE_STEP7` namespace.

## Trust and runtime limits

- HMAC is a shared-secret prototype, not asymmetric node identity or KMS/HSM.
- A valid signature authenticates an issuer's statement; it does not prove factual truth.
- The legacy `create_candidate` method is migration-only and does not authenticate
  evidence. Security-sensitive callers must use `create_verified_candidate`.
- The orchestrator invokes injected in-process callbacks. It does not establish
  independent hosts, hypervisors, operators or physical hardware.
- SQLite triggers and hashes are application-level controls, not WORM storage,
  tamper-proof persistence or distributed consensus.
- Knowledge merge and graph snapshot use separate SQLite databases and are not
  one atomic transaction; interrupted cross-store commits need reconciliation.
- Do not enable network discovery or production scheduling from this prototype.

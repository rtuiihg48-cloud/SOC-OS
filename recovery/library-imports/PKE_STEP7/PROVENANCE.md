# STEP7 era_core provenance

- Archive: `ERA_ASCF_Core_v0.7.2_MetaVM_Integrated_PARALLEL_KERNEL_SECURITY_REGISTRY_STEP7.zip`
- Archive SHA-256: `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519`
- Archive size: 409,598 bytes
- ZIP CRC validation: PASS
- Source root: `step5/era_core/`
- Files: 35 Python source files
- Extraction comparison: all 35 files match archive bytes exactly
- Secret scan: 0 hits for private-key PEM headers, GitHub token patterns, AWS access-key patterns, Slack token patterns
- Sensitive filename scan: 0 hits for .env, credential, secret, PEM, or key filenames
- Import policy: preserve exact bytes; exclude __pycache__, .pyc, and .pyo; do not rewrite source.

## Import progress

Seven of the 35 source files are committed under `original/era_core/`. Their Git blob SHA-1 values match the source bytes from the ZIP exactly:

- `adaptive_resource_scheduler.py` — `09b4fbfeacff28d3dd5a632864f1c3e77f33d750`
- `identity_trust.py` — `50f93e4c38cef3903d14415187b7f9da0f59b934`
- `distributed_swarm_compute.py` — `c92565aa98fb74c467337588e3571b93e5950409`
- `verified_compute_layer.py` — `c65d79740b16b46487dfb34a7b814c16e83a3c52`
- `persistent_security_registry.py` — `3ce91fb7ad75c399ec6e67cae03621b0a41b3b5b`
- `pke_evidence.py` — `0ceaba960d86e5907ffbd71028075a10e08d0086`
- `persistent_intelligence_memory.py` — `4c83467bed784861a2d84c675b26001cadf9b369` (SHA-256 `6d64b7bc3d9b71cdca8be8c3d4a0a93ae2115aaab81666c5e5fdf9bf09610f98`)

The remaining 28 source files are pending. The package initializer is intentionally not imported yet, so the partial directory is not presented as an installable package.

The SHA-256 values below are calculated from each file's bytes inside the original ZIP archive. Destination mapping for the planned source import is `recovery/library-imports/PKE_STEP7/original/era_core/<relative-path>`.

| Archive-relative path | SHA-256 | Bytes |
|---|---|---:|
| __init__.py | d05e4397dabea0158f1fb02da40295f4808ef200fa498aae8c771adfe31f79dd | 4193 |
| adaptive_resource_scheduler.py | 545af8daef8c4678bfb422c1e40422b7fbd143a5db79bfe4dd07c16f8ea4c5b3 | 4617 |
| alembic.py | 117e1799637a133d14ef4a9a70ca03fbecf41649bd7a386bd7a6d6c23f47f911 | 3112 |
| ascf_bridge.py | 358b557d437cee9cbcb1a64a930bda41ef10d165cb850afbc7027462fded2682 | 1580 |
| control_plane.py | c7cdb37778054db7cbe4f1d23e73823a50cbb49b882a116a64a6a8a2d0b4ad0f | 5827 |
| distributed_swarm_compute.py | 66a19d7fe7413240235514055450cc007130aa1b628bbe28eb37665e47397294 | 5760 |
| gateway.py | 50f696e35d8b762cce5dcf64caa410d76a5ae73169ae9bd96318fa145f6c3792 | 3442 |
| hck_adapter.py | 5686a863f21e2a6df488f9112b9a2d84ef4ed6a19182209d3c3f60a2aea47aac | 1554 |
| hck_cycle/__init__.py | eae9ccb0a851145898a9f25cdc0db6a0e1e75eca5927590478ac2564fa3d4e50 | 165 |
| hck_cycle/core.py | ff663183f8aeeea0c67ea0c8869af2558ca7a902de0f51672500f5f9146f3d53 | 7466 |
| hck_cycle/hypervisor.py | 1090b8eb8a291dc944b05973751a111ce6eb1aada0e921d61173fe84e725ee7b | 1150 |
| hck_cycle/memory.py | 2043b79c67ed5b439a4c01d983d53e2d99110b1957ac2f333267e89af1ea5e1c | 2294 |
| hck_cycle/model.py | 101d27fe3cd299af13f40f2a5502ed100eb243390172a6ef8e33cd3ac86ff336 | 1135 |
| hck_cycle/rl.py | 065efd01d1e50119be128e9535ac02e6bcf23bb11e6dbbcb971621501fa7f3de | 1239 |
| identity_trust.py | 2e09b24d24e303a6355f33d114f0239aeb33de4cbd95d5f0b1d5e362fbbbf945 | 6469 |
| ivx.py | dc190c2520212d3dba6fb82d1d9c4e3b8e53860febc06842dcab15ad8e33f919 | 3145 |
| market_observer.py | 21a490790374e26366eb660a7b08eb76abe4a50fd134d712ca09368ec219ed2b | 6886 |
| meta_brain.py | 9d337e6bd7b3b5f7978818043b381dd33a90c6aff8290dc5db307c2ca72d9241 | 1965 |
| meta_vm_runtime.py | d3e706ae238e367cbc77719e9d4d5c624024f4b0ae592cf562de081cd60f26f3 | 11169 |
| mobius_gate.py | d1e5a192a4e554f62ce368b375c5808408ec1a39e91da700860f5917b70d23ef | 1091 |
| node_pool.py | 9079fba01291ca8df37562ad5088f58711bc4a01610ede30c0c085a9ea94ebf6 | 1208 |
| omni_sovereign.py | 905a8f69b38ad19a35d1b1d31ffd01114679e7fd852ff4385da5a01713cb659d | 7702 |
| orbital_sync.py | 14b4d229f6c80a748b34e39400207a136128401fb966b99b52b95b78b6cd6439 | 1974 |
| persistent_intelligence_memory.py | 6d64b7bc3d9b71cdca8be8c3d4a0a93ae2115aaab81666c5e5fdf9bf09610f98 | 3902 |
| persistent_knowledge_evolution.py | aea4dc7653c9104011504d70611950a48c82ed74a552c6c67ab7c11355a68159 | 10969 |
| persistent_security_registry.py | 644111ab2b3fe101756f5706049aadc43acd948031742b47946265a2dd95516e | 3381 |
| pke_evidence.py | 7a2d1992e04052ed2cb0cd50b668962791638603ce943516bcc276f6551d9cbb | 4526 |
| pke_knowledge_graph.py | dec1669988bf9073f92a6f17c90297dc7980787d8b9d45e5935e4685547a80f5 | 7125 |
| pke_orchestrator.py | d640bb40690d88d4527c0d81eaac9fd1186ce7630b0e9642927549245aad682d | 12030 |
| runtime.py | 24d6723244ecfff41fce45aced3898245a0128e3c279121a37750a298df8b81c | 1666 |
| security_enforcement.py | 2861181ddea053332e10336b63f9684ac7f89f60e4f4ae868638bda110cacd31 | 9181 |
| sovereign_vault.py | 1f91a8418d6409202f2e0053e354c72e9cc131eb08c0a99a1dd8b38c5d2fd474 | 4439 |
| tensor_geometry.py | 0ca3b086749e8d7a850b3ca78fcb90df855b25ba396095891d750da193273669 | 1326 |
| verified_compute_layer.py | d7d73e3c9d681ba7ea7ebe63bd7a060be3697a1e1476ad77177efeaebe538c05 | 2618 |
| verified_gossip_mesh.py | 88543178eb9b5e7bd8d17ae686194ad7b990b6a0772eeb443fb72275e65e804e | 4520 |

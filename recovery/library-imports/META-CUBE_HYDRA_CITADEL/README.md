# META-CUBE HYDRA source import

Recovered Python source modules from Library folder `/META-CUBE_HYDRA_CITADEL/`.
Imported as a separate package without overwriting SOC-OS source paths.

| File | Library file ID | Bytes |
|---|---|---:|
| 01_distributed_swarm_compute.py | file_00000000fc549210822ed56862141bd8 | 4,227 |
| 02_verified_gossip_mesh.py | file_00000000a74492109f68a5bccbaef8e2 | 4,520 |
| 03_adaptive_resource_scheduler.py | file_000000000d009210889f2d06690fbdd4 | 3,597 |
| 04_verified_compute_layer.py | file_00000000d1a09210a0707fa9247682f7 | 2,618 |
| 05_persistent_intelligence_memory.py | file_00000000186c9210962e53f4e1f6c959 | 3,806 |

The text reader returned complete source files. These are UTF-8 source imports,
not raw ZIP archive copies. Original Library objects remain unchanged.

## Security limitations

- Gossip verifies signatures against the public key embedded in each envelope;
  it does not bind that key to BRC registration, tenant, device, or revocation.
- Gossip deduplication and scheduler state are in-memory only.
- Worker handlers execute as local Python callbacks without sandboxing or remote
  attestation.
- TaskSpec.timeout_s is recorded but not enforced by the scheduler.
- Quorum/hash agreement is not semantic correctness; worker IDs are not
  cryptographically bound to independent devices here.
- SQLite memory is local, not replicated consensus storage.
- Default Ed25519 identity keys are ephemeral; durable key lifecycle is absent.

Do not enable network discovery or production scheduling from these modules
alone. Integrate through the single authorized ARS scheduler and BRC identity
registry only after security hardening and tests.

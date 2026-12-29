# PKE_STEP7 worker binding, challenge attestation and quorum adapter

The original STEP7 source modules are not modified. The adapter layer is additive.

## Challenge-bound same-task dispatch

- ChallengeDirectory binds worker ID, kernel ID and tenant ID to an Ed25519 public key.
- Registration requires an Ed25519 proof-of-possession; private keys are not stored.
- Each dispatch receives a random, single-use challenge bound to worker, tenant, kernel, task ID/type, input hash and task ABI.
- ChallengeAttestedWorker signs the challenge context, status and output hash.
- Verification checks active identity, signature, context and 300-second expiry, then atomically consumes the challenge in SQLite.
- ChallengeAwareQuorumScheduler invokes original ARS separately for every eligible registered worker, requires at least two distinct worker IDs, and fails closed if any eligible worker fails, fails attestation or disagrees.
- ChallengeBoundIPCAdapter selects the quorum dispatcher from the authenticated IPC context subject_id, preserving the original IPC authorization, policy, audit and memory path.

The adapter expects original ARS methods eligible(task) and execute(task, allowed_node_ids=...). It returns a result-compatible object with quorum_report; the original IPC verifier still performs its configured integrity check on the aggregate output.

## Validation boundary

Recovery CI includes 10 isolated adapter contract tests using local test doubles. A separate local integration test exercised the original STEP7 Identity Trust, MC-SPE, IPC, ARS, Verified Compute and PKE orchestrator classes; the original source package is not yet vendored into this repository, so that integration test is not claimed as a CI test.

Ed25519 signatures authenticate possession of a registered key and bind a result to its execution challenge. They do not prove physical-host independence, secure boot, hypervisor isolation, hardware-backed key custody, semantic correctness, or distributed consensus. SQLite is a local durable registry, not a distributed consensus system. Multiple worker IDs may still run on one physical host. Production requires device-bound keys, remote attestation, independent-host evidence, distributed revocation and multi-host failure testing.

No deployment or merge is performed by this recovery workflow.

# Citadel Resilience source import

Recovered source files from `Citadel_Resilience_v0_1.zip`, imported under a
separate namespace to avoid overwriting any existing SOC-OS module.

Archive: 9,532 bytes; SHA-256:
`b63670aff9edac50474b551fbcf96c0969afe80a2298660749da26b05cc5b574`.
ZIP integrity passed (14 entries, 8 Python source files).

The import contains the original node, sentinel, SQLite snapshot store, swarm
manager, defense facade, package initializers, and focused unit tests.

## Review limitations

- The swarm manager is single-process Python state replication, not distributed
  consensus, network replication, independent-node quorum, or self-healing OS.
- Acknowledgements count local in-process peer objects. They are not signed
  remote acknowledgements.
- State is mutated and snapshots are persisted before quorum success is checked;
  a failed quorum can therefore leave minority state changed.
- SnapshotStore uses `INSERT OR REPLACE`, so a same-version snapshot can be
  overwritten. Use append-only insert semantics and explicit conflict handling
  before relying on it for immutable recovery history.
- HMAC key is supplied as a string with only a 16-character minimum. Production
  requires high-entropy external secret storage, key rotation, and separation
  between signing and verification roles.
- Sentinel authenticity is only as strong as the shared secret and its custody.
- No network protocol, remote attestation, multi-host fault injection, or
  Byzantine fault tolerance is implemented.

Keep this prototype behind authenticated BRC identity, PKE evidence, and
authorized recovery policy. Do not treat it as production failover.

# ERA/ASCF STEP7 source import

This package contains a source-preserving import of
`step5/era_core/persistent_security_registry.py` and its original focused
unit tests, recovered from the verified STEP7 archive.

## Archive provenance and integrity

- Archive: `ERA_ASCF_Core_v0.7.2_MetaVM_Integrated_PARALLEL_KERNEL_SECURITY_REGISTRY_STEP7.zip`
- SHA-256: `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519`
- Size: 409,598 bytes
- ZIP entries: 269; Python sources: 130; bytecode entries: 49
- ZIP integrity: PASS (`ZipFile.testzip()` returned no corrupt member)

The ZIP itself remains an unchanged Library original. This source import is
not a replacement for preserving the raw archive binary in Git.

## Component behavior

- SQLite stores key IDs, SHA-256 fingerprints, active/revoked state and
  consumed request IDs. Raw signing keys and bearer tokens are not stored.
- `claim_request` uses a unique request ID and SQLite insert semantics to
  provide single-database idempotent claims.
- Revocation is persisted and survives reopening the registry.
- The registry is a local, single-host SQLite component; it is not a
  distributed consensus or multi-host replay service.

## Review limitations

- Key fingerprints are unkeyed SHA-256 digests of supplied key bytes. They
  identify key material but do not authenticate the caller supplying it.
- There is no tenant-scoped key namespace, authorization layer, key expiry,
  rotation protocol, or hardware-backed secret storage in this class.
- Request IDs are globally unique in this database table, but there is no
  retention/expiry policy or distributed coordination.
- `register_key` uses INSERT OR IGNORE: re-registering a previously revoked
  matching key does not reactivate it. This is conservative and is covered
  by a regression test.
- Integrate only behind the authorized identity and policy layers; do not
  expose this SQLite registry directly as a network service.

# PKE_STEP7 worker identity adapter

This additive adapter binds a worker identifier to a kernel, tenant, and SHA-256
fingerprint of a >=256-bit shared secret. Registration and per-task proofs are
HMAC-SHA256 domain-separated messages. The raw secret is never stored in SQLite.

`NodeBoundScheduler` constrains the existing ARS scheduler to exactly one
registered worker for a kernel/task and checks the returned node identity.
Revocation is persistent and fail-closed. The adapter is intentionally separate
from the original STEP4 package and does not modify original STEP7 source.

## Security boundary

This is a local prototype control, not proof of physical worker independence.
Distinct worker IDs and HMAC keys can still be operated by one host or one
administrator. HMAC verification also requires shared-secret custody. Production
requires asymmetric device identities, hardware-backed key protection, trusted
attestation bound to registered device identity, anti-replay challenges, durable
revocation distribution, and a multi-host quorum test.

The SQLite registry is single-host state, not distributed consensus. Do not use
this adapter to authorize production workloads or network discovery.

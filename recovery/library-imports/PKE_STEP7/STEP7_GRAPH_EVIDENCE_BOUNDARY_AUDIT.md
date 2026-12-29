# STEP7 PKE graph evidence-boundary finding

Date: 2026-12-29
Scope: read-only review of the original STEP7 source extracted from the verified archive. No original source was modified.

## Finding: graph snapshots do not independently authenticate evidence

Affected source:
- `step5/era_core/pke_knowledge_graph.py`
- `step5/era_core/pke_evidence.py`

### Reproduction

A caller can instantiate the public `VerifiedEvidence` dataclass directly with arbitrary issuer, subject hash, timestamp, payload, and envelope hash values. `VersionedKnowledgeGraph.append_snapshot()` checks only that the supplied evidence collection contains objects exposing evidence IDs; it does not call `EvidenceVerifier.verify()`, validate the subject hash against graph content, or establish that the instance was produced by a verifier.

A local isolated reproduction constructed a `VerifiedEvidence` instance with an all-zero subject hash and envelope hash and successfully appended a graph snapshot referencing it. Observed result: the snapshot was accepted and version 1 was returned.

### Impact

The graph API's name and type annotation can give callers a false assurance that evidence is authenticated. A caller that bypasses the intended verifier boundary can persist fabricated evidence references. On read, `get_version()` verifies only the graph snapshot's own content hash; it does not re-verify evidence envelopes or signatures.

The graph stores evidence IDs, not the signed evidence envelopes. Therefore later readers cannot independently revalidate issuer signatures, freshness, or the subject binding from the graph snapshot alone.

### Required integration controls

1. Keep the original STEP7 source unchanged.
2. At the trusted integration boundary, accept raw signed evidence envelopes, derive the expected subject hash from the canonical graph/knowledge payload, and invoke the configured `EvidenceVerifier` before graph persistence.
3. Persist the original signed envelope (or a durable immutable reference to it) alongside each evidence ID so later audits can re-verify issuer, signature, expiry, and subject binding.
4. Do not treat Python type identity or a caller-created `VerifiedEvidence` instance as proof of cryptographic verification.
5. Add negative tests for fabricated, expired, wrong-issuer, wrong-subject, and tampered evidence, including attempts to call the graph API directly.

## Validation performed

- Original STEP7 archive SHA-256 remains: `a5cfa0d92f468f1637c0480207e334af4e2c3362871dd61cd658377bde6f5519`.
- Full original STEP7 test suite: **93 passed**.
- `python -m compileall -q era_core`: passed.
- Forged-evidence graph reproduction: **accepted**, confirming the boundary gap described above.

This is a targeted source/API-boundary finding, not a complete security audit. It does not establish exploitability in a deployment that correctly enforces an upstream verifier boundary, and it is not a production-readiness assessment.

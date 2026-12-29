"""Deterministic evidence-envelope verification for the local PKE prototype.

This proves that a trusted issuer signed a specific evidence payload; it does
not prove that the payload is objectively true. HMAC keys are local prototype
secrets and must be replaced by asymmetric/KMS-backed identities in production.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import time
from typing import Any, Mapping


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class VerifiedEvidence:
    evidence_id: str
    issuer: str
    subject_hash: str
    issued_at: int
    payload: dict[str, Any]
    envelope_hash: str


class EvidenceVerificationError(ValueError):
    """Raised when evidence is malformed, untrusted, stale, or tampered."""


class EvidenceVerifier:
    def __init__(self, trusted_issuers: Mapping[str, bytes], *, max_age_s: int = 86400,
                 clock_skew_s: int = 60):
        if not trusted_issuers or any(not k or not isinstance(v, bytes) or len(v) < 32
                                      for k, v in trusted_issuers.items()):
            raise ValueError("trusted issuer keys must be non-empty and at least 32 bytes")
        if max_age_s <= 0 or clock_skew_s < 0:
            raise ValueError("invalid evidence age/skew configuration")
        self._keys = dict(trusted_issuers)
        self.max_age_s = max_age_s
        self.clock_skew_s = clock_skew_s

    @staticmethod
    def _signed_fields(evidence: Mapping[str, Any]) -> dict[str, Any]:
        required = {"evidence_id", "issuer", "subject_hash", "issued_at", "payload", "signature"}
        if set(evidence) != required:
            raise EvidenceVerificationError("evidence envelope fields are incomplete or unknown")
        if not all(isinstance(evidence[k], str) and evidence[k] for k in
                   ("evidence_id", "issuer", "subject_hash", "signature")):
            raise EvidenceVerificationError("evidence identity fields must be non-empty strings")
        if not isinstance(evidence["issued_at"], int) or isinstance(evidence["issued_at"], bool):
            raise EvidenceVerificationError("issued_at must be an integer Unix timestamp")
        if not isinstance(evidence["payload"], dict) or not evidence["payload"]:
            raise EvidenceVerificationError("evidence payload must be a non-empty object")
        return {k: evidence[k] for k in required if k != "signature"}

    @classmethod
    def sign(cls, *, evidence_id: str, issuer: str, subject_hash: str,
             issued_at: int, payload: dict[str, Any], secret: bytes) -> dict[str, Any]:
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("evidence signing key must be at least 32 bytes")
        fields = {"evidence_id": evidence_id, "issuer": issuer,
                  "subject_hash": subject_hash, "issued_at": issued_at, "payload": payload}
        signature = hmac.new(secret, canonical_json(fields).encode(), hashlib.sha256).hexdigest()
        return {**fields, "signature": signature}

    def verify(self, evidence: Mapping[str, Any], *, expected_subject_hash: str,
               now: int | None = None) -> VerifiedEvidence:
        fields = self._signed_fields(evidence)
        key = self._keys.get(fields["issuer"])
        if key is None:
            raise EvidenceVerificationError("untrusted evidence issuer")
        if fields["subject_hash"] != expected_subject_hash:
            raise EvidenceVerificationError("evidence subject does not match knowledge content")
        current = int(time.time()) if now is None else int(now)
        age = current - fields["issued_at"]
        if age < -self.clock_skew_s:
            raise EvidenceVerificationError("evidence issued in the future")
        if age > self.max_age_s:
            raise EvidenceVerificationError("evidence has expired")
        expected = hmac.new(key, canonical_json(fields).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, evidence["signature"]):
            raise EvidenceVerificationError("evidence signature mismatch")
        digest = hashlib.sha256(canonical_json(dict(evidence)).encode()).hexdigest()
        return VerifiedEvidence(fields["evidence_id"], fields["issuer"],
                                fields["subject_hash"], fields["issued_at"],
                                dict(fields["payload"]), digest)

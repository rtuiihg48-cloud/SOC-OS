"""Local Identity & Trust Manager for the ERA prototype.

Uses stdlib HMAC-signed, short-lived bearer tokens. Production deployments should
replace the shared secret with KMS/HSM-backed asymmetric signing and persistent
revocation/session storage.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Iterable


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


@dataclass(frozen=True)
class IdentityClaims:
    subject_id: str
    tenant_id: str
    roles: tuple[str, ...]
    issued_at: int
    expires_at: int
    token_id: str


class IdentityError(PermissionError):
    """Authentication or authorization failed; callers must fail closed."""


class IdentityTrustManager:
    def __init__(self, signing_secret: bytes, *, issuer: str = "meta-cube-local",
                 max_ttl_s: int = 900, clock_skew_s: int = 5,
                 persistent_registry=None, key_id: str = "identity-authority"):
        if not isinstance(signing_secret, bytes) or len(signing_secret) < 32:
            raise ValueError("signing_secret must contain at least 32 random bytes")
        if not issuer or max_ttl_s < 1 or clock_skew_s < 0:
            raise ValueError("invalid identity manager configuration")
        self._secret = signing_secret
        self.issuer = issuer
        self.max_ttl_s = max_ttl_s
        self.clock_skew_s = clock_skew_s
        self._revoked: set[str] = set()
        self.persistent_registry = persistent_registry
        self.key_id = key_id
        if self.persistent_registry is not None:
            self.persistent_registry.register_key(self.key_id, signing_secret)

    @classmethod
    def ephemeral(cls, **kwargs) -> "IdentityTrustManager":
        """Convenience for tests/local demos only; tokens die with this process."""
        return cls(secrets.token_bytes(32), **kwargs)

    def issue_token(self, subject_id: str, tenant_id: str, roles: Iterable[str],
                    *, ttl_s: int = 300, now: int | None = None) -> str:
        if not subject_id or not tenant_id:
            raise ValueError("subject_id and tenant_id are required")
        role_set = sorted(set(roles))
        if not role_set or any(not isinstance(r, str) or not r for r in role_set):
            raise ValueError("at least one non-empty role is required")
        if not 1 <= ttl_s <= self.max_ttl_s:
            raise ValueError("token TTL outside configured bounds")
        issued = int(time.time() if now is None else now)
        claims = {"iss": self.issuer, "sub": subject_id, "tid": tenant_id,
                  "roles": role_set, "iat": issued, "exp": issued + ttl_s,
                  "jti": secrets.token_urlsafe(18)}
        body = _b64(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode())
        sig = _b64(hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest())
        return body + "." + sig

    def authenticate(self, token: str, *, now: int | None = None) -> IdentityClaims:
        try:
            body, signature = token.split(".", 1)
            expected = hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest()
            if not hmac.compare_digest(expected, _unb64(signature)):
                raise IdentityError("invalid token signature")
            claims = json.loads(_unb64(body))
            if claims.get("iss") != self.issuer:
                raise IdentityError("untrusted token issuer")
            subject, tenant, roles = claims["sub"], claims["tid"], claims["roles"]
            issued, expires, token_id = claims["iat"], claims["exp"], claims["jti"]
            if not subject or not tenant or not isinstance(roles, list) or not roles:
                raise IdentityError("invalid token claims")
            if not all(isinstance(r, str) and r for r in roles):
                raise IdentityError("invalid role claims")
            if not isinstance(issued, int) or not isinstance(expires, int) or expires <= issued:
                raise IdentityError("invalid token time claims")
            current = int(time.time() if now is None else now)
            if issued > current + self.clock_skew_s or expires <= current:
                raise IdentityError("token expired or not yet valid")
            if (expires - issued > self.max_ttl_s or token_id in self._revoked or
                    (self.persistent_registry is not None and
                     not self.persistent_registry.is_key_active(self.key_id, self._secret))):
                raise IdentityError("token revoked or TTL invalid")
            return IdentityClaims(subject, tenant, tuple(roles), issued, expires, token_id)
        except IdentityError:
            raise
        except Exception as exc:
            raise IdentityError("malformed token") from exc

    def revoke(self, token: str, *, now: int | None = None) -> None:
        claims = self.authenticate(token, now=now)
        self._revoked.add(claims.token_id)


class PolicyEvaluator:
    """Explicit RBAC matrix; unknown roles/actions/resources are denied."""
    def __init__(self, grants: dict[str, Iterable[tuple[str, str]]] | None = None):
        self._grants = {role: frozenset(pairs) for role, pairs in (grants or {}).items()}

    def authorize(self, claims: IdentityClaims, *, tenant_id: str,
                  action: str, resource: str) -> bool:
        if not tenant_id or tenant_id != claims.tenant_id or not action or not resource:
            return False
        return any((action, resource) in self._grants.get(role, ()) for role in claims.roles)


class IdentityTrustGateway:
    """Authentication + tenant/RBAC enforcement adapter for a control-plane call."""
    def __init__(self, identity: IdentityTrustManager, policy: PolicyEvaluator):
        self.identity = identity
        self.policy = policy

    def authorize(self, bearer_token: str, *, tenant_id: str,
                  action: str, resource: str, now: int | None = None) -> IdentityClaims:
        claims = self.identity.authenticate(bearer_token, now=now)
        if not self.policy.authorize(claims, tenant_id=tenant_id,
                                     action=action, resource=resource):
            raise IdentityError("policy denied request")
        return claims

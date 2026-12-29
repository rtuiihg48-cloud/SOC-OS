"""Transport-neutral signed gossip envelopes and Merkle synchronization helpers."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Iterable
import hashlib, json, time
from .distributed_swarm_compute import canonical_json

class Ed25519Identity:
    """Optional Ed25519 identity. Install `cryptography` to enable real signatures."""
    def __init__(self, private_key: Any = None):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives import serialization
        except ImportError as exc:
            raise RuntimeError("Ed25519 requires optional dependency: pip install cryptography") from exc
        self._serialization = serialization
        self._key = private_key or Ed25519PrivateKey.generate()

    @property
    def public_key_bytes(self) -> bytes:
        return self._key.public_key().public_bytes(
            encoding=self._serialization.Encoding.Raw,
            format=self._serialization.PublicFormat.Raw)

    def sign(self, message: bytes) -> bytes:
        return self._key.sign(message)

    @staticmethod
    def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
            return True
        except Exception:
            return False

@dataclass(frozen=True)
class GossipEnvelope:
    message_id: str
    sender_id: str
    topic: str
    created_at: float
    expires_at: float
    payload: dict[str, Any]
    public_key: str
    signature: str

    def signing_bytes(self) -> bytes:
        return canonical_json({"message_id": self.message_id, "sender_id": self.sender_id,
            "topic": self.topic, "created_at": self.created_at, "expires_at": self.expires_at,
            "payload": self.payload, "public_key": self.public_key})

class GossipCodec:
    @staticmethod
    def create(identity: Ed25519Identity, sender_id: str, topic: str,
               payload: dict[str, Any], ttl_s: float = 60.0, message_id: str | None = None) -> GossipEnvelope:
        import base64, uuid
        if not sender_id or not topic or ttl_s <= 0:
            raise ValueError("sender_id/topic required and ttl_s must be positive")
        now = time.time()
        provisional = GossipEnvelope(message_id or str(uuid.uuid4()), sender_id, topic, now,
            now + ttl_s, payload, base64.b64encode(identity.public_key_bytes).decode(), "")
        sig = base64.b64encode(identity.sign(provisional.signing_bytes())).decode()
        return GossipEnvelope(**{**provisional.__dict__, "signature": sig})

    @staticmethod
    def verify(envelope: GossipEnvelope, now: float | None = None) -> bool:
        import base64
        now = time.time() if now is None else now
        if envelope.expires_at <= now or envelope.created_at > now + 60:
            return False
        try:
            return Ed25519Identity.verify(base64.b64decode(envelope.public_key),
                envelope.signing_bytes(), base64.b64decode(envelope.signature))
        except Exception:
            return False

class GossipDeduplicator:
    def __init__(self, max_entries: int = 10000):
        if max_entries < 1: raise ValueError("max_entries must be positive")
        self.max_entries = max_entries
        self._seen: dict[str, float] = {}

    def accept(self, envelope: GossipEnvelope, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        self._seen = {k: expiry for k, expiry in self._seen.items() if expiry > now}
        if envelope.message_id in self._seen or envelope.expires_at <= now:
            return False
        self._seen[envelope.message_id] = envelope.expires_at
        if len(self._seen) > self.max_entries:
            oldest = sorted(self._seen, key=self._seen.get)[:len(self._seen)-self.max_entries]
            for key in oldest: self._seen.pop(key, None)
        return True

def merkle_root(items: Iterable[bytes | str]) -> str:
    leaves = [hashlib.sha256(x.encode() if isinstance(x, str) else x).digest() for x in items]
    if not leaves: return hashlib.sha256(b"").hexdigest()
    while len(leaves) > 1:
        if len(leaves) % 2: leaves.append(leaves[-1])
        leaves = [hashlib.sha256(leaves[i] + leaves[i+1]).digest() for i in range(0, len(leaves), 2)]
    return leaves[0].hex()
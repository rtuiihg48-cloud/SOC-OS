from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any


class CitadelSentinel:
    """HMAC-SHA256 snapshot authentication, not availability or immortality."""
    def __init__(self, root_secret: str) -> None:
        if len(root_secret) < 16:
            raise ValueError("root_secret must contain at least 16 characters")
        self._key = root_secret.encode("utf-8")

    @staticmethod
    def _canonical(snapshot: dict[str, Any]) -> bytes:
        unsigned = {k: v for k, v in snapshot.items() if k != "signature"}
        return json.dumps(unsigned, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False).encode("utf-8")

    def sign_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        signed = dict(snapshot)
        signed["signature"] = hmac.new(self._key, self._canonical(signed),
                                       hashlib.sha256).hexdigest()
        return signed

    def verify_snapshot(self, snapshot: dict[str, Any]) -> bool:
        signature = snapshot.get("signature")
        if not isinstance(signature, str):
            return False
        expected = hmac.new(self._key, self._canonical(snapshot), hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature, expected)

    def verify_lineage(self, snapshot: dict[str, Any]) -> bool:
        return self.verify_snapshot(snapshot)

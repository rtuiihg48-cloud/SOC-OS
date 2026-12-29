import sys
import tempfile
import unittest
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parents[1] / "library-imports"
sys.path.insert(0, str(MODULE_ROOT))

from ERA_ASCF_STEP7.era_core.persistent_security_registry import PersistentSecurityRegistry


class PersistentSecurityRegistryTests(unittest.TestCase):
    def test_key_registration_is_idempotent_but_rebinding_is_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = PersistentSecurityRegistry(Path(tmp) / "registry.db")
            secret = b"k" * 32
            fingerprint = registry.register_key("kernel-a", secret)
            self.assertEqual(registry.register_key("kernel-a", secret), fingerprint)
            with self.assertRaisesRegex(ValueError, "different key"):
                registry.register_key("kernel-a", b"x" * 32)

    def test_request_claim_is_atomic_and_persistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "registry.db"
            first = PersistentSecurityRegistry(path)
            self.assertTrue(first.claim_request("r1", "t1", "s1"))
            second = PersistentSecurityRegistry(path)
            self.assertFalse(second.claim_request("r1", "t1", "s1"))

    def test_revocation_survives_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "registry.db"
            registry = PersistentSecurityRegistry(path)
            registry.register_key("kernel-a", b"a" * 32)
            self.assertTrue(registry.revoke_key("kernel-a"))
            self.assertFalse(PersistentSecurityRegistry(path).is_key_active("kernel-a"))

    def test_revoked_key_cannot_be_reactivated_by_register(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = PersistentSecurityRegistry(Path(tmp) / "registry.db")
            secret = b"z" * 32
            registry.register_key("kernel-a", secret)
            registry.revoke_key("kernel-a")
            registry.register_key("kernel-a", secret)
            self.assertFalse(registry.is_key_active("kernel-a", secret))

    def test_fingerprint_rejects_short_or_non_bytes_key(self):
        for bad in (b"short", "not-bytes"):
            with self.assertRaises(ValueError):
                PersistentSecurityRegistry.fingerprint(bad)

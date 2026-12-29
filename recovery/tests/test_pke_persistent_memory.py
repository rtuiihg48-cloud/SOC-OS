import hashlib
import pytest
from pathlib import Path
import sys
MODULE_ROOT=Path(__file__).resolve().parents[1]/"library-imports"/"PKE_STEP4"
sys.path.insert(0,str(MODULE_ROOT))
from era_core import PersistentIntelligenceMemory, canonical_json

def test_event_append_is_idempotent_and_conflict_detected(tmp_path):
    store=PersistentIntelligenceMemory(tmp_path/"memory.db")
    assert store.append_event("e1","tenant-a","created",{"v":1}) is True
    assert store.append_event("e1","tenant-a","created",{"v":1}) is False
    with pytest.raises(ValueError,match="conflicts"):
        store.append_event("e1","tenant-b","created",{"v":2})
    assert len(store.recent_events("tenant-a"))==1
    assert store.recent_events("tenant-b")==[]

def test_verified_result_is_hash_checked_idempotent_and_tenant_scoped(tmp_path):
    store=PersistentIntelligenceMemory(tmp_path/"memory.db")
    result={"answer":42}
    digest=hashlib.sha256(canonical_json(result).encode()).hexdigest()
    store.save_verified_result("task-1","tenant-a",digest,result)
    store.save_verified_result("task-1","tenant-a",digest,result)
    assert store.get_verified_result("task-1",tenant_id="tenant-a")["result"]==result
    with pytest.raises(PermissionError):
        store.get_verified_result("task-1",tenant_id="tenant-b")
    with pytest.raises(ValueError,match="hash mismatch"):
        store.save_verified_result("task-2","tenant-a","0"*64,result)

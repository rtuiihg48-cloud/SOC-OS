import asyncio
import pytest
from meta_cube.engine import ExecutionEngine
from meta_cube.models import EventRequest, StepSpec
from meta_cube.worker import ExecutionWorker

class Stream:
    def __init__(self):
        self.published=[]; self.available=True
    async def ensure_group(self,*a): pass
    async def publish(self,stream,event):
        self.published.append(event); return f"{len(self.published)}-0"
    async def read_group(self,*a,**k):
        await asyncio.sleep(.005); return []
    async def autoclaim(self,*a,**k): return []
    async def xack(self,*a): return 1
    async def close(self): self.available=False
    async def connect(self): self.available=True; return True

@pytest.mark.asyncio
async def test_outbox_reconciles_once_not_each_poll(tmp_path):
    engine=ExecutionEngine(tmp_path/"state.json")
    row=engine.accept(EventRequest(steps=[StepSpec(id="pending")]))
    state=engine.store.read(); state["executions"][row.id]["status"]="running"; engine.store.update(state)
    engine.execute=lambda *_a,**_k: None
    stream=Stream(); worker=ExecutionWorker(engine,stream)
    await worker.start(); await asyncio.sleep(.06); await worker.stop()
    assert len(stream.published)==1

@pytest.mark.asyncio
async def test_recovery_flag_reaches_engine_and_keeps_timestamp(tmp_path):
    engine=ExecutionEngine(tmp_path/"state.json")
    row=engine.submit(EventRequest(steps=[StepSpec(id="done",action="value",value=1)]))
    recovered=engine.transition_operation(0,row.id,"recover","recover-test")
    assert recovered.status.value=="recovered"
    worker=ExecutionWorker(engine,type("Local",(),{"available":False})())
    await worker.start(); await worker.submit(row.id); await asyncio.sleep(.02); await worker.stop()
    current=engine.get(row.id)
    assert current.status.value=="completed" and current.recovered_at is not None

def test_worker_consumers_are_unique(tmp_path):
    engine=ExecutionEngine(tmp_path/"state.json"); local=type("Local",(),{"available":False})()
    assert ExecutionWorker(engine,local).consumer != ExecutionWorker(engine,local).consumer

def test_postgres_list_query_pushes_tenant_status_limit():
    import threading
    from meta_cube.postgres_store import PostgresStore
    class Rows:
        def fetchall(self): return [({"id":"x"},)]
    class Conn:
        def execute(self,q,p): self.q,self.p=q,p; return Rows()
    store=PostgresStore.__new__(PostgresStore); store._local=threading.local()
    conn=Conn(); store._local.conn=conn
    assert store.list_executions(tenant_id=9,status="running",limit=10)==[{"id":"x"}]
    assert "tenant_id = %s" in conn.q and "status = %s" in conn.q and conn.q.endswith("LIMIT %s")
    assert conn.p==(9,"running",10)

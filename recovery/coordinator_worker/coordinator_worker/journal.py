from __future__ import annotations
import hashlib, json, sqlite3, time
from contextlib import closing
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

class TaskState(StrEnum):
    RECEIVED="RECEIVED"; VALIDATED="VALIDATED"; QUEUED="QUEUED"; DISPATCHED="DISPATCHED"
    EXECUTING="EXECUTING"; EVIDENCE_PENDING="EVIDENCE_PENDING"; MERGING="MERGING"
    PUBLISHING="PUBLISHING"; VERIFIED="VERIFIED"; REJECTED="REJECTED"; FAILED="FAILED"
    CANCELLED="CANCELLED"; RECOVERY_REQUIRED="RECOVERY_REQUIRED"

TERMINAL={TaskState.VERIFIED,TaskState.REJECTED,TaskState.FAILED,TaskState.CANCELLED}
TRANSITIONS={
 TaskState.RECEIVED:{TaskState.VALIDATED,TaskState.REJECTED},
 TaskState.VALIDATED:{TaskState.QUEUED,TaskState.REJECTED},
 TaskState.QUEUED:{TaskState.DISPATCHED,TaskState.CANCELLED,TaskState.RECOVERY_REQUIRED},
 TaskState.DISPATCHED:{TaskState.EXECUTING,TaskState.FAILED,TaskState.RECOVERY_REQUIRED},
 TaskState.EXECUTING:{TaskState.EVIDENCE_PENDING,TaskState.FAILED,TaskState.RECOVERY_REQUIRED},
 TaskState.EVIDENCE_PENDING:{TaskState.MERGING,TaskState.FAILED,TaskState.RECOVERY_REQUIRED},
 TaskState.MERGING:{TaskState.PUBLISHING,TaskState.FAILED,TaskState.RECOVERY_REQUIRED},
 TaskState.PUBLISHING:{TaskState.VERIFIED,TaskState.FAILED,TaskState.RECOVERY_REQUIRED},
 TaskState.RECOVERY_REQUIRED:{TaskState.QUEUED,TaskState.DISPATCHED,TaskState.EXECUTING,TaskState.EVIDENCE_PENDING,TaskState.MERGING,TaskState.PUBLISHING,TaskState.FAILED,TaskState.CANCELLED},
 TaskState.VERIFIED:set(),TaskState.REJECTED:set(),TaskState.FAILED:set(),TaskState.CANCELLED:set()
}
class TaskConflict(RuntimeError): pass
class InvalidTransition(RuntimeError): pass

@dataclass(frozen=True)
class TaskRecord:
    task_id:str; payload_hash:str; payload:dict[str,Any]; state:TaskState
    created_at:float; updated_at:float; version:int
    result:dict[str,Any]|None; error:str|None

class TaskJournal:
    """SQLite WAL journal; task input and event history are immutable."""
    def __init__(self,path:str|Path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(self._db()) as db:
            db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA synchronous=FULL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks(task_id TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,payload_json TEXT NOT NULL,state TEXT NOT NULL,created_at REAL NOT NULL,updated_at REAL NOT NULL,version INTEGER NOT NULL,result_json TEXT,error TEXT);
            CREATE TABLE IF NOT EXISTS task_events(event_id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT NOT NULL REFERENCES tasks(task_id),from_state TEXT,to_state TEXT NOT NULL,at REAL NOT NULL,actor_uid INTEGER NOT NULL,detail_json TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS events_task_idx ON task_events(task_id,event_id);
            CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON task_events BEGIN SELECT RAISE(ABORT,'append only'); END;
            CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON task_events BEGIN SELECT RAISE(ABORT,'append only'); END;
            CREATE TRIGGER IF NOT EXISTS input_immutable BEFORE UPDATE OF task_id,payload_hash,payload_json,created_at ON tasks BEGIN SELECT RAISE(ABORT,'immutable task input'); END;
            """)
    def _db(self):
        db=sqlite3.connect(self.path,timeout=10,isolation_level=None); db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON"); db.execute("PRAGMA busy_timeout=10000"); return db
    @staticmethod
    def _json(v): return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
    @staticmethod
    def _record(r):
        return TaskRecord(r["task_id"],r["payload_hash"],json.loads(r["payload_json"]),TaskState(r["state"]),r["created_at"],r["updated_at"],r["version"],json.loads(r["result_json"]) if r["result_json"] else None,r["error"])
    def submit(self,task_id:str,payload:dict[str,Any],actor_uid:int):
        if not isinstance(task_id,str) or not 1<=len(task_id)<=128: raise ValueError("invalid task_id")
        if not isinstance(payload,dict): raise ValueError("payload must be object")
        body=self._json(payload); digest=hashlib.sha256(body.encode()).hexdigest(); now=time.time()
        with closing(self._db()) as db:
            db.execute("BEGIN IMMEDIATE"); row=db.execute("SELECT * FROM tasks WHERE task_id=?",(task_id,)).fetchone()
            if row:
                if row["payload_hash"]!=digest: db.rollback(); raise TaskConflict("task_id bound to different payload")
                db.commit(); return self._record(row),False
            db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,1,NULL,NULL)",(task_id,digest,body,TaskState.RECEIVED.value,now,now))
            db.execute("INSERT INTO task_events(task_id,from_state,to_state,at,actor_uid,detail_json) VALUES(?,?,?,?,?,?)",(task_id,None,TaskState.RECEIVED.value,now,actor_uid,"{}"))
            row=db.execute("SELECT * FROM tasks WHERE task_id=?",(task_id,)).fetchone(); db.commit()
            return self._record(row),True
    def transition(self,task_id,expected_version,target,actor_uid,detail=None,result=None,error=None):
        now=time.time()
        with closing(self._db()) as db:
            db.execute("BEGIN IMMEDIATE"); row=db.execute("SELECT * FROM tasks WHERE task_id=?",(task_id,)).fetchone()
            if row is None: db.rollback(); raise KeyError(task_id)
            current=TaskState(row["state"])
            if row["version"]!=expected_version: db.rollback(); raise TaskConflict("stale version")
            if target not in TRANSITIONS[current]: db.rollback(); raise InvalidTransition(f"{current}->{target}")
            result_json=self._json(result) if result is not None else row["result_json"]
            db.execute("UPDATE tasks SET state=?,updated_at=?,version=version+1,result_json=?,error=? WHERE task_id=?",(target.value,now,result_json,error,task_id))
            db.execute("INSERT INTO task_events(task_id,from_state,to_state,at,actor_uid,detail_json) VALUES(?,?,?,?,?,?)",(task_id,current.value,target.value,now,actor_uid,self._json(detail or {})))
            row=db.execute("SELECT * FROM tasks WHERE task_id=?",(task_id,)).fetchone(); db.commit(); return self._record(row)
    def get(self,task_id):
        with closing(self._db()) as db:
            row=db.execute("SELECT * FROM tasks WHERE task_id=?",(task_id,)).fetchone(); return self._record(row) if row else None
    def recoverable(self,limit=100):
        if not 1<=limit<=1000: raise ValueError("invalid limit")
        states=tuple(x.value for x in TERMINAL); marks=",".join("?" for _ in states)
        with closing(self._db()) as db:
            rows=db.execute(f"SELECT * FROM tasks WHERE state NOT IN ({marks}) ORDER BY created_at LIMIT ?",(*states,limit)).fetchall()
            return [self._record(x) for x in rows]

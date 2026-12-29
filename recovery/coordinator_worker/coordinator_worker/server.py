from __future__ import annotations
import errno,json,os,socket,struct,threading,stat
from pathlib import Path
from .journal import TaskJournal,TaskConflict
MAX_REQUEST=65536

class CoordinatorSocketServer:
    """Local JSONL IPC authenticated with Linux SO_PEERCRED."""
    def __init__(self,path,journal:TaskJournal,submit_uids:set[int],read_uids:set[int],socket_gid:int,mode=0o660,on_submit=None):
        if isinstance(socket_gid,bool) or not isinstance(socket_gid,int) or not 0<=socket_gid<=0x7fffffff:
            raise ValueError("socket_gid must be a valid non-negative Linux GID")
        if isinstance(mode,bool) or not isinstance(mode,int) or mode<0 or mode>0o777 or mode&0o007:
            raise ValueError("socket mode must not grant world permissions")
        submit=set(submit_uids); readers=set(read_uids)
        for label, values in (("submit_uids",submit),("read_uids",readers)):
            if not values or any(isinstance(uid,bool) or not isinstance(uid,int) or not 0<=uid<=0x7fffffff for uid in values):
                raise ValueError(f"{label} must contain valid non-negative Linux UIDs")
        self.path=Path(path); self.journal=journal; self.submit_uids=submit; self.read_uids=readers
        self.socket_gid=socket_gid; self.mode=mode; self.on_submit=on_submit
        self.sock=None; self.stop_event=threading.Event(); self._socket_identity=None
        self._slots=threading.BoundedSemaphore(32); self._threads=set(); self._threads_lock=threading.Lock()
    @staticmethod
    def peer_uid(conn):
        if not hasattr(socket,"SO_PEERCRED"): raise RuntimeError("Linux SO_PEERCRED required")
        raw=conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize("3i"))
        _pid,uid,_gid=struct.unpack("3i",raw); return uid
    def bind(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if self.path.exists() or self.path.is_symlink():
            st=self.path.lstat()
            if not stat.S_ISSOCK(st.st_mode):
                raise RuntimeError("refuse non-socket path")
            if st.st_uid!=os.geteuid():
                raise RuntimeError("stale socket not owned by service UID")
            probe=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            try:
                probe.settimeout(.2)
                probe.connect(str(self.path))
                raise RuntimeError("socket already active")
            except OSError as exc:
                if exc.errno not in (errno.ECONNREFUSED, errno.ENOENT):
                    raise RuntimeError("cannot establish whether existing socket is stale") from exc
                try:
                    current=self.path.lstat()
                except FileNotFoundError:
                    current=None
                if current is not None:
                    if (current.st_dev,current.st_ino)!=(st.st_dev,st.st_ino):
                        raise RuntimeError("socket path changed during stale-socket check")
                    self.path.unlink()
            finally:
                probe.close()
        s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        old_umask=os.umask((~self.mode)&0o777)
        try:
            s.bind(str(self.path))
        finally:
            os.umask(old_umask)
        os.chown(self.path,os.geteuid(),self.socket_gid); os.chmod(self.path,self.mode)
        st=self.path.lstat()
        self._socket_identity=(st.st_dev,st.st_ino)
        s.listen(64); s.settimeout(.5); self.sock=s
    def serve_forever(self):
        if self.sock is None: self.bind()
        while not self.stop_event.is_set():
            try: conn,_=self.sock.accept()
            except socket.timeout: continue
            except OSError:
                if self.stop_event.is_set(): break
                raise
            if not self._slots.acquire(blocking=False):
                conn.close()
                continue
            thread=threading.Thread(target=self._handle_and_release,args=(conn,),daemon=True)
            with self._threads_lock: self._threads.add(thread)
            thread.start()
    def _handle_and_release(self,conn):
        current=threading.current_thread()
        try:
            self._handle(conn)
        finally:
            self._slots.release()
            with self._threads_lock: self._threads.discard(current)

    def _handle(self,conn):
        with conn:
            try:
                conn.settimeout(5); uid=self.peer_uid(conn); data=bytearray()
                while len(data)<=MAX_REQUEST:
                    chunk=conn.recv(min(4096,MAX_REQUEST+1-len(data)))
                    if not chunk: break
                    data.extend(chunk)
                    if b"\n" in data: break
                if len(data)>MAX_REQUEST or b"\n" not in data: return self.reply(conn,{"ok":False,"error":"invalid_or_oversized_request"})
                req=json.loads(bytes(data).split(b"\n",1)[0].decode())
                if not isinstance(req,dict): raise ValueError("object required")
                action=req.get("action")
                if action=="submit":
                    if uid not in self.submit_uids: raise PermissionError("submit_denied")
                    rec,created=self.journal.submit(req.get("task_id"),req.get("payload"),uid)
                    scheduled=False
                    if self.on_submit is not None:
                        scheduled=bool(self.on_submit(rec.task_id,rec.payload))
                    return self.reply(conn,{"ok":True,"created":created,"scheduled":scheduled,"task":self.serialize(rec)})
                if action=="status":
                    if uid not in self.read_uids: raise PermissionError("read_denied")
                    return self.reply(conn,{"ok":True,"task":self.serialize(self.journal.get(req.get("task_id","")))})
                raise ValueError("unsupported_action")
            except PermissionError as e: self.reply(conn,{"ok":False,"error":str(e)})
            except TaskConflict as e: self.reply(conn,{"ok":False,"error":"task_conflict","detail":str(e)})
            except (ValueError,TypeError,json.JSONDecodeError) as e: self.reply(conn,{"ok":False,"error":"invalid_request","detail":str(e)[:200]})
            except Exception: self.reply(conn,{"ok":False,"error":"internal_error"})
    @staticmethod
    def serialize(r):
        if r is None:return None
        return {"task_id":r.task_id,"payload_hash":r.payload_hash,"payload":r.payload,"state":r.state.value,"created_at":r.created_at,"updated_at":r.updated_at,"version":r.version,"result":r.result,"error":r.error}
    @staticmethod
    def reply(conn,value): conn.sendall(json.dumps(value,separators=(",",":")).encode()+b"\n")
    def close(self):
        self.stop_event.set()
        if self.sock:self.sock.close(); self.sock=None
        try:
            st=self.path.lstat()
            if (stat.S_ISSOCK(st.st_mode) and st.st_uid==os.geteuid()
                    and self._socket_identity==(st.st_dev,st.st_ino)):
                self.path.unlink()
        except FileNotFoundError: pass

import json,os,socket,threading
import pytest
from coordinator_worker.journal import TaskJournal
from coordinator_worker.server import CoordinatorSocketServer

@pytest.mark.skipif(not hasattr(socket,"SO_PEERCRED"),reason="Linux only")
def test_socket_submit_status(tmp_path):
    if os.geteuid()!=0: pytest.skip("root required for socket ownership test")
    path=tmp_path/"coordinator.sock"; j=TaskJournal(tmp_path/"db.sqlite")
    s=CoordinatorSocketServer(path,j,{os.getuid()},{os.getuid()},os.getgid()); s.bind()
    t=threading.Thread(target=s.serve_forever,daemon=True); t.start()
    def call(obj):
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
            c.connect(str(path)); c.sendall(json.dumps(obj).encode()+b"\n")
            return json.loads(c.makefile("rb").readline())
    try:
        assert call({"action":"submit","task_id":"s1","payload":{"x":1}})["created"]
        assert call({"action":"status","task_id":"s1"})["task"]["state"]=="RECEIVED"
    finally: s.close(); t.join(1)

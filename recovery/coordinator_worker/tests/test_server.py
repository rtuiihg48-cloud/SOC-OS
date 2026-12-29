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


@pytest.mark.skipif(not hasattr(socket,"SO_PEERCRED"),reason="Linux only")
def test_submit_callback_is_invoked_after_durable_journal_insert(tmp_path):
    if os.geteuid()!=0: pytest.skip("root required for socket ownership test")
    path=tmp_path/"coordinator.sock"; journal=TaskJournal(tmp_path/"db.sqlite")
    scheduled=[]
    server=CoordinatorSocketServer(path,journal,{os.getuid()},{os.getuid()},os.getgid(),
                                   on_submit=lambda task_id,payload: scheduled.append((task_id,payload)) or True)
    server.bind()
    try:
        assert (path.stat().st_mode & 0o777) == 0o660
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
            client.connect(str(path))
            client.sendall(json.dumps({"action":"submit","task_id":"scheduled-1","payload":{"x":2}}).encode()+b"\\n")
            response=json.loads(client.makefile("rb").readline())
        assert response["ok"] is True and response["scheduled"] is True
        assert scheduled == [("scheduled-1",{"x":2})]
        assert journal.get("scheduled-1") is not None
    finally:
        server.close()


@pytest.mark.skipif(not hasattr(socket,"SO_PEERCRED"),reason="Linux only")
def test_close_does_not_unlink_replacement_socket_inode(tmp_path):
    if os.geteuid()!=0: pytest.skip("root required for socket ownership test")
    path=tmp_path/"coordinator.sock"; journal=TaskJournal(tmp_path/"db.sqlite")
    server=CoordinatorSocketServer(path,journal,{os.getuid()},{os.getuid()},os.getgid())
    server.bind()
    path.unlink()
    replacement=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    replacement.bind(str(path))
    try:
        server.close()
        assert path.exists() and path.is_socket()
    finally:
        replacement.close()
        if path.exists(): path.unlink()


@pytest.mark.skipif(not hasattr(socket,"SO_PEERCRED"),reason="Linux only")
def test_second_server_refuses_live_socket_without_unlinking_it(tmp_path):
    if os.geteuid()!=0: pytest.skip("root required for socket ownership test")
    path=tmp_path/"coordinator.sock"; journal=TaskJournal(tmp_path/"db.sqlite")
    first=CoordinatorSocketServer(path,journal,{os.getuid()},{os.getuid()},os.getgid())
    second=CoordinatorSocketServer(path,journal,{os.getuid()},{os.getuid()},os.getgid())
    first.bind()
    original=path.stat()
    try:
        with pytest.raises(RuntimeError,match="already active"):
            second.bind()
        current=path.stat()
        assert (current.st_dev,current.st_ino)==(original.st_dev,original.st_ino)
    finally:
        first.close()


@pytest.mark.skipif(not hasattr(socket,"SO_PEERCRED"),reason="Linux only")
def test_stale_owned_socket_is_replaced_safely(tmp_path):
    if os.geteuid()!=0: pytest.skip("root required for socket ownership test")
    path=tmp_path/"coordinator.sock"; journal=TaskJournal(tmp_path/"db.sqlite")
    stale=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    stale.bind(str(path)); stale.close()
    server=CoordinatorSocketServer(path,journal,{os.getuid()},{os.getuid()},os.getgid())
    server.bind()
    try:
        assert path.is_socket()
        assert server._socket_identity==(path.stat().st_dev,path.stat().st_ino)
    finally:
        server.close()


def test_invalid_coordinator_socket_identity_policy_is_rejected(tmp_path):
    journal=TaskJournal(tmp_path/"db.sqlite")
    with pytest.raises(ValueError):
        CoordinatorSocketServer(tmp_path/"x.sock",journal,{True},{1},1)
    with pytest.raises(ValueError):
        CoordinatorSocketServer(tmp_path/"x.sock",journal,{1},{1},-1)
    with pytest.raises(ValueError):
        CoordinatorSocketServer(tmp_path/"x.sock",journal,{1},{1},1,mode=0o666)

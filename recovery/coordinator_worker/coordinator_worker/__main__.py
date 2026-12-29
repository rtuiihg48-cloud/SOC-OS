import argparse,signal
from .journal import TaskJournal
from .server import CoordinatorSocketServer

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--socket",required=True); p.add_argument("--journal",required=True)
    p.add_argument("--socket-gid",type=int,required=True)
    p.add_argument("--submit-uids",required=True); p.add_argument("--read-uids",required=True)
    a=p.parse_args()
    submits={int(x) for x in a.submit_uids.split(",") if x}
    readers={int(x) for x in a.read_uids.split(",") if x}
    server=CoordinatorSocketServer(a.socket,TaskJournal(a.journal),submits,readers,a.socket_gid)
    signal.signal(signal.SIGTERM,lambda *_:server.close())
    signal.signal(signal.SIGINT,lambda *_:server.close())
    server.serve_forever()
    return 0
if __name__=="__main__": raise SystemExit(main())

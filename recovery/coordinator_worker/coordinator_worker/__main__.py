from __future__ import annotations

import argparse
import signal

from .execution import CoordinatorExecutionService
from .journal import TaskJournal
from .runtime_adapter import PKECoordinatorRuntime
from .server import CoordinatorSocketServer


def _uid_set(value: str) -> set[int]:
    try:
        result = {int(item) for item in value.split(",") if item}
    except ValueError as exc:
        raise argparse.ArgumentTypeError("UID lists must be comma-separated integers") from exc
    if not result or any(uid < 0 for uid in result):
        raise argparse.ArgumentTypeError("UID lists must contain non-negative UIDs")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="pke-coordinator")
    parser.add_argument("--socket", required=True)
    parser.add_argument("--journal", required=True)
    parser.add_argument("--socket-gid", type=int, required=True)
    parser.add_argument("--submit-uids", type=_uid_set, required=True)
    parser.add_argument("--read-uids", type=_uid_set, required=True)
    parser.add_argument("--data-socket", required=True)
    parser.add_argument("--kernel-a-socket", required=True)
    parser.add_argument("--kernel-b-socket", required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)

    journal = TaskJournal(args.journal)
    runtime = PKECoordinatorRuntime(
        journal,
        actor_uid=__import__("os").geteuid(),
        data_socket=args.data_socket,
        kernel_a_socket=args.kernel_a_socket,
        kernel_b_socket=args.kernel_b_socket,
    )
    execution = CoordinatorExecutionService(journal, runtime, max_workers=args.workers)
    server = CoordinatorSocketServer(
        args.socket, journal, args.submit_uids, args.read_uids,
        args.socket_gid, on_submit=execution.submit,
    )
    signal.signal(signal.SIGTERM, lambda *_: server.close())
    signal.signal(signal.SIGINT, lambda *_: server.close())

    try:
        # Recover all durable nonterminal work before accepting new requests.
        execution.recover()
        server.serve_forever()
    finally:
        server.close()
        execution.close(wait=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

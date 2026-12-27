from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .daemon import STATES, LaapdLite


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="laapd-lite", description="LAAP-OS Phase 0 reference prototype"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="run the in-process closed-loop demo")

    serve = sub.add_parser("serve", help="run the loopback Unix-socket server")
    serve.add_argument("--socket", default="/tmp/laapd-lite.sock")
    serve.add_argument("--state", default="active", choices=STATES)
    serve.add_argument("--audit", default=None)
    serve.add_argument("--consent", default=None)
    serve.add_argument("--auth-token", default=None)

    args = parser.parse_args(argv)
    if args.cmd == "demo":
        from .demo import run_demo

        return run_demo()

    daemon = LaapdLite(
        state=args.state,
        audit_path=args.audit,
        consent_path=args.consent,
    )
    from .socket_server import LaapdSocketServer

    server = LaapdSocketServer(daemon, args.socket, auth_token=args.auth_token).start()
    print(f"laapd-lite listening on unix:{args.socket} (state={daemon.state})")
    if args.auth_token is None:
        print("WARNING: no --auth-token; loopback socket is unauthenticated (dev only)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

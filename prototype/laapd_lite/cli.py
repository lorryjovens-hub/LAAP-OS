from __future__ import annotations

import argparse
import os
import secrets
import sys
import time
from pathlib import Path

from .daemon import STATES, LaapdLite

DEFAULT_TOKEN_FILE = Path.home() / ".config" / "laapd-lite" / "token"


def _resolve_token(auth_token: str | None, token_file: str | None) -> tuple[str, Path | None]:
    if auth_token:
        return auth_token, None
    env = os.environ.get("LAAPD_LITE_TOKEN")
    if env:
        return env, None
    path = Path(token_file).expanduser() if token_file else DEFAULT_TOKEN_FILE
    if path.exists():
        return path.read_text(encoding="utf-8").strip(), None
    token = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return token, path


def _parse_endpoint(value: str) -> tuple[str, int]:
    host, _, port = value.rpartition(":")
    return (host or "127.0.0.1"), int(port)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="laapd-lite", description="LAAP-OS Phase 0 reference prototype"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="run the in-process closed-loop demo")

    serve = sub.add_parser("serve", help="run the JSON-lines server")
    serve.add_argument("--socket", default="/tmp/laapd-lite.sock")
    serve.add_argument(
        "--tcp", default=None, help="use loopback TCP instead of Unix socket, e.g. 127.0.0.1:47820"
    )
    serve.add_argument("--state", default="active", choices=STATES)
    serve.add_argument("--audit", default=None)
    serve.add_argument("--consent", default=None)
    serve.add_argument("--auth-token", default=None)
    serve.add_argument("--token-file", default=None)

    bridge = sub.add_parser("bridge-sim", help="run the simulated Android device bridge")
    bridge.add_argument("--host", default="127.0.0.1")
    bridge.add_argument("--port", type=int, default=47820)
    bridge.add_argument("--socket", default=None)
    bridge.add_argument("--auth-token", default=None)
    bridge.add_argument("--token-file", default=None)
    bridge.add_argument("--interval", type=float, default=1.0)
    bridge.add_argument("--once", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "demo":
        from .demo import run_demo

        return run_demo()

    if args.cmd == "bridge-sim":
        token, _ = _resolve_token(args.auth_token, args.token_file)
        from .bridge_sim import DeviceBridgeSimulator

        sim = DeviceBridgeSimulator(
            host=args.host,
            port=args.port,
            socket_path=args.socket,
            auth_token=token,
        )
        sim.connect()
        print(f"bridge registered: {sim.executor_id}")
        sim.emit_battery()
        try:
            while True:
                executed = sim.poll_once()
                if executed:
                    action = executed["action"]
                    print(
                        "executed:",
                        action["capability"],
                        action["action_id"],
                        executed["result"].get("status"),
                    )
                if args.once:
                    break
                time.sleep(args.interval)
        except KeyboardInterrupt:
            pass
        finally:
            sim.close()
        return 0

    token, token_path = _resolve_token(args.auth_token, args.token_file)
    if token_path:
        print(f"auth token written to {token_path}")
    daemon = LaapdLite(
        state=args.state,
        audit_path=args.audit,
        consent_path=args.consent,
    )
    from .socket_server import LaapdSocketServer

    tcp_host = tcp_port = None
    if args.tcp:
        tcp_host, tcp_port = _parse_endpoint(args.tcp)
    server_kwargs = dict(auth_token=token, tcp_host=tcp_host, tcp_port=tcp_port)
    if args.socket:
        server = LaapdSocketServer(daemon, args.socket, **server_kwargs).start()
        print(f"laapd-lite listening on unix:{args.socket} (state={daemon.state})")
        if args.tcp:
            print(f"laapd-lite listening on tcp://{tcp_host}:{server.bound_port}")
    else:
        server = LaapdSocketServer(daemon, None, **server_kwargs).start()
        print(f"laapd-lite listening on tcp://{tcp_host}:{server.bound_port} (state={daemon.state})")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

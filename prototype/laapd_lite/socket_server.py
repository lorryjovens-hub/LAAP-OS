from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path
from typing import Any

from .daemon import LaapdLite


class LaapdSocketServer:
    """JSON-lines server over a Unix socket and/or loopback TCP.

    Prototype limitation: caller identity is a shared token, not SO_PEERCRED
    or an Android signature. Bind TCP to 127.0.0.1 only.
    """

    def __init__(
        self,
        daemon: LaapdLite,
        socket_path: str | Path | None = None,
        auth_token: str | None = None,
        tcp_host: str | None = None,
        tcp_port: int | None = None,
    ) -> None:
        self.daemon = daemon
        self.socket_path = str(socket_path) if socket_path is not None else None
        self.auth_token = auth_token
        self.tcp_host = tcp_host
        self.tcp_port = tcp_port
        self.bound_port: int | None = None
        self._listeners: list[socket.socket] = []
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._conns: set[socket.socket] = set()
        self._conns_lock = threading.Lock()

    def start(self) -> "LaapdSocketServer":
        self._stop.clear()
        self._listeners = []
        self._threads = []

        if self.socket_path:
            path = Path(self.socket_path)
            if path.exists():
                path.unlink()
            unix_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            unix_sock.bind(self.socket_path)
            unix_sock.listen(16)
            unix_sock.settimeout(0.2)
            self._listeners.append(unix_sock)

        if self.tcp_port is not None:
            tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            tcp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            tcp_sock.bind((self.tcp_host or "127.0.0.1", int(self.tcp_port)))
            tcp_sock.listen(16)
            tcp_sock.settimeout(0.2)
            self.bound_port = tcp_sock.getsockname()[1]
            self._listeners.append(tcp_sock)

        if not self._listeners:
            raise ValueError("socket_path or tcp_port is required")

        for listener in self._listeners:
            thread = threading.Thread(
                target=self._accept_loop,
                args=(listener,),
                name="laapd-lite-socket",
                daemon=True,
            )
            thread.start()
            self._threads.append(thread)
        return self

    def stop(self) -> None:
        self._stop.set()
        for listener in self._listeners:
            try:
                listener.close()
            except OSError:
                pass
        with self._conns_lock:
            conns = list(self._conns)
        for conn in conns:
            try:
                conn.close()
            except OSError:
                pass
        for thread in self._threads:
            thread.join(timeout=2)
        if self.socket_path:
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass

    def _accept_loop(self, listener: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self._conns_lock:
                self._conns.add(conn)
            threading.Thread(
                target=self._serve_conn, args=(conn,), daemon=True
            ).start()

    def _serve_conn(self, conn: socket.socket) -> None:
        subs: list[Any] = []
        executors: list[str] = []
        send_lock = threading.Lock()

        def send(obj: dict[str, Any]) -> None:
            data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
            with send_lock:
                try:
                    conn.sendall(data)
                except OSError:
                    pass

        try:
            reader = conn.makefile("r", encoding="utf-8", newline="\n")
            for line in reader:
                if self._stop.is_set():
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    send({"ok": False, "error": "invalid_json"})
                    continue
                if not isinstance(msg, dict):
                    send({"ok": False, "error": "invalid_message"})
                    continue
                if self.auth_token is not None and msg.get("auth") != self.auth_token:
                    send({"ok": False, "error": "unauthorized"})
                    continue
                response = self._dispatch(msg, subs, executors, send)
                if response is not None:
                    send(response)
        except OSError:
            pass
        finally:
            for sub in subs:
                self.daemon.unsubscribe(sub.subscriber_id)
            for executor_id in executors:
                self.daemon.unregister_executor(executor_id)
            try:
                conn.close()
            except OSError:
                pass
            with self._conns_lock:
                self._conns.discard(conn)

    def _dispatch(
        self,
        msg: dict[str, Any],
        subs: list[Any],
        executors: list[str],
        send,
    ) -> dict[str, Any]:
        op = msg.get("op")
        if op == "ping":
            return {"ok": True, "pong": True}
        if op == "status":
            return {"ok": True, **self.daemon.status()}
        if op == "subscribe":
            topics = msg.get("topics")
            if topics is not None and (
                not isinstance(topics, list) or not all(isinstance(t, str) for t in topics)
            ):
                return {"ok": False, "error": "invalid_topics"}
            try:
                sub = self.daemon.subscribe(
                    topics=topics,
                    callback=lambda event, send=send: send({"type": "event", "event": event}),
                    max_privacy=str(msg.get("max_privacy") or "personal"),
                    allow_secret=bool(msg.get("allow_secret", False)),
                )
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            subs.append(sub)
            return {"ok": True, "subscription": sub.subscriber_id}
        if op == "unsubscribe":
            sid = str(msg.get("subscription") or "")
            ok = self.daemon.unsubscribe(sid)
            subs[:] = [s for s in subs if s.subscriber_id != sid]
            return {"ok": ok}
        if op == "ingest":
            event = msg.get("event")
            if not isinstance(event, dict):
                return {"ok": False, "error": "missing_event"}
            return {"ok": True, **self.daemon.ingest(event)}
        if op == "action":
            request = msg.get("request")
            if not isinstance(request, dict):
                return {"ok": False, "error": "missing_request"}
            return {"ok": True, **self.daemon.submit_action(request)}
        if op == "confirm":
            return {
                "ok": True,
                **self.daemon.confirm_action(
                    str(msg.get("token") or ""),
                    bool(msg.get("approved", False)),
                    actor=str(msg.get("actor") or "user"),
                ),
            }
        if op == "grant_consent":
            try:
                record = self.daemon.grant_consent(
                    str(msg.get("scope") or ""),
                    mode=str(msg.get("mode") or "session"),
                    ttl_ms=msg.get("ttl_ms"),
                    grantee=str(msg.get("grantee") or "laap.core"),
                )
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            return {"ok": True, "consent": record}
        if op == "revoke_consent":
            return {
                "ok": True,
                "removed": self.daemon.revoke_consent(str(msg.get("scope") or "")),
            }
        if op == "set_state":
            try:
                result = self.daemon.set_state(
                    str(msg.get("state") or ""), reason=str(msg.get("reason") or "")
                )
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            return {"ok": True, **result}
        if op == "register_executor":
            capabilities = msg.get("capabilities")
            if not isinstance(capabilities, list) or not all(
                isinstance(c, str) for c in capabilities
            ):
                return {"ok": False, "error": "invalid_capabilities"}
            record = self.daemon.register_executor(capabilities)
            executors.append(record["executor_id"])
            return {"ok": True, **record}
        if op == "unregister_executor":
            executor_id = str(msg.get("executor_id") or "")
            removed = self.daemon.unregister_executor(executor_id)
            executors[:] = [e for e in executors if e != executor_id]
            return {"ok": True, "removed": removed}
        if op == "executor_next":
            executor_id = str(msg.get("executor_id") or "")
            return {"ok": True, "action": self.daemon.executor_next(executor_id)}
        if op == "executor_result":
            result = self.daemon.executor_result(
                str(msg.get("executor_id") or ""),
                str(msg.get("action_id") or ""),
                str(msg.get("status") or ""),
                evidence=msg.get("evidence"),
                error_code=msg.get("error_code"),
            )
            if result.get("ok") is False:
                return {"ok": False, "error": result.get("error")}
            return {"ok": True, **result}
        if op == "audit_tail":
            return {
                "ok": True,
                "entries": self.daemon.audit_tail(int(msg.get("limit") or 20)),
            }
        if op == "audit_verify":
            return {"ok": True, "valid": self.daemon.verify_audit()}
        return {"ok": False, "error": "unknown_op"}

from __future__ import annotations

import json
import socket
from typing import Any

from .events import new_event


class DeviceBridgeSimulator:
    """Stand-in for the Android bridge: pushes body events and executes actions."""

    DEFAULT_CAPABILITIES = ["system.set_timer", "system.open_app", "system.set_volume"]

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 47820,
        socket_path: str | None = None,
        auth_token: str | None = None,
        capabilities: list[str] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.socket_path = socket_path
        self.auth_token = auth_token
        self.capabilities = capabilities or list(self.DEFAULT_CAPABILITIES)
        self.executor_id: str | None = None
        self._sock: socket.socket | None = None
        self._file = None
        self._seq = 0

    def connect(self) -> str:
        if self.socket_path:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect(self.socket_path)
        else:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect((self.host, self.port))
        self._sock = sock
        self._file = sock.makefile("rwb")
        record = self.call({"op": "register_executor", "capabilities": self.capabilities})
        if not record.get("ok"):
            raise RuntimeError(f"register_executor failed: {record}")
        self.executor_id = record["executor_id"]
        return self.executor_id

    def call(self, message: dict[str, Any]) -> dict[str, Any]:
        if self._file is None:
            raise RuntimeError("not connected")
        payload = dict(message)
        if self.auth_token:
            payload["auth"] = self.auth_token
        self._file.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        self._file.flush()
        line = self._file.readline()
        if not line:
            raise ConnectionError("laapd-lite closed the connection")
        return json.loads(line.decode("utf-8"))

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def emit_battery(self, level_percent: int = 80, charging: bool = True) -> dict[str, Any]:
        event = new_event(
            seq=self._next_seq(),
            source="android.battery",
            topic="body.power",
            kind="battery_sampled",
            privacy="personal",
            importance="ambient",
            retention="short",
            payload={"level_percent": level_percent, "charging": charging},
            adapter="bridge-sim",
        )
        return self.call({"op": "ingest", "event": event})

    def emit_screen(self, interactive: bool = True) -> dict[str, Any]:
        event = new_event(
            seq=self._next_seq(),
            source="android.power",
            topic="sense.screen",
            kind="interactive_changed",
            privacy="personal",
            importance="ambient",
            retention="short",
            payload={"interactive": interactive, "locked": not interactive},
            adapter="bridge-sim",
        )
        return self.call({"op": "ingest", "event": event})

    def emit_notification(self, package: str = "com.example.chat") -> dict[str, Any]:
        event = new_event(
            seq=self._next_seq(),
            source="android.notification",
            topic="sense.notification",
            kind="posted",
            privacy="sensitive",
            importance="attention",
            retention="short",
            redaction={"state": "metadata_only", "reason": "content consent not granted"},
            payload={
                "package": package,
                "category": "msg",
                "priority": 0,
                "ongoing": False,
                "text_available": False,
            },
            adapter="bridge-sim",
        )
        return self.call({"op": "ingest", "event": event})

    def poll_once(self) -> dict[str, Any] | None:
        response = self.call({"op": "executor_next", "executor_id": self.executor_id})
        action = response.get("action")
        if not action:
            return None
        result = self.call(
            {
                "op": "executor_result",
                "executor_id": self.executor_id,
                "action_id": action["action_id"],
                "status": "succeeded",
                "evidence": f"bridge-sim executed {action['capability']}",
            }
        )
        return {"action": action, "result": result}

    def close(self) -> None:
        if self._file is not None:
            try:
                self._file.close()
            except OSError:
                pass
            self._file = None
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

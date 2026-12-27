from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

PROTOTYPE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PROTOTYPE_DIR.parent
sys.path.insert(0, str(PROTOTYPE_DIR))

from laapd_lite.audit import AuditLog
from laapd_lite.bus import EventBus
from laapd_lite.daemon import LaapdLite
from laapd_lite.events import new_event
from laapd_lite.protocol import ProtocolError, validate_event
from laapd_lite.socket_server import LaapdSocketServer

FIXED_TS = 1_800_000_000_000


class FakeClock:
    def __init__(self, now: int = FIXED_TS) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now

    def advance(self, ms: int) -> None:
        self.now += ms


def notification(seq: int = 1, *, with_content: bool = False) -> dict:
    payload: dict = {
        "package": "com.example.chat",
        "category": "msg",
        "priority": 0,
        "ongoing": False,
        "text_available": with_content,
    }
    if with_content:
        payload["title"] = "hello"
        payload["text"] = "secret body"
    return new_event(
        seq=seq,
        source="android.notification",
        topic="sense.notification",
        kind="posted",
        privacy="sensitive",
        importance="attention",
        retention="short",
        payload=payload,
        ts_unix_ms=FIXED_TS,
    )


def battery(seq: int) -> dict:
    return new_event(
        seq=seq,
        source="android.battery",
        topic="body.power",
        kind="battery_sampled",
        privacy="personal",
        importance="ambient",
        retention="short",
        payload={"level_percent": 60, "charging": True},
        ts_unix_ms=FIXED_TS,
    )


class ContractTests(unittest.TestCase):
    def test_contract_examples_validate(self) -> None:
        examples = sorted((REPO_ROOT / "contracts/v0.1/examples").glob("*.json"))
        self.assertGreaterEqual(len(examples), 4)
        for path in examples:
            with self.subTest(path=path.name):
                validate_event(json.loads(path.read_text(encoding="utf-8")))

    def test_invalid_event_raises(self) -> None:
        event = notification()
        event.pop("topic")
        with self.assertRaises(ProtocolError):
            validate_event(event)


class ConsentAndBusTests(unittest.TestCase):
    def test_consent_gating(self) -> None:
        clock = FakeClock()
        daemon = LaapdLite(now_ms=clock)

        receipt = daemon.ingest(notification(1))
        self.assertFalse(receipt["accepted"])
        self.assertIn("notifications.meta", receipt["reason"])

        daemon.grant_consent("notifications.meta")
        self.assertTrue(daemon.ingest(notification(2))["accepted"])

        content = daemon.ingest(notification(3, with_content=True))
        self.assertFalse(content["accepted"])
        self.assertIn("notifications.content", content["reason"])

        daemon.grant_consent("notifications.content")
        self.assertTrue(daemon.ingest(notification(4, with_content=True))["accepted"])

        daemon.revoke_consent("notifications.meta")
        self.assertFalse(daemon.ingest(notification(5))["accepted"])

    def test_once_consent_is_consumed(self) -> None:
        daemon = LaapdLite(now_ms=FakeClock())
        daemon.grant_consent("notifications.meta", mode="once")
        self.assertTrue(daemon.ingest(notification(1))["accepted"])
        self.assertFalse(daemon.ingest(notification(2))["accepted"])

    def test_consent_expiry(self) -> None:
        clock = FakeClock()
        daemon = LaapdLite(now_ms=clock)
        daemon.grant_consent("notifications.meta", ttl_ms=1000)
        clock.advance(1001)
        self.assertFalse(daemon.ingest(notification(1))["accepted"])

    def test_bus_prefers_filters(self) -> None:
        bus = EventBus(now_ms=FakeClock())
        personal: list[dict] = []
        sensitive: list[dict] = []
        bus.subscribe(topics=["sense.notification"], callback=personal.append, max_privacy="personal")
        bus.subscribe(
            topics=["sense.notification"], callback=sensitive.append, max_privacy="sensitive"
        )
        bus.publish(notification(1))
        self.assertEqual(personal, [])
        self.assertEqual(len(sensitive), 1)

    def test_bus_secret_delivery_requires_opt_in(self) -> None:
        bus = EventBus(now_ms=FakeClock())
        normal: list[dict] = []
        trusted: list[dict] = []
        bus.subscribe(topics=None, callback=normal.append, max_privacy="sensitive")
        bus.subscribe(
            topics=None, callback=trusted.append, max_privacy="secret", allow_secret=True
        )
        secret = new_event(
            seq=1,
            source="android.audio",
            topic="sense.audio",
            kind="transcript",
            privacy="secret",
            importance="ambient",
            retention="ephemeral",
            payload={"text": "private"},
            ts_unix_ms=FIXED_TS,
        )
        bus.publish(secret)
        self.assertEqual(normal, [])
        self.assertEqual(len(trusted), 1)

    def test_bus_bounds_and_ttl(self) -> None:
        clock = FakeClock()
        bus = EventBus(now_ms=clock)
        for seq in range(1, 21):
            bus.publish(battery(seq))
        recent = bus.recent()
        self.assertEqual(len(recent), 16)
        self.assertEqual(bus.stats()["dropped"]["ambient"], 4)

        clock.advance(10 * 60 * 1000 + 1)
        self.assertEqual(bus.recent(), [])


class ActionGateTests(unittest.TestCase):
    def test_risk_levels(self) -> None:
        daemon = LaapdLite(now_ms=FakeClock())
        allow = daemon.submit_action({"capability": "system.set_timer", "args": {}})
        self.assertEqual(allow["decision"], "allow")
        self.assertEqual(allow["status"], "succeeded")

        ask = daemon.submit_action({"capability": "system.send_message", "args": {}})
        self.assertEqual(ask["decision"], "ask")

        pay = daemon.submit_action({"capability": "system.pay", "args": {}})
        self.assertEqual(pay["decision"], "ask")

        unknown = daemon.submit_action({"capability": "system.not_in_catalog", "args": {}})
        self.assertEqual(unknown["decision"], "deny")
        self.assertEqual(unknown["reason"], "unknown_capability")

    def test_states(self) -> None:
        clock = FakeClock()
        daemon = LaapdLite(now_ms=clock)

        ask = daemon.submit_action({"capability": "system.send_message", "args": {}})
        token = ask["confirmation_token"]

        daemon.set_state("reflex")
        self.assertEqual(
            daemon.submit_action({"capability": "system.set_timer", "args": {}})["decision"],
            "allow",
        )
        self.assertEqual(
            daemon.submit_action({"capability": "system.send_message", "args": {}})["decision"],
            "deny",
        )

        daemon.set_state("suspended")
        self.assertEqual(
            daemon.submit_action({"capability": "system.set_timer", "args": {}})["decision"],
            "deny",
        )
        self.assertFalse(daemon.ingest(notification(1))["accepted"])
        self.assertEqual(daemon.confirm_action(token, True)["decision"], "deny")

        daemon.set_state("disconnected")
        self.assertEqual(
            daemon.submit_action({"capability": "system.set_alarm", "args": {}})["decision"],
            "allow",
        )
        self.assertEqual(
            daemon.submit_action({"capability": "system.place_call", "args": {}})["decision"],
            "deny",
        )

    def test_confirmation_flow_and_expiry(self) -> None:
        clock = FakeClock()
        daemon = LaapdLite(now_ms=clock)

        ask = daemon.submit_action({"capability": "system.send_message", "args": {}})
        denied = daemon.confirm_action(ask["confirmation_token"], approved=False)
        self.assertEqual(denied["decision"], "deny")
        self.assertEqual(denied["reason"], "user_denied")
        self.assertEqual(
            daemon.confirm_action(ask["confirmation_token"], approved=True)["decision"],
            "deny",
        )

        ask2 = daemon.submit_action({"capability": "system.send_message", "args": {}})
        clock.advance(121_000)
        expired = daemon.confirm_action(ask2["confirmation_token"], approved=True)
        self.assertEqual(expired["decision"], "deny")
        self.assertEqual(expired["reason"], "confirmation_expired")

    def test_idempotent_action(self) -> None:
        daemon = LaapdLite(now_ms=FakeClock())
        request = {
            "action_id": "act-fixed-0001",
            "capability": "system.set_timer",
            "args": {"at": "07:00"},
        }
        first = daemon.submit_action(request)
        second = daemon.submit_action(request)
        self.assertEqual(first["decision"], "allow")
        self.assertTrue(second.get("idempotent_replay"))
        self.assertEqual(len(daemon.effects), 1)

    def test_action_result_event_emitted(self) -> None:
        daemon = LaapdLite(now_ms=FakeClock())
        received: list[dict] = []
        daemon.subscribe(topics=["act.result"], callback=received.append, max_privacy="personal")
        daemon.submit_action({"capability": "system.set_timer", "args": {"at": "07:00"}})
        self.assertEqual(len(received), 1)
        payload = received[0]["payload"]
        self.assertEqual(payload["capability"], "system.set_timer")
        self.assertEqual(payload["status"], "succeeded")


class AuditTests(unittest.TestCase):
    def test_audit_chain_and_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            daemon = LaapdLite(audit_path=path, now_ms=FakeClock())
            daemon.submit_action({"capability": "system.set_timer", "args": {}})
            daemon.grant_consent("notifications.meta")
            self.assertTrue(daemon.verify_audit())

            lines = path.read_text(encoding="utf-8").splitlines()
            tampered = json.loads(lines[0])
            tampered["state"] = "tampered"
            lines[0] = json.dumps(tampered, ensure_ascii=False)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertFalse(AuditLog(path).verify())

    def test_audit_has_no_raw_event_content(self) -> None:
        daemon = LaapdLite(now_ms=FakeClock())
        daemon.grant_consent("notifications.content")
        daemon.ingest(notification(7, with_content=True))
        blob = json.dumps(daemon.audit_tail(10**6), ensure_ascii=False)
        self.assertNotIn("secret body", blob)
        self.assertNotIn("hello", blob)


class SocketServerTests(unittest.TestCase):
    def test_loopback_round_trip(self) -> None:
        tmpdir = tempfile.mkdtemp(prefix="laapd-", dir="/tmp")
        sock_path = Path(tmpdir) / "bus.sock"
        daemon = LaapdLite(now_ms=FakeClock())
        server = LaapdSocketServer(daemon, sock_path, auth_token="test-token").start()
        sockets: list[socket.socket] = []
        files: list = []
        try:
            sub_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sub_sock.settimeout(5)
            sub_sock.connect(str(sock_path))
            sockets.append(sub_sock)
            sub_file = sub_sock.makefile("rwb")
            files.append(sub_file)

            def send(file, obj: dict) -> None:
                file.write((json.dumps(obj) + "\n").encode("utf-8"))
                file.flush()

            def read(file) -> dict:
                line = file.readline()
                self.assertTrue(line, "expected a JSON line from server")
                return json.loads(line.decode("utf-8"))

            send(
                sub_file,
                {
                    "op": "subscribe",
                    "auth": "test-token",
                    "topics": ["sense.notification", "act.result"],
                    "max_privacy": "sensitive",
                },
            )
            self.assertTrue(read(sub_file)["ok"])

            ctl_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            ctl_sock.settimeout(5)
            ctl_sock.connect(str(sock_path))
            sockets.append(ctl_sock)
            ctl_file = ctl_sock.makefile("rwb")
            files.append(ctl_file)

            send(
                ctl_file,
                {"op": "ingest", "auth": "test-token", "event": notification(1)},
            )
            receipt = read(ctl_file)
            self.assertFalse(receipt["accepted"])

            send(
                ctl_file,
                {"op": "grant_consent", "auth": "test-token", "scope": "notifications.meta"},
            )
            self.assertTrue(read(ctl_file)["ok"])

            send(
                ctl_file,
                {"op": "ingest", "auth": "test-token", "event": notification(2)},
            )
            self.assertTrue(read(ctl_file)["accepted"])

            streamed = read(sub_file)
            self.assertEqual(streamed["type"], "event")
            self.assertEqual(streamed["event"]["topic"], "sense.notification")

            send(
                ctl_file,
                {
                    "op": "action",
                    "auth": "test-token",
                    "request": {"capability": "system.set_timer", "args": {"at": "07:00"}},
                },
            )
            action = read(ctl_file)
            self.assertEqual(action["decision"], "allow")
            self.assertEqual(action["status"], "succeeded")

            result_event = read(sub_file)
            self.assertEqual(result_event["type"], "event")
            self.assertEqual(result_event["event"]["topic"], "act.result")
            self.assertEqual(result_event["event"]["payload"]["status"], "succeeded")

            send(ctl_file, {"op": "audit_verify", "auth": "test-token"})
            self.assertTrue(read(ctl_file)["valid"])

            raw_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            raw_sock.settimeout(5)
            raw_sock.connect(str(sock_path))
            sockets.append(raw_sock)
            raw_file = raw_sock.makefile("rwb")
            files.append(raw_file)
            send(raw_file, {"op": "status"})
            self.assertEqual(read(raw_file)["error"], "unauthorized")
        finally:
            for file in files:
                try:
                    file.close()
                except OSError:
                    pass
            for sock in sockets:
                try:
                    sock.close()
                except OSError:
                    pass
            server.stop()
            shutil.rmtree(tmpdir, ignore_errors=True)


class JsonLineClient:
    def __init__(self, *, path=None, host: str = "127.0.0.1", port: int | None = None, auth: str | None = None):
        if path is not None:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect(str(path))
        else:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect((host, port))
        self._sock = sock
        self._file = sock.makefile("rwb")
        self.auth = auth

    def send(self, obj: dict) -> None:
        payload = dict(obj)
        if self.auth is not None and "auth" not in payload:
            payload["auth"] = self.auth
        self._file.write((json.dumps(payload) + "\n").encode("utf-8"))
        self._file.flush()

    def read(self) -> dict:
        line = self._file.readline()
        if not line:
            raise AssertionError("expected a JSON line from server")
        return json.loads(line.decode("utf-8"))

    def call(self, obj: dict) -> dict:
        self.send(obj)
        return self.read()

    def close(self) -> None:
        try:
            self._file.close()
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass


class ExternalExecutorTests(unittest.TestCase):
    def test_dispatch_and_result(self) -> None:
        daemon = LaapdLite(now_ms=FakeClock())
        events: list[dict] = []
        daemon.subscribe(topics=["act.result"], callback=events.append, max_privacy="personal")
        record = daemon.register_executor(["system.set_timer"])

        submitted = daemon.submit_action(
            {"capability": "system.set_timer", "args": {"duration_seconds": 60}}
        )
        self.assertEqual(submitted["decision"], "allow")
        self.assertEqual(submitted["status"], "dispatched")
        self.assertEqual(daemon.effects, [])

        action = daemon.executor_next(record["executor_id"])
        self.assertIsNotNone(action)
        assert action is not None
        self.assertEqual(action["capability"], "system.set_timer")
        self.assertIsNone(daemon.executor_next(record["executor_id"]))

        result = daemon.executor_result(
            record["executor_id"], action["action_id"], "succeeded", evidence="timer set"
        )
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(len(daemon.effects), 1)
        self.assertEqual(events[0]["payload"]["status"], "succeeded")
        self.assertEqual(events[0]["payload"]["evidence"], "timer set")

        replay = daemon.submit_action(
            {
                "action_id": action["action_id"],
                "capability": "system.set_timer",
                "args": {"duration_seconds": 60},
            }
        )
        self.assertTrue(replay.get("idempotent_replay"))
        self.assertEqual(len(daemon.effects), 1)

    def test_unregister_fails_inflight_action(self) -> None:
        daemon = LaapdLite(now_ms=FakeClock())
        record = daemon.register_executor(["system.open_app"])
        submitted = daemon.submit_action(
            {"capability": "system.open_app", "args": {"package": "com.example.app"}}
        )
        self.assertEqual(submitted["status"], "dispatched")
        self.assertTrue(daemon.unregister_executor(record["executor_id"]))
        self.assertEqual(daemon.effects[-1]["status"], "failed")
        self.assertTrue(daemon.verify_audit())

    def test_tcp_bridge_end_to_end(self) -> None:
        daemon = LaapdLite(now_ms=FakeClock())
        server = LaapdSocketServer(
            daemon, auth_token="t0k", tcp_host="127.0.0.1", tcp_port=0
        ).start()
        ctl = bridge = None
        try:
            ctl = JsonLineClient(port=server.bound_port, auth="t0k")
            subscribed = ctl.call(
                {
                    "op": "subscribe",
                    "topics": ["sense.notification", "act.result"],
                    "max_privacy": "sensitive",
                }
            )
            self.assertTrue(subscribed["ok"])

            bridge = JsonLineClient(port=server.bound_port, auth="t0k")
            registered = bridge.call(
                {"op": "register_executor", "capabilities": ["system.set_timer"]}
            )
            self.assertTrue(registered["ok"])
            executor_id = registered["executor_id"]

            self.assertTrue(
                ctl.call({"op": "grant_consent", "scope": "notifications.meta"})["ok"]
            )
            ingested = bridge.call({"op": "ingest", "event": notification(1)})
            self.assertTrue(ingested["accepted"])
            streamed = ctl.read()
            self.assertEqual(streamed["event"]["topic"], "sense.notification")

            submitted = ctl.call(
                {
                    "op": "action",
                    "request": {
                        "capability": "system.set_timer",
                        "args": {"duration_seconds": 60},
                    },
                }
            )
            self.assertEqual(submitted["status"], "dispatched")

            next_msg = bridge.call({"op": "executor_next", "executor_id": executor_id})
            action = next_msg["action"]
            self.assertIsNotNone(action)
            done = bridge.call(
                {
                    "op": "executor_result",
                    "executor_id": executor_id,
                    "action_id": action["action_id"],
                    "status": "succeeded",
                    "evidence": "timer set",
                }
            )
            self.assertTrue(done["ok"])
            self.assertEqual(done["status"], "succeeded")

            result_event = ctl.read()
            self.assertEqual(result_event["event"]["topic"], "act.result")
            self.assertEqual(result_event["event"]["payload"]["evidence"], "timer set")
            self.assertTrue(ctl.call({"op": "audit_verify"})["valid"])
        finally:
            if ctl is not None:
                ctl.close()
            if bridge is not None:
                bridge.close()
            server.stop()


if __name__ == "__main__":
    unittest.main()

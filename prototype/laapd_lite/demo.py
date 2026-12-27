from __future__ import annotations

from .daemon import LaapdLite
from .events import new_event


def demo_notification(seq: int) -> dict:
    return new_event(
        seq=seq,
        source="android.notification",
        topic="sense.notification",
        kind="posted",
        privacy="sensitive",
        importance="attention",
        retention="short",
        redaction={"state": "metadata_only", "reason": "content consent not granted"},
        payload={
            "package": "com.example.chat",
            "category": "msg",
            "priority": 0,
            "ongoing": False,
            "text_available": False,
        },
    )


def run_demo() -> int:
    daemon = LaapdLite()
    print("== LAAP-OS laapd-lite 最小闭环 ==")
    print(f"life state: {daemon.state}")

    def kernel_adapter(event: dict) -> None:
        print(f"  [kernel-adapter] 收到 {event['topic']}/{event['kind']} {event['event_id']}")
        if event["topic"] == "sense.notification" and event["importance"] == "attention":
            print("  [kernel-adapter] 注意力规则: 值得注意 -> 建议 system.set_timer")
        if event["topic"] == "act.result":
            payload = event["payload"]
            print(f"  [kernel-adapter] 动作回执: {payload['capability']} -> {payload['status']}")

    daemon.subscribe(topics=None, callback=kernel_adapter, max_privacy="sensitive")

    grant = daemon.grant_consent("notifications.meta", mode="session")
    print(f"1) 授予 notifications.meta 同意: {grant['consent_id']}")

    event = demo_notification(1)
    print(f"2) 写入通知事件: {event['event_id']}")
    print("   receipt:", daemon.ingest(event))

    result = daemon.submit_action(
        {"capability": "system.set_timer", "args": {"at": "07:00"}, "actor": "laap.core"}
    )
    print(f"3) L1 set_timer: decision={result['decision']} status={result['status']}")

    result = daemon.submit_action(
        {
            "capability": "system.send_message",
            "args": {"to": "sample", "text": "hi"},
            "actor": "laap.core",
        }
    )
    print(
        f"4) L2 send_message: decision={result['decision']} "
        f"expires_in_ms={result.get('expires_in_ms')}"
    )
    confirmed = daemon.confirm_action(result["confirmation_token"], approved=True)
    print(f"   confirm(approve) -> decision={confirmed['decision']} status={confirmed['status']}")

    result = daemon.submit_action({"capability": "system.pay", "args": {"amount": 100}})
    print(f"5) L3 pay: decision={result['decision']}")
    denied = daemon.confirm_action(result["confirmation_token"], approved=False)
    print(f"   confirm(deny) -> decision={denied['decision']} reason={denied['reason']}")

    daemon.revoke_consent("notifications.meta")
    print("6) 撤销 notifications.meta 后写入通知:")
    print("   receipt:", daemon.ingest(demo_notification(2)))

    print("7) 审计链校验:", daemon.verify_audit(), "| 条目:", len(daemon.audit_tail(10**6)))
    print("   status:", daemon.status())
    return 0 if daemon.verify_audit() else 1

from __future__ import annotations

from typing import Any

CAPABILITY_RISK: dict[str, str] = {
    "system.read_battery": "L0",
    "system.read_schedule": "L0",
    "system.read_notifications_meta": "L0",
    "system.set_timer": "L1",
    "system.set_alarm": "L1",
    "system.set_volume": "L1",
    "system.open_app": "L1",
    "system.send_message": "L2",
    "system.place_call": "L2",
    "system.share": "L2",
    "system.install_app": "L2",
    "system.pay": "L3",
    "system.delete_data": "L3",
    "system.change_account": "L3",
    "system.change_security": "L3",
    "system.factory_reset": "L3",
}


def risk_for(capability: str) -> str | None:
    return CAPABILITY_RISK.get(capability)


def required_scope(event: dict[str, Any]) -> str | None:
    topic = event["topic"]
    kind = event["kind"]
    payload = event.get("payload") or {}

    if topic == "body.power":
        return "body.power"
    if topic == "body.thermal":
        return "body.thermal"
    if topic == "sense.screen":
        return "screen.foreground" if kind == "foreground_changed" else "screen.state"
    if topic == "sense.notification":
        if any(key in payload for key in ("title", "text", "content")):
            return "notifications.content"
        return "notifications.meta"
    if topic == "sense.location":
        return "location.fine" if payload.get("fine") else "location.coarse"
    if topic == "sense.audio":
        return "microphone"
    if topic == "sense.motion":
        return "motion.activity"
    if topic in ("body.network", "sense.time", "act.result", "life.state", "system.boot"):
        return None
    return "__unknown__"


def decide(risk: str | None, state: str) -> tuple[str, str]:
    if risk not in ("L0", "L1", "L2", "L3"):
        return "deny", "unknown_capability"
    if state == "suspended":
        return "deny", "life_suspended"
    if state in ("reflex", "disconnected") and risk in ("L2", "L3"):
        return "deny", f"life_{state}"
    if risk in ("L0", "L1"):
        return "allow", "policy_allow"
    return "ask", "confirmation_required"

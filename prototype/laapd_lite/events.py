from __future__ import annotations

import time
from typing import Any

from .ids import ulid


def new_event(
    *,
    seq: int,
    source: str,
    topic: str,
    kind: str,
    privacy: str,
    importance: str,
    retention: str,
    payload: dict[str, Any],
    redaction: dict[str, Any] | None = None,
    consent_ref: str | None = None,
    adapter: str = "laapd-lite",
    trace_id: str | None = None,
    ts_unix_ms: int | None = None,
    monotonic_ns: int | None = None,
    event_id: str | None = None,
    device_id: str = "local",
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "schema": "laap.body.event/v0.1",
        "event_id": event_id or ulid(ts_unix_ms),
        "seq": int(seq),
        "ts_unix_ms": int(time.time() * 1000) if ts_unix_ms is None else int(ts_unix_ms),
        "monotonic_ns": time.monotonic_ns() if monotonic_ns is None else int(monotonic_ns),
        "device_id": device_id,
        "source": source,
        "topic": topic,
        "kind": kind,
        "privacy": privacy,
        "importance": importance,
        "retention": retention,
        "payload": payload,
    }
    if redaction is not None:
        event["redaction"] = redaction
    if consent_ref is not None:
        event["consent_ref"] = consent_ref
    if adapter is not None:
        event["adapter"] = adapter
    if trace_id is not None:
        event["trace_id"] = trace_id
    return event

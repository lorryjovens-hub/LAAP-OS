from __future__ import annotations

import copy
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable

from .ids import ulid

PRIVACY_RANK = {"public": 0, "personal": 1, "sensitive": 2, "secret": 3}
IMPORTANCE_LIMITS = {"ambient": 16, "attention": 64, "interrupt": 16}
RETENTION_TTL_MS = {
    "ephemeral": 0,
    "short": 10 * 60 * 1000,
    "session": 60 * 60 * 1000,
    "durable": 24 * 60 * 60 * 1000,
}


@dataclass(frozen=True)
class Subscriber:
    subscriber_id: str
    topics: frozenset[str] | None
    max_privacy: str
    allow_secret: bool
    callback: Callable[[dict[str, Any]], None]


class EventBus:
    def __init__(self, now_ms: Callable[[], int] | None = None) -> None:
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self._lock = threading.RLock()
        self._subs: dict[str, Subscriber] = {}
        self._buffers: dict[str, deque[tuple[int, dict[str, Any]]]] = {
            importance: deque(maxlen=limit)
            for importance, limit in IMPORTANCE_LIMITS.items()
        }
        self._dropped = {importance: 0 for importance in IMPORTANCE_LIMITS}
        self._delivery_errors = 0

    def subscribe(
        self,
        *,
        topics: list[str] | tuple[str, ...] | set[str] | None,
        callback: Callable[[dict[str, Any]], None],
        max_privacy: str = "personal",
        allow_secret: bool = False,
    ) -> Subscriber:
        if max_privacy not in PRIVACY_RANK:
            raise ValueError(f"unknown privacy level: {max_privacy}")
        sub = Subscriber(
            subscriber_id="sub-" + ulid(self._now_ms()),
            topics=frozenset(topics) if topics is not None else None,
            max_privacy=max_privacy,
            allow_secret=bool(allow_secret),
            callback=callback,
        )
        with self._lock:
            self._subs[sub.subscriber_id] = sub
        return sub

    def unsubscribe(self, subscriber_id: str) -> bool:
        with self._lock:
            return self._subs.pop(subscriber_id, None) is not None

    def publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            now = self._now_ms()
            self._prune_locked(now)
            retention = event["retention"]
            ttl = RETENTION_TTL_MS.get(retention, 0)
            if retention != "ephemeral" and ttl > 0:
                importance = event["importance"]
                buffer = self._buffers[importance]
                if len(buffer) == buffer.maxlen:
                    self._dropped[importance] += 1
                buffer.append((now + ttl, event))
            subscribers = list(self._subs.values())

        for sub in subscribers:
            if not self._accepts(sub, event):
                continue
            try:
                sub.callback(event)
            except Exception:
                with self._lock:
                    self._delivery_errors += 1

    def _accepts(self, sub: Subscriber, event: dict[str, Any]) -> bool:
        if sub.topics is not None and event["topic"] not in sub.topics:
            return False
        rank = PRIVACY_RANK[event["privacy"]]
        if rank > PRIVACY_RANK[sub.max_privacy]:
            return False
        if event["privacy"] == "secret" and not sub.allow_secret:
            return False
        return True

    def _prune_locked(self, now: int) -> None:
        for buffer in self._buffers.values():
            while buffer and buffer[0][0] <= now:
                buffer.popleft()

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            self._prune_locked(self._now_ms())
            events = [event for buffer in self._buffers.values() for _, event in buffer]
        events.sort(key=lambda e: (e["ts_unix_ms"], e["seq"]))
        return copy.deepcopy(events[-limit:])

    def stats(self) -> dict[str, Any]:
        with self._lock:
            self._prune_locked(self._now_ms())
            return {
                "subscribers": len(self._subs),
                "buffered": sum(len(b) for b in self._buffers.values()),
                "dropped": dict(self._dropped),
                "delivery_errors": self._delivery_errors,
            }

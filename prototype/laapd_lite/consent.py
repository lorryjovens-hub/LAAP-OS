from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .ids import ulid

DEFAULT_ON_SCOPES = ("body.power", "body.thermal")
MODES = ("once", "session", "standing")


class ConsentStore:
    def __init__(
        self,
        path: str | Path | None = None,
        now_ms: Callable[[], int] | None = None,
    ) -> None:
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self._lock = threading.RLock()
        self._path = Path(path) if path else None
        self._grants: dict[str, dict[str, Any]] = {}
        if self._path and self._path.exists():
            data = json.loads(self._path.read_text(encoding="utf-8") or "{}")
            self._grants = data.get("grants", {})
        else:
            for scope in DEFAULT_ON_SCOPES:
                self._grants[scope] = self._new_grant(scope, "standing", "user", None)
            self._save()

    def _new_grant(
        self,
        scope: str,
        mode: str,
        grantee: str,
        ttl_ms: int | None,
        constraints: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if mode not in MODES:
            raise ValueError(f"unsupported consent mode: {mode}")
        now = self._now_ms()
        return {
            "consent_id": "cons-" + ulid(now),
            "scope": scope,
            "grantee": grantee,
            "mode": mode,
            "granted_at_ms": now,
            "expires_at_ms": (now + int(ttl_ms)) if ttl_ms else None,
            "constraints": constraints or {},
        }

    def grant(
        self,
        scope: str,
        mode: str = "session",
        grantee: str = "laap.core",
        ttl_ms: int | None = None,
        constraints: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            record = self._new_grant(scope, mode, grantee, ttl_ms, constraints)
            self._grants[scope] = record
            self._save()
            return dict(record)

    def get(self, scope: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._grants.get(scope)
            if record is None:
                return None
            expires = record.get("expires_at_ms")
            if expires is not None and self._now_ms() >= expires:
                self._grants.pop(scope, None)
                self._save()
                return None
            return dict(record)

    def is_granted(self, scope: str) -> bool:
        return self.get(scope) is not None

    def consume_once(self, scope: str) -> None:
        with self._lock:
            record = self._grants.get(scope)
            if record and record.get("mode") == "once":
                self._grants.pop(scope, None)
                self._save()

    def revoke(self, scope: str) -> bool:
        with self._lock:
            removed = self._grants.pop(scope, None) is not None
            if removed:
                self._save()
            return removed

    def revoke_all(self) -> int:
        with self._lock:
            count = len(self._grants)
            self._grants.clear()
            self._save()
            return count

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            for scope in list(self._grants):
                self.get(scope)
            return [dict(record) for record in self._grants.values()]

    def _save(self) -> None:
        if not self._path:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"grants": self._grants}
        self._path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

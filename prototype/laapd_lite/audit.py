from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

GENESIS = "0" * 64


def _canonical(entry: dict[str, Any]) -> bytes:
    return json.dumps(
        entry, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")


class AuditLog:
    def __init__(
        self,
        path: str | Path | None = None,
        now_ms: Callable[[], int] | None = None,
    ) -> None:
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self._lock = threading.RLock()
        self._path = Path(path) if path else None
        self._entries: list[dict[str, Any]] = []
        self._last_digest = GENESIS
        if self._path and self._path.exists():
            for line in self._path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                entry = json.loads(line)
                self._entries.append(entry)
                self._last_digest = entry.get("digest", GENESIS)

    def append(self, entry_kind: str, /, **fields: Any) -> dict[str, Any]:
        with self._lock:
            entry: dict[str, Any] = {
                "ts_ms": self._now_ms(),
                "kind": entry_kind,
                **fields,
                "prev_digest": self._last_digest,
            }
            digest = hashlib.sha256(_canonical(entry)).hexdigest()
            entry["digest"] = digest
            self._entries.append(entry)
            self._last_digest = digest
            if self._path:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with self._path.open("a", encoding="utf-8") as handle:
                    handle.write(
                        json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
                    )
            return entry

    def verify(self) -> bool:
        with self._lock:
            prev = GENESIS
            for entry in self._entries:
                copy = dict(entry)
                digest = copy.pop("digest", None)
                if copy.get("prev_digest") != prev:
                    return False
                if digest != hashlib.sha256(_canonical(copy)).hexdigest():
                    return False
                prev = digest
            return True

    def tail(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(entry) for entry in self._entries[-limit:]]

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

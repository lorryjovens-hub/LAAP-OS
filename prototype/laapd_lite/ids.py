from __future__ import annotations

import secrets
import time

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def ulid(ts_ms: int | None = None) -> str:
    ts = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
    head = "".join(CROCKFORD[(ts >> (5 * (9 - i))) & 31] for i in range(10))
    tail = "".join(CROCKFORD[secrets.randbelow(32)] for _ in range(16))
    return head + tail

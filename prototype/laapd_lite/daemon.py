from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Callable

from .audit import AuditLog
from .bus import EventBus
from .consent import ConsentStore
from .events import new_event
from .ids import ulid
from .protocol import ProtocolError, validate_event
from .risk import decide, required_scope, risk_for

STATES = ("active", "reflex", "disconnected", "suspended")
CONFIRM_TTL_MS = 120_000
EXECUTOR_STATUSES = ("succeeded", "failed", "cancelled")


class LaapdLite:
    def __init__(
        self,
        *,
        state: str = "active",
        consent_path: str | Path | None = None,
        audit_path: str | Path | None = None,
        now_ms: Callable[[], int] | None = None,
        device_id: str = "local",
        confirm_ttl_ms: int = CONFIRM_TTL_MS,
    ) -> None:
        if state not in STATES:
            raise ValueError(f"unknown state: {state}")
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self.device_id = device_id
        self._confirm_ttl_ms = confirm_ttl_ms
        self.consent = ConsentStore(consent_path, self._now_ms)
        self.bus = EventBus(self._now_ms)
        self.audit = AuditLog(audit_path, self._now_ms)
        self._lock = threading.RLock()
        self._seq: dict[str, int] = defaultdict(int)
        self._pending: dict[str, dict[str, Any]] = {}
        self._processed: dict[str, dict[str, Any]] = {}
        self._in_flight: dict[str, dict[str, Any]] = {}
        self._executors: dict[str, set[str]] = {}
        self._executor_idle: dict[str, deque[dict[str, Any]]] = {}
        self._executor_pending: dict[str, dict[str, Any]] = {}
        self.effects: list[dict[str, Any]] = []
        self.state = state
        self.audit.append("life_state", previous=None, state=state, reason="boot")

    def _next_seq(self, source: str) -> int:
        self._seq[source] += 1
        return self._seq[source]

    def subscribe(
        self,
        *,
        topics: list[str] | None,
        callback: Callable[[dict[str, Any]], None],
        max_privacy: str = "personal",
        allow_secret: bool = False,
    ):
        return self.bus.subscribe(
            topics=topics,
            callback=callback,
            max_privacy=max_privacy,
            allow_secret=allow_secret,
        )

    def unsubscribe(self, subscriber_id: str) -> bool:
        return self.bus.unsubscribe(subscriber_id)

    def ingest(self, event: dict[str, Any]) -> dict[str, Any]:
        try:
            validate_event(event)
        except ProtocolError as exc:
            self.audit.append("event_rejected", reason="invalid_event", detail=str(exc))
            return {"accepted": False, "reason": f"invalid_event: {exc}"}

        event_id = event["event_id"]
        if self.state == "suspended":
            self.audit.append(
                "event_dropped",
                event_id=event_id,
                topic=event["topic"],
                event_kind=event["kind"],
                reason="life_suspended",
            )
            return {"accepted": False, "event_id": event_id, "reason": "life_suspended"}

        scope = required_scope(event)
        grant = self.consent.get(scope) if scope else None
        if scope and grant is None:
            self.audit.append(
                "event_dropped",
                event_id=event_id,
                topic=event["topic"],
                event_kind=event["kind"],
                reason=f"consent_missing:{scope}",
            )
            return {
                "accepted": False,
                "event_id": event_id,
                "reason": f"consent_missing:{scope}",
            }

        self.bus.publish(event)
        if scope:
            self.consent.consume_once(scope)
        self.audit.append(
            "event_ingested",
            event_id=event_id,
            topic=event["topic"],
            event_kind=event["kind"],
            privacy=event["privacy"],
            importance=event["importance"],
            consent_ref=(grant or {}).get("consent_id") or event.get("consent_ref"),
        )
        return {"accepted": True, "event_id": event_id}

    def submit_action(self, request: dict[str, Any]) -> dict[str, Any]:
        action_id = str(request.get("action_id") or ("act-" + ulid(self._now_ms())))
        capability = str(request.get("capability") or "")
        args = request.get("args") or {}
        actor = str(request.get("actor") or "laap.core")
        trace_id = request.get("trace_id")
        consent_ref = request.get("consent_ref")

        if not capability:
            return {"decision": "deny", "action_id": action_id, "reason": "missing_capability"}
        if not isinstance(args, dict):
            return {"decision": "deny", "action_id": action_id, "reason": "invalid_args"}

        with self._lock:
            cached = self._processed.get(action_id)
            if cached is not None:
                replay = dict(cached)
                replay["idempotent_replay"] = True
                return replay
            in_flight = self._in_flight.get(action_id)
            if in_flight is not None:
                replay = dict(in_flight)
                replay["idempotent_replay"] = True
                return replay

            risk = risk_for(capability)
            decision, reason = decide(risk, self.state)
            self.audit.append(
                "action_decision",
                action_id=action_id,
                capability=capability,
                risk=risk,
                decision=decision,
                reason=reason,
                actor=actor,
                trace_id=trace_id,
                consent_ref=consent_ref,
            )

            if decision == "deny":
                return {
                    "decision": "deny",
                    "action_id": action_id,
                    "capability": capability,
                    "risk": risk,
                    "reason": reason,
                }

            if decision == "ask":
                token = secrets.token_urlsafe(18)
                self._pending[token] = {
                    "action_id": action_id,
                    "capability": capability,
                    "risk": risk,
                    "args": args,
                    "actor": actor,
                    "trace_id": trace_id,
                    "consent_ref": consent_ref,
                    "expires_at_ms": self._now_ms() + self._confirm_ttl_ms,
                }
                return {
                    "decision": "ask",
                    "action_id": action_id,
                    "capability": capability,
                    "risk": risk,
                    "reason": reason,
                    "confirmation_token": token,
                    "expires_in_ms": self._confirm_ttl_ms,
                }

            return self._execute(
                action_id=action_id,
                capability=capability,
                risk=risk,
                args=args,
                trace_id=trace_id,
                consent_ref=consent_ref,
                approved_by=None,
            )

    def confirm_action(
        self, token: str, approved: bool, actor: str = "user"
    ) -> dict[str, Any]:
        with self._lock:
            pending = self._pending.pop(token, None)
            if pending is None:
                self.audit.append("confirmation_invalid", actor=actor)
                return {"decision": "deny", "reason": "unknown_or_used_token"}
            if self._now_ms() > pending["expires_at_ms"]:
                self.audit.append(
                    "confirmation_expired", action_id=pending["action_id"], actor=actor
                )
                return {
                    "decision": "deny",
                    "action_id": pending["action_id"],
                    "reason": "confirmation_expired",
                }
            if not approved:
                self.audit.append(
                    "confirmation_denied", action_id=pending["action_id"], actor=actor
                )
                return {
                    "decision": "deny",
                    "action_id": pending["action_id"],
                    "reason": "user_denied",
                }
            self.audit.append(
                "confirmation_approved", action_id=pending["action_id"], actor=actor
            )
            return self._execute(
                action_id=pending["action_id"],
                capability=pending["capability"],
                risk=pending["risk"],
                args=pending["args"],
                trace_id=pending["trace_id"],
                consent_ref=pending["consent_ref"],
                approved_by=actor,
            )

    def _pick_executor(self, capability: str) -> str | None:
        for executor_id, caps in self._executors.items():
            if capability in caps or "*" in caps:
                return executor_id
        return None

    def _execute(
        self,
        *,
        action_id: str,
        capability: str,
        risk: str | None,
        args: dict[str, Any],
        trace_id: str | None,
        consent_ref: str | None,
        approved_by: str | None,
    ) -> dict[str, Any]:
        executor_id = self._pick_executor(capability)
        if executor_id is None:
            return self._finish(
                action_id=action_id,
                capability=capability,
                risk=risk,
                args=args,
                status="succeeded",
                evidence=f"simulated:{capability}",
                approved_by=approved_by,
                trace_id=trace_id,
                consent_ref=consent_ref,
                executor_id=None,
            )

        dispatch = {
            "action_id": action_id,
            "capability": capability,
            "risk": risk,
            "args": args,
            "trace_id": trace_id,
            "consent_ref": consent_ref,
            "approved_by": approved_by,
            "executor_id": executor_id,
        }
        self._executor_pending[action_id] = dispatch
        self._executor_idle[executor_id].append(dispatch)
        interim = {
            "decision": "allow",
            "action_id": action_id,
            "capability": capability,
            "risk": risk,
            "status": "dispatched",
            "executor_id": executor_id,
        }
        self._in_flight[action_id] = interim
        self.audit.append(
            "action_dispatched",
            action_id=action_id,
            capability=capability,
            risk=risk,
            executor_id=executor_id,
            approved_by=approved_by,
            trace_id=trace_id,
        )
        return dict(interim)

    def _finish(
        self,
        *,
        action_id: str,
        capability: str,
        risk: str | None,
        args: dict[str, Any],
        status: str,
        approved_by: str | None,
        trace_id: str | None,
        consent_ref: str | None,
        executor_id: str | None,
        evidence: str | None = None,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        self.effects.append(
            {
                "action_id": action_id,
                "capability": capability,
                "risk": risk,
                "args": args,
                "status": status,
                "approved_by": approved_by,
                "executor_id": executor_id,
            }
        )
        payload: dict[str, Any] = {
            "action_id": action_id,
            "capability": capability,
            "risk": risk,
            "status": status,
        }
        if evidence is not None:
            payload["evidence"] = evidence
        if error_code is not None:
            payload["error_code"] = error_code
        if consent_ref is not None:
            payload["consent_ref"] = consent_ref

        event = new_event(
            seq=self._next_seq("laapd.arbiter"),
            source="laapd.arbiter",
            topic="act.result",
            kind="action_completed",
            privacy="personal",
            importance="attention",
            retention="session",
            payload=payload,
            consent_ref=consent_ref,
            trace_id=trace_id,
            ts_unix_ms=self._now_ms(),
            device_id=self.device_id,
        )
        self.bus.publish(event)
        self.audit.append(
            "action_result",
            action_id=action_id,
            capability=capability,
            risk=risk,
            status=status,
            approved_by=approved_by,
            trace_id=trace_id,
            executor_id=executor_id,
        )

        detail: dict[str, Any] = {}
        if evidence is not None:
            detail["evidence"] = evidence
        if error_code is not None:
            detail["error_code"] = error_code
        result = {
            "decision": "allow",
            "action_id": action_id,
            "capability": capability,
            "risk": risk,
            "status": status,
            "result": detail,
        }
        self._processed[action_id] = result
        self._in_flight.pop(action_id, None)
        self._executor_pending.pop(action_id, None)
        return dict(result)

    def register_executor(self, capabilities: list[str]) -> dict[str, Any]:
        with self._lock:
            executor_id = "ex-" + ulid(self._now_ms())
            caps = {str(c) for c in capabilities if isinstance(c, str) and c}
            self._executors[executor_id] = caps
            self._executor_idle[executor_id] = deque()
            self.audit.append(
                "executor_registered",
                executor_id=executor_id,
                capability_count=len(caps),
            )
            return {"executor_id": executor_id, "capabilities": sorted(caps)}

    def unregister_executor(self, executor_id: str) -> bool:
        with self._lock:
            if executor_id not in self._executors:
                return False
            self._executors.pop(executor_id, None)
            self._executor_idle.pop(executor_id, None)
            for action_id, pending in list(self._executor_pending.items()):
                if pending["executor_id"] != executor_id:
                    continue
                self._finish(
                    action_id=action_id,
                    capability=pending["capability"],
                    risk=pending["risk"],
                    args=pending["args"],
                    status="failed",
                    evidence=None,
                    error_code="executor_disconnected",
                    approved_by=pending["approved_by"],
                    trace_id=pending["trace_id"],
                    consent_ref=pending["consent_ref"],
                    executor_id=executor_id,
                )
            self.audit.append("executor_unregistered", executor_id=executor_id)
            return True

    def executor_next(self, executor_id: str) -> dict[str, Any] | None:
        with self._lock:
            queue = self._executor_idle.get(executor_id)
            if not queue:
                return None
            dispatch = queue.popleft()
            return {
                "action_id": dispatch["action_id"],
                "capability": dispatch["capability"],
                "risk": dispatch["risk"],
                "args": dict(dispatch["args"]),
                "trace_id": dispatch["trace_id"],
                "approved_by": dispatch["approved_by"],
            }

    def executor_result(
        self,
        executor_id: str,
        action_id: str,
        status: str,
        evidence: str | None = None,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            pending = self._executor_pending.get(action_id)
            if pending is None:
                return {"ok": False, "error": "unknown_action"}
            if pending["executor_id"] != executor_id:
                return {"ok": False, "error": "executor_mismatch"}
            if status not in EXECUTOR_STATUSES:
                return {"ok": False, "error": "invalid_status"}
            return self._finish(
                action_id=action_id,
                capability=pending["capability"],
                risk=pending["risk"],
                args=pending["args"],
                status=status,
                evidence=evidence,
                error_code=error_code,
                approved_by=pending["approved_by"],
                trace_id=pending["trace_id"],
                consent_ref=pending["consent_ref"],
                executor_id=executor_id,
            )

    def grant_consent(
        self,
        scope: str,
        mode: str = "session",
        ttl_ms: int | None = None,
        grantee: str = "laap.core",
    ) -> dict[str, Any]:
        record = self.consent.grant(scope, mode=mode, grantee=grantee, ttl_ms=ttl_ms)
        self.audit.append(
            "consent_granted",
            scope=scope,
            mode=mode,
            consent_id=record["consent_id"],
        )
        return record

    def revoke_consent(self, scope: str) -> bool:
        removed = self.consent.revoke(scope)
        self.audit.append("consent_revoked", scope=scope, removed=removed)
        return removed

    def set_state(self, state: str, reason: str = "") -> dict[str, Any]:
        if state not in STATES:
            raise ValueError(f"unknown state: {state}")
        with self._lock:
            previous = self.state
            self.state = state
            cancelled = 0
            if state == "suspended":
                cancelled = len(self._pending)
                self._pending.clear()
            self.audit.append(
                "life_state",
                previous=previous,
                state=state,
                reason=reason,
                cancelled_confirmations=cancelled,
            )
            event = new_event(
                seq=self._next_seq("laapd.life"),
                source="laapd.life",
                topic="life.state",
                kind="state_changed",
                privacy="public",
                importance="attention",
                retention="short",
                payload={"state": state, "reason": reason or ""},
                ts_unix_ms=self._now_ms(),
                device_id=self.device_id,
            )
            self.bus.publish(event)
        return {"state": state, "previous": previous, "cancelled_confirmations": cancelled}

    def audit_tail(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.audit.tail(limit)

    def verify_audit(self) -> bool:
        return self.audit.verify()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self.state,
                "audit_entries": len(self.audit),
                "audit_valid": self.audit.verify(),
                "pending_confirmations": len(self._pending),
                "effects": len(self.effects),
                "executors": len(self._executors),
                "queued_actions": sum(len(q) for q in self._executor_idle.values()),
                "bus": self.bus.stats(),
            }

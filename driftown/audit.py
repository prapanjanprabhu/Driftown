"""Step 3: check the identity behind a write, using the Kubernetes audit log.

managedFields names a *manager*, but a client can set that name to anything
(``kubectl --field-manager=...``). The audit log records the authenticated
``user.username`` that the API server itself saw, so it cannot be set by the
client. DriftOwn compares that identity with the one expected for the manager.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from driftown.shell import run

WRITE_VERBS = {"create", "update", "patch", "delete"}


@dataclass(frozen=True)
class AuditEvent:
    audit_id: str
    time: datetime
    verb: str
    user: str
    user_agent: str
    resource: str
    namespace: str
    name: str
    subresource: str | None
    code: int
    request: dict | None = None     # request body, when the policy logs it
    impersonated: str | None = None  # set when the caller used `--as`; `user` is still the real caller

    def short(self) -> str:
        sub = f"/{self.subresource}" if self.subresource else ""
        who = f"{self.user} (impersonating {self.impersonated})" if self.impersonated else self.user
        return f"{self.verb} {self.resource}{sub} by {who}"


def parse_time(text: str) -> datetime:
    """Parse the RFC 3339 times used by Kubernetes (with or without fractions)."""
    text = text.strip().replace("Z", "+00:00")
    if "." in text:
        head, rest = text.split(".", 1)
        frac, tz = rest[:-6], rest[-6:]
        if "+" not in tz and "-" not in tz:  # no zone suffix
            frac, tz = rest, "+00:00"
        text = f"{head}.{frac[:6].ljust(6, '0')}{tz}"
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_lines(lines: Iterable[str]) -> list[AuditEvent]:
    """Read audit events from JSON lines. Other lines (log noise) are skipped."""
    events: dict[str, AuditEvent] = {}
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("kind") != "Event" or e.get("stage") != "ResponseComplete":
            continue
        ref = e.get("objectRef") or {}
        status = e.get("responseStatus") or {}
        try:
            ev = AuditEvent(
                audit_id=e.get("auditID", ""),
                time=parse_time(e.get("stageTimestamp") or e["requestReceivedTimestamp"]),
                verb=e.get("verb", ""),
                user=(e.get("user") or {}).get("username", ""),
                user_agent=e.get("userAgent", ""),
                resource=ref.get("resource", ""),
                namespace=ref.get("namespace", "") or "",
                name=ref.get("name", "") or "",
                subresource=ref.get("subresource") or None,
                code=int(status.get("code", 0)),
                request=e.get("requestObject"),
                impersonated=(e.get("impersonatedUser") or {}).get("username"),
            )
        except (KeyError, ValueError):
            continue
        events[ev.audit_id or f"{ev.time}-{ev.name}-{ev.verb}"] = ev
    return sorted(events.values(), key=lambda x: x.time)


def load_file(path: str) -> list[AuditEvent]:
    with open(path, encoding="utf-8", errors="replace") as fh:
        return parse_lines(fh)


def load_cluster(context: str | None = None) -> list[AuditEvent]:
    """Read audit events from the kube-apiserver pod log (policy sends them to stdout).

    The log of the current container is not enough on its own: after an
    apiserver restart, older events are only in the previous container's log.
    """
    base = ["kubectl"] + (["--context", context] if context else [])
    cmd = base + ["logs", "-n", "kube-system", "-l", "component=kube-apiserver", "--tail=-1"]
    text = run(cmd, check=False)
    text += "\n" + run(cmd + ["--previous"], check=False)
    return parse_lines(text.splitlines())


def find_write(events: list[AuditEvent], resource: str, namespace: str, name: str,
               subresource: str | None, near: str | None = None,
               window: float = 15.0) -> AuditEvent | None:
    """Find the successful write on one object and subresource.

    With ``near`` (the managedFields time) the closest event within ``window``
    seconds is chosen. Without it, which happens for some entries, the newest
    write is used: managedFields always shows the latest writer, so the newest
    write on the same subresource is the one that set the field.
    """
    cands = [e for e in events
             if e.verb in WRITE_VERBS and 200 <= e.code < 300
             and e.resource == resource and e.name == name
             and e.namespace == namespace and e.subresource == subresource]
    if not cands:
        return None
    if near:
        t = parse_time(near)
        best = min(cands, key=lambda e: abs((e.time - t).total_seconds()))
        return best if abs((best.time - t).total_seconds()) <= window else None
    return cands[-1]


def writes_since(events: list[AuditEvent], resource: str, since: datetime | None = None) -> list[AuditEvent]:
    """All successful writes on a resource type, oldest first (used by the guard sweep)."""
    return [e for e in events
            if e.verb in WRITE_VERBS and 200 <= e.code < 300 and e.resource == resource
            and (since is None or e.time > since)]

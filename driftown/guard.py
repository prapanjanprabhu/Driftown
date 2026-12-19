"""Step 6: guard the approved rules.

``ignore_changes`` hides a field from Terraform, so after a rule is approved a
plan can no longer see who changes that field. The guard keeps watching. It
checks two things for every instance the rule hides:

1. *Foreign write.* The audit log has a write to the guarded field from an
   identity that is not the approved one (and is not Terraform).
2. *Owner changed.* The live field is now owned by a manager other than the
   approved one, even if no audit record is available.

A rule ignores the controller, not the field.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from driftown import audit, owner_finder, paths
from driftown.approved import Approved
from driftown.audit import AuditEvent
from driftown.rules import Candidate


@dataclass
class Alert:
    kind: str           # foreign-write | owner-changed
    rule: str
    object: str         # namespace/name
    field: str
    who: str
    when: str
    detail: str
    audit_id: str = ""

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def body_touches(body: Any, tokens: list[str]) -> bool:
    """Does a request body set the field? List items are treated as touched once reached."""
    cur = body
    for tok in tokens:
        if not isinstance(cur, dict):
            return isinstance(cur, list)
        if tok.startswith("k:"):
            return True
        key = tok[2:]
        if key not in cur:
            return False
        cur = cur[key]
    return True


def sweep(cands: list[Candidate], events: list[AuditEvent], approved: Approved,
          seen: set[str], instances: dict[str, list[tuple[str, str]]]) -> list[Alert]:
    """Look through the audit log for writes to a guarded field by someone else."""
    alerts: list[Alert] = []
    for c in cands:
        group, resource = paths.kind_info(c.kind)
        tokens = paths.parse_readable(c.field)
        guarded = set(instances.get(c.id, []))
        for ev in audit.writes_since(events, resource):
            if ev.audit_id in seen or (ev.namespace, ev.name) not in guarded:
                continue
            if approved.is_terraform_agent(ev.user_agent) or ev.user in c.identities:
                continue
            if ev.subresource:
                touched = ev.subresource == c.subresource
            elif ev.verb == "delete":
                touched = True
            else:  # no body logged: cannot tell, the owner check covers it
                touched = ev.request is not None and body_touches(ev.request, tokens)
            if not touched:
                continue
            alerts.append(Alert(
                "foreign-write", c.id, f"{ev.namespace}/{ev.name}", c.field, ev.user,
                ev.time.isoformat(),
                f"{ev.short()} (agent {ev.user_agent.split(' ')[0]}); approved identity is {', '.join(c.identities)}",
                ev.audit_id))
    return alerts


def check_owners(cands: list[Candidate], approved: Approved,
                 instances: dict[str, list[tuple[str, str]]],
                 fetch: Callable[[str, str, str], dict | None]) -> list[Alert]:
    """Look at the live objects: is the guarded field still owned by the approved manager?"""
    alerts: list[Alert] = []
    for c in cands:
        tokens = paths.parse_readable(c.field)
        for ns, name in instances.get(c.id, []):
            obj = fetch(c.kind, ns, name)
            if obj is None:
                continue
            for o in owner_finder.find_owners(obj, tokens):
                if approved.is_terraform(o):
                    continue
                if o.manager == c.manager and (o.subresource or None) == (c.subresource or None):
                    continue
                alerts.append(Alert(
                    "owner-changed", c.id, f"{ns}/{name}", c.field, o.manager, o.time or "",
                    f"field is owned by {o.label()}; approved owner is {c.manager}"
                    + (f"/{c.subresource}" if c.subresource else "")))
    return alerts


class GuardState:
    """Audit IDs already reported, so a write is alerted once."""

    def __init__(self, directory: str | Path = ".driftown", keep: int = 2000):
        self.path = Path(directory) / "guard.json"
        self.keep = keep
        self.seen: list[str] = []
        if self.path.exists():
            self.seen = json.loads(self.path.read_text(encoding="utf-8")).get("seen", [])

    def add(self, ids: list[str]) -> None:
        self.seen = (self.seen + ids)[-self.keep:]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"seen": self.seen}), encoding="utf-8")


def block_instances(tf_dir: str | None, cands: list[Candidate], store_fallback: bool = False) -> dict[str, list[tuple[str, str]]]:
    """Which objects a rule hides: every instance of its resource block in the Terraform state.

    ``ignore_changes`` is static, so it hides the field on every instance of a ``for_each``
    block, including ones that never drifted. Without a Terraform directory the instances
    seen drifting are used instead (``store_fallback``).
    """
    out: dict[str, list[tuple[str, str]]] = {}
    state = None
    if tf_dir:
        from driftown.shell import run_json
        state = run_json(["terraform", f"-chdir={tf_dir}", "show", "-json"])

    def walk(mod: dict):
        yield from mod.get("resources", [])
        for child in mod.get("child_modules", []):
            yield from walk(child)

    for c in cands:
        found: list[tuple[str, str]] = []
        if state:
            for r in walk(state.get("values", {}).get("root_module", {})):
                if r["address"].startswith(c.block + "[") or r["address"] == c.block:
                    meta = (r["values"].get("metadata") or [{}])[0]
                    found.append((meta.get("namespace") or "", meta.get("name") or ""))
        elif store_fallback:
            for addr in c.instances:
                name = addr.split('["')[-1].rstrip('"]')
                found += [(ns, name) for ns in c.namespaces]
        out[c.id] = found
    return out

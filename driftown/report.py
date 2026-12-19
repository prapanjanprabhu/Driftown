"""Print scan results as text or JSON. Output is plain ASCII so it works on any console."""
from __future__ import annotations

import json
from collections import Counter

from driftown.classifier import EXPECTED, REAL, REVIEW, Finding
from driftown.guard import Alert
from driftown.severity import ORDER

LABEL = {EXPECTED: "expected", REAL: "REAL DRIFT", REVIEW: "needs review"}


def summary(findings: list[Finding]) -> dict:
    c = Counter(f.verdict for f in findings)
    return {"total": len(findings), "expected": c[EXPECTED], "real": c[REAL], "needs_review": c[REVIEW]}


def text(findings: list[Finding], timing: float | None = None) -> str:
    if not findings:
        return "No drift found."
    order = {REAL: 0, REVIEW: 1, EXPECTED: 2}
    rows = sorted(findings, key=lambda f: (order[f.verdict], -ORDER[f.severity], f.item.address, f.item.field))
    out = []
    for f in rows:
        where = f"{f.item.namespace}/{f.item.name}" if f.item.namespace else f.item.name
        out.append(f"[{LABEL[f.verdict]:<12}] {f.severity:<8} {f.item.kind} {where}  {f.item.field}")
        out.append(f"{'':16}{f.reason}")
    s = summary(findings)
    tail = f"{s['total']} drifted field(s): {s['real']} real, {s['needs_review']} need review, {s['expected']} expected"
    if timing is not None:
        tail += f"  ({timing:.1f}s)"
    return "\n".join(out + ["", tail])


def as_json(findings: list[Finding], timing: float | None = None) -> str:
    data = {"summary": summary(findings), "findings": [f.to_dict() for f in findings]}
    if timing is not None:
        data["seconds"] = round(timing, 2)
    return json.dumps(data, indent=2)


def alerts_text(alerts: list[Alert]) -> str:
    if not alerts:
        return "Guard: no foreign writes and no owner changes on guarded fields."
    out = []
    for a in alerts:
        out.append(f"[GUARD {a.kind}] {a.object}  {a.field}  by {a.who}")
        out.append(f"{'':8}{a.detail}")
    out.append("")
    out.append(f"{len(alerts)} guard alert(s)")
    return "\n".join(out)

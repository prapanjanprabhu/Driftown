"""Step 5: propose ``ignore_changes`` rules. A human approves them; DriftOwn never applies them.

A candidate is one Terraform resource block plus one field, for example
``kubernetes_deployment_v1.app`` and ``spec[0].replicas``. Each ``scan`` run
that classifies a field as EXPECTED adds 1 to the candidate's streak. A run
that classifies the same block and field as anything else resets it to 0. A
run with no drift on the field leaves the streak as it is. At ``k`` (default 3)
the candidate becomes a proposal.

``lifecycle { ignore_changes }`` is static: it applies to every instance of a
``for_each`` block, not only to the instance that was seen. The proposal says
so, and the guard keeps watching all instances.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from driftown.classifier import EXPECTED, Finding

DEFAULT_K = 3
STATE_DIR = Path(".driftown")


def block_of(address: str) -> str:
    """``kubernetes_deployment_v1.app["web-01"]`` -> ``kubernetes_deployment_v1.app``"""
    return re.sub(r"\[[^\]]*\]$", "", address)


def candidate_id(address: str, tf_field: str) -> str:
    return f"{block_of(address)}::{tf_field}"


@dataclass
class Candidate:
    id: str
    block: str
    tf_field: str               # spec[0].replicas
    field: str                  # .spec.replicas
    kind: str
    manager: str
    subresource: str | None
    identities: list[str]
    namespaces: list[str] = field(default_factory=list)
    instances: list[str] = field(default_factory=list)
    streak: int = 0
    status: str = "watching"    # watching | proposed | approved | rejected
    rule_id: str = ""

    def hcl(self) -> str:
        return (f"# in resource \"{self.block.split('.')[0]}\" \"{self.block.split('.', 1)[1]}\"\n"
                f"lifecycle {{\n  ignore_changes = [{self.tf_field}]\n}}")


class RuleStore:
    """Small JSON file in ``.driftown/rules.json``."""

    def __init__(self, directory: str | Path = STATE_DIR):
        self.path = Path(directory) / "rules.json"
        self.candidates: dict[str, Candidate] = {}
        if self.path.exists():
            for raw in json.loads(self.path.read_text(encoding="utf-8")).get("candidates", []):
                c = Candidate(**raw)
                self.candidates[c.id] = c

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"candidates": [asdict(c) for c in self.candidates.values()]}
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def record_run(self, findings: list[Finding], k: int = DEFAULT_K) -> list[Candidate]:
        """Update streaks from one scan run. Returns the candidates that became proposals now."""
        expected: dict[str, list[Finding]] = {}
        other: set[str] = set()
        for f in findings:
            if f.item.deleted or not f.item.tokens:
                continue
            cid = candidate_id(f.item.address, f.item.tf_field)
            if f.verdict == EXPECTED and f.rule is not None:
                expected.setdefault(cid, []).append(f)
            else:
                other.add(cid)

        for cid in other:
            c = self.candidates.get(cid)
            if c and c.status in ("watching", "proposed"):
                c.streak = 0
                c.status = "watching"

        new: list[Candidate] = []
        for cid, group in expected.items():
            if cid in other:
                continue  # one instance was not expected: do not count this run
            f = group[0]
            c = self.candidates.get(cid)
            if c is None:
                owner = f.owners[-1] if f.owners else None
                c = Candidate(
                    id=cid, block=block_of(f.item.address), tf_field=f.item.tf_field, field=f.item.field,
                    kind=f.item.kind, manager=owner.manager if owner else "",
                    subresource=owner.subresource if owner else None,
                    identities=list(f.rule.identities), rule_id=f.rule.id)
                self.candidates[cid] = c
            for g in group:
                if g.item.namespace not in c.namespaces:
                    c.namespaces.append(g.item.namespace)
                if g.item.address not in c.instances:
                    c.instances.append(g.item.address)
            if c.status in ("approved", "rejected"):
                continue
            c.streak += 1
            if c.streak >= k and c.status != "proposed":
                c.status = "proposed"
                new.append(c)
        self.save()
        return new

    def by_status(self, *statuses: str) -> list[Candidate]:
        return [c for c in self.candidates.values() if c.status in statuses]

    def decide(self, cid: str, approve: bool) -> Candidate:
        c = self.candidates.get(cid)
        if c is None:
            raise KeyError(f"no such rule: {cid}")
        if approve and c.status != "proposed":
            raise ValueError(f"{cid} is {c.status}; only a proposed rule can be approved")
        c.status = "approved" if approve else "rejected"
        self.save()
        return c

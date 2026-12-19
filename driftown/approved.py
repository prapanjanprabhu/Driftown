"""Approved owners: the list of controllers that may change a field."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from driftown import paths
from driftown.drift_reader import DriftItem
from driftown.owner_finder import Owner

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "approved-owners.yaml"


@dataclass(frozen=True)
class ApprovedOwner:
    id: str
    kind: str
    field: str
    manager: str
    subresource: str | None
    identities: tuple[str, ...]
    verified: bool = False
    note: str = ""

    @property
    def tokens(self) -> list[str]:
        return paths.parse_readable(self.field)

    def covers(self, item: DriftItem) -> bool:
        """Does this rule's field equal the drifted field or one of its parents?"""
        t = self.tokens
        return item.kind == self.kind and item.tokens[:len(t)] == t and len(item.tokens) >= len(t)

    def matches(self, item: DriftItem, owner: Owner) -> bool:
        return (self.covers(item) and owner.manager == self.manager
                and (owner.subresource or None) == (self.subresource or None))


@dataclass
class Approved:
    owners: list[ApprovedOwner] = field(default_factory=list)
    terraform_managers: tuple[str, ...] = ("HashiCorp",)
    terraform_user_agents: tuple[str, ...] = ("HashiCorp/",)

    def match(self, item: DriftItem, owner: Owner) -> ApprovedOwner | None:
        for rule in self.owners:
            if rule.matches(item, owner):
                return rule
        return None

    def is_terraform(self, owner: Owner) -> bool:
        return owner.manager in self.terraform_managers

    def is_terraform_agent(self, user_agent: str) -> bool:
        return any(user_agent.startswith(p) for p in self.terraform_user_agents)


def load(path: str | Path | None = None) -> Approved:
    data = yaml.safe_load(Path(path or DEFAULT_PATH).read_text(encoding="utf-8")) or {}
    owners = []
    for o in data.get("owners", []):
        owners.append(ApprovedOwner(
            id=o["id"], kind=o["kind"], field=o["field"], manager=o["manager"],
            subresource=o.get("subresource"), identities=tuple(o.get("identities", [])),
            verified=bool(o.get("verified", False)), note=o.get("note", ""),
        ))
    return Approved(owners, tuple(data.get("terraform_managers", ["HashiCorp"])),
                    tuple(data.get("terraform_user_agents", ["HashiCorp/"])))

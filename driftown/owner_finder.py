"""Step 2: find who owns a drifted field.

Kubernetes records field ownership in ``metadata.managedFields`` (server-side
apply). Each entry names a *manager*, the operation, an optional subresource
and the set of fields (``fieldsV1``) that manager owns. This module walks that
tree and returns every entry that owns the drifted field.

The manager name is only a label chosen by the client, so it is not proof of
who wrote the field. Step 3 (``audit.py``) checks it.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from driftown.drift_reader import DriftItem
from driftown.shell import run_json


@dataclass(frozen=True)
class Owner:
    manager: str
    operation: str
    subresource: str | None
    time: str | None        # missing on some entries (for example the scale subresource)
    api_version: str = ""

    def label(self) -> str:
        sub = f"/{self.subresource}" if self.subresource else ""
        return f"{self.manager} ({self.operation}{sub})"


def fetch_object(item: DriftItem, context: str | None = None) -> dict | None:
    """Read the live object with its managedFields. Returns None if it is gone."""
    resource = f"{item.resource}.{item.group}" if item.group else item.resource
    cmd = ["kubectl"]
    if context:
        cmd += ["--context", context]
    cmd += ["get", resource, item.name, "-o", "json", "--show-managed-fields"]
    if item.namespace:
        cmd += ["-n", item.namespace]
    try:
        return run_json(cmd)
    except Exception as err:  # noqa: BLE001 - kubectl reports NotFound on stderr
        if "NotFound" in str(err) or "not found" in str(err):
            return None
        raise


def _same_key(a: str, b: str) -> bool:
    """Compare two ``k:{...}`` tokens ignoring key order and spacing."""
    try:
        return json.loads(a[2:]) == json.loads(b[2:])
    except ValueError:
        return a == b


def _child(node: dict, token: str) -> Any:
    if token in node:
        return node[token]
    if token.startswith("k:"):
        for k, v in node.items():
            if k.startswith("k:") and _same_key(k, token):
                return v
    return None


def owns(fields: dict, tokens: list[str]) -> bool:
    """True if ``fields`` (a FieldsV1 tree) contains the path ``tokens``.

    A leaf (``{}``) met before the path ends means the manager owns an
    ancestor as one atomic value, so it owns the field too.
    """
    node: Any = fields
    for tok in tokens:
        if not isinstance(node, dict) or not node:
            return bool(tokens) and node == {}
        node = _child(node, tok)
        if node is None:
            return False
    return True


def find_owners(obj: dict, tokens: list[str]) -> list[Owner]:
    """Every managedFields entry that owns the field, in the order Kubernetes stores them."""
    if not tokens:
        return []
    found = []
    for entry in (obj.get("metadata", {}) or {}).get("managedFields", []) or []:
        fields = entry.get("fieldsV1")
        if fields and owns(fields, tokens):
            found.append(Owner(
                manager=entry.get("manager", ""),
                operation=entry.get("operation", ""),
                subresource=entry.get("subresource"),
                time=entry.get("time"),
                api_version=entry.get("apiVersion", ""),
            ))
    return found

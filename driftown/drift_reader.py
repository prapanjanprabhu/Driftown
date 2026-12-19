"""Step 1: read the drift that Terraform reports.

DriftOwn runs ``terraform plan -refresh-only``, reads the JSON plan and turns
every entry of ``resource_drift`` into one item per changed field.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from typing import Any

from driftown import paths
from driftown.shell import run


@dataclass
class DriftItem:
    address: str            # kubernetes_deployment_v1.app["web-01"]
    resource_type: str      # kubernetes_deployment_v1
    group: str              # apps
    kind: str               # Deployment
    resource: str           # deployments
    namespace: str
    name: str
    tf_path: list[Any]      # ['spec', 0, 'replicas']
    tokens: list[str]       # ['f:spec', 'f:replicas']
    before: Any = None
    after: Any = None
    deleted: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def tf_field(self) -> str:
        return paths.tf_path_str(self.tf_path)

    @property
    def field(self) -> str:
        return "(object deleted)" if self.deleted else paths.readable(self.tokens)

    @property
    def object_key(self) -> tuple[str, str, str, str]:
        return (self.group, self.resource, self.namespace, self.name)


def run_plan(tf_dir: str, extra_args: list[str] | None = None) -> dict:
    """Run a refresh-only plan and return Terraform's JSON plan."""
    fd, plan_file = tempfile.mkstemp(suffix=".tfplan")
    os.close(fd)
    try:
        run(["terraform", f"-chdir={tf_dir}", "plan", "-refresh-only", "-input=false", "-no-color",
             f"-out={plan_file}", *(extra_args or [])])
        return json.loads(run(["terraform", f"-chdir={tf_dir}", "show", "-json", plan_file]))
    finally:
        os.remove(plan_file)


def _empty(v: Any) -> bool:
    return v is None or v == [] or v == {} or v == ""


def diff(before: Any, after: Any, path: list[Any] | None = None, hint: str | None = None) -> list[tuple[list[Any], Any, Any, str]]:
    """List the changed leaves as (path, before, after, side).

    ``side`` says which object the path's list indexes refer to: ``after``,
    or ``before`` for an item that was removed.
    """
    path = path or []
    out: list[tuple[list[Any], Any, Any, str]] = []
    if before == after or (_empty(before) and _empty(after)):
        return out
    if isinstance(before, dict) and isinstance(after, dict):
        for k in sorted(set(before) | set(after), key=str):
            out += diff(before.get(k), after.get(k), path + [k], k)
    elif isinstance(before, list) and isinstance(after, list):
        keys = paths.LIST_BLOCKS.get(hint or "", (None, ()))[1]
        if keys and all(isinstance(x, dict) for x in before + after):
            def mk(x: dict) -> str:
                return json.dumps(paths.merge_key(x, keys), sort_keys=True)
            bmap = {mk(x): (i, x) for i, x in enumerate(before)}
            amap = {mk(x): (i, x) for i, x in enumerate(after)}
            for k in list(amap) + [k for k in bmap if k not in amap]:
                b, a = bmap.get(k), amap.get(k)
                if b and a:
                    out += diff(b[1], a[1], path + [a[0]])
                elif a:
                    out.append((path + [a[0]], None, a[1], "after"))
                else:
                    out.append((path + [b[0]], b[1], None, "before"))
        elif len(before) == len(after):
            for i, (b, a) in enumerate(zip(before, after)):
                out += diff(b, a, path + [i])
        else:
            out.append((path, before, after, "after"))
    else:
        out.append((path, before, after, "after"))
    return out


def _meta(obj: dict | None) -> dict:
    try:
        return (obj or {}).get("metadata", [{}])[0] or {}
    except (IndexError, TypeError):
        return {}


def read_drift(plan: dict) -> list[DriftItem]:
    """Turn a JSON plan into drift items, one per changed field."""
    items: list[DriftItem] = []
    for rc in plan.get("resource_drift", []) or []:
        rtype = rc.get("type", "")
        if rc.get("mode") != "managed" or rtype not in paths.RESOURCE_KINDS:
            continue
        group, kind, resource = paths.RESOURCE_KINDS[rtype]
        change = rc.get("change", {})
        before, after = change.get("before"), change.get("after")
        meta = _meta(after) or _meta(before)
        base = dict(address=rc["address"], resource_type=rtype, group=group, kind=kind, resource=resource,
                    namespace=meta.get("namespace") or "", name=meta.get("name") or "")
        if "delete" in change.get("actions", []) and after is None:
            items.append(DriftItem(**base, tf_path=[], tokens=[], before=before, deleted=True))
            continue
        for path, b, a, side in diff(before, after):
            if paths.is_tf_only(path):
                continue
            root = after if side == "after" else before
            try:
                tokens = paths.to_k8s(path, root)
            except paths.PathError as err:
                tokens = []
                base_extra = {"path_error": str(err)}
            else:
                base_extra = {}
            items.append(DriftItem(**base, tf_path=path, tokens=tokens, before=b, after=a, extra=base_extra))
    return items

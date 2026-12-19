"""Command line: ``driftown scan | rules | guard``."""
from __future__ import annotations

import argparse
import json
import sys

from driftown import approved as approved_mod
from driftown import audit, guard, owner_finder, paths, report
from driftown.classifier import REAL
from driftown.rules import DEFAULT_K, RuleStore
from driftown.scan import scan


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--context", help="kubectl context to use (always set this on a shared machine)")
    p.add_argument("--approved", help="approved-owners YAML (default: config/approved-owners.yaml)")
    p.add_argument("--state-dir", default=".driftown", help="where rules and guard state are kept")
    p.add_argument("--audit-file", help="read audit events from a JSON-lines file instead of the cluster")


def cmd_scan(a: argparse.Namespace) -> int:
    approved = approved_mod.load(a.approved)
    res = scan(a.tf_dir, a.context, approved, identity_check=not a.no_identity_check,
               audit_file=a.audit_file, plan_file=a.plan_json)
    print(report.as_json(res.findings, res.seconds) if a.format == "json" else report.text(res.findings, res.seconds))
    if not a.no_record:
        store = RuleStore(a.state_dir)
        new = store.record_run(res.findings, a.k)
        for c in new:
            print(f"\nNew rule proposal {c.id}: {c.field} was expected {c.streak} runs in a row."
                  f"\n  Review it with: driftown rules show \"{c.id}\"", file=sys.stderr)
    return 1 if any(f.verdict == REAL for f in res.findings) else 0


def cmd_rules(a: argparse.Namespace) -> int:
    store = RuleStore(a.state_dir)
    if a.action == "list":
        if not store.candidates:
            print("No rule candidates yet. Run `driftown scan` a few times.")
        for c in store.candidates.values():
            print(f"{c.status:<9} streak {c.streak}  {c.id}  ({len(c.instances)} instance(s) seen)")
        return 0
    if not a.id:
        print("give a rule id (see `driftown rules list`)", file=sys.stderr)
        return 2
    try:
        if a.action == "show":
            c = store.candidates[a.id]
            print(c.hcl())
            print(f"\nstatus: {c.status}, expected {c.streak} run(s) in a row")
            print(f"owner: {c.manager}" + (f"/{c.subresource}" if c.subresource else "")
                  + f", identity: {', '.join(c.identities)}")
            print("Note: ignore_changes applies to EVERY instance of this resource block,")
            print("not only the ones seen. `driftown guard` keeps watching all of them.")
        else:
            c = store.decide(a.id, a.action == "approve")
            print(f"{c.id}: {c.status}")
            if c.status == "approved":
                print("DriftOwn does not edit your Terraform. Add this yourself:\n")
                print(c.hcl())
    except (KeyError, ValueError) as err:
        print(err, file=sys.stderr)
        return 2
    return 0


def _instances(a: argparse.Namespace, cands) -> dict[str, list[tuple[str, str]]]:
    """Which objects a rule hides: every instance of the block in the Terraform state."""
    out: dict[str, list[tuple[str, str]]] = {}
    state = None
    if a.tf_dir:
        from driftown.shell import run_json
        state = run_json(["terraform", f"-chdir={a.tf_dir}", "show", "-json"])
    for c in cands:
        found = []
        if state:
            def walk(mod: dict):
                yield from mod.get("resources", [])
                for child in mod.get("child_modules", []):
                    yield from walk(child)
            for r in walk(state.get("values", {}).get("root_module", {})):
                if r["address"].startswith(c.block + "[") or r["address"] == c.block:
                    meta = (r["values"].get("metadata") or [{}])[0]
                    found.append((meta.get("namespace") or "", meta.get("name") or ""))
        else:  # no Terraform directory: fall back to the instances seen drifting
            for addr in c.instances:
                name = addr.split('["')[-1].rstrip('"]')
                found += [(ns, name) for ns in c.namespaces]
        out[c.id] = found
    return out


def cmd_guard(a: argparse.Namespace) -> int:
    store = RuleStore(a.state_dir)
    cands = store.by_status("approved")
    if not cands:
        print("No approved rules to guard.")
        return 0
    approved = approved_mod.load(a.approved)
    events = audit.load_file(a.audit_file) if a.audit_file else audit.load_cluster(a.context)
    state = guard.GuardState(a.state_dir)
    inst = _instances(a, cands)

    def fetch(kind: str, ns: str, name: str):
        group, resource = paths.kind_info(kind)
        from driftown.drift_reader import DriftItem
        item = DriftItem("", "", group, kind, resource, ns, name, [], [])
        return owner_finder.fetch_object(item, a.context)

    alerts = guard.sweep(cands, events, approved, set(state.seen), inst)
    alerts += guard.check_owners(cands, approved, inst, fetch)
    state.add([x.audit_id for x in alerts if x.audit_id])
    if a.format == "json":
        print(json.dumps([x.to_dict() for x in alerts], indent=2))
    else:
        print(report.alerts_text(alerts))
    return 1 if alerts else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="driftown", description="Ownership-aware drift detection for Terraform and Kubernetes.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="find drift and say which of it is expected")
    s.add_argument("--tf-dir", help="Terraform directory")
    s.add_argument("--plan-json", help="use a saved `terraform show -json` plan instead of running one")
    s.add_argument("--no-identity-check", action="store_true", help="trust the manager name (variant B3; for experiments)")
    s.add_argument("--no-record", action="store_true", help="do not update rule streaks")
    s.add_argument("-k", type=int, default=DEFAULT_K, help="expected runs in a row before a rule is proposed")
    s.add_argument("--format", choices=["text", "json"], default="text")
    _common(s)
    s.set_defaults(fn=cmd_scan)

    r = sub.add_parser("rules", help="list, show, approve or reject proposed ignore rules")
    r.add_argument("action", choices=["list", "show", "approve", "reject"])
    r.add_argument("id", nargs="?")
    r.add_argument("--state-dir", default=".driftown")
    r.set_defaults(fn=cmd_rules)

    g = sub.add_parser("guard", help="watch approved rules for writes by other identities")
    g.add_argument("--tf-dir", help="Terraform directory (to list every instance a rule hides)")
    g.add_argument("--format", choices=["text", "json"], default="text")
    _common(g)
    g.set_defaults(fn=cmd_guard)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except Exception as err:  # noqa: BLE001
        print(f"driftown: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

"""Experiment 3: ten scenarios, Deployments, StatefulSets, NetworkPolicies and RoleBindings,
with CPU and memory measured for every method.

    python -m experiments.run_wide --rounds 13 --seed 100

Export the Terraform variables from the shell first (Windows upper-cases names set from Python, and
Terraform variable names are case-sensitive):

    export TF_VAR_statefulset_count=4 TF_VAR_api_count=6 TF_VAR_policy_count=2

Set DRIFTOWN_PROFILE=<profile> to run on a second Minikube cluster (own Terraform workspace).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from driftown import approved as approved_mod                     # noqa: E402
from driftown import audit, drift_reader, guard, paths            # noqa: E402
from driftown.classifier import EXPECTED as C_EXPECTED            # noqa: E402
from driftown.rules import RuleStore                              # noqa: E402
from driftown.scan import scan                                    # noqa: E402
from driftown.severity import ORDER                               # noqa: E402
from experiments import scenarios_wide as sw                      # noqa: E402
from experiments.meter import Meter                               # noqa: E402
from experiments.run import CTX, TF_DIR, TFDRIFT, _fetch, tfdrift_alerts, unit, verify_clean   # noqa: E402
from experiments.run_ext import B2_CONFIG, REPLICAS, ensure_hpas, phase_rules                   # noqa: E402
from testbed import lab                                           # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ADDR = re.compile(r'^(kubernetes_[a-z0-9_]+)\.[a-z0-9_]+\["([^"]+)"\]$')
# Terraform's for_each key is "01"; the object's name is "rb-01" or "np-01".
NAME_PREFIX = {"RoleBinding": "rb-", "NetworkPolicy": "np-"}


def tfdrift_units(config: Path | None) -> tuple[list[str], float]:
    """tfdrift's alerts in the same unit names as the other methods (Kind/name for non-workloads)."""
    alerts, secs = tfdrift_alerts(config)
    out = []
    for a in alerts:
        m = ADDR.match(a)
        if m and m.group(1) in paths.RESOURCE_KINDS:
            kind = paths.RESOURCE_KINDS[m.group(1)][1]
            out.append(unit(kind, NAME_PREFIX.get(kind, "") + m.group(2)))
        else:
            out.append(a)
    return sorted(set(out)), secs


def run_round(seed: int, approved, cands, instances) -> dict:
    sw.reset()
    verify_clean()
    before = {e.audit_id for e in audit.load_cluster(CTX)}      # audit IDs, not clock times (see experiment 2)
    events = sw.inject(seed)
    time.sleep(3)

    with Meter() as m_plan:
        t = time.perf_counter()
        plan = drift_reader.run_plan(TF_DIR)
        t_plan = time.perf_counter() - t
    items = drift_reader.read_drift(plan)
    plan_cost = {"cpu_s": m_plan.cpu_s, "peak_mb": m_plan.peak_mb}
    methods: dict[str, dict] = {"B1": {"alerts": sorted({unit(i.kind, i.name) for i in items}), "seconds": t_plan, **plan_cost}}
    for key, cfg in (("B2", B2_CONFIG), ("B2-norule", None)):
        with Meter() as m:
            a, secs = tfdrift_units(cfg)
        methods[key] = {"alerts": a, "seconds": secs, "cpu_s": m.cpu_s, "peak_mb": m.peak_mb}
    for key, ident in (("B3", False), ("B4", True)):
        with Meter(include_self=True) as m:
            res = scan(TF_DIR, CTX, approved, identity_check=ident, plan=plan)
        sev: dict[str, str] = {}
        for f in res.findings:
            u = unit(f.item.kind, f.item.name)
            if f.verdict != C_EXPECTED and ORDER[f.severity] >= ORDER.get(sev.get(u, "LOW"), 0):
                sev[u] = f.severity
        methods[key] = {"alerts": sorted({unit(f.item.kind, f.item.name) for f in res.findings if f.verdict != C_EXPECTED}),
                        "seconds": t_plan + res.seconds, "cpu_s": plan_cost["cpu_s"] + m.cpu_s,
                        "peak_mb": max(plan_cost["peak_mb"], m.peak_mb),
                        "verdicts": {unit(f.item.kind, f.item.name): f.verdict for f in res.findings},
                        "severities": sev}
    kept = {unit(i.kind, i.name) for i in items if i.tokens != REPLICAS}
    methods["B5"] = {"alerts": sorted(kept), "seconds": t_plan, **plan_cost}
    with Meter(include_self=True) as m:
        t = time.perf_counter()
        fresh = audit.load_cluster(CTX)
        g = guard.sweep(cands, fresh, approved, before, instances)
        g += guard.check_owners(cands, approved, instances, _fetch)
        t_guard = time.perf_counter() - t
    methods["B6"] = {"alerts": sorted(kept | {a.object.split("/")[-1] for a in g}), "seconds": t_plan + t_guard,
                     "cpu_s": plan_cost["cpu_s"] + m.cpu_s, "peak_mb": max(plan_cost["peak_mb"], m.peak_mb),
                     "guard": sorted((a.kind, a.object.split("/")[-1], a.who) for a in g)}
    return {"seed": seed, "events": [e.__dict__ for e in events], "methods": methods}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=13)
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    approved = approved_mod.load()
    out = Path(a.out or ROOT / "results" / "runs" / f"wide-{lab.PROFILE}-{datetime.now():%Y%m%d-%H%M%S}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    ver = json.loads(lab.kubectl("version", "-o", "json"))["serverVersion"]["gitVersion"]
    meta = {"started": datetime.now(timezone.utc).isoformat(), "profile": lab.PROFILE, "kubernetes": ver, "seed": a.seed,
            "experiment": 3, "scenarios": "S1-S10",
            "tfdrift": subprocess.run([str(TFDRIFT), "--version"], capture_output=True, text=True).stdout.strip()}
    print(f"cluster {lab.PROFILE} ({ver}); creating the workloads, policies and HPAs", flush=True)
    lab.apply()
    out_tf = lab.outputs()
    want = {"statefulsets": 4, "api_deployments": 6, "rolebindings": 2, "networkpolicies": 2}
    got = {k: len(out_tf.get(k, [])) for k in want}
    if got != want:
        raise SystemExit(f"Terraform made {got}, expected {want}. Export TF_VAR_statefulset_count=4 "
                         "TF_VAR_api_count=6 TF_VAR_policy_count=2 in the shell and run again.")
    ensure_hpas()
    state = Path(tempfile.mkdtemp(prefix="driftown-exp3-"))
    rules = phase_rules(state, approved)
    cands = RuleStore(state).by_status("approved")
    instances = guard.block_instances(TF_DIR, cands)
    print("approved:", [r["id"] for r in rules], flush=True)

    rounds = []
    for r in range(1, a.rounds + 1):
        t = time.perf_counter()
        rounds.append(run_round(a.seed + r, approved, cands, instances))
        out.write_text(json.dumps({"meta": meta, "rules": rules, "rounds": rounds}, indent=1), encoding="utf-8")
        print(f"round {r}/{a.rounds} done in {time.perf_counter() - t:.0f}s", flush=True)
    sw.reset()
    print("saved", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

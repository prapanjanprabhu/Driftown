"""Run the experiment: rounds of drift events, scored for six methods.

    python -m experiments.run --rounds 13

Methods
  B1  plain ``terraform plan -refresh-only``: every drifted object is an alert
  B2  real tfdrift 0.x with the narrowest ignore rule it can express for replicas
  B3  DriftOwn without the identity check (trusts the manager name)
  B4  full DriftOwn (REAL and NEEDS_REVIEW are alerts, EXPECTED is not)
  B5  what an approved ``ignore_changes = [spec[0].replicas]`` does in Terraform alone
  B6  B5 plus the DriftOwn guard

The unit of scoring is one Deployment in one round. Raw alerts are saved so the
tables can be rebuilt with ``python -m experiments.evaluate``.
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

from driftown import approved as approved_mod
from driftown import audit, drift_reader, guard
from driftown.classifier import EXPECTED as C_EXPECTED
from driftown.rules import RuleStore
from driftown.scan import scan
from experiments import scenarios as sc
from testbed import lab

ROOT = Path(__file__).resolve().parent.parent
TFDRIFT = ROOT / ".venv-tfdrift" / "Scripts" / "tfdrift.exe"
B2_CONFIG = ROOT / "experiments" / "tfdrift-b2.yml"
TF_DIR = str(lab.TF_DIR)
CTX = lab.CONTEXT


def unit(kind: str, name: str) -> str:
    return name if kind in ("Deployment", "StatefulSet") else f"{kind}/{name}"


def tfdrift_alerts(config: Path | None) -> tuple[list[str], float]:
    fd, name = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    out = Path(name)
    cmd = [str(TFDRIFT), "scan", "-p", TF_DIR, "-f", "json", "-o", str(out), "-q"]
    if config:
        cmd += ["-c", str(config)]
    t = time.perf_counter()
    subprocess.run(cmd, capture_output=True, text=True)
    secs = time.perf_counter() - t
    data = json.loads(out.read_text(encoding="utf-8"))
    out.unlink()
    alerts = []
    for w in data["workspaces"]:
        for r in w["drifted_resources"]:
            m = re.search(r'\["([^"]+)"\]$', r["address"])
            workload = r["resource_type"].startswith(("kubernetes_deployment", "kubernetes_stateful_set"))
            alerts.append(m.group(1) if workload and m else r["address"])
    return sorted(set(alerts)), secs


def verify_clean() -> None:
    items = drift_reader.read_drift(drift_reader.run_plan(TF_DIR))
    if items:
        raise RuntimeError("reset left drift behind: " + ", ".join(f"{i.name}{i.field}" for i in items))


def phase_rules(state_dir: Path, approved) -> dict:
    """Let the rule generator watch three S1-only runs, then approve the proposal (as a human would)."""
    store = RuleStore(state_dir)
    for n in range(3):
        sc.reset()
        for t in sc.S1_TARGETS:
            lab.set_hpa_min(t, sc.NS, 4)
        for t in sc.S1_TARGETS:
            if not lab.wait_replicas(t, sc.NS, 4, timeout=120):
                raise RuntimeError("HPA did not scale in the rule phase")
        time.sleep(2)
        res = scan(TF_DIR, CTX, approved)
        store.record_run(res.findings, k=3)
        print(f"  rule phase {n + 1}/3: streak {[c.streak for c in store.candidates.values()]}", flush=True)
    proposed = store.by_status("proposed")
    if len(proposed) != 1:
        raise RuntimeError(f"expected one proposal, got {len(proposed)}")
    cand = store.decide(proposed[0].id, True)
    return {"id": cand.id, "hcl": cand.hcl(), "instances_seen": cand.instances}


def run_round(r: int, approved, cand, instances) -> dict:
    sc.reset()
    verify_clean()
    # Audit IDs that exist before this round. Comparing IDs, not clock times, avoids the
    # second or so of skew between this machine and the Minikube VM.
    before = {e.audit_id for e in audit.load_cluster(CTX)}
    events = sc.inject(r)
    time.sleep(3)                                  # let the audit log catch up

    t = time.perf_counter()
    plan = drift_reader.run_plan(TF_DIR)
    t_plan = time.perf_counter() - t
    items = drift_reader.read_drift(plan)

    methods: dict[str, dict] = {}
    methods["B1"] = {"alerts": sorted({unit(i.kind, i.name) for i in items}), "seconds": t_plan}
    a, secs = tfdrift_alerts(B2_CONFIG)
    methods["B2"] = {"alerts": a, "seconds": secs}
    a0, secs0 = tfdrift_alerts(None)
    methods["B2-norule"] = {"alerts": a0, "seconds": secs0}

    for key, ident in (("B3", False), ("B4", True)):
        res = scan(TF_DIR, CTX, approved, identity_check=ident, plan=plan)
        alerts = sorted({unit(f.item.kind, f.item.name) for f in res.findings if f.verdict != C_EXPECTED})
        methods[key] = {"alerts": alerts, "seconds": t_plan + res.seconds,
                        "verdicts": {unit(f.item.kind, f.item.name): f.verdict for f in res.findings}}

    hidden = {unit(i.kind, i.name) for i in items if i.tokens == ["f:spec", "f:replicas"]}
    kept = {unit(i.kind, i.name) for i in items if i.tokens != ["f:spec", "f:replicas"]}
    methods["B5"] = {"alerts": sorted(kept), "seconds": t_plan, "hidden_by_rule": sorted(hidden - kept)}

    t = time.perf_counter()
    events_log = audit.load_cluster(CTX)
    g = guard.sweep([cand], events_log, approved, before, instances)
    g += guard.check_owners([cand], approved, instances,
                            lambda kind, ns, name: _fetch(kind, ns, name))
    t_guard = time.perf_counter() - t
    galerts = sorted({a.object.split("/")[-1] for a in g})
    methods["B6"] = {"alerts": sorted(set(kept) | set(galerts)), "seconds": t_plan + t_guard,
                     "guard": sorted((a.kind, a.object.split("/")[-1], a.who) for a in g)}
    return {"round": r, "events": [e.__dict__ for e in events], "methods": methods}


def _fetch(kind: str, ns: str, name: str):
    from driftown.drift_reader import DriftItem
    from driftown import owner_finder, paths
    group, resource = paths.kind_info(kind)
    return owner_finder.fetch_object(DriftItem("", "", group, kind, resource, ns, name, [], []), CTX)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=13)
    ap.add_argument("--out", default=None)
    ap.add_argument("--skip-rule-phase", action="store_true")
    a = ap.parse_args()

    approved = approved_mod.load()
    out = Path(a.out or ROOT / "results" / "runs" / f"run-{datetime.now():%Y%m%d-%H%M%S}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    state = Path(tempfile.mkdtemp(prefix="driftown-exp-"))

    meta = {"started": datetime.now(timezone.utc).isoformat(), "rounds": a.rounds,
            "tfdrift": subprocess.run([str(TFDRIFT), "--version"], capture_output=True, text=True).stdout.strip(),
            "kubernetes": json.loads(lab.kubectl("version", "-o", "json"))["serverVersion"]["gitVersion"]}
    print("rule phase", flush=True)
    rule = phase_rules(state, approved)
    cand = RuleStore(state).by_status("approved")[0]
    instances = guard.block_instances(TF_DIR, [cand])
    print(f"proposal approved: {rule['id']}; guarding {len(instances[cand.id])} instances", flush=True)

    rounds = []
    for r in range(1, a.rounds + 1):
        t = time.perf_counter()
        rounds.append(run_round(r, approved, cand, instances))
        out.write_text(json.dumps({"meta": meta, "rule": rule, "rounds": rounds}, indent=1), encoding="utf-8")
        print(f"round {r}/{a.rounds} done in {time.perf_counter() - t:.0f}s", flush=True)
    sc.reset()
    print("saved", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

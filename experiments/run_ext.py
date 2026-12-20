"""Experiment 2: randomized scenarios, Deployments and StatefulSets, same six methods.

    python -m experiments.run_ext --rounds 13 --seed 100

Set DRIFTOWN_PROFILE=<profile> to run on a second Minikube cluster (own Terraform workspace).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("TF_VAR_statefulset_count", "4")          # before testbed.lab is used

from driftown import approved as approved_mod                    # noqa: E402
from driftown import audit, drift_reader, guard                  # noqa: E402
from driftown.classifier import EXPECTED as C_EXPECTED           # noqa: E402
from driftown.rules import RuleStore                             # noqa: E402
from driftown.scan import scan                                   # noqa: E402
from experiments import scenarios_ext as sc                      # noqa: E402
from experiments.run import CTX, TF_DIR, TFDRIFT, _fetch, tfdrift_alerts, unit, verify_clean   # noqa: E402
from testbed import lab                                          # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
B2_CONFIG = ROOT / "experiments" / "tfdrift-b2-ext.yml"
REPLICAS = ["f:spec", "f:replicas"]


def ensure_hpas() -> None:
    """HPAs for the StatefulSets (the Deployments' HPAs already exist from testbed.setup)."""
    names = [t for t in sc.HPA_TARGETS if sc.kind_of(t) == "statefulset"]
    lab.kubectl("apply", "-f", "-", input=lab.hpa_manifest(names, sc.NS, 2, kind="StatefulSet"))


def phase_rules(state_dir: Path, approved) -> list[dict]:
    """Three S1-only runs on both kinds; the generator proposes one rule per kind; a human approves."""
    store = RuleStore(state_dir)
    targets = ["web-01", "db-01"]
    for n in range(3):
        sc.reset()
        for t in targets:
            lab.set_hpa_min(t, sc.NS, 4)
        for t in targets:
            if not lab.wait_replicas(t, sc.NS, 4, timeout=150, kind=sc.kind_of(t)):
                raise RuntimeError("HPA did not scale in the rule phase")
        time.sleep(2)
        store.record_run(scan(TF_DIR, CTX, approved).findings, k=3)
        print(f"  rule phase {n + 1}/3: streaks {[c.streak for c in store.candidates.values()]}", flush=True)
    proposed = store.by_status("proposed")
    if len(proposed) != 2:
        raise RuntimeError(f"expected two proposals (Deployment, StatefulSet), got {len(proposed)}")
    return [{"id": c.id, "hcl": c.hcl()} for c in (store.decide(p.id, True) for p in proposed)]


def run_round(seed: int, approved, cands, instances) -> dict:
    sc.reset()
    verify_clean()
    # Audit IDs that exist before this round. Comparing IDs, not clock times, avoids the
    # second or so of skew between this machine and the Minikube VM.
    before = {e.audit_id for e in audit.load_cluster(CTX)}
    events = sc.inject(seed)
    time.sleep(3)

    t = time.perf_counter()
    plan = drift_reader.run_plan(TF_DIR)
    t_plan = time.perf_counter() - t
    items = drift_reader.read_drift(plan)
    methods: dict[str, dict] = {"B1": {"alerts": sorted({unit(i.kind, i.name) for i in items}), "seconds": t_plan}}
    a, secs = tfdrift_alerts(B2_CONFIG)
    methods["B2"] = {"alerts": a, "seconds": secs}
    a0, secs0 = tfdrift_alerts(None)
    methods["B2-norule"] = {"alerts": a0, "seconds": secs0}
    for key, ident in (("B3", False), ("B4", True)):
        res = scan(TF_DIR, CTX, approved, identity_check=ident, plan=plan)
        methods[key] = {"alerts": sorted({unit(f.item.kind, f.item.name) for f in res.findings if f.verdict != C_EXPECTED}),
                        "seconds": t_plan + res.seconds,
                        "verdicts": {unit(f.item.kind, f.item.name): f.verdict for f in res.findings}}
    kept = {unit(i.kind, i.name) for i in items if i.tokens != REPLICAS}
    methods["B5"] = {"alerts": sorted(kept), "seconds": t_plan}
    t = time.perf_counter()
    fresh = audit.load_cluster(CTX)
    g = guard.sweep(cands, fresh, approved, before, instances)
    g += guard.check_owners(cands, approved, instances, _fetch)
    t_guard = time.perf_counter() - t
    methods["B6"] = {"alerts": sorted(kept | {a.object.split("/")[-1] for a in g}), "seconds": t_plan + t_guard,
                     "guard": sorted((a.kind, a.object.split("/")[-1], a.who) for a in g)}
    return {"seed": seed, "events": [e.__dict__ for e in events], "methods": methods}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=13)
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    approved = approved_mod.load()
    out = Path(a.out or ROOT / "results" / "runs" / f"ext-{lab.PROFILE}-{datetime.now():%Y%m%d-%H%M%S}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    ver = json.loads(lab.kubectl("version", "-o", "json"))["serverVersion"]["gitVersion"]
    meta = {"started": datetime.now(timezone.utc).isoformat(), "profile": lab.PROFILE, "kubernetes": ver, "seed": a.seed,
            "tfdrift": subprocess.run([str(TFDRIFT), "--version"], capture_output=True, text=True).stdout.strip()}
    print(f"cluster {lab.PROFILE} ({ver}); making sure the StatefulSets and their HPAs exist", flush=True)
    lab.apply()
    ensure_hpas()
    state = Path(tempfile.mkdtemp(prefix="driftown-exp2-"))
    rules = phase_rules(state, approved)
    cands = RuleStore(state).by_status("approved")
    instances = guard.block_instances(TF_DIR, cands)
    print("approved:", [r["id"] for r in rules], {c.id: len(v) for c, v in ((c, instances[c.id]) for c in cands)}, flush=True)

    rounds = []
    for r in range(1, a.rounds + 1):
        t = time.perf_counter()
        rounds.append(run_round(a.seed + r, approved, cands, instances))
        out.write_text(json.dumps({"meta": meta, "rules": rules, "rounds": rounds}, indent=1), encoding="utf-8")
        print(f"round {r}/{a.rounds} done in {time.perf_counter() - t:.0f}s", flush=True)
    sc.reset()
    print("saved", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

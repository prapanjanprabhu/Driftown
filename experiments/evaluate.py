"""Score the raw runs: precision, recall, F1, noise reduction, hidden-drift rate, run time.

    python -m experiments.evaluate results/runs/run-*.json

Unit of scoring: one Deployment in one round. An alert on a Deployment that has
a real drift is a true positive. An alert on a Deployment whose only change is
expected (S1), on an untouched one, or on a non-Deployment object is a false
positive. A real drift with no alert is a false negative (it is "hidden").

  NR  = 1 - A_m / A_B1        alerts removed compared with the plain plan
  HDR = hidden real / all real   (the complement of recall; named for rule-based
                                  methods, where a rule hides the drift)
"""
from __future__ import annotations

import csv
import json
import statistics
import sys
from pathlib import Path

from experiments import scenarios as sc

ORDER = ["B1", "B2-norule", "B2", "B3", "B4", "B5", "B6"]
NAMES = {
    "B1": "Plain terraform plan -refresh-only",
    "B2-norule": "tfdrift, no ignore rule",
    "B2": "tfdrift + replicas ignore rule (spec)",
    "B3": "DriftOwn, no identity check",
    "B4": "DriftOwn (full)",
    "B5": "ignore_changes on replicas (Terraform only)",
    "B6": "ignore_changes + DriftOwn guard",
}


def score(rounds: list[dict], method: str) -> dict:
    tp = fp = fn = 0
    per_scn: dict[str, list[int]] = {}
    alerts_total = 0
    secs = []
    for rd in rounds:
        truth = {e["target"]: (e["truth"], e["scenario"]) for e in rd["events"]}
        m = rd["methods"].get(method)
        if m is None:
            continue
        alerted = set(m["alerts"])
        alerts_total += len(alerted)
        secs.append(m["seconds"])
        for t, (label, scn) in truth.items():
            hit = t in alerted
            if label == sc.REAL:
                tp += hit
                fn += not hit
                per_scn.setdefault(scn, []).append(int(hit))
            elif hit:
                fp += 1
        fp += len(alerted - set(truth))        # alerts on untouched objects or other kinds
    real = tp + fn
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / real if real else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if prec == prec and rec == rec and prec + rec else float("nan")
    return {"method": method, "alerts": alerts_total, "tp": tp, "fp": fp, "fn": fn,
            "precision": prec, "recall": rec, "f1": f1, "hdr": fn / real if real else float("nan"),
            "seconds_mean": statistics.mean(secs) if secs else float("nan"),
            "seconds_sd": statistics.pstdev(secs) if secs else float("nan"),
            "per_scenario_recall": {k: sum(v) / len(v) for k, v in sorted(per_scn.items())}}


def evaluate(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = [score(data["rounds"], m) for m in ORDER]
    base = rows[0]["alerts"]
    for r in rows:
        r["nr"] = 1 - r["alerts"] / base if base else float("nan")
    return rows


def f(x: float, d: int = 3) -> str:
    return "n/a" if x != x else f"{x:.{d}f}"


def markdown(rows: list[dict], meta: dict, n_rounds: int) -> str:
    out = [f"Rounds: {n_rounds}; Kubernetes {meta.get('kubernetes')}; tfdrift {meta.get('tfdrift')}", "",
           "| Method | Alerts | TP | FP | FN | Precision | Recall | F1 | NR | HDR | Time (s) |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['method']} {NAMES[r['method']]} | {r['alerts']} | {r['tp']} | {r['fp']} | {r['fn']} | "
                   f"{f(r['precision'])} | {f(r['recall'])} | {f(r['f1'])} | {f(r['nr'], 2)} | {f(r['hdr'], 2)} | "
                   f"{f(r['seconds_mean'], 1)} +/- {f(r['seconds_sd'], 1)} |")
    out += ["", "Recall per scenario (real drift found):", "",
            "| Method | S2 person edit | S3 kubectl scale | S4 fake manager |", "|---|---|---|---|"]
    for r in rows:
        p = r["per_scenario_recall"]
        out.append(f"| {r['method']} | {f(p.get('S2', float('nan')), 2)} | {f(p.get('S3', float('nan')), 2)} | {f(p.get('S4', float('nan')), 2)} |")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    path = Path(argv[0])
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = evaluate(path)
    out_dir = Path("results")
    out_dir.mkdir(exist_ok=True)
    with open(out_dir / "metrics.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["method", "name", "alerts", "tp", "fp", "fn", "precision", "recall", "f1", "nr", "hdr",
                    "seconds_mean", "seconds_sd", "recall_S2", "recall_S3", "recall_S4"])
        for r in rows:
            p = r["per_scenario_recall"]
            w.writerow([r["method"], NAMES[r["method"]], r["alerts"], r["tp"], r["fp"], r["fn"],
                        f(r["precision"]), f(r["recall"]), f(r["f1"]), f(r["nr"]), f(r["hdr"]),
                        f(r["seconds_mean"], 2), f(r["seconds_sd"], 2),
                        f(p.get("S2", float("nan"))), f(p.get("S3", float("nan"))), f(p.get("S4", float("nan")))])
    md = markdown(rows, data["meta"], len(data["rounds"]))
    (out_dir / "tables.md").write_text(md + "\n", encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

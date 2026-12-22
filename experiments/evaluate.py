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

SCN_NAMES = {"S1": "HPA", "S2": "person edit", "S3": "kubectl scale", "S4": "fake name", "S5": "fake name + impersonation",
             "S6": "HPA then person", "S7": "person then HPA", "S8": "scale to 0", "S9": "NetworkPolicy edit",
             "S10": "RoleBinding edit"}
SECURITY = {"S9": "HIGH", "S10": "CRITICAL"}      # security scenarios and the severity DriftOwn should give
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


def _f1(tp: int, fp: int, fn: int) -> float:
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    return 2 * p * r / (p + r) if p == p and r == r and p + r else float("nan")


def _fix_name(a: str) -> str:
    """Runs made before the runner added name prefixes list tfdrift's RoleBinding/NetworkPolicy alerts by
    Terraform's for_each key ("RoleBinding/01"); the objects are named "rb-01" and "np-01"."""
    for kind, pre in (("RoleBinding/", "rb-"), ("NetworkPolicy/", "np-")):
        if a.startswith(kind) and not a[len(kind):].startswith(pre):
            return kind + pre + a[len(kind):]
    return a


def score(rounds: list[dict], method: str) -> dict:
    tp = fp = fn = 0
    per_scn: dict[str, list[int]] = {}
    alerts_total = 0
    secs, cpu, peak, round_f1 = [], [], [], []
    sec_hits: list[int] = []
    sev_ok: list[int] = []
    by_sev: dict[str, int] = {}
    for rd in rounds:
        rtp = rfp = rfn = 0
        truth = {e["target"]: (e["truth"], e["scenario"]) for e in rd["events"]}
        m = rd["methods"].get(method)
        if m is None:
            continue
        alerted = {_fix_name(a) for a in m["alerts"]}
        alerts_total += len(alerted)
        secs.append(m["seconds"])
        if "cpu_s" in m:
            cpu.append(m["cpu_s"])
            peak.append(m["peak_mb"])
        sev = m.get("severities", {})
        for u in alerted:
            if sev.get(u):
                by_sev[sev[u]] = by_sev.get(sev[u], 0) + 1
        for t, (label, scn) in truth.items():
            hit = t in alerted
            if label == sc.REAL:
                tp += hit
                fn += not hit
                rtp += hit
                rfn += not hit
                per_scn.setdefault(scn, []).append(int(hit))
                if scn in SECURITY:
                    sec_hits.append(int(hit))
                    if sev:
                        sev_ok.append(int(sev.get(t) == SECURITY[scn]))
            else:
                fp += hit
                rfp += hit
                per_scn.setdefault(scn, []).append(int(not hit))     # expected: correct = no alert
        extra = len(alerted - set(truth))      # alerts on untouched objects or other kinds
        fp += extra
        rfp += extra
        round_f1.append(_f1(rtp, rfp, rfn))
    real = tp + fn
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / real if real else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if prec == prec and rec == rec and prec + rec else float("nan")
    return {"method": method, "alerts": alerts_total, "tp": tp, "fp": fp, "fn": fn,
            "precision": prec, "recall": rec, "f1": f1, "hdr": fn / real if real else float("nan"),
            "seconds_mean": statistics.mean(secs) if secs else float("nan"),
            "seconds_sd": statistics.pstdev(secs) if secs else float("nan"),
            "cpu_mean": statistics.mean(cpu) if cpu else float("nan"),
            "peak_mb_mean": statistics.mean(peak) if peak else float("nan"),
            "peak_mb_max": max(peak) if peak else float("nan"),
            "round_f1_mean": statistics.mean(x for x in round_f1 if x == x) if any(x == x for x in round_f1) else float("nan"),
            "round_f1_sd": statistics.pstdev([x for x in round_f1 if x == x]) if any(x == x for x in round_f1) else float("nan"),
            "round_f1_min": min((x for x in round_f1 if x == x), default=float("nan")),
            "security_recall": sum(sec_hits) / len(sec_hits) if sec_hits else float("nan"),
            "severity_ok": sum(sev_ok) / len(sev_ok) if sev_ok else float("nan"),
            "alerts_by_severity": by_sev,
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
    scns = sorted({k for r in rows for k in r["per_scenario_recall"]})
    out += ["", "Correct rate per scenario (real drift: alerted; expected drift S1 and S7: not alerted):", "",
            "| Method | " + " | ".join(f"{k} {SCN_NAMES.get(k, '')}" for k in scns) + " |",
            "|---|" + "---|" * len(scns)]
    for r in rows:
        p = r["per_scenario_recall"]
        out.append(f"| {r['method']} | " + " | ".join(f(p.get(k, float("nan")), 2) for k in scns) + " |")
    out += extra_sections(rows)
    return "\n".join(out)


def extra_sections(rows: list[dict]) -> list[str]:
    """Tables for the metrics the base paper lists as future work: resources, security, consistency."""
    out: list[str] = []
    if any(r["cpu_mean"] == r["cpu_mean"] for r in rows):
        out += ["", "Resource use per scan (CPU time of the whole step; peak resident memory of the step's processes):", "",
                "| Method | CPU time (s) | Peak memory, mean (MB) | Peak memory, max (MB) |", "|---|---|---|---|"]
        out += [f"| {r['method']} | {f(r['cpu_mean'], 2)} | {f(r['peak_mb_mean'], 0)} | {f(r['peak_mb_max'], 0)} |" for r in rows]
    if any(r["security_recall"] == r["security_recall"] for r in rows):
        out += ["", "Security: share of security changes (S9 NetworkPolicy, S10 RoleBinding) that raised an alert, and whether "
                    "DriftOwn gave the expected severity (S9 HIGH, S10 CRITICAL):", "",
                "| Method | Security recall | Severity as expected | Alerts by severity |", "|---|---|---|---|"]
        for r in rows:
            sev = ", ".join(f"{k} {v}" for k, v in sorted(r["alerts_by_severity"].items())) or "n/a"
            out.append(f"| {r['method']} | {f(r['security_recall'])} | {f(r['severity_ok'])} | {sev} |")
    out += ["", "Consistency: F1 of each round on its own (mean, standard deviation, worst round):", "",
            "| Method | Mean | SD | Min |", "|---|---|---|---|"]
    out += [f"| {r['method']} | {f(r['round_f1_mean'])} | {f(r['round_f1_sd'])} | {f(r['round_f1_min'])} |" for r in rows]
    return out


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    out_dir = Path("results")
    out_dir.mkdir(exist_ok=True)
    for arg in argv:
        path = Path(arg)
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = evaluate(path)
        scns = sorted({k for r in rows for k in r["per_scenario_recall"]})
        with open(out_dir / f"{path.stem}-metrics.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["method", "name", "alerts", "tp", "fp", "fn", "precision", "recall", "f1", "nr", "hdr",
                        "seconds_mean", "seconds_sd", "cpu_s", "peak_mb_mean", "security_recall", "severity_ok",
                        "round_f1_mean", "round_f1_sd", "round_f1_min"] + [f"correct_{k}" for k in scns])
            for r in rows:
                p = r["per_scenario_recall"]
                w.writerow([r["method"], NAMES[r["method"]], r["alerts"], r["tp"], r["fp"], r["fn"],
                            f(r["precision"]), f(r["recall"]), f(r["f1"]), f(r["nr"]), f(r["hdr"]),
                            f(r["seconds_mean"], 2), f(r["seconds_sd"], 2), f(r["cpu_mean"], 2), f(r["peak_mb_mean"], 0),
                            f(r["security_recall"]), f(r["severity_ok"]), f(r["round_f1_mean"]), f(r["round_f1_sd"]),
                            f(r["round_f1_min"])] + [f(p.get(k, float("nan"))) for k in scns])
        md = markdown(rows, data["meta"], len(data["rounds"]))
        (out_dir / f"{path.stem}-tables.md").write_text(md + "\n", encoding="utf-8")
        print(f"## {path.name}\n\n{md}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

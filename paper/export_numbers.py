"""Collect every number the paper uses from the saved result files.

    python paper/export_numbers.py        # writes paper/numbers.json

The paper builder (build_paper.js) reads only this file, so no number in the paper is typed by hand.
"""
from __future__ import annotations

import glob
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from experiments import evaluate as ev   # noqa: E402

RUNS = ROOT / "results" / "runs"
FILES = {
    "exp1": RUNS / "run-20261219-192354.json",
    "exp2_k135": RUNS / "ext-driftown-20261219-193358.json",
    "exp2_k133": RUNS / "ext-driftown-k133-20261219-190458.json",
}


def latest(pattern: str) -> Path | None:
    found = sorted(glob.glob(str(RUNS / pattern)))
    return Path(found[-1]) if found else None


def clean(x):
    if isinstance(x, float) and math.isnan(x):
        return None
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [clean(v) for v in x]
    return x


def load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = ev.evaluate(path)
    events = [e for r in data["rounds"] for e in r["events"]]
    return clean({
        "file": path.name, "meta": data["meta"], "rounds": len(data["rounds"]),
        "events": len(events), "real": sum(e["truth"] == "real" for e in events),
        "expected": sum(e["truth"] == "expected" for e in events),
        "rules": data.get("rules", []), "rows": {r["method"]: r for r in rows},
        "names": ev.NAMES,
    })


def main() -> int:
    wide135 = latest("wide-driftown-2*.json")
    wide133 = latest("wide-driftown-k133-2*.json")
    files = dict(FILES)
    if wide135:
        files["exp3_k135"] = wide135
    if wide133:
        files["exp3_k133"] = wide133
    out = {k: load(v) for k, v in files.items() if v.exists()}
    (ROOT / "paper" / "numbers.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("wrote paper/numbers.json for", ", ".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

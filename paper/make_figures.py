"""Draw the paper's figures from paper/numbers.json (run paper/export_numbers.py first).

    python paper/make_figures.py [exp3_k135]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                     # noqa: E402
from matplotlib.patches import FancyBboxPatch                       # noqa: E402

HERE = Path(__file__).resolve().parent
FIG = HERE / "figures"
FIG.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.linewidth": 0.6})
METHODS = ["B1", "B2", "B3", "B4", "B5", "B6"]          # B2-norule is identical to B1 in every run
GREY, DARK = "#9a9a9a", "#1f3b63"


def pipeline() -> None:
    fig, ax = plt.subplots(figsize=(3.4, 3.1))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10.4)
    ax.axis("off")
    steps = [("1  Drift Reader", "terraform plan -refresh-only"), ("2  Owner Finder", "managedFields: who owns the field"),
             ("3  Identity Check", "audit log: who made the write"), ("4  Classifier", "EXPECTED / REAL / NEEDS_REVIEW + severity"),
             ("5  Rule Generator", "ignore_changes proposed after k runs"), ("6  Guard", "watches what a rule hides")]
    top = 9.6
    for i, (t, s) in enumerate(steps):
        y = top - i * 1.65
        ax.add_patch(FancyBboxPatch((0.4, y - 1.0), 9.2, 1.2, boxstyle="round,pad=0.02,rounding_size=0.15",
                                    fc="#eef2f7" if i != 3 else "#d5e0ef", ec=DARK, lw=0.8))
        ax.text(0.7, y - 0.15, t, fontsize=8, fontweight="bold", va="center")
        ax.text(0.7, y - 0.65, s, fontsize=6.6, va="center", color="#333333")
        if i < len(steps) - 1:
            ax.annotate("", xy=(5, y - 1.15 - 0.3), xytext=(5, y - 1.0), arrowprops=dict(arrowstyle="-|>", lw=0.8, color=DARK))
    fig.savefig(FIG / "fig1_pipeline.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


def scores(data: dict, key: str) -> None:
    rows = data[key]["rows"]
    fig, ax = plt.subplots(figsize=(3.4, 2.1))
    w = 0.26
    xs = range(len(METHODS))
    for j, (metric, hatch, col) in enumerate((("precision", "", "#c9c9c9"), ("recall", "///", GREY), ("f1", "", DARK))):
        vals = [rows[m][metric] or 0 for m in METHODS]
        ax.bar([x + (j - 1) * w for x in xs], vals, w, label=metric.upper() if metric == "f1" else metric.capitalize(),
               color=col, hatch=hatch, edgecolor="black", linewidth=0.4)
    ax.set_xticks(list(xs))
    ax.set_xticklabels(METHODS)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("score")
    ax.legend(ncol=3, frameon=False, loc="upper center", fontsize=7, bbox_to_anchor=(0.5, 1.16))
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.savefig(FIG / "fig2_scores.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


def heatmap(data: dict, key: str) -> None:
    rows = data[key]["rows"]
    scns = sorted({k for r in rows.values() for k in r["per_scenario_recall"]}, key=lambda s: int(s[1:]))
    grid = [[rows[m]["per_scenario_recall"].get(s, 0) for s in scns] for m in METHODS]
    fig, ax = plt.subplots(figsize=(3.4, 1.9))
    im = ax.imshow(grid, cmap="Blues", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(scns)))
    ax.set_xticklabels(scns, fontsize=6.5)
    ax.set_yticks(range(len(METHODS)))
    ax.set_yticklabels(METHODS)
    for i, row in enumerate(grid):
        for j, v in enumerate(row):
            ax.text(j, i, ("0" if v == 0 else "1" if v == 1 else f"{v:.2f}"[1:]), ha="center", va="center", fontsize=5.8,
                    color="white" if v > 0.6 else "black")
    ax.tick_params(length=0)
    fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02).ax.tick_params(labelsize=6)
    fig.savefig(FIG / "fig3_scenarios.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


def resources(data: dict, key: str) -> None:
    """CPU time and peak memory of one scan, per method (experiment 3)."""
    rows = data[key]["rows"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(3.4, 1.8))
    cols = [DARK if m == "B4" else GREY for m in METHODS]
    a.bar(METHODS, [rows[m]["cpu_mean"] for m in METHODS], color=cols, width=0.7)
    a.set_title("CPU time per scan (s)", fontsize=7)
    b.bar(METHODS, [rows[m]["peak_mb_mean"] for m in METHODS], color=cols, width=0.7)
    b.set_title("Peak memory (MB)", fontsize=7)
    for ax in (a, b):
        ax.tick_params(labelsize=6.5, length=2)
        ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "fig4_resources.png", dpi=300, bbox_inches="tight", pad_inches=0.03)


def main() -> int:
    data = json.loads((HERE / "numbers.json").read_text(encoding="utf-8"))
    key = sys.argv[1] if len(sys.argv) > 1 else ("exp3_k135" if "exp3_k135" in data else "exp2_k135")
    pipeline()
    scores(data, key)
    heatmap(data, key)
    resources(data, key)
    print("figures from", key, "->", FIG)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

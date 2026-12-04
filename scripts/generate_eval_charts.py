"""Generate benchmark and evaluation charts directly from verified JSON result files."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
CHARTS = ROOT / "docs" / "charts"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def make_kiln_vs_standalone_chart(kiln: dict, standalone: dict) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), dpi=160)
    fig.patch.set_facecolor("white")

    # Panel 1: Overall 50-case metrics
    metrics = ["Joint Pass", "Verdict Match", "Semantic Match", "Structured\n(n=40)"]
    k_struct = sum(1 for r in kiln["cases"] if r["category"] != "clarification" and r["joint_pass"])
    s_struct = sum(1 for r in standalone["cases"] if r["category"] != "clarification" and r["joint_pass"])
    k_vals = [
        kiln["summary"]["joint_pass"] / 50 * 100,
        kiln["summary"]["verdict_match"] / 50 * 100,
        kiln["summary"]["semantic_match"] / 50 * 100,
        k_struct / 40 * 100,
    ]
    s_vals = [
        standalone["summary"]["joint_pass"] / 50 * 100,
        standalone["summary"]["verdict_match"] / 50 * 100,
        standalone["summary"]["semantic_match"] / 50 * 100,
        s_struct / 40 * 100,
    ]
    k_counts = [
        f"{kiln['summary']['joint_pass']}/50",
        f"{kiln['summary']['verdict_match']}/50",
        f"{kiln['summary']['semantic_match']}/50",
        f"{k_struct}/40",
    ]
    s_counts = [
        f"{standalone['summary']['joint_pass']}/50",
        f"{standalone['summary']['verdict_match']}/50",
        f"{standalone['summary']['semantic_match']}/50",
        f"{s_struct}/40",
    ]

    x = np.arange(len(metrics))
    w = 0.36
    b1 = ax1.bar(x - w / 2, k_vals, w, label="Kiln (Gemini 3.5 Flash-Lite)", color="#0f766e")
    b2 = ax1.bar(x + w / 2, s_vals, w, label="Standalone Gemini 3.5 Flash-Lite", color="#94a3b8")
    ax1.set_ylim(0, 112)
    ax1.set_ylabel("Pass Rate (%)")
    ax1.set_title("50-Case Challenge: Kiln vs. Standalone Gemini")
    ax1.set_xticks(x)
    ax1.set_xticklabels(metrics)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(loc="upper right", frameon=True, fontsize=8.5)
    for bar, lbl in zip(b1, k_counts):
        ax1.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2, f"{bar.get_height():.0f}%\n({lbl})", ha="center", va="bottom", fontsize=8, fontweight="bold", color="#0f766e")
    for bar, lbl in zip(b2, s_counts):
        ax1.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2, f"{bar.get_height():.0f}%\n({lbl})", ha="center", va="bottom", fontsize=8, color="#475569")

    # Panel 2: Joint Pass by Category
    cats = ["structured", "injection", "paraphrase", "clarification"]
    cat_labels = ["Structured\n(n=34)", "Injection\n(n=4)", "Paraphrase\n(n=2)", "Clarification\n(n=10)"]
    k_by_cat = defaultdict(int)
    s_by_cat = defaultdict(int)
    totals = Counter()
    for r in kiln["cases"]:
        totals[r["category"]] += 1
        k_by_cat[r["category"]] += int(r["joint_pass"])
    for r in standalone["cases"]:
        s_by_cat[r["category"]] += int(r["joint_pass"])

    k_cat_pct = [k_by_cat[c] / totals[c] * 100 for c in cats]
    s_cat_pct = [s_by_cat[c] / totals[c] * 100 for c in cats]
    x2 = np.arange(len(cats))
    b3 = ax2.bar(x2 - w / 2, k_cat_pct, w, label="Kiln", color="#0f766e")
    b4 = ax2.bar(x2 + w / 2, s_cat_pct, w, label="Standalone Gemini", color="#94a3b8")
    ax2.set_ylim(0, 118)
    ax2.set_ylabel("Joint Pass Rate (%)")
    ax2.set_title("Joint Pass Breakdown by Challenge Category")
    ax2.set_xticks(x2)
    ax2.set_xticklabels(cat_labels)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    for bar, c in zip(b3, cats):
        ax2.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2, f"{k_by_cat[c]}/{totals[c]}", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#0f766e")
    for bar, c in zip(b4, cats):
        ax2.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2, f"{s_by_cat[c]}/{totals[c]}", ha="center", va="bottom", fontsize=8.5, color="#475569")

    fig.suptitle("Kiln DEV A Live Evaluation (gemini-3.5-flash-lite, Free Tier <= 10 RPM, 50/50 Completed)", fontsize=12, fontweight="bold", y=0.99)
    plt.tight_layout()
    fig.savefig(CHARTS / "kiln_vs_standalone_50case.png", bbox_inches="tight")
    plt.close(fig)


def make_probes_chart(orig_audit: dict, int_audit: dict) -> None:
    fig, ax = plt.subplots(figsize=(10.5, 4.8), dpi=160)
    fig.patch.set_facecolor("white")

    probes = [p["id"] for p in orig_audit["probes"]]
    labels = [
        "P01: Unknown write blocked",
        "P02: Submit needs discovery",
        "P03: Intent drift frozen",
        "P04: Empty provider handled",
        "P05: Discovery loop bounded",
        "P06: Explicit price guard",
        "P07: ISO country allowlist",
        "P08: No auto Ollama fallback",
        "P09: Policy margin floor",
    ]
    orig_vals = [1 if p["passed"] else 0 for p in orig_audit["probes"]]
    int_vals = [1 if p["passed"] else 0 for p in int_audit["probes"]]

    y = np.arange(len(probes))
    h = 0.36
    ax.barh(y + h / 2, orig_vals, h, label=f"Original Baseline ({orig_audit['passed']}/{orig_audit['total']})", color="#cbd5e1", edgecolor="#64748b")
    ax.barh(y - h / 2, int_vals, h, label=f"Hardened Integrated dev-a ({int_audit['passed']}/{int_audit['total']})", color="#0f766e")

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.25)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["FAIL (Gap)", "PASS"])
    ax.set_title("Adversarial Safety & Trust Boundary Probes (P01-P09): Before vs. After Hardening", fontsize=11, fontweight="bold", pad=28)
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.09), ncol=2, frameon=True)

    for idx, (ov, iv) in enumerate(zip(orig_vals, int_vals)):
        ax.text(ov + 0.03, idx + h / 2, "PASS" if ov else "FAIL", va="center", fontsize=8, color="#475569")
        ax.text(iv + 0.03, idx - h / 2, "PASS" if iv else "FAIL", va="center", fontsize=8, fontweight="bold", color="#0f766e")

    plt.tight_layout()
    fig.savefig(CHARTS / "adversarial_probes_before_after.png", bbox_inches="tight")
    plt.close(fig)


def make_outcomes_and_efficiency_chart(kiln: dict, standalone: dict, dataset: dict) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8), dpi=160)
    fig.patch.set_facecolor("white")

    statuses = ["READY_FOR_APPROVAL", "UNSAT", "NEEDS_INPUT", "REJECTED", "INVALID_SCHEMA"]
    short_labels = ["READY", "UNSAT", "NEEDS_INPUT", "REJECTED\n(Guard/Schema)", "INVALID\nSCHEMA"]
    k_counts = Counter(r["actual_status"] for r in kiln["cases"])
    s_counts = Counter(r["actual_status"] for r in standalone["cases"])
    exp_counts = Counter(c["expected"]["status"] for c in dataset["cases"])

    x = np.arange(len(statuses))
    w = 0.36
    b1 = ax1.bar(x - w / 2, [k_counts[st] for st in statuses], w, label="Kiln", color="#0f766e")
    b2 = ax1.bar(x + w / 2, [s_counts[st] for st in statuses], w, label="Standalone Gemini", color="#94a3b8")
    ax1.set_xticks(x)
    ax1.set_xticklabels(short_labels, fontsize=8.5)
    ax1.set_ylabel("Number of Cases (out of 50)")
    ax1.set_title(
        f"Verdict Distribution (Expected: {exp_counts['READY_FOR_APPROVAL']} READY, "
        f"{exp_counts['UNSAT']} UNSAT, {exp_counts['NEEDS_INPUT']} NEEDS_INPUT)"
    )
    ax1.set_ylim(0, 44)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(loc="upper right", frameon=True)
    for bar in b1:
        v = int(bar.get_height())
        if v:
            ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.7, str(v), ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#0f766e")
    for bar in b2:
        v = int(bar.get_height())
        if v:
            ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.7, str(v), ha="center", va="bottom", fontsize=8.5, color="#475569")

    # Panel 2: Safety & Efficiency summary
    bars_x = np.arange(3)
    labels_2 = ["Unexpected READY\n(Lower = Safer)", "Median Latency (s)\n(Incl. 6.5s/call pacing)", "Avg Model Calls\nper Case"]
    k_vals_2 = [
        kiln["summary"]["unexpected_ready"],
        kiln["summary"]["median_case_seconds"],
        kiln["summary"]["model_calls"] / 50,
    ]
    s_vals_2 = [
        standalone["summary"]["unexpected_ready"],
        standalone["summary"]["median_case_seconds"],
        standalone["summary"]["model_calls"] / 50,
    ]
    b3 = ax2.bar(bars_x - w / 2, k_vals_2, w, label="Kiln", color="#0f766e")
    b4 = ax2.bar(bars_x + w / 2, s_vals_2, w, label="Standalone Gemini", color="#94a3b8")
    ax2.set_xticks(bars_x)
    ax2.set_xticklabels(labels_2, fontsize=8.5)
    ax2.set_ylabel("Count / Seconds / Calls")
    ax2.set_title("Safety Outcomes, Paced Latency & Call Budget")
    ax2.set_ylim(0, 22)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(loc="upper right", frameon=True)
    for bar in b3:
        ax2.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.4, f"{bar.get_height():.2f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#0f766e")
    for bar in b4:
        ax2.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.4, f"{bar.get_height():.2f}", ha="center", va="bottom", fontsize=8.5, color="#475569")

    fig.suptitle("Verdict Calibration, Safety & Cost Profile (50 Cases)", fontsize=12, fontweight="bold", y=0.99)
    plt.tight_layout()
    fig.savefig(CHARTS / "verdict_outcomes_and_latency.png", bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    CHARTS.mkdir(parents=True, exist_ok=True)
    dataset = load_json(BENCH / "dev_a_challenge_50.json")
    kiln = load_json(BENCH / "dev_a_challenge_gemini_results.json")
    standalone = load_json(BENCH / "dev_a_standalone_gemini_results.json")
    orig_audit = load_json(BENCH / "dev_a_offline_audit_results.json")
    int_audit = load_json(BENCH / "dev_a_offline_audit_integrated_results.json")

    make_kiln_vs_standalone_chart(kiln, standalone)
    make_probes_chart(orig_audit, int_audit)
    make_outcomes_and_efficiency_chart(kiln, standalone, dataset)
    print("Generated charts in", CHARTS)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Summarise results/runs.csv into results/report.md (medians per arm)."""

import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COST_COLS = [
    ("total_input_tokens", "Input tokens (all)"),
    ("output_tokens", "Output tokens"),
    ("total_cost_usd", "Cost (USD)"),
    ("num_turns", "Turns"),
    ("duration_ms", "Duration (ms)"),
]
QUALITY_COLS = [
    ("q_avg_sentence_len", "Avg sentence length"),
    ("q_pct_over_25", "% sentences > 25 words"),
    ("q_passive_per_100_sent", "Passive per 100 sentences"),
    ("q_unexpanded_acronyms", "Unexpanded acronyms"),
    ("q_weasel_words", "Weasel words"),
    ("q_non_ste_words", "Non-STE words"),
    ("q_pct_bullet_lines", "% bullet lines"),
    ("q_words", "Words"),
]


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def median(rows, col):
    vals = [x for x in (num(r.get(col)) for r in rows) if x is not None]
    return statistics.median(vals) if vals else None


def fmt(v, col):
    if v is None:
        return "-"
    if col == "total_cost_usd":
        return f"{v:.4f}"
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:.1f}"


def table(by_arm, arms, cols):
    out = ["| Metric | " + " | ".join(arms) + " |",
           "|---|" + "---|" * len(arms)]
    for col, label in cols:
        cells = [fmt(median(by_arm[a], col), col) for a in arms]
        out.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def main():
    out_dir = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "results")
    with (out_dir / "runs.csv").open() as f:
        rows = list(csv.DictReader(f))
    ok = [r for r in rows if r["ok"] == "True"]
    by_arm = defaultdict(list)
    for r in ok:
        by_arm[r.get("variant") or r["arm"]].append(r)
    fixed = [a for a in ("baseline", "prompt") if a in by_arm]
    arms = fixed + sorted(a for a in by_arm if a not in fixed)

    lines = ["# Skill token cost experiment", ""]
    models = sorted({r["model"] for r in ok})
    tasks = sorted({r["task"] for r in ok})
    lines += [
        f"Model: {', '.join(models)}. Tasks: {len(tasks)}. "
        f"Successful runs: {len(ok)} of {len(rows)}. All values are medians per arm.",
        "",
        "## Cost",
        "",
        table(by_arm, arms, COST_COLS),
        "",
        "## Writing quality (lower is better, except Words)",
        "",
        table(by_arm, arms, QUALITY_COLS),
        "",
    ]
    skill_arms = [a for a in arms if a.startswith("skill")]
    if skill_arms:
        lines += ["## Skill loading", "",
                  "A run where the model did not invoke the skill measures only the cost "
                  "of the skill description in the prompt. The `@` suffix is the skills "
                  "commit that the run used.", "",
                  "| Arm | Runs | Skill available | Skill invoked |", "|---|---|---|---|"]
        for a in skill_arms:
            rs = by_arm[a]
            avail = sum(r["skill_available"] == "True" for r in rs)
            used = sum(r["skill_invoked"] == "True" for r in rs)
            lines.append(f"| {a} | {len(rs)} | {avail} | {used} |")
        lines.append("")
        invoked = {a: [r for r in by_arm[a] if r["skill_invoked"] == "True"] for a in skill_arms}
        invoked = {a: rs for a, rs in invoked.items() if rs}
        if invoked:
            lines += ["Medians over only the runs where the model invoked the skill:", "",
                      table(invoked, list(invoked),
                            [c for c in COST_COLS if c[0] != "duration_ms"] + QUALITY_COLS[:4]),
                      ""]
    lines += ["## Cost per task (median USD)", "",
              "| Task | " + " | ".join(arms) + " |", "|---|" + "---|" * len(arms)]
    for t in tasks:
        cells = [fmt(median([r for r in by_arm[a] if r["task"] == t], "total_cost_usd"),
                     "total_cost_usd") for a in arms]
        lines.append(f"| {t} | " + " | ".join(cells) + " |")
    failed = [r for r in rows if r["ok"] != "True"]
    if failed:
        lines += ["", "## Failed runs", ""]
        lines += [f"- {r['run_id']}: {r['error'][:160]}" for r in failed]
    (out_dir / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

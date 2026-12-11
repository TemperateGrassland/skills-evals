#!/usr/bin/env python3
"""Run each writing task under each arm and record tokens, cost and quality.

Arms:
  baseline  no custom prompt
  prompt    --append-system-prompt "Use ASD-STE100."
  skill     the sdlc-skills plugin loaded with --plugin-dir
  skill-forced
            the plugin, with the skill forced into the run. The default
            --force-mode slash starts the prompt with the skill's slash
            command, so Claude Code loads the skill text before the model
            starts. --force-mode tool instead adds a system prompt line that
            tells the model to call the Skill tool.

Every run is a fresh, isolated headless session: --bare, a new empty
CLAUDE_CONFIG_DIR, an empty working directory and no session persistence.
All arms get the same tool set (only the Skill tool), so the only difference
between arms is the prompt or the plugin.
"""

import argparse
import csv
import json
import os
import random
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from metrics import score  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "agent-writing-style"
ARMS = ("baseline", "prompt", "skill", "skill-forced")
SKILL_ARMS = ("skill", "skill-forced")
SKILL_COMMAND = "/sdlc-skills:agent-writing-style"
SKILL_MARKERS = ("# Agent writing style", SKILL_NAME)
FORCE_TEXT = ("Before you write anything, invoke the sdlc-skills:agent-writing-style "
              "skill with the Skill tool. Then follow it and write the full document.")
# A run whose result has fewer words than this did not write the document.
MIN_WORDS = 40
FIELDS = [
    "run_id", "task", "arm", "variant", "plugin_ref", "repeat", "model", "ok", "error",
    "skill_available", "skill_invoked",
    "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
    "output_tokens", "total_input_tokens", "total_cost_usd",
    "num_turns", "duration_ms", "stop_reason", "terminal_reason",
    "permission_denials", "result_head",
    "q_words", "q_sentences", "q_avg_sentence_len", "q_max_sentence_len",
    "q_pct_over_25", "q_pct_over_20", "q_passive_per_100_sent",
    "q_unexpanded_acronyms", "q_weasel_words", "q_non_ste_words",
    "q_pct_bullet_lines",
]


def get_plugin_dir(args) -> tuple[Path, str]:
    """Return the plugin directory and a short label for its version."""
    if args.plugin_dir:
        return Path(args.plugin_dir).resolve(), "local"
    cache = ROOT / ".cache" / "skills"
    if not cache.exists():
        cache.parent.mkdir(exist_ok=True)
        subprocess.run(
            ["git", "clone", "--quiet", args.skills_repo, str(cache)], check=True
        )
    git = ["git", "-C", str(cache)]
    subprocess.run(git + ["fetch", "--quiet", "origin", "+refs/heads/*:refs/remotes/origin/*"],
                   check=True)
    ref = args.plugin_ref
    if subprocess.run(git + ["rev-parse", "--verify", "--quiet", f"origin/{ref}"],
                      capture_output=True).returncode == 0:
        ref = f"origin/{ref}"
    subprocess.run(git + ["checkout", "--quiet", "--detach", ref], check=True)
    sha = subprocess.run(git + ["rev-parse", "--short=7", "HEAD"], check=True,
                         capture_output=True, text=True).stdout.strip()
    return cache / "plugins" / "sdlc-skills", sha


def variant_of(arm, plugin_label):
    return f"{arm}@{plugin_label}" if arm in SKILL_ARMS else arm


def build_cmd(arm, prompt, args, plugin_dir):
    if arm == "skill-forced" and args.force_mode == "slash":
        prompt = f"{SKILL_COMMAND}\n\n{prompt}"
    cmd = [
        args.claude_bin, "-p", prompt,
        "--bare",
        "--output-format", "stream-json", "--verbose",
        "--model", args.model,
        "--no-session-persistence",
        "--tools", "Skill",
        "--allowedTools", "Skill",
        "--max-turns", str(args.max_turns),
    ]
    if args.effort:
        cmd += ["--effort", args.effort]
    if arm == "prompt":
        cmd += ["--append-system-prompt", args.prompt_text]
    elif arm in SKILL_ARMS:
        cmd += ["--plugin-dir", str(plugin_dir)]
        if arm == "skill-forced" and args.force_mode == "tool":
            cmd += ["--append-system-prompt", args.force_text]
    return cmd


def parse_stream(lines):
    """Pull the result event and skill signals out of stream-json output."""
    result, available, invoked = None, False, False
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            blob = json.dumps(ev.get("skills", [])) + json.dumps(ev.get("slash_commands", []))
            available = available or SKILL_NAME in blob
        elif ev.get("type") == "assistant":
            for block in ev.get("message", {}).get("content", []) or []:
                if block.get("type") == "tool_use" and block.get("name") == "Skill":
                    if SKILL_NAME in json.dumps(block.get("input", {})):
                        invoked = True
        elif ev.get("type") == "user":
            # A slash command or a Skill tool result puts the skill text into
            # a user message.
            blob = json.dumps(ev.get("message", {}))
            if any(m in blob for m in SKILL_MARKERS):
                invoked = True
        elif ev.get("type") == "result":
            result = ev
    return result, available, invoked


def run_id_of(job, plugin_label):
    return f"{job['task']}__{variant_of(job['arm'], plugin_label)}__r{job['repeat']}"


def run_one(job, args, plugin_dir, plugin_label, out_dir):
    task_name, arm, rep = job["task"], job["arm"], job["repeat"]
    run_id = run_id_of(job, plugin_label)
    prompt = (ROOT / "tasks" / f"{task_name}.md").read_text()
    row = {"run_id": run_id, "task": task_name, "arm": arm,
           "variant": variant_of(arm, plugin_label),
           "plugin_ref": plugin_label if arm in SKILL_ARMS else "",
           "repeat": rep,
           "model": args.model, "ok": False, "error": ""}
    with tempfile.TemporaryDirectory() as cfg, tempfile.TemporaryDirectory() as cwd:
        env = dict(os.environ, CLAUDE_CONFIG_DIR=cfg)
        cmd = build_cmd(arm, prompt, args, plugin_dir)
        t0 = time.time()
        try:
            proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                                  stdin=subprocess.DEVNULL,
                                  text=True, timeout=args.timeout)
            stdout, stderr = proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as e:
            stdout, stderr = e.stdout or "", f"timeout after {args.timeout}s"
    (out_dir / "raw" / f"{run_id}.jsonl").write_text(stdout or "")
    result, available, invoked = parse_stream((stdout or "").splitlines())
    row["skill_available"], row["skill_invoked"] = available, invoked
    if result and not (result.get("usage") or {}).get("output_tokens"):
        result = dict(result, is_error=True)  # no model call happened
    if not result or result.get("is_error"):
        row["error"] = (stderr or json.dumps(result or {}))[:300].replace("\n", " ")
        row["duration_ms"] = int((time.time() - t0) * 1000)
        return row
    usage = result.get("usage", {})
    for k in ("input_tokens", "cache_creation_input_tokens",
              "cache_read_input_tokens", "output_tokens"):
        row[k] = usage.get(k, 0)
    row["total_input_tokens"] = sum(
        usage.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                  "cache_read_input_tokens"))
    row["total_cost_usd"] = result.get("total_cost_usd")
    row["num_turns"] = result.get("num_turns")
    row["duration_ms"] = result.get("duration_ms")
    row["stop_reason"] = result.get("stop_reason", "")
    row["terminal_reason"] = result.get("terminal_reason", result.get("subtype", ""))
    row["permission_denials"] = len(result.get("permission_denials") or [])
    text = result.get("result", "") or ""
    row["result_head"] = " ".join(text.split())[:100]
    (out_dir / "outputs" / f"{run_id}.md").write_text(text)
    row.update(score(text))
    row["ok"], row["error"] = check_output(row)
    return row


def check_output(row):
    """A run counts only if it wrote a document. Returns (ok, error)."""
    try:
        n = int(float(row.get("q_words") or 0))
    except ValueError:
        n = 0
    if n < MIN_WORDS:
        return False, (f"no document: {n} words in result "
                       f"(terminal_reason={row.get('terminal_reason') or '?'}, "
                       f"permission_denials={row.get('permission_denials') or 0})")
    return True, ""


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="claude-sonnet-5-5",
                   help="pin one model for all arms (default: %(default)s)")
    p.add_argument("--effort", default=None, help="optional --effort level")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--arms", nargs="+", default=list(ARMS), choices=ARMS,
                   help="arms to run (default: all). Example: --arms skill skill-forced")
    p.add_argument("--tasks", nargs="*", default=None,
                   help="task names without .md (default: all in tasks/)")
    p.add_argument("--prompt-text", default="Use ASD-STE100.")
    p.add_argument("--force-mode", choices=("slash", "tool"), default="slash",
                   help="how the skill-forced arm forces the skill (default: %(default)s)")
    p.add_argument("--force-text", default=FORCE_TEXT,
                   help="system prompt line for --force-mode tool")
    p.add_argument("--skills-repo", default="https://github.com/TemperateGrassland/skills")
    p.add_argument("--plugin-ref", default="main",
                   help="git ref of the skills repo to test (pin a commit for repeatable runs)")
    p.add_argument("--plugin-dir", default=None,
                   help="use a local plugin directory instead of cloning")
    p.add_argument("--out", default="results")
    p.add_argument("--jobs", type=int, default=2, help="parallel runs")
    p.add_argument("--max-turns", type=int, default=4)
    p.add_argument("--timeout", type=int, default=300)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--claude-bin", default="claude")
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan and one command per arm, then stop")
    args = p.parse_args()

    tasks = args.tasks or sorted(f.stem for f in (ROOT / "tasks").glob("*.md"))
    jobs = [{"task": t, "arm": a, "repeat": r}
            for r in range(1, args.repeats + 1) for t in tasks for a in args.arms]
    random.Random(args.seed).shuffle(jobs)  # spread arms over time

    out_dir = (ROOT / args.out).resolve()
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)
    (out_dir / "outputs").mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "runs.csv"
    done = set()
    if csv_path.exists():
        with csv_path.open() as f:
            reader = csv.DictReader(f)
            old_rows, old_fields = list(reader), reader.fieldnames
        changed = old_fields != FIELDS  # an older harness wrote fewer columns
        for r in old_rows:
            r.setdefault("variant", r["arm"])
            r.setdefault("plugin_ref", "")
            if r["ok"] == "True":
                ok, err = check_output(r)
                if not ok:  # an older harness accepted a run with no document
                    r["ok"], r["error"], changed = False, err, True
        if changed:
            with csv_path.open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
                w.writeheader()
                w.writerows(old_rows)
        done = {r["run_id"] for r in old_rows if r["ok"] == "True"}

    plugin_dir, plugin_label = (get_plugin_dir(args) if set(args.arms) & set(SKILL_ARMS)
                                else (None, ""))
    jobs = [j for j in jobs if run_id_of(j, plugin_label) not in done]
    print(f"{len(jobs)} runs to do ({len(done)} already done). Model: {args.model}."
          + (f" Plugin: {plugin_label}." if plugin_label else ""))
    if args.dry_run:
        for arm in args.arms:
            print(" ".join(build_cmd(arm, "<task>", args, plugin_dir)))
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY. --bare runs do not use a claude.ai login.")

    new_file = not csv_path.exists()
    with csv_path.open("a", newline="") as f, ThreadPoolExecutor(args.jobs) as pool:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if new_file:
            w.writeheader()
        futures = [pool.submit(run_one, j, args, plugin_dir, plugin_label, out_dir) for j in jobs]
        for i, fut in enumerate(as_completed(futures), 1):
            row = fut.result()
            w.writerow(row)
            f.flush()
            status = (f"${row.get('total_cost_usd')} out={row.get('output_tokens')}"
                      if row["ok"] else f"ERROR {row['error'][:120]}")
            skill = " skill-used" if row["skill_invoked"] else ""
            print(f"[{i}/{len(jobs)}] {row['run_id']}: {status}{skill}", flush=True)
    print(f"Wrote {csv_path}. Next: python3 scripts/report.py {args.out}")


if __name__ == "__main__":
    main()

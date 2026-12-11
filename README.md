# skills-evals

Experiments that measure what the [sdlc-skills](https://github.com/TemperateGrassland/skills) plugin costs and what it changes.

## Token cost experiment

The experiment compares four arms on the same writing tasks:

| Arm | What changes |
|---|---|
| `baseline` | Nothing. Claude Code runs with its default prompt. |
| `prompt` | The run adds `--append-system-prompt "Use ASD-STE100."` |
| `skill` | The run loads the `sdlc-skills` plugin with `--plugin-dir`. The model decides if it invokes the skill. |
| `skill-forced` | The run loads the plugin and starts the prompt with `/sdlc-skills:agent-writing-style`, so Claude Code loads the skill text before the model starts. Use this arm to measure the real effect of the skill. `--force-mode tool` instead tells the model to call the Skill tool. |

Each run is a fresh headless session. The harness uses `--bare`, a new empty `CLAUDE_CONFIG_DIR`, an empty working directory and `--no-session-persistence`. Your own `CLAUDE.md`, plugins and skills do not leak into any arm. All arms get the same tool set, which is only the `Skill` tool.

### Requirements

- Claude Code (`claude`) on your `PATH`.
- Python 3.10 or later. The scripts use only the standard library.
- `ANTHROPIC_API_KEY` in your environment. `--bare` does not use a claude.ai login, so the runs bill to that API key.

### Run it

```sh
export ANTHROPIC_API_KEY=...
# Check the plan and the exact commands. This makes no model calls.
python3 scripts/run.py --dry-run
# Smoke test: 1 task, 1 repeat, 3 runs.
python3 scripts/run.py --tasks 06-commit-message --repeats 1 --out results-smoke
# Full run: 6 tasks x 4 arms x 5 repeats = 120 runs.
python3 scripts/run.py --repeats 5 --model claude-sonnet-5-5 --plugin-ref <commit-sha>
python3 scripts/report.py results
```

`run.py` appends to `results/runs.csv` and skips runs that already succeeded, so you can stop it and start it again.

### Rerun only the skill arms

Use `--arms` to run a subset and add the rows to the same results:

```sh
python3 scripts/run.py --arms skill skill-forced --repeats 5 --plugin-ref <commit-sha>
python3 scripts/report.py results
```

The skill arms are labelled with the skills commit, for example `skill@a1b17b9`. Runs against a new commit do not replace older rows, so the report shows each skill version as its own column. Rows from the first version of this harness have no commit label and show as `skill`. Pin `--plugin-ref` to a commit of the skills repository so that you can repeat the experiment. Use `--plugin-dir` to test a local copy of the plugin before you push it.

### Runs with no document

A run counts only if its result has at least 40 words. A shorter run is marked `ok=False` with the reason, and the report lists it under "Failed runs" with the start of its result text. `run.py` checks older rows in `runs.csv` the same way, so the next call with the same arms runs them again. You do not need to delete rows by hand.

### Outputs

- `results/runs.csv`: one row per run with tokens, cost, turns, duration, skill signals and quality metrics.
- `results/raw/<run>.jsonl`: the full `stream-json` transcript of each run.
- `results/outputs/<run>.md`: the text that the model wrote.
- `results/report.md`: medians per arm, skill use and cost per task.

### What the metrics mean

Cost comes from the `result` event of `claude -p --output-format stream-json`. "Input tokens (all)" adds uncached, cache-write and cache-read input tokens. Cost alone favours the baseline, so `scripts/metrics.py` also scores each output:

- average sentence length and the share of sentences over 25 words and over 20 words;
- passive constructions per 100 sentences;
- acronyms with no expansion in parentheses at first use;
- weasel words and non-STE words from the skill's word lists;
- the share of lines that are bullets.

These metrics are heuristics, not a full ASD-STE100 checker. Read a sample of `results/outputs/` before you draw conclusions.

### Check that the skill loaded

`skill_available` is true when the init event lists `agent-writing-style`. `skill_invoked` is true when the model called the `Skill` tool for it. If the model does not invoke the skill, the `skill` arm measures only the cost of the skill description in the prompt. The report gives both counts for each skill arm, and medians over only the runs that invoked the skill.

### Tasks

`tasks/` holds six self-contained writing tasks: a pull request description, an incident summary, a design doc section, a runbook entry, release notes and a commit message. Add a task as a new Markdown file. The file content is the whole prompt.

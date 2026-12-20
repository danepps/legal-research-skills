#!/usr/bin/env python3
"""What a legal-research run actually cost, from the workflow's agent transcripts — run after every run.

Why (1.6.26): the workflow's budget guard can see only output tokens (`budget.spent()`, the one
figure the runtime exposes), and output is a small share of what a run costs: each agent re-reads
its whole context on every turn, so input and cache reads dominate. Two lean runs in November 2026
totaled 4.9M and 7.4M tokens counted once per response, against output in the tens of thousands
per model. This script totals each agent's input, cache writes, cache reads and output, and
reports them by phase, by agent kind and by model, so a memo's production footer can state the
cost and the read budget can be calibrated from measured runs.

The cost unit is the one cite-check's run_usage.py uses, INPUT-EQUIVALENT TOKENS: uncached input
+ cache writes + cache reads / 10 + output x 5, the Sonnet price ratios, so 1M is about three
dollars at Sonnet rates. It ignores the price differences between models (Fable and Opus cost
more per token than Sonnet, Haiku less), which is why the per-model table gives raw counts too.

One response is ONE turn: the transcript logs a response on one line per content block, each
repeating the response's usage, so lines are grouped by message id before summing (a per-line sum
doubled the figures of the first memo that reported a transcript total, 2026-11-16).

Usage:
    python3 run_usage.py <transcript dir>           # the dir the Workflow launch result names
    python3 run_usage.py <transcript dir> --json    # machine-readable

The transcript dir holds journal.jsonl (label and phase per agent) and agent-*.jsonl (one message
per line; assistant messages carry `usage` and `model`). Stdlib only; read-only.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import sys

CACHE_READ_WEIGHT = 0.1
OUTPUT_WEIGHT = 5.0
FIELDS = ("turns", "output", "input", "cacheWrite", "cacheRead", "iet")


def iet(out: int, inp: int, cw: int, cr: int) -> int:
    return int(round(inp + cw + cr * CACHE_READ_WEIGHT + out * OUTPUT_WEIGHT))


def agent_kind(label: str, phase: str) -> str:
    """legal-research.workflow.js's agent kinds, from the label it gives each agent (Scope, Draft
    and Finalize carry no label, so their phase names them)."""
    L = label or ""
    for prefix, kind in (("survey", "survey"), ("triage", "triage"), ("read", "read"), ("gapfill", "gapfill"),
                         ("cited-read", "citedRead"), ("named-retry", "namedRetry"), ("history-read", "historyRead"),
                         ("verify", "verify"), ("refute", "refute"), ("calibrate", "calibrate"),
                         ("finalize:revise", "callIn"), ("finalize:repair", "editRepair")):
        if L.startswith(prefix):
            return kind
    return {"Scope": "scope", "Draft": "draft", "Finalize": "finalize"}.get(phase or L, "other")


def _blank() -> dict:
    return {"agents": 0, **{k: 0 for k in FIELDS}}


def read_agent(path: str) -> dict:
    """Sum one agent transcript, counting each response once."""
    seen = set()
    tot = {k: 0 for k in FIELDS}
    by_model: dict = collections.OrderedDict()
    for n, line in enumerate(open(path, encoding="utf-8")):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        m = o.get("message") if isinstance(o.get("message"), dict) else None
        if not m or m.get("role") != "assistant" or not m.get("usage"):
            continue
        key = m.get("id") or f"line{n}"
        if key in seen:
            continue
        seen.add(key)
        u = m["usage"]
        row = {"turns": 1, "output": u.get("output_tokens", 0), "input": u.get("input_tokens", 0),
               "cacheWrite": u.get("cache_creation_input_tokens", 0), "cacheRead": u.get("cache_read_input_tokens", 0)}
        row["iet"] = iet(row["output"], row["input"], row["cacheWrite"], row["cacheRead"])
        mt = by_model.setdefault(m.get("model") or "?", {k: 0 for k in FIELDS})
        for k in FIELDS:
            tot[k] += row[k]
            mt[k] += row[k]
    return {**tot, "byModel": by_model}


def read_run(transcript_dir: str) -> dict:
    labels = {}
    jpath = os.path.join(transcript_dir, "journal.jsonl")
    if os.path.exists(jpath):
        for line in open(jpath, encoding="utf-8"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("type") == "started":
                labels[o.get("agentId")] = (o.get("label") or "", o.get("phase") or "")
    agents = []
    for f in sorted(glob.glob(os.path.join(transcript_dir, "agent-*.jsonl"))):
        aid = os.path.basename(f)[len("agent-"):-len(".jsonl")]
        a = read_agent(f)
        label, phase = labels.get(aid, ("", ""))
        agents.append({"id": aid, "label": label, "phase": phase or "?", "kind": agent_kind(label, phase), **a})
    by_phase: dict = collections.OrderedDict()
    by_kind: dict = collections.OrderedDict()
    by_model: dict = collections.OrderedDict()
    for a in agents:
        for table, key in ((by_phase, a["phase"]), (by_kind, a["kind"])):
            r = table.setdefault(key, _blank())
            r["agents"] += 1
            for k in FIELDS:
                r[k] += a[k]
        for model, mt in a["byModel"].items():
            r = by_model.setdefault(model, _blank())
            r["agents"] += 1
            for k in FIELDS:
                r[k] += mt[k]
    for r in by_kind.values():
        r["ietPerAgent"] = int(round(r["iet"] / r["agents"])) if r["agents"] else 0
    total = {k: sum(a[k] for a in agents) for k in FIELDS}
    total["agents"] = len(agents)
    return {"dir": transcript_dir, "agents": agents, "byPhase": by_phase, "byKind": by_kind, "byModel": by_model, "total": total}


def footer_line(run: dict) -> str:
    """One line for the memo's Production details."""
    t = run["total"]
    models = "; ".join(f"{m} {r['output']:,} out / {r['input'] + r['cacheWrite'] + r['cacheRead']:,} in"
                       for m, r in sorted(run["byModel"].items(), key=lambda kv: -kv[1]["iet"]))
    return (f"measured {t['iet']:,} input-equivalent tokens (run_usage.py: {t['agents']} agents, {t['turns']} turns; "
            f"output {t['output']:,}; by model: {models})")


def render(run: dict) -> str:
    lines = []
    t = run["total"]
    head = f"{'':12} {'agents':>6} {'turns':>6} {'output':>9} {'input+cw':>11} {'cache_r':>11} {'IET':>11}"

    def row(name, r):
        return f"{name[:12]:12} {r['agents']:6} {r['turns']:6} {r['output']:9} {r['input'] + r['cacheWrite']:11} {r['cacheRead']:11} {r['iet']:11}"

    for title, table in (("phase", run["byPhase"]), ("kind", run["byKind"]), ("model", run["byModel"])):
        lines.append(head.replace(" " * 12, f"{title:12}", 1))
        for k, r in sorted(table.items(), key=lambda kv: -kv[1]["iet"]):
            lines.append(row(k, r))
        lines.append(row("TOTAL", t))
        lines.append("")
    lines.append(f"measured: {t['iet']:,} input-equivalent tokens (about ${t['iet'] / 1_000_000 * 3:.2f} at Sonnet rates; "
                 f"models priced above Sonnet cost more); {t['agents']} agents, {t['turns']} turns")
    lines.append("footer: " + footer_line(run))
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    d = argv[1]
    if not os.path.isdir(d):
        print(f"not a directory: {d}", file=sys.stderr)
        return 2
    run = read_run(d)
    if "--json" in argv:
        print(json.dumps({**run, "footer": footer_line(run)}, ensure_ascii=False))
    else:
        print(render(run))
    return 0


if __name__ == "__main__":
    # python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
    import os
    import sys
    _here = os.path.dirname(os.path.realpath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main(sys.argv))

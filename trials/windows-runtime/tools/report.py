"""Gather the trial's results from every job into one summary.

    python report.py <folder holding each job's results folder> <summary.md> <summary.json>

Reads, per suite job, status.json and the run_tests.py logs it names; from the prepare job,
fetch.json and embed-check.json; and the two PDF tool outputs, which it compares.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import samples  # noqa: E402

LINE = re.compile(r"^  (ok|FAILED \(exit -?\d+\))\s+(\S.*)$")


def parse_suite(log: Path) -> dict:
    if not log.exists():
        return {"ran": False}
    text = log.read_text(encoding="utf-8", errors="replace")
    tests = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if m:
            tests[m.group(2).strip().replace("\\", "/")] = "ok" if m.group(1) == "ok" else m.group(1)
    summary = [l.strip() for l in text.splitlines()
               if re.match(r"^\s+\d+ (test programs|Python files|relative Markdown|SKILL\.md|Codex UI)", l)
               or l.strip().startswith(("plugin ", "OK", "FAIL"))]
    failed = sorted(k for k, v in tests.items() if v != "ok")
    return {"ran": True, "programs": len(tests), "passed": len(tests) - len(failed), "failed": failed,
            "summary_lines": summary[-12:]}


def main(argv: list[str]) -> int:
    root, md_out, json_out = Path(argv[0]), Path(argv[1]), Path(argv[2])
    out: dict = {"jobs": {}}
    lines = ["# Windows runtime trial: summary", ""]
    for status in sorted(root.rglob("status.json")):
        st = json.loads(status.read_text(encoding="utf-8"))
        d = status.parent
        job = f"{st['form']} @ {st['place']}"
        st["suites"] = {k: parse_suite(d / v) for k, v in st.get("suite_logs", {}).items()}
        out["jobs"][job] = st
        lines += [f"## {job}", "", f"- base path ({st.get('base_len')} characters): `{st.get('base')}`",
                  f"- LongPathsEnabled: {st.get('longpaths')}",
                  f"- python: {st.get('python_info', '').strip()[:300]}"]
        for k, s in st["suites"].items():
            if s.get("ran"):
                lines.append(f"- suite ({k}): {s['passed']} of {s['programs']} test programs passed; "
                             f"exit {st['steps'].get('suite-' + k, {}).get('exit')}")
                for f in s["failed"]:
                    lines.append(f"  - FAILED {f}")
                for l in s["summary_lines"]:
                    lines.append(f"  - `{l}`")
        for name, step in st.get("steps", {}).items():
            if not name.startswith("suite-"):
                lines.append(f"- step {name}: exit {step.get('exit')}")
        for name in ("diff-writable.json", "diff-sealed.json", "diff-skills.json"):
            p = d / name
            if p.exists():
                dd = json.loads(p.read_text(encoding="utf-8"))
                lines.append(f"- {name}: {dd['added']} added, {dd['changed']} changed, {dd['removed']} removed "
                             f"(of {dd['before']} files)")
        lines.append("")
    lin = next((p for p in root.rglob("pdf-linux.json")), None)
    for p in root.rglob("pdf-windows.json"):
        if lin:
            c = samples.compare(json.loads(lin.read_text(encoding="utf-8")),
                                json.loads(p.read_text(encoding="utf-8")))
            out.setdefault("pdf_compare", {})[p.parent.name] = c
            lines.append(f"## PDF tools, Linux against Windows ({p.parent.name})")
            lines.append(f"{c['a_version']} against {c['b_version']}; same samples {c['same_samples']}: "
                         f"{c['same']} same text, {c['differ']} differ")
            for r in c["rows"]:
                if not r.get("same_text_after_line_endings"):
                    lines.append(f"- DIFF {r['run']}: {json.dumps(r.get('a'))} / {json.dumps(r.get('b'))}")
            lines.append("")
    md_out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    json_out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))

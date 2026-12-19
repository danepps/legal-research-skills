"""Gather the trial's results from every job into one summary.

    python report.py <folder holding each job's results folder> <summary.md> <summary.json>

Reads, per suite job, status.json, the run_tests.py logs it names and the JSON files the job
wrote; from the prepare job, fetch.json and the checks of the downloads; and the PDF tool
outputs of Linux and Windows, which it compares. The workflow prints the summary to the job's
log as well, since the log is what a reader without access to the artifacts can see.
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
REASON = re.compile(r"(\w+(Error|Exception)\b.*|^FAIL\b.*|^FAIL:.*|.*\bfailure\(s\).*)")


def load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def parse_suite(log: Path) -> dict:
    if not log.exists():
        return {"ran": False}
    text = log.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    tests = {}
    for line in lines:
        m = LINE.match(line)
        if m:
            tests[m.group(2).strip().replace("\\", "/")] = "ok" if m.group(1) == "ok" else m.group(1)
    # the failure section: "- <rel>:" then indented tail lines
    reasons: dict[str, list[str]] = {}
    tails: dict[str, list[str]] = {}
    current = None
    for line in lines:
        m = re.match(r"^- (\S.*\.py):$", line)
        if m:
            current = m.group(1).replace("\\", "/")
            reasons[current] = []
            continue
        if current and line.startswith("    "):
            r = REASON.search(line.strip())
            if r and r.group(0) not in reasons[current] and len(reasons[current]) < 4:
                reasons[current].append(r.group(0)[:220])
            if line.strip():
                tails.setdefault(current, []).append(line.strip()[:200])
        elif current and not line.startswith("    "):
            current = None
    summary = [l.strip() for l in lines
               if re.match(r"^\s+\d+ (test programs|Python files|relative Markdown|SKILL\.md|Codex UI)", l)
               or l.startswith(("FAILED:", "All checks passed"))]
    crashed = "Traceback (most recent call last)" in text and not summary
    failed = sorted(k for k, v in tests.items() if v != "ok")
    return {"ran": True, "programs": len(tests), "passed": len(tests) - len(failed), "failed": failed,
            "reasons": {k: reasons.get(k) or tails.get(k, [])[-3:] for k in failed}, "summary_lines": summary,
            "run_tests_crashed": crashed, "last_lines": lines[-6:] if crashed else []}


def diff_line(d: Path, name: str) -> str | None:
    dd = load(d / name)
    if not dd:
        return None
    s = f"{name}: {dd['added']} added, {dd['changed']} changed, {dd['removed']} removed (of {dd['before']} files)"
    if dd.get("added_by_folder"):
        s += "; added, by folder: " + json.dumps(dd["added_by_folder"])[:400]
    if dd.get("changed_files"):
        s += "; changed e.g. " + ", ".join(dd["changed_files"][:3])
    return s


def main(argv: list[str]) -> int:
    root, md_out, json_out = Path(argv[0]), Path(argv[1]), Path(argv[2])
    out: dict = {"jobs": {}}
    L = ["# Windows runtime trial: summary", ""]

    prep = next(root.rglob("fetch.json"), None)
    if prep:
        f = load(prep)
        out["fetch"] = f
        L += ["## Downloads and sizes", ""]
        for k, v in f["downloads"].items():
            L.append(f"- {k}: {v['status']}; sha256 {v['sha256']}; md5 {v['md5']}; {v['size']} bytes")
        for k, v in f["sizes"].items():
            L.append(f"- size {k}: {json.dumps(v)}")
        for k, v in f["forms"].items():
            L.append(f"- form {k}: {json.dumps(v, ensure_ascii=False)[:900]}")
        pc = f.get("poppler_closure", {})
        L.append(f"- poppler carried: {', '.join(pc.get('carried', []))}")
        L.append(f"- poppler imports from Windows: {', '.join(pc.get('imports_from_outside', []))}")
        for extra in ("embed-check.txt", "asset-digests.txt"):
            p = prep.parent / extra
            if p.exists():
                L += ["", f"{extra}:", "```", p.read_text(encoding="utf-8-sig", errors="replace").strip(), "```"]
        L.append("")

    for status in sorted(root.rglob("status.json")):
        st = load(status)
        d = status.parent
        job = f"{st['form']} @ {st['place']}"
        st["suites"] = {k: parse_suite(d / v) for k, v in (st.get("suite_logs") or {}).items()}
        out["jobs"][job] = st
        L += [f"## {job}", "", f"- base path ({st.get('base_len')} characters): `{st.get('base')}`",
              f"- LongPathsEnabled: {st.get('longpaths')}; carried folder: {st.get('runtime_size')}",
              f"- python: {(st.get('python_info') or '').strip()[:700]}",
              f"- stdlib modules: {(st.get('imports') or '').strip()[:400]}",
              f"- long path probe: {(st.get('long_path_probe') or '').strip()[:300]}",
              f"- seal probe: {(st.get('seal_probe') or '')[:200]}",
              f"- shells: {st.get('shells')}"]
        for c in st.get("commands") or []:
            L.append(f"- on PATH: {c}")
        for k, s in st["suites"].items():
            if not s.get("ran"):
                continue
            L.append(f"- suite ({k}): {s['passed']} of {s['programs']} test programs passed; "
                     f"exit {st['steps'].get('suite-' + k, {}).get('exit')}"
                     + ("; run_tests.py itself stopped with a traceback" if s["run_tests_crashed"] else ""))
            for f in s["failed"]:
                L.append(f"  - FAILED {f}: {' | '.join(s['reasons'].get(f, []))}")
            for l in s["summary_lines"]:
                L.append(f"  - `{l}`")
            for l in s["last_lines"]:
                L.append(f"  - last: `{l.strip()[:250]}`")
        for name, step in (st.get("steps") or {}).items():
            if not name.startswith("suite-"):
                L.append(f"- step {name}: exit {step.get('exit')} ({step.get('seconds')} s)")
        for name in ("diff-probes.json", "diff-writable.json", "diff-uv-unsealed.json", "diff-restored.json",
                     "diff-sealed.json", "diff-skills.json", "diff-after-uv.json"):
            s = diff_line(d, name)
            if s:
                L.append(f"- {s}")
        for name in ("hooks.txt", "shell-commands.txt"):
            p = d / name
            if p.exists():
                t = p.read_text(encoding="utf-8", errors="replace").splitlines()
                fails = [l for l in t if l.startswith(("FAIL", "skip"))]
                L.append(f"- {name}: {sum(1 for l in t if l.startswith('ok '))} ok, {len(fails)} FAIL/skip"
                         + "".join(f"\n  - `{l[:240]}`" for l in fails[:12]))
        for uvname in ("uv-unsealed.json", "uv.json"):
            uv = load(d / uvname)
            if not uv:
                continue
            L.append(f"- {uvname}:")
            for k, v in uv.items():
                status_ = v.get("exit", v.get("replied"))
                txt = (v.get("stdout") or "").strip().splitlines()[-1:] if status_ in (0, True) else \
                      ((v.get("stderr") or v.get("stdout") or "").strip().splitlines()[-3:])
                extra = f"; pdf changed {v['pdf_changed']}" if "pdf_changed" in v else ""
                extra += f"; server {v.get('serverInfo')}" if "replied" in v else ""
                L.append(f"  - uv {k}: {status_} ({v.get('seconds')} s){extra}: {' / '.join(x[:300] for x in txt)}")
        deps = load(d / "deps.json")
        if deps:
            L.append(f"- DLL check: {deps['program_files']} program files, {len(deps['problems'])} problems"
                     + "".join(f"\n  - {p}" for p in deps["problems"][:30]))
        sig = load(d / "signatures.json")
        if sig:
            rows = sig if isinstance(sig, list) else [sig]
            counts: dict[str, int] = {}
            for r in rows:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            L.append(f"- Authenticode: {counts}")
            signers = sorted({(r['signer'].split(',')[0]) for r in rows if r["status"] == "Valid"})
            L.append(f"  - signers: {signers}")
            L.append(f"  - signed files: {', '.join(r['file'] for r in rows if r['status'] == 'Valid')}")
        L.append("")

    lin = next(root.rglob("pdf-linux.json"), None)
    for p in root.rglob("pdf-windows.json"):
        if lin:
            c = samples.compare(load(lin), load(p))
            out.setdefault("pdf_compare", {})[p.parent.name] = c
            L.append(f"## PDF tools, Linux against Windows ({p.parent.name})")
            L.append(f"{c['a_version']} against {c['b_version']}; same samples {c['same_samples']}: "
                     f"{c['same']} same text, {c['differ']} differ; Windows output with CRLF in "
                     f"{sum(1 for r in c['rows'] if r.get('crlf', [0, 0])[1])} runs")
            for r in c["rows"]:
                if not r.get("same_text_after_line_endings"):
                    L.append(f"- DIFF {r['run']}: exit {r.get('exit')}: {json.dumps(r.get('a'))} / {json.dumps(r.get('b'))}")
            L.append("")
    md_out.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    json_out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))

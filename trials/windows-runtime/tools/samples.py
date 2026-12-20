"""Make the sample PDFs the skills' tests use, run pdftotext and pdfinfo on them, record the output.

    python samples.py --repo <skills checkout> --work <empty folder> --out pdf-<system>.json [--bin <poppler bin>]
    python samples.py compare a.json b.json --out compare.json

The skills' tests write their PDFs at run time; there is no PDF file in the repository. This
script takes the generating functions from the test files themselves (build_pdf in
claude-code/skills/legal-research/test_fetch_page.py, synthetic_pdf and the QUOTE constant in
claude-code/skills/cite-check/scripts/test_local_lookup.py) by reading their source, so the
PDFs are byte for byte the ones the tests make. Each tool is run with the argument lists the
skills use (fetch_page.py, zotero_lookup.py, check_memo_quotes.py, fetch_source.py).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def load_functions(path: Path, names: set[str]) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    keep = [n for n in tree.body
            if (isinstance(n, ast.FunctionDef) and n.name in names)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets))]
    ns: dict = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]), str(path), "exec"), ns)  # noqa: S102
    return ns


def make_samples(repo: Path, work: Path) -> dict[str, Path]:
    fp = load_functions(repo / "claude-code/skills/legal-research/test_fetch_page.py", {"build_pdf"})
    ll = load_functions(repo / "claude-code/skills/cite-check/scripts/test_local_lookup.py",
                        {"synthetic_pdf", "QUOTE"})
    out = {"five.pdf": work / "five.pdf", "symbols.pdf": work / "symbols.pdf",
           "article.pdf": work / "article.pdf", "scan.pdf": work / "scan.pdf", "crop.pdf": work / "crop.pdf"}
    fp["build_pdf"](str(out["five.pdf"]), 5)
    fp["build_pdf"](str(out["symbols.pdf"]), 1, line="Page %d of %d says \\247 2 \\252holds\\272")
    out["article.pdf"].write_bytes(ll["synthetic_pdf"]())
    out["scan.pdf"].write_bytes(ll["synthetic_pdf"](False))
    # Not a test's PDF: build_pdf with a second line 400 points lower, so that case-prep's
    # crop_pdf.py finds a content box over its 200-point minimum (used by uvcheck.py).
    fp["build_pdf"](str(out["crop.pdf"]), 2,
                    line="Page %d of %d top line) Tj 0 -400 Td (a bottom line wide enough to crop")
    return out


# Argument lists as the skills give them (the file name goes where PDF is; - is standard output).
RUNS = {
    "pdftotext -enc UTF-8 PDF -": ["pdftotext", "-enc", "UTF-8", "PDF", "-"],
    "pdftotext -enc UTF-8 -l 2 PDF -": ["pdftotext", "-enc", "UTF-8", "-l", "2", "PDF", "-"],
    "pdftotext -enc UTF-8 -f 6 -l 6 PDF -": ["pdftotext", "-enc", "UTF-8", "-f", "6", "-l", "6", "PDF", "-"],
    "pdftotext -l 40 PDF OUT": ["pdftotext", "-l", "40", "PDF", "OUT"],
    "pdftotext -layout PDF OUT": ["pdftotext", "-layout", "PDF", "OUT"],
    "pdfinfo -enc UTF-8 PDF": ["pdfinfo", "-enc", "UTF-8", "PDF"],
}
# pdfinfo lines that name the machine, the file's path or its times, not the PDF's content
VOLATILE = ("File size", "CreationDate", "ModDate", "Producer", "Creator")


def run_tools(samples: dict[str, Path], bindir: Path | None, work: Path) -> dict:
    results = {}
    for sname, pdf in samples.items():
        for rname, argv in RUNS.items():
            out = work / (pdf.stem + ".out.txt")
            if out.exists():
                out.unlink()
            exe = argv[0]
            if bindir is not None:
                exe = str(next(p for p in bindir.iterdir() if p.stem.lower() == argv[0]))
            cmd = [exe] + [str(pdf) if a == "PDF" else str(out) if a == "OUT" else a for a in argv[1:]]
            p = subprocess.run(cmd, capture_output=True, timeout=60)
            raw = out.read_bytes() if "OUT" in argv and out.exists() else p.stdout
            text = raw.decode("utf-8", errors="replace")
            if argv[0] == "pdfinfo":
                text = "\n".join(l for l in text.splitlines() if not l.startswith(VOLATILE))
            results[f"{sname} | {rname}"] = {
                "exit": p.returncode, "bytes": len(raw), "crlf": b"\r\n" in raw,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "text_lf": text.replace("\r\n", "\n"),
                "stderr": p.stderr.decode("utf-8", errors="replace").strip()[:300]}
    return results


def version(exe: str) -> str:
    p = subprocess.run([exe, "-v"], capture_output=True)
    return (p.stdout + p.stderr).decode("utf-8", errors="replace").strip().splitlines()[0]


def compare(a: dict, b: dict) -> dict:
    rows, same, differ = [], 0, 0
    for k in sorted(set(a["results"]) | set(b["results"])):
        x, y = a["results"].get(k), b["results"].get(k)
        if x is None or y is None:
            rows.append({"run": k, "result": "missing on one side"}); differ += 1; continue
        identical_bytes = x["sha256"] == y["sha256"]
        same_text = x["text_lf"] == y["text_lf"] and x["exit"] == y["exit"]
        row = {"run": k, "exit": [x["exit"], y["exit"]], "identical_bytes": identical_bytes,
               "same_text_after_line_endings": same_text, "crlf": [x["crlf"], y["crlf"]]}
        if not same_text:
            row["a"], row["b"] = x["text_lf"][:400], y["text_lf"][:400]
            differ += 1
        else:
            same += 1
        rows.append(row)
    return {"a": a["system"], "b": b["system"], "a_version": a["pdftotext_version"],
            "b_version": b["pdftotext_version"], "same_samples": a["samples"] == b["samples"],
            "same": same, "differ": differ, "rows": rows}


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == "compare":
        ap = argparse.ArgumentParser()
        ap.add_argument("a"); ap.add_argument("b"); ap.add_argument("--out", required=True)
        args = ap.parse_args(argv[1:])
        res = compare(json.loads(Path(args.a).read_text(encoding="utf-8")),
                      json.loads(Path(args.b).read_text(encoding="utf-8")))
        Path(args.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"{res['a']} ({res['a_version']}) against {res['b']} ({res['b_version']}): "
              f"same sample PDFs {res['same_samples']}; "
              f"{res['same']} runs give the same text, {res['differ']} differ")
        for r in res["rows"]:
            print(f"  {'same' if r.get('same_text_after_line_endings') else 'DIFF'}  bytes-identical={r.get('identical_bytes')}  crlf={r.get('crlf')}  {r['run']}")
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--bin")
    args = ap.parse_args(argv)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=False)
    bindir = Path(args.bin) if args.bin else None
    samples = make_samples(Path(args.repo), work)
    exe = str(next(p for p in bindir.iterdir() if p.stem.lower() == "pdftotext")) if bindir else shutil.which("pdftotext")
    res = {"system": platform.platform(), "pdftotext": exe, "pdftotext_version": version(exe),
           "samples": {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in samples.items()},
           "results": run_tools(samples, bindir, work)}
    Path(args.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{res['pdftotext_version']} at {exe}: {len(res['results'])} runs")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

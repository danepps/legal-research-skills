#!/usr/bin/env python3
"""Self-test for extract_proof.py --workflow-args (WIN5). Run: python3 test_extract_proof_workflow_args.py

The option replaced a `python3 -c` one-liner in proofread/SKILL.md step 3. Its line must be the
one-liner's line, byte for byte, and it must read proof.json as UTF-8 (the one-liner's bare
open() used the Windows code page). No network.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EXTRACT = os.path.join(HERE, "extract_proof.py")

# The one-liner as SKILL.md gave it before WIN5, with the proof.json path filled in.
ONE_LINER = ("import json;d=json.load(open(%r));print(json.dumps({'chunkFiles':d['chunk_files'],'lintFindings':d['lint_findings'],"
             "'headings':d['headings'],'noteParas':d['note_para'],'endnotes':d.get('endnotes',[]),'limitations':d.get('limitations',[]),"
             "'sha256':d['sha256'],'formatting':d['formatting'],'counts':{'paragraphs':d['paragraph_count'],'footnotes':d['footnote_count'],"
             "'endnotes':d.get('endnote_count',0),'words':d['word_count']}}))")

DRAFT = """# I. The Taxing Power

Courts have said \u201cthe power to tax involves the power to destroy.\u201d[^1] The statute, 26 U.S.C. \u00a7 501, says more \u2014 much more.[^2]

## A. Later Cases

The the Court narrowed it.[^3]

[^1]: McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819).
[^2]: See \u00a7 501(c)(3).
[^3]: Id. at 436.
"""

fails = 0


def check(name, cond, detail=""):
    global fails
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else "\n     " + repr(detail)[:400]))
    if not cond:
        fails += 1


TMP = tempfile.mkdtemp()
try:
    md = os.path.join(TMP, "draft.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(DRAFT)
    outdir = os.path.join(TMP, "proof")
    r = subprocess.run([sys.executable, "-B", EXTRACT, md, outdir], capture_output=True)
    check("fixture: the extractor ran", r.returncode == 0, r.stderr[-300:])

    new = subprocess.run([sys.executable, "-B", EXTRACT, "--workflow-args", outdir], capture_output=True)
    check("--workflow-args: exit 0", new.returncode == 0, new.stderr[-300:])
    args = json.loads(new.stdout.decode("ascii"))
    check("--workflow-args: the fields the workflow takes",
          sorted(args) == sorted(["chunkFiles", "lintFindings", "headings", "noteParas", "endnotes", "limitations",
                                  "sha256", "formatting", "counts"]) and args["counts"]["footnotes"] == 3, sorted(args))
    check("--workflow-args: one line of ASCII (other characters escaped)",
          new.stdout.count(b"\n") == 1 and all(b < 128 for b in new.stdout))
    if os.name != "nt":
        old = subprocess.run([sys.executable, "-B", "-c", ONE_LINER % os.path.join(outdir, "proof.json")], capture_output=True)
        check("--workflow-args: byte for byte the one-liner's line", old.returncode == 0 and new.stdout == old.stdout,
              (old.stdout[:200], new.stdout[:200]))
    r = subprocess.run([sys.executable, "-B", EXTRACT, "--workflow-args", os.path.join(TMP, "nowhere")], capture_output=True)
    check("--workflow-args: a folder with no proof.json fails", r.returncode != 0)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

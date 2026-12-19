#!/usr/bin/env python3
"""Self-test for --out FILE (WIN5) on the scripts whose output a SKILL file used to redirect with
`>`: citation_ledger.py (--compact, --render), prepare_support_units.py --compact,
local_lookup.py (--compact, --summary) and legal-research/zotero_servers.py.
Run: python3 test_out_option.py

--out writes what the script would print, as UTF-8 with \\n line ends. On macOS and Linux the
file must be byte for byte what `>` wrote (the standard output captured here); everywhere it must
be UTF-8, keep a section sign and curly quotation marks, and hold no \\r. No network.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LR = os.path.join(HERE, "..", "..", "legal-research")
sys.dont_write_bytecode = True

fails = 0


def check(name, cond, detail=""):
    global fails
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else "\n     " + repr(detail)[:400]))
    if not cond:
        fails += 1


DRAFT = """Courts have said \u201cthe power to tax involves the power to destroy.\u201d[^1] The statute, 26 U.S.C. \u00a7 501, says more.[^2] Scholars disagree.[^3]

[^1]: McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819).
[^2]: 26 U.S.C. \u00a7 501(c)(3) (2018); see Jane Doe, The Taxing Power \u2014 Reconsidered, 110 Harv. L. Rev. 815, 820 (1997).
[^3]: Doe, supra note 2, at 821.
"""

TMP = tempfile.mkdtemp()
ENV = dict(os.environ, HOME=TMP, USERPROFILE=TMP, PYTHONDONTWRITEBYTECODE="1")


def py(script, *args, cwd=None):
    return subprocess.run([sys.executable, script, *args], capture_output=True, env=ENV, cwd=cwd or TMP)


def compare(name, script, args, must_hold=()):
    """Run once printing to standard output and once with --out; compare."""
    shown = py(script, *args)
    out_file = os.path.join(TMP, "out-%d.txt" % compare.n)
    compare.n += 1
    written = py(script, *args, "--out", out_file)
    check("%s: exit status 0 both ways" % name, shown.returncode == 0 and written.returncode == 0,
          (shown.stderr[-300:], written.stderr[-300:]))
    data = open(out_file, "rb").read() if os.path.exists(out_file) else b""
    check("%s: --out prints nothing to standard output" % name, written.stdout == b"", written.stdout[:200])
    try:
        text = data.decode("utf-8")
        utf8 = True
    except UnicodeDecodeError:
        text, utf8 = "", False
    check("%s: the file is UTF-8 with \\n line ends" % name, utf8 and b"\r" not in data and data.endswith(b"\n"))
    for s in must_hold:
        check("%s: the file holds %r" % (name, s), s in text)
    if os.name != "nt":
        check("%s: the file is byte for byte what > wrote" % name, data == shown.stdout,
              (data[:200], shown.stdout[:200]))


compare.n = 0

try:
    md = os.path.join(TMP, "draft.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(DRAFT)
    ex = os.path.join(TMP, "extract.json")
    r = py(os.path.join(HERE, "extract_cites.py"), md, ex)
    check("fixture: extract_cites.py ran", r.returncode == 0, r.stderr[-300:])
    ledger = os.path.join(TMP, "ledger.json")
    r = py(os.path.join(HERE, "citation_ledger.py"), ex, ledger)
    check("fixture: citation_ledger.py wrote the full ledger", r.returncode == 0 and os.path.isfile(ledger), r.stderr[-300:])

    compare("citation_ledger.py --compact", os.path.join(HERE, "citation_ledger.py"), [ex, "--compact"], ["\u00a7", "\u2014"])
    compare("citation_ledger.py --render", os.path.join(HERE, "citation_ledger.py"), ["--render", ledger, "--extract", ex],
            ["\u00a7", "\u201c"])
    compare("prepare_support_units.py --compact", os.path.join(HERE, "prepare_support_units.py"), [ex, "--compact"], ["\u00a7"])

    report = os.path.join(TMP, "source_lookup.json")
    entry = {"matched": True, "origin": "local", "title": "The Taxing Power \u2014 Reconsidered", "creators": ["Doe"],
             "cite": "110 Harv. L. Rev. 815", "textPath": "/x/doe.txt", "textPages": 12, "textSource": "pdftotext",
             "fileName": "Doe \u2014 Taxing.pdf", "filePath": "/x/Doe \u2014 Taxing.pdf", "fileSha256": "0" * 64,
             "version": "published", "versionNote": "", "confirm": [], "candidates": [{"file": "a.pdf"}, {"file": "b.pdf"}]}
    with open(report, "w", encoding="utf-8") as f:
        json.dump({"sources": {"doe": entry}, "stats": {"matched": 1, "note": "\u00a7 ok"}, "folderErrors": []}, f, ensure_ascii=False)
    compare("local_lookup.py --compact", os.path.join(HERE, "local_lookup.py"), [report, "--compact"], ["\u2014"])
    compare("local_lookup.py --summary", os.path.join(HERE, "local_lookup.py"), [report, "--summary"], ["\u00a7"])

    compare("zotero_servers.py", os.path.join(LR, "zotero_servers.py"), ["--no-network", "--project", TMP])

    r = py(os.path.join(HERE, "citation_ledger.py"), ex, "--compact", "--out")
    check("--out with no file name is refused", r.returncode == 2 and b"--out needs a file name" in r.stderr, r.stderr[-200:])

    # --out-file (C5): the companion ledger is named after the draft, whose name may hold $ or a
    # backtick, which a shell changes inside double quotation marks; its path goes in a file. The
    # file holds the path with a byte-order mark and a final \r\n (both dropped).
    cl = os.path.join(HERE, "citation_ledger.py")
    via_out = os.path.join(TMP, "via-out.md")
    r1 = py(cl, "--render", ledger, "--extract", ex, "--out", via_out)
    named = os.path.join(TMP, "My Draft $5 `n \u2014 Citation Ledger (Claude).md")
    path_file = os.path.join(TMP, "ledger-path.txt")
    with open(path_file, "wb") as f:
        f.write(b"\xef\xbb\xbf" + named.encode("utf-8") + b"\r\n")
    r2 = py(cl, "--render", ledger, "--extract", ex, "--out-file", path_file)
    check("citation_ledger.py --render --out-file: writes to the path the file holds ($5, backtick), the same bytes as --out",
          r1.returncode == 0 and r2.returncode == 0 and r2.stdout == b"" and os.path.isfile(named)
          and open(named, "rb").read() == open(via_out, "rb").read(), (r2.returncode, r2.stderr[-300:]))
    r = py(cl, "--render", ledger, "--out", via_out, "--out-file", path_file)
    check("citation_ledger.py: --out and --out-file together are refused (exit 2), saying so",
          r.returncode == 2 and b"were both given" in r.stderr, r.stderr[-200:])
    r = py(cl, "--render", ledger, "--out-file", os.path.join(TMP, "missing.txt"))
    check("citation_ledger.py: a missing path file is refused (exit 2)", r.returncode == 2 and b"missing.txt" in r.stderr,
          r.stderr[-200:])
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

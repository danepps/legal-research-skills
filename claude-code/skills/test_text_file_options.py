#!/usr/bin/env python3
"""Self-test: free text passed in a file gives the same result as on the command line (WIN9,
2026-12-18). Run: python3 test_text_file_options.py

Words from a draft, a source or the user are written to a file with the Write tool and passed
with a file option, because a shell changes them on a command line (test_shell_neutral_commands.py
gives the reasons and runs some of these lines in PowerShell). This test checks, on any system:

- utf8_stdio.read_text_file strips exactly a leading byte-order mark and one final line break
  (\\n or \\r\\n), nothing else; read_text_lines splits one value per line and skips empty lines;
  a file that is not UTF-8 is refused with a plain message; the seven copies of utf8_stdio.py
  under claude-code/skills are identical;
- for each script given a file option, the same text through the command line and through the
  file gives identical output, for text holding straight and curly double and single quotation
  marks, $, a backtick, %, a backslash, &, a line break where the script allows one, and Greek,
  Arabic and CJK text: save_memo.py --header-file/--footer-file, md2docx.py --title-file,
  zotero_servers.py --match-file, library_inventory.py --grep-file, cl_case_tools.py --name-file,
  citeform.py journal-abbr --title-file, and verify_quotes.py's existing --json;
- both forms given together is refused (exit status 2) with a message naming both.

The command-line form is passed as a list of arguments (no shell), so it reaches the script
exactly; the comparison is between the script's two ways in. library_inventory.py and
cl_case_tools.py need the network for their real work, so their network calls are replaced in
the process and what is compared is the text each received. No network, no credentials.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent          # claude-code/skills
LR = HERE / "legal-research"
BL = HERE / "build-library"
VQ = HERE / "cite-check" / "scripts" / "verify_quotes.py"
sys.path.insert(0, str(LR))
import utf8_stdio  # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or not detail else "\n     " + repr(detail)[:1500]))
    if not ok:
        fails += 1


# Straight and curly double and single quotation marks, $ (also before a digit and as $env:), a
# backtick (also before n), %, backslashes, &, and Greek, Arabic and CJK text.
TEXT = ("He said \"stop\" and \u201cgo\u201d \u2014 it's \u2018fine\u2019, $1.50 $env:PATH `tick` `n 100% "
        "C:\\Users\\me & co \u65e5\u672c\u8a9e \u0395\u03bb\u03bb\u03ac\u03b4\u03b1 \u0627\u0644\u0639\u0631\u0628\u064a\u0629")
TEXT_2 = TEXT + "\nsecond line \u00a7 1983"      # with a line break, where a script allows one
TMP = Path(tempfile.mkdtemp(prefix="win9 text files \u2014 "))


def put(name, data):
    p = TMP / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return str(p)


def run(args, env=None, cwd=None):
    p = subprocess.run([sys.executable] + [str(a) for a in args], capture_output=True, env=env, cwd=cwd, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


try:
    # ---- the reader ----------------------------------------------------------------------------
    copies = sorted(HERE.rglob("utf8_stdio.py"))
    check("the seven copies of utf8_stdio.py are found", len(copies) == 7, [c.as_posix() for c in copies])
    first = copies[0].read_bytes()
    check("the copies of utf8_stdio.py are identical", all(c.read_bytes() == first for c in copies),
          [c.relative_to(HERE).as_posix() for c in copies if c.read_bytes() != first])

    rt = utf8_stdio.read_text_file
    for label, raw, want in (
        ("no final line break: unchanged", TEXT_2, TEXT_2),
        ("one final \\n: dropped", TEXT + "\n", TEXT),
        ("one final \\r\\n: dropped", TEXT + "\r\n", TEXT),
        ("two final \\n: one dropped, one kept", TEXT + "\n\n", TEXT + "\n"),
        ("a byte-order mark: dropped", "\ufeff" + TEXT + "\r\n", TEXT),
        ("spaces and tabs at both ends: kept", "  \t" + TEXT + " \t", "  \t" + TEXT + " \t"),
        ("a final lone \\r: kept", TEXT + "\r", TEXT + "\r"),
        ("inner \\r\\n and blank lines: kept", "a\r\n\r\nb\n", "a\r\n\r\nb"),
        ("a byte-order mark inside: kept", "a\ufeffb", "a\ufeffb"),
        ("an empty file: empty text", "", ""),
        ("only a final line break: empty text", "\n", ""),
        ("decomposed accent: not normalized", "e\u0301", "e\u0301"),
    ):
        got = rt(put("reader.txt", raw))
        check("read_text_file, " + label, got == want, (want, got))
    try:
        rt(put("latin1.txt", "caf\u00e9".encode("latin-1")))
        check("read_text_file refuses a file that is not UTF-8", False, "no error")
    except ValueError as e:
        check("read_text_file refuses a file that is not UTF-8, with a plain message", "not UTF-8" in str(e), str(e))
    got = utf8_stdio.read_text_lines(put("lines.txt", "\ufeff  kahan \r\nlenity\n\n\u201cclear statement\u201d\n"))
    check("read_text_lines: one value per line, empty lines skipped, spaces kept",
          got == ["  kahan ", "lenity", "\u201cclear statement\u201d"], got)
    try:
        utf8_stdio.text_argument("x", put("both.txt", "y"), "--opt", "--opt-file")
        check("text_argument refuses both forms", False)
    except ValueError as e:
        check("text_argument refuses both forms, naming them", "--opt and --opt-file were both given" in str(e), str(e))
    check("text_argument: neither form gives None", utf8_stdio.text_argument(None, None, "--opt", "--opt-file") is None)

    # ---- save_memo.py --header-file / --footer-file ----------------------------------------------
    memo = "# Venue\n\nBy: draft's own line\n\nBody \u201cquoted\u201d.\n"
    out_json = put("run output.json", json.dumps({"result": {"memo": memo}}))
    header = "Topic: " + TEXT + "\nDate: 2026-12-18\nBy: Claude"
    footer = "Production details: " + TEXT_2
    d1, d2 = TMP / "memo one.md", TMP / "memo two.md"
    r1 = run([LR / "save_memo.py", out_json, d1, "--header", header, "--footer", footer])
    r2 = run([LR / "save_memo.py", out_json, d2, "--header-file", put("h.txt", "\ufeff" + header + "\r\n"),
              "--footer-file", put("f.txt", footer + "\n")])
    j1, j2 = (json.loads(r[1]) if r[0] == 0 else {} for r in (r1, r2))
    for j in (j1, j2):
        j.pop("path", None)
    check("save_memo.py: --header/--footer and --header-file/--footer-file save the same file and summary",
          r1[0] == 0 and r2[0] == 0 and d1.read_bytes() == d2.read_bytes() and j1 == j2
          and header in d1.read_text(encoding="utf-8") and footer in d1.read_text(encoding="utf-8"), (r1, r2))
    r3 = run([LR / "save_memo.py", out_json, TMP / "memo three.md", "--header", "x", "--header-file", put("h3.txt", "y")])
    check("save_memo.py: --header with --header-file is refused (exit 2), saying both were given",
          r3[0] == 2 and "--header and --header-file were both given" in r3[2] and not (TMP / "memo three.md").exists(), r3)

    # ---- md2docx.py --title-file -----------------------------------------------------------------
    md_in = put("report.md", "# Report\n\nA line.\n")

    def document_xml(path):
        with zipfile.ZipFile(str(path)) as z:
            return z.read("word/document.xml")
    r1 = run([LR / "md2docx.py", md_in, TMP / "one.docx", TEXT])
    r2 = run([LR / "md2docx.py", md_in, TMP / "two.docx", "--title-file", put("t.txt", TEXT + "\n")])
    r2b = run([LR / "md2docx.py", "--title-file", put("t2.txt", TEXT), md_in, TMP / "three.docx"])
    check("md2docx.py: the title as the third argument and in --title-file (before or after the paths) "
          "give the same document",
          r1[0] == r2[0] == r2b[0] == 0 and document_xml(TMP / "one.docx") == document_xml(TMP / "two.docx")
          == document_xml(TMP / "three.docx") and "\"stop\"" in document_xml(TMP / "one.docx").decode("utf-8"),
          (r1, r2, r2b))
    r3 = run([LR / "md2docx.py", md_in, TMP / "four.docx", "A title", "--title-file", put("t3.txt", "B")])
    check("md2docx.py: a third argument with --title-file is refused (exit 2), saying both were given",
          r3[0] == 2 and "were both given" in r3[2] and not (TMP / "four.docx").exists(), r3)

    # ---- zotero_servers.py --match-file (a fake home and project, no network) --------------------
    home, project = TMP / "home", TMP / "project"
    home.mkdir()
    project.mkdir()
    (project / ".mcp.json").write_bytes(json.dumps({"mcpServers": {
        "zotero": {"env": {"ZOTERO_API_KEY": "k", "ZOTERO_LIBRARY_ID": "1", "ZOTERO_LIBRARY_TYPE": "user"}},
        "zotero-fccl": {"env": {"ZOTERO_API_KEY": "k", "ZOTERO_LIBRARY_ID": "88", "ZOTERO_LIBRARY_TYPE": "group"}},
        "zotero-group": {"env": {"ZOTERO_API_KEY": "k", "ZOTERO_LIBRARY_ID": "77", "ZOTERO_LIBRARY_TYPE": "group"}},
    }}).encode("utf-8"))
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
    desc = "the \u201cfccl\u201d one " + TEXT
    r1 = run([LR / "zotero_servers.py", "--no-network", "--project", project, "--match", desc], env=env)
    r2 = run([LR / "zotero_servers.py", "--no-network", "--project", project, "--match-file",
              put("desc.txt", desc + "\r\n")], env=env)
    check("zotero_servers.py: --match and --match-file give the same answer (and it finds the library)",
          r1[0] == r2[0] == 0 and r1[1] == r2[1] and json.loads(r1[1]).get("match", {}).get("server") == "zotero-fccl",
          (r1, r2))
    r3 = run([LR / "zotero_servers.py", "--no-network", "--project", project, "--match", "x", "--match-file",
              put("desc2.txt", "y")], env=env)
    check("zotero_servers.py: --match with --match-file is refused (exit 2), saying both were given",
          r3[0] == 2 and "--match and --match-file were both given" in r3[2], r3)

    # ---- library_inventory.py --grep-file (the Zotero API replaced in the process) ---------------
    sys.path.insert(0, str(BL))
    import library_inventory as li  # noqa: E402
    items = [{"data": {"key": "K%d" % i, "title": t, "date": "2020", "creators": [{"creatorType": "author", "lastName": "Doe"}],
                       "publicationTitle": "J."}, "meta": {}}
             for i, t in enumerate(["About $1.50 `tick` and \"stop\"", "\u65e5\u672c\u8a9e studies", "Unrelated work",
                                    "it's \u2018fine\u2019 & 100% C:\\Users\\me"])]
    li.api_key = lambda: "k"
    li.fetch_all = lambda base, key, path="items/top", query="": items
    li.pdf_parents = lambda base, key: set()

    def inventory(argv):
        buf, code = io.StringIO(), 0
        old = sys.argv
        sys.argv = ["library_inventory.py"] + argv
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()) as e:
                li.main()
        except SystemExit as x:
            code = x.code
        finally:
            sys.argv = old
        return code, buf.getvalue()
    terms = ["$1.50 `tick` and \"stop\"", "\u65e5\u672c\u8a9e", "it's \u2018fine\u2019 & 100% C:\\Users\\me"]
    c1, o1 = inventory(["--group", "1", "--grep"] + terms)
    c2, o2 = inventory(["--group", "1", "--grep-file", put("terms.txt", "\ufeff" + "\r\n".join(terms) + "\r\n\r\n")])
    check("library_inventory.py: --grep TERMS and --grep-file (one term per line) show the same rows",
          c1 == c2 == 0 and o1 == o2 and "TOTAL 3 " in o1, (c1, c2, o1, o2))
    c3, o3 = inventory(["--group", "1", "--grep", "x", "--grep-file", put("terms2.txt", "y")])
    check("library_inventory.py: --grep with --grep-file is refused (exit 2)", c3 == 2, (c3, o3))

    # ---- cl_case_tools.py --name-file (the commands replaced in the process) ---------------------
    import cl_case_tools as clt  # noqa: E402
    for name in ("cmd_citing", "cmd_history", "cmd_find", "cmd_pdf"):
        setattr(clt, name, lambda args: print(json.dumps({"cmd": args.cmd, "name": args.name})) or 0)

    def case_tools(argv):
        buf, code = io.StringIO(), None
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                code = clt.main(argv)
        except SystemExit as x:
            code = x.code
        return code, buf.getvalue()
    case_name = "United States v. $8,850 in U.S. Currency \u2014 In re \"Agent Orange\" \u201cProd.\u201d it's " + TEXT
    nf = put("name.txt", case_name + "\n")
    for cmd, a1, a2 in (("find", ["find", case_name], ["find", "--name-file", nf]),
                        ("citing", ["citing", "1 U.S. 1", "--name", case_name], ["citing", "1 U.S. 1", "--name-file", nf]),
                        ("history", ["history", "1 U.S. 1", "--name", case_name], ["history", "1 U.S. 1", "--name-file", nf]),
                        ("pdf", ["pdf", "1 U.S. 1", "--name", case_name], ["pdf", "1 U.S. 1", "--name-file", nf])):
        g1, g2 = case_tools(a1), case_tools(a2)
        check("cl_case_tools.py %s: the case name as an argument and in --name-file reach the command alike" % cmd,
              g1[0] == g2[0] == 0 and g1[1] == g2[1] and json.loads(g1[1])["name"] == case_name, (g1, g2))
    g3 = case_tools(["find", "A v. B", "--name-file", nf])
    check("cl_case_tools.py find: a name argument with --name-file is refused (exit 2)", g3[0] == 2, g3)
    g4 = case_tools(["citing", "1 U.S. 1", "--name", "A v. B", "--name-file", nf])
    check("cl_case_tools.py citing: --name with --name-file is refused (exit 2)", g4[0] == 2, g4)
    g5 = case_tools(["find", "--cite", "1 U.S. 1"])
    check("cl_case_tools.py find: no name at all is refused (exit 2)", g5[0] == 2, g5)

    # ---- citeform.py journal-abbr --title-file ----------------------------------------------------
    titles = ["Harvard Journal of Law & Public Policy", "The \"Green Bag\" \u2014 $1 `x` 100% a\\b",
              "\u0395\u03bb\u03bb\u03b7\u03bd\u03b9\u03ba\u03ae Law Review"]
    r1 = run([LR / "citeform.py", "journal-abbr"] + titles)
    r2 = run([LR / "citeform.py", "journal-abbr", "--title-file", put("journals.txt", "\n".join(titles) + "\n")])
    check("citeform.py journal-abbr: titles as arguments and in --title-file (one per line) give the same abbreviations",
          r1[0] == r2[0] == 0 and r1[1] == r2[1] and len(r1[1].splitlines()) == 3, (r1, r2))
    r3 = run([LR / "citeform.py", "journal-abbr", "Yale Law Journal", "--title-file", put("journals2.txt", "x")])
    check("citeform.py journal-abbr: a title argument with --title-file is refused (exit 2)",
          r3[0] == 2 and "were both given" in r3[2], r3)

    # ---- verify_quotes.py: a quotation as an argument and in --json --------------------------------
    source = put("source.txt", "Intro. " + TEXT_2.replace("\n", " ") + " Outro.\n")
    for label, quote in (("one line", TEXT), ("with a line break", TEXT_2), ("not in the source", "never \"said\" $9")):
        r1 = run([VQ, source, quote])
        r2 = run([VQ, source, "--json", put("q.json", json.dumps([{"quote": quote}], ensure_ascii=False))])
        check("verify_quotes.py, %s: the quotation as an argument and in --json give the same report" % label,
              r1[0] == r2[0] and r1[1] == r2[1] and json.loads(r1[1])["results"][0]["status"]
              in (("not_found",) if label == "not in the source" else ("verbatim", "normalized")), (r1, r2))
finally:
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

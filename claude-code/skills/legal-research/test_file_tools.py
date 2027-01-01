#!/usr/bin/env python3
"""Self-test for file_tools.py (WIN5): the snapshot, UTC time and copy-without-overwrite steps
that replaced `cp ... && chmod a-w`, `shasum -a 256`, `$(date -u ...)` and `cp -n` in the
cite-check and proofread SKILL files. Run: python3 test_file_tools.py

On macOS and Linux the results are compared with the commands they replace (cp, chmod, shasum,
date), where those are installed. No network.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "file_tools.py")
POSIX = os.name != "nt"

fails = 0


def check(name, cond, detail=""):
    global fails
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else "\n     " + repr(detail)[:400]))
    if not cond:
        fails += 1


def tool(*args):
    p = subprocess.run([sys.executable, "-B", TOOL, *args], capture_output=True)
    return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8", "replace")


def make_writable(path):
    if os.path.exists(path):
        os.chmod(path, stat.S_IMODE(os.stat(path).st_mode) | stat.S_IWUSR)


TMP = tempfile.mkdtemp()
try:
    # A draft name with a space and an em dash, as real drafts have; contents with a section sign.
    draft = os.path.join(TMP, "My Article \u2014 draft.docx")
    body = ("PK\x03\x04 fake docx \u00a7 1983 \u201cquoted\u201d\n" * 50).encode("utf-8")
    with open(draft, "wb") as f:
        f.write(body)
    os.chmod(draft, 0o644)
    # Windows keeps only a read-only flag, so the mode reads back as 0o666 there; on macOS and
    # Linux it is 0o644. Either way the snapshot must leave it as it was.
    draft_mode = stat.S_IMODE(os.stat(draft).st_mode)

    # ---- snapshot -----------------------------------------------------------------------
    snap = os.path.join(TMP, "scratch", "snapshot.docx")
    os.makedirs(os.path.dirname(snap))
    rc, out, err = tool("snapshot", draft, snap)
    info = json.loads(out) if rc == 0 else {}
    check("snapshot: exit 0, one JSON line", rc == 0 and out.count("\n") == 1, (rc, out, err))
    check("snapshot: the copy holds the draft's bytes", open(snap, "rb").read() == body)
    check("snapshot: sha256 is the copy's SHA-256", info.get("sha256") == hashlib.sha256(body).hexdigest(), info)
    check("snapshot: the copy is write-protected", info.get("read_only") is True and not os.access(snap, os.W_OK))
    check("snapshot: the draft is untouched (bytes and mode)",
          open(draft, "rb").read() == body and stat.S_IMODE(os.stat(draft).st_mode) == draft_mode
          and (draft_mode == 0o644 or not POSIX), oct(draft_mode))
    check("snapshot: utc is the time in the date -u form",
          re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", info.get("utc", "")) is not None, info)
    check("snapshot: output is ASCII", all(ord(c) < 128 for c in out), out)
    rc, out2, err2 = tool("snapshot", draft, snap)
    check("snapshot: an existing snapshot is refused, not replaced", rc == 1 and "already exists" in err2
          and open(snap, "rb").read() == body, (rc, err2))

    if POSIX and shutil.which("cp") and shutil.which("chmod"):
        ref = os.path.join(TMP, "scratch", "ref.docx")
        subprocess.run('cp "%s" "%s" && chmod a-w "%s"' % (draft, ref, ref), shell=True, check=True)
        check("snapshot: same bytes and mode as cp && chmod a-w",
              open(ref, "rb").read() == open(snap, "rb").read()
              and stat.S_IMODE(os.stat(ref).st_mode) == stat.S_IMODE(os.stat(snap).st_mode),
              (oct(os.stat(ref).st_mode), oct(os.stat(snap).st_mode)))
        make_writable(ref)
    if POSIX and shutil.which("shasum"):
        sh = subprocess.run(["shasum", "-a", "256", snap], capture_output=True, text=True).stdout.split()[0]
        check("snapshot: same hash as shasum -a 256", sh == info.get("sha256"), (sh, info))

    # ---- now ----------------------------------------------------------------------------
    rc, out, err = tool("now")
    stamp = out.strip()
    ok = re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp) is not None
    check("now: prints the UTC time as 2026-12-18T15:04:05Z", rc == 0 and ok, out)
    if ok:
        then = datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        check("now: it is the current time", abs((datetime.datetime.now(datetime.timezone.utc) - then).total_seconds()) < 60)
    if POSIX and shutil.which("date"):
        d = subprocess.run(["date", "-u", "+%Y-%m-%dT%H:%M:%SZ"], capture_output=True, text=True).stdout.strip()
        check("now: same form and day as date -u +%Y-%m-%dT%H:%M:%SZ", len(d) == len(stamp) and d[:10] == stamp[:10],
              (d, stamp))

    # ---- now --local (WIN8: replaces date "+%Y-%m-%d %H:%M %Z" in the SKILL files) -------
    rc, out, err = tool("now", "--local")
    local = out.strip()
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d \d\d:\d\d) (\S+)", local)
    sys.path.insert(0, HERE)
    import file_tools as ft  # noqa: E402
    check("now --local: the zone is one word; a full Windows zone name, a non-ASCII one or none gives the UTC offset",
          ft.zone_label("CST", "-0600") == "CST" and ft.zone_label("Central Standard Time", "-0600") == "UTC-06:00"
          and ft.zone_label("Coordinated Universal Time", "+0000") == "UTC+00:00"
          and ft.zone_label("\u4e2d\u56fd\u6807\u51c6\u65f6\u95f4", "+0800") == "UTC+08:00"
          and ft.zone_label("", "+0530") == "UTC+05:30", "zone_label")
    check("now --local: prints the local time and zone as 2026-12-18 09:04 CST", rc == 0 and m is not None
          and local.isascii(), out)
    if m:
        then = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M")
        check("now --local: it is the current local time",
              abs((datetime.datetime.now() - then).total_seconds()) < 120, local)
    if POSIX and shutil.which("date"):
        d = subprocess.run(["date", "+%Y-%m-%d %H:%M %Z"], capture_output=True, text=True).stdout.strip()
        check('now --local: same form, day and zone as date "+%Y-%m-%d %H:%M %Z"',
              m is not None and d[:10] == local[:10] and d.split()[-1] == local.split()[-1], (d, local))

    # ---- copy-new -----------------------------------------------------------------------
    dest = os.path.join(TMP, "My Article \u2014 Proofread redline.docx")
    rc, out, err = tool("copy-new", draft, dest)
    check("copy-new: copies when the destination does not exist",
          rc == 0 and json.loads(out) == {"copied": dest} and open(dest, "rb").read() == body, (rc, out, err))
    with open(dest, "wb") as f:
        f.write(b"the user's own file")
    rc, out, err = tool("copy-new", draft, dest)
    check("copy-new: never replaces an existing file, and says so",
          rc == 1 and json.loads(out) == {"exists": dest} and open(dest, "rb").read() == b"the user's own file", (rc, out))

    if os.name == "posix":
        for mask, source_mode, expected in ((0o077, 0o644, 0o600), (0o022, 0o666, 0o644), (0, 0o600, 0o600)):
            os.chmod(draft, source_mode)
            old_mask = os.umask(mask)
            try:
                for command in ("copy-new", "snapshot"):
                    path = os.path.join(TMP, f"{command}-{mask}.docx")
                    rc, _, err = tool(command, draft, path)
                    want = expected if command == "copy-new" else expected & ~0o222
                    check(f"{command}: respects source mode and umask {mask:o}",
                          rc == 0 and stat.S_IMODE(os.stat(path).st_mode) == want, err)
            finally:
                os.umask(old_mask)
                os.chmod(draft, draft_mode)

    # ---- a path that holds the draft's own name, read from a file (C5) ---------------------
    # A shell changes $5 and `n in a path inside double quotation marks; the path goes in a file.
    # The path file is read as utf8_stdio.read_text_file reads one: a byte-order mark at the start
    # and one final \r\n or \n are dropped.
    odd = os.path.join(TMP, "My Article $5 `n \u2014 draft.docx")
    with open(odd, "wb") as f:
        f.write(body)
    path_file = os.path.join(TMP, "draft-path.txt")
    with open(path_file, "wb") as f:
        f.write(b"\xef\xbb\xbf" + odd.encode("utf-8") + b"\r\n")
    snap2 = os.path.join(TMP, "scratch", "snapshot-2.docx")
    rc, out, err = tool("snapshot", "--src-file", path_file, snap2)
    check("snapshot --src-file: copies the draft whose path the file holds ($5, backtick, em dash)",
          rc == 0 and json.loads(out).get("snapshot") == snap2 and open(snap2, "rb").read() == body
          and json.loads(out).get("sha256") == hashlib.sha256(body).hexdigest(), (rc, out, err))
    rc, out, err = tool("snapshot", "--src-file", path_file, snap2)
    check("snapshot --src-file: an existing snapshot is still refused", rc == 1 and "already exists" in err, (rc, err))
    for name, content in (("an empty path file", b""), ("a path file with two lines", odd.encode("utf-8") + b"\nx\n")):
        bad = os.path.join(TMP, "bad-path.txt")
        with open(bad, "wb") as f:
            f.write(content)
        rc, out, err = tool("snapshot", "--src-file", bad, os.path.join(TMP, "scratch", "never.docx"))
        check("snapshot --src-file: %s is refused (exit 2), nothing copied" % name,
              rc == 2 and "one path, on one line" in err and not os.path.exists(os.path.join(TMP, "scratch", "never.docx")),
              (rc, err))
    rc, out, err = tool("snapshot", "--src-file", os.path.join(TMP, "no such file.txt"), os.path.join(TMP, "scratch", "never.docx"))
    check("snapshot --src-file: a missing path file is refused (exit 2) and named", rc == 2 and "no such file.txt" in err, (rc, err))
    odd_dest = os.path.join(TMP, "My Article $5 `n \u2014 Proofread redline.docx")
    dst_file = os.path.join(TMP, "redline-path.txt")
    with open(dst_file, "wb") as f:
        f.write(odd_dest.encode("utf-8"))
    rc, out, err = tool("copy-new", draft, "--dst-file", dst_file)
    check("copy-new --dst-file: copies to the path the file holds ($5, backtick, em dash)",
          rc == 0 and json.loads(out) == {"copied": odd_dest} and open(odd_dest, "rb").read() == body, (rc, out, err))
    rc, out, err = tool("copy-new", draft, "--dst-file", dst_file)
    check("copy-new --dst-file: never replaces an existing file, and says so",
          rc == 1 and json.loads(out) == {"exists": odd_dest}, (rc, out))

    # ---- scratch (C5: a scratchDir that exists on every system; /tmp is C:\tmp on Windows) ---
    # The system's temporary folder is set through the variables tempfile reads (TMPDIR, TEMP,
    # TMP, on every system) to a folder whose name has a space and an em dash.
    temp_root = os.path.join(TMP, "Temp \u2014 me")
    os.makedirs(temp_root)
    env = dict(os.environ, TMPDIR=temp_root, TEMP=temp_root, TMP=temp_root)

    def scratch_tool(*args):
        p = subprocess.run([sys.executable, "-B", TOOL, *args], capture_output=True, env=env)
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8", "replace")

    # The workflows' scratchDir rule, as the three workflows write it; checked to be there, so a
    # change to the rule is seen here.
    WF_RULE_JS = r"/^(?:[A-Za-z]:)?\/+[^/]/.test("
    for wf in ("legal-research/legal-research.workflow.js", "cite-check/cite-check.workflow.js",
               "find-cite/find-cite.workflow.js"):
        with open(os.path.join(HERE, "..", wf), encoding="utf-8") as f:
            src = f.read()
        check("scratch: %s still holds the scratchDir rule this test applies" % wf,
              WF_RULE_JS in src and r'/["`$\\\n\r]/.test(' in src)

    def workflow_accepts(p):
        return re.match(r"^(?:[A-Za-z]:)?/+[^/]", p.strip()) is not None and re.search(r'["`$\\\n\r]', p) is None

    rc, out, err = scratch_tool("scratch")
    got = json.loads(out) if rc == 0 else {}
    folder = got.get("scratch", "")
    check("scratch: exit 0, one ASCII JSON line {\"scratch\": <path>}",
          rc == 0 and out.count("\n") == 1 and out.isascii() and list(got) == ["scratch"], (rc, out, err))
    check("scratch: the folder exists, is empty and is in the system's temporary folder",
          bool(folder) and os.path.isdir(folder) and os.listdir(folder) == []
          and os.path.samefile(os.path.dirname(folder), temp_root), (folder, temp_root))
    check("scratch: the path is absolute, written with forward slashes, and the workflows accept it",
          os.path.isabs(folder) and "\\" not in folder and workflow_accepts(folder), folder)
    rc2, out2, err2 = scratch_tool("scratch")
    folder2 = json.loads(out2).get("scratch", "") if rc2 == 0 else ""
    check("scratch: a second call makes another folder", rc2 == 0 and os.path.isdir(folder2) and folder2 != folder,
          (folder, folder2, err2))
    rc, out, err = scratch_tool("scratch", "extra")
    check("scratch: an extra argument is a wrong call (usage, exit 2)", rc == 2 and "usage:" in err, (rc, err[:200]))

    # Each SKILL.md that launches a workflow taking scratchDir tells Claude to always pass one,
    # and gives this command for when the program that launched the session gives none; the
    # command line as the skill writes it makes a folder.
    for skill in ("legal-research", "cite-check", "find-cite"):
        with open(os.path.join(HERE, "..", skill, "SKILL.md"), encoding="utf-8") as f:
            text = f.read()
        flat = re.sub(r"\s+", " ", text)
        lines = re.findall(r'`(python3 "\$\{CLAUDE_PLUGIN_ROOT\}/skills/legal-research/file_tools\.py" scratch)`', text)
        check("scratch: %s/SKILL.md says to always pass a scratchDir that exists, and how to make one" % skill,
              "Always pass one that exists" in flat and len(lines) == 1 and "scratchDir:" in text
              and "Leave it out unless the program" not in flat, skill)
        if lines:
            cmd = lines[0].replace("${CLAUDE_PLUGIN_ROOT}", os.path.dirname(os.path.dirname(HERE)))
            argv = [sys.executable, "-B"] + [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', cmd[len("python3 "):])]
            p = subprocess.run(argv, capture_output=True, env=env)
            made = json.loads(p.stdout.decode("utf-8")).get("scratch", "") if p.returncode == 0 else ""
            check("scratch: %s/SKILL.md's command line makes a folder" % skill, os.path.isdir(made), (argv, p.stderr[-300:]))

    # ---- usage --------------------------------------------------------------------------
    rc, out, err = tool("snapshot", draft)
    check("a wrong call prints the usage and exits 2", rc == 2 and "usage:" in err and out == "", (rc, err[:200]))
finally:
    for dirpath, _, names in os.walk(TMP):
        for n in names:
            make_writable(os.path.join(dirpath, n))
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

"""Run the carried uv the two ways the skills use it, and record what happened.

    python uvcheck.py --uv <folder with uv.exe> --python <carried python.exe> --repo <skills checkout>
                      --pdf <a sample PDF> --work <empty folder> --out uv.json

1. case-prep's crop step, as its SKILL.md gives it: uv run "<skills>/case-prep/crop_pdf.py" "<file.pdf>"
   (a script with inline metadata asking for pymupdf; uv makes an environment for it in its cache).
   Run twice: once with the interpreter found by uv itself (the carried Python is the only one on
   PATH), once with --python naming the carried Python.
2. The Zotero server that setup registers: command uvx, args ["zotero-mcp"]. Started with dummy
   Zotero settings; the check sends an MCP initialize request on standard input and waits for
   the reply, which shows that uvx fetched, installed and started the server.
uv's cache and data folders go to <work>, never inside the carried folder; downloads of Python
by uv are switched off, so uv can only use the carried Python.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path


def run(cmd, env, cwd, timeout=900) -> dict:
    t = time.monotonic()
    try:
        p = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, timeout=timeout)
        out = {"exit": p.returncode, "stdout": p.stdout.decode("utf-8", "replace")[-1500:],
               "stderr": p.stderr.decode("utf-8", "replace")[-2500:]}
    except subprocess.TimeoutExpired:
        out = {"exit": "timeout"}
    out["cmd"] = [str(c) for c in cmd]
    out["seconds"] = round(time.monotonic() - t, 1)
    return out


def mcp_initialize(cmd, env, cwd, timeout=600) -> dict:
    req = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
           "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                      "clientInfo": {"name": "windows-runtime-trial", "version": "0"}}}
    t = time.monotonic()
    p = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE)
    lines: list[bytes] = []
    err: list[bytes] = []
    errt = threading.Thread(target=lambda: err.extend(iter(p.stderr.readline, b"")), daemon=True)
    errt.start()
    reader = threading.Thread(target=lambda: lines.append(p.stdout.readline()), daemon=True)
    reader.start()
    p.stdin.write((json.dumps(req) + "\n").encode("utf-8"))
    p.stdin.flush()
    reader.join(timeout)
    reply = lines[0].decode("utf-8", "replace").strip() if lines else ""
    exited = p.poll()
    p.kill()
    p.wait()
    errt.join(10)
    try:
        parsed = json.loads(reply)
        ok = parsed.get("id") == 1 and "result" in parsed
        server = parsed.get("result", {}).get("serverInfo")
    except ValueError:
        ok, server = False, None
    return {"cmd": [str(c) for c in cmd], "replied": ok, "exited_before_reply": exited, "serverInfo": server, "reply": reply[:600],
            "stderr": b"".join(err).decode("utf-8", "replace")[-2500:],
            "seconds": round(time.monotonic() - t, 1)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    for a in ("--uv", "--python", "--repo", "--pdf", "--work", "--out"):
        ap.add_argument(a, required=True)
    args = ap.parse_args(argv)
    uvdir, work = Path(args.uv), Path(args.work)
    work.mkdir(parents=True, exist_ok=False)
    uv, uvx = str(uvdir / "uv.exe"), str(uvdir / "uvx.exe")
    if not Path(uv).exists():                      # not Windows: let the name resolve
        uv, uvx = str(uvdir / "uv"), str(uvdir / "uvx")
    env = dict(os.environ)
    env.update({"UV_CACHE_DIR": str(work / "uv-cache"), "UV_PYTHON_DOWNLOADS": "never",
                "UV_TOOL_DIR": str(work / "uv-tools"), "UV_PYTHON_INSTALL_DIR": str(work / "uv-python"),
                "UV_NO_PROGRESS": "1"})
    crop = Path(args.repo) / "claude-code" / "skills" / "case-prep" / "crop_pdf.py"
    res: dict = {"uv_version": run([uv, "--version"], env, work),
                 "uvx_version": run([uvx, "--version"], env, work),
                 "python_found_by_uv": run([uv, "python", "find"], env, work),
                 "python_list": run([uv, "python", "list", "--only-installed"], env, work)}
    for label, extra in (("crop_pdf, interpreter found by uv", []),
                         ("crop_pdf, --python names the carried Python", ["--python", args.python])):
        pdf = work / (("a" if not extra else "b") + " copy.pdf")
        shutil.copyfile(args.pdf, pdf)
        before = pdf.read_bytes()
        r = run([uv, "run"] + extra + [str(crop), str(pdf)], env, work)
        r["pdf_changed"] = pdf.read_bytes() != before
        res[label] = r
    zenv = dict(env, ZOTERO_API_KEY="dummy", ZOTERO_LIBRARY_ID="1", ZOTERO_LIBRARY_TYPE="user")
    res["uvx zotero-mcp, MCP initialize"] = mcp_initialize([uvx, "zotero-mcp"], zenv, work)
    Path(args.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for k, v in res.items():
        status = v.get("exit", v.get("replied"))
        print(f"{k}: {status} ({v.get('seconds')} s)")
        if status not in (0, True):
            print("   " + (v.get("stderr") or v.get("stdout") or "")[-800:].replace("\n", "\n   "))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

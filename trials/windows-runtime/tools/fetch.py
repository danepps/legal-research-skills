"""Download the pinned programs, check their SHA-256, and lay out the folders an app would carry.

    python fetch.py --pins ../pins.json --cache <download folder> --out <carried folder> --report fetch.json

For each Python form (pbs = python-build-standalone, embed = python.org's embeddable package)
it makes <out>/<form>/ holding python/, poppler/ and uv/, with no installer run and nothing
written to PATH or the registry. A file whose SHA-256 differs from its pin stops the script.
A pin of null is reported (computed value, MD5, size) and the file is used, so that the run
that first fetches it can show the value to pin.

Also writes sizes (unpacked bytes and the bytes of a zip of each form) to the report.
Runs on any system; the layout is only exercised on Windows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pedeps  # noqa: E402

# Left out of the carried python-build-standalone tree, as the Mac app leaves the same parts
# of its Python out: headers and import libraries, Tcl/Tk and tkinter, IDLE, turtle, the test
# suite, pip and ensurepip.
PBS_TRIM = ["include", "libs", "tcl", "Scripts", "Lib/test", "Lib/idlelib", "Lib/tkinter",
            "Lib/turtledemo", "Lib/turtle.py", "Lib/ensurepip", "Lib/site-packages/pip",
            "DLLs/_tkinter.pyd", "DLLs/tcl86t.dll", "DLLs/tk86t.dll"]
POPPLER_ROOTS = ["pdftotext.exe", "pdfinfo.exe"]
UA = {"User-Agent": "windows-runtime-trial"}


def digest(path: Path, algo: str) -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url: str, dest: Path) -> None:
    if dest.exists():
        return
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(dest)


def fetch(pin: dict, cache: Path, report: dict, key: str) -> Path:
    dest = cache / pin["file"]
    download(pin["url"], dest)
    got = digest(dest, "sha256")
    entry = {"file": pin["file"], "url": pin["url"], "sha256": got, "md5": digest(dest, "md5"),
             "size": dest.stat().st_size, "pinned": pin.get("sha256")}
    if pin.get("sha256") is None:
        entry["status"] = "NOT PINNED: computed value reported, file used"
    elif got != pin["sha256"]:
        dest.rename(dest.with_name(dest.name + ".bad"))
        raise SystemExit(f"{key}: SHA-256 {got} does not match the pin {pin['sha256']}")
    else:
        entry["status"] = "matches pin"
    report["downloads"][key] = entry
    print(f"{key}: {entry['status']} ({got}, {entry['size']} bytes)")
    return dest


def tree_bytes(folder: Path) -> tuple[int, int]:
    files = [p for p in folder.rglob("*") if p.is_file()]
    return len(files), sum(p.stat().st_size for p in files)


def zip_bytes(folder: Path, scratch: Path) -> int:
    z = scratch / (folder.name + ".zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(folder).as_posix())
    size = z.stat().st_size
    z.unlink()
    return size


def unpack_pbs(archive: Path, dest: Path) -> None:
    with tarfile.open(archive, "r:gz") as tf:
        if hasattr(tarfile, "data_filter"):
            tf.extractall(dest.parent / "_pbs", filter="data")
        else:
            tf.extractall(dest.parent / "_pbs")
    (dest.parent / "_pbs" / "python").rename(dest)
    (dest.parent / "_pbs").rmdir()


def trim(python: Path) -> list[str]:
    removed = []
    for rel in PBS_TRIM:
        p = python / rel
        if p.is_dir():
            shutil.rmtree(p)
            removed.append(rel + "/")
        elif p.exists():
            p.unlink()
            removed.append(rel)
    for p in sorted((python / "Lib" / "site-packages").glob("pip-*.dist-info")):
        shutil.rmtree(p)
        removed.append(p.relative_to(python).as_posix() + "/")
    return removed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pins", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    args = ap.parse_args(argv)
    pins = json.loads(Path(args.pins).read_text(encoding="utf-8"))
    cache, out = Path(args.cache), Path(args.out)
    cache.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise SystemExit(f"{out} exists; give a new folder")
    out.mkdir(parents=True)
    work = out.parent / (out.name + "-work")
    work.mkdir()
    report: dict = {"downloads": {}, "forms": {}, "sizes": {}}

    pbs = fetch(pins["python_pbs"], cache, report, "python_pbs")
    emb = fetch(pins["python_embed"], cache, report, "python_embed")
    pop = fetch(pins["poppler"], cache, report, "poppler")
    uvz = fetch(pins["uv"], cache, report, "uv")

    # poppler: unpack once, then copy pdftotext, pdfinfo and the DLLs they load. The API-set
    # forwarders (api-ms-win-*.dll) in the zip are left out: Windows 10 and later resolve those
    # names itself, before looking in the program's folder.
    popx = work / "poppler"
    with zipfile.ZipFile(pop) as zf:
        zf.extractall(popx)
    popbin = next(popx.rglob("pdftotext.exe")).parent
    closure = pedeps.cmd_closure(argparse.Namespace(dirs=[str(popbin)], roots=POPPLER_ROOTS))
    carried_pop = [n for n in closure["files"] if not n.startswith("api-ms-win-")]
    report["poppler_closure"] = {"files": closure["files"], "carried": carried_pop,
                                 "imports_from_outside": closure["imports_from_outside"]}
    full_count, full_bytes = tree_bytes(popx)
    report["sizes"]["poppler-windows zip, all of it unpacked"] = {"files": full_count, "bytes": full_bytes}

    uvx = work / "uv"
    with zipfile.ZipFile(uvz) as zf:
        zf.extractall(uvx)

    pbs_full = work / "pbs-untrimmed"
    unpack_pbs(pbs, pbs_full)
    n, b = tree_bytes(pbs_full)
    report["sizes"]["python-build-standalone, untrimmed"] = {"files": n, "bytes": b}

    for form in ("pbs", "embed"):
        root = out / form
        py = root / "python"
        root.mkdir()
        if form == "pbs":
            unpack_pbs(pbs, py)
            report["forms"][form] = {"trimmed": trim(py)}
        else:
            with zipfile.ZipFile(emb) as zf:
                zf.extractall(py)
            pth = sorted(p.name for p in py.glob("*._pth"))
            report["forms"][form] = {"pth_files": pth,
                                     "pth_text": {n: (py / n).read_text(encoding="utf-8") for n in pth},
                                     "has_vcruntime140": (py / "vcruntime140.dll").exists(),
                                     "has_vcruntime140_1": (py / "vcruntime140_1.dll").exists()}
        # The skills call python3; neither form has a python3.exe. A copy of python.exe stands
        # in for the app's own launcher (which on the Mac also adds -B).
        shutil.copy2(py / "python.exe", py / "python3.exe")
        report["forms"][form]["top_level"] = sorted(p.name for p in py.iterdir())
        (root / "poppler" / "bin").mkdir(parents=True)
        for name in carried_pop:
            src = next(p for p in popbin.iterdir() if p.name.lower() == name)
            shutil.copy2(src, root / "poppler" / "bin" / src.name)
        shutil.copytree(uvx, root / "uv")
        part = {}
        for sub in ("python", "poppler", "uv"):
            n, b = tree_bytes(root / sub)
            part[sub] = {"files": n, "bytes": b}
        n, b = tree_bytes(root)
        part["total"] = {"files": n, "bytes": b, "zip_bytes": zip_bytes(root, work)}
        part["python"]["zip_bytes"] = zip_bytes(py, work)
        report["sizes"][form] = part
        print(f"{form}: {n} files, {b} bytes unpacked, {part['total']['zip_bytes']} bytes zipped")

    shutil.rmtree(work)
    Path(args.report).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n",
                                 encoding="utf-8", newline="\n")
    return 0


def python_org_row(page: str, filename: str) -> dict:
    """The table row of one file on a python.org release page: any 32- or 64-hex values in it."""
    i = page.find(filename)
    if i < 0:
        return {"found": False}
    end = page.find("</tr>", i)
    row = page[i:end if end > 0 else i + 2000]
    return {"found": True, "md5": re.findall(r"\b[0-9a-f]{32}\b", row),
            "sha256": re.findall(r"\b[0-9a-f]{64}\b", row),
            "row_text": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", row)).strip()[:400]}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1 and sys.argv[1] == "python-org-row":
        # python fetch.py python-org-row <saved release page> <file name> <out.json>
        text = Path(sys.argv[2]).read_text(encoding="utf-8", errors="replace")
        res = python_org_row(text, sys.argv[3])
        Path(sys.argv[4]).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(res, indent=1))
        sys.exit(0)
    sys.exit(main())

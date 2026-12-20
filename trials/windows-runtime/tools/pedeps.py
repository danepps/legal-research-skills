"""Read the DLL imports of Windows program files (PE format) without Windows tools.

Used two ways by the Windows runtime trial:
  closure  - the DLLs a set of programs needs, following each import that is found in the
             given folders; used to copy only the poppler DLLs that pdftotext and pdfinfo load.
  check    - for every .exe, .dll and .pyd in a folder: each import, and where it is found
             (in the folder, an API set, the Visual C++ runtime, or Windows' System32).

Runs on any system (the closure is computed the same way on Linux and Windows). The
classification of a DLL as part of Windows is a heuristic, stated in the output.

    python pedeps.py closure --dirs <folder> [<folder> ...] --roots pdftotext.exe pdfinfo.exe --out deps.json
    python pedeps.py check --folder <carried folder> [--system32 C:/Windows/System32] --out check.json
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
from pathlib import Path

PROGRAM_SUFFIXES = (".exe", ".dll", ".pyd")
VC_RUNTIME_PREFIXES = ("vcruntime", "msvcp", "concrt", "vccorlib", "vcomp")


def _rva_to_offset(sections, rva):
    for va, vsize, raw_ptr, raw_size in sections:
        if va <= rva < va + max(vsize, raw_size):
            return raw_ptr + (rva - va)
    return None


def _cstr(data, off):
    end = data.find(b"\0", off)
    return data[off:end].decode("ascii", errors="replace")


def pe_info(path: Path) -> dict:
    """Machine type and imported DLL names (normal and delay-load) of one PE file."""
    data = path.read_bytes()
    if data[:2] != b"MZ":
        raise ValueError("not a PE file (no MZ header)")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("not a PE file (no PE signature)")
    machine, nsections = struct.unpack_from("<HH", data, pe + 4)
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    dd = opt + (112 if magic == 0x20B else 96)   # data directories: PE32+ or PE32
    ndirs = struct.unpack_from("<I", data, dd - 4)[0]
    dirs = [struct.unpack_from("<II", data, dd + 8 * i) for i in range(min(ndirs, 16))]
    sec = opt + opt_size
    sections = []
    for i in range(nsections):
        vsize, va, raw_size, raw_ptr = struct.unpack_from("<IIII", data, sec + 40 * i + 8)
        sections.append((va, vsize, raw_ptr, raw_size))
    imports: list[str] = []
    delay: list[str] = []
    if len(dirs) > 1 and dirs[1][0]:
        off = _rva_to_offset(sections, dirs[1][0])
        while off is not None:
            fields = struct.unpack_from("<IIIII", data, off)
            if not any(fields):
                break
            name_off = _rva_to_offset(sections, fields[3])
            if name_off is not None:
                imports.append(_cstr(data, name_off))
            off += 20
    if len(dirs) > 13 and dirs[13][0]:
        off = _rva_to_offset(sections, dirs[13][0])
        while off is not None:
            fields = struct.unpack_from("<8I", data, off)
            if not any(fields):
                break
            name_off = _rva_to_offset(sections, fields[1])
            if name_off is not None:
                delay.append(_cstr(data, name_off))
            off += 32
    signed = len(dirs) > 4 and dirs[4][0] != 0 and dirs[4][1] != 0   # certificate table present
    return {"machine": {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}.get(machine, hex(machine)),
            "imports": imports, "delay_imports": delay, "has_signature_entry": signed}


def classify(name: str, local: dict[str, Path], system32: Path | None) -> str:
    low = name.lower()
    if low in local:
        return "in folder"
    if low.startswith(("api-ms-win-", "ext-ms-")):
        return "API set (Windows)"
    if low.startswith(VC_RUNTIME_PREFIXES):
        return "MISSING: Visual C++ runtime, not part of Windows"
    if system32 is not None:
        return "Windows (System32)" if (system32 / name).exists() or (system32 / low).exists() else "MISSING"
    return "not in folder (assumed Windows)"


def index(dirs) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for d in dirs:
        for p in Path(d).rglob("*"):
            if p.is_file() and p.suffix.lower() in PROGRAM_SUFFIXES:
                out.setdefault(p.name.lower(), p)
    return out


def cmd_closure(args) -> dict:
    local = index(args.dirs)
    todo = [r.lower() for r in args.roots]
    seen: dict[str, dict] = {}
    while todo:
        name = todo.pop()
        if name in seen or name not in local:
            continue
        info = pe_info(local[name])
        seen[name] = {"path": str(local[name]), **info}
        for dep in info["imports"] + info["delay_imports"]:
            if dep.lower() in local and dep.lower() not in seen:
                todo.append(dep.lower())
    outside = sorted({d for v in seen.values() for d in v["imports"] + v["delay_imports"]
                      if d.lower() not in local})
    return {"roots": args.roots, "files": sorted(seen), "count": len(seen),
            "bytes": sum(local[n].stat().st_size for n in seen),
            "imports_from_outside": outside, "detail": seen}


def cmd_check(args) -> dict:
    folder = Path(args.folder)
    system32 = Path(args.system32) if args.system32 else None
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in PROGRAM_SUFFIXES)
    # A DLL resolves from the program's own folder; Python's .pyd files load DLLs from the
    # interpreter's folder and DLLs\ too. Treated here as one search set per carried program
    # (python, poppler, uv): the folder's top level and its DLLs\ subfolder.
    rows, problems = [], []
    for f in files:
        top = f.relative_to(folder).parts[0]
        search = [folder / top, folder / top / "DLLs", f.parent]
        local = {}
        for d in search:
            if d.is_dir():
                for p in d.iterdir():
                    if p.is_file() and p.suffix.lower() in (".dll", ".pyd"):
                        local.setdefault(p.name.lower(), p)
        try:
            info = pe_info(f)
        except (ValueError, struct.error) as exc:
            rows.append({"file": f.relative_to(folder).as_posix(), "error": str(exc)})
            continue
        deps = {d: classify(d, local, system32) for d in info["imports"] + info["delay_imports"]}
        row = {"file": f.relative_to(folder).as_posix(), "machine": info["machine"],
               "has_signature_entry": info["has_signature_entry"], "imports": deps}
        rows.append(row)
        for d, where in deps.items():
            if where.startswith("MISSING") and d not in info["delay_imports"]:
                problems.append(f"{row['file']}: {d}: {where}")
            elif where.startswith("MISSING"):
                problems.append(f"{row['file']}: {d} (delay-loaded): {where}")
        if info["machine"] != "x64":
            problems.append(f"{row['file']}: machine {info['machine']}")
    return {"folder": str(folder), "system32": str(system32) if system32 else None,
            "program_files": len(rows),
            "with_signature_entry": sum(1 for r in rows if r.get("has_signature_entry")),
            "heuristic": "API sets and System32 DLLs count as Windows'; vcruntime/msvcp/concrt/vccorlib/vcomp "
                         "count as the Visual C++ runtime, which Windows does not include",
            "problems": problems, "files": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("closure")
    c.add_argument("--dirs", nargs="+", required=True)
    c.add_argument("--roots", nargs="+", required=True)
    c.add_argument("--out", required=True)
    k = sub.add_parser("check")
    k.add_argument("--folder", required=True)
    k.add_argument("--system32")
    k.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    result = cmd_closure(args) if args.cmd == "closure" else cmd_check(args)
    Path(args.out).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    if args.cmd == "closure":
        print(f"closure of {args.roots}: {result['count']} files, {result['bytes']} bytes; "
              f"from outside: {', '.join(result['imports_from_outside'])}")
    else:
        print(f"{result['program_files']} program files, {result['with_signature_entry']} with a signature entry, "
              f"{len(result['problems'])} problems")
        for p in result["problems"]:
            print("  " + p)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

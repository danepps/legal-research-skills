"""Inspect the selected PDF export locally. Never writes a source or submits a filing."""

import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brief_review import array, encoded, fields, prose, read, require, sha, write_new
from pdf_symbols import damaged_symbols
from utf8_stdio import use_utf8


# Keep lines for contents leaders and running page labels. The ordinary prose
# reader joins adjacent lines, which loses the distinction between TOC entries.
NUMBER = r"(?:[1-9][0-9]{0,6}|[ivxlcdm]{1,12})"
PAGE = re.compile(rf"[-–—]?\s*(?:page\s+)?({NUMBER})(?:\s+of\s+\d+)?\s*[-–—]?", re.I)
ENTRY = re.compile(rf"(.+?)(?:[.·…]{{2,}}|(?:\.\s+){{3,}}|\s{{3,}})\s*({NUMBER})\s*$", re.I)
# A table of authorities uses the same leaders as the contents, and its entries name no heading.
AUTHORITIES = re.compile(r"(?:(?:table|index) of (?:cited )?(?:authorities|citations)|authorities cited|"
                         r"cited authorities)(?: continued| cont)?")
LISTING = re.compile(rf"(?:[.·…]{{2,}}|(?:\.\s+){{3,}}|\s{{3,}})\s*(?:{NUMBER}|passim)"
                     rf"(?:\s*[,–-]\s*(?:{NUMBER}|passim))*\s*$", re.I)
# Exported sizes are rarely whole points: US Letter can measure 611.976 by 791.968.
TOLERANCE = 0.5
PLACEHOLDER = re.compile(
    r"\b(?:TBD|TK|TODO|FIXME|XXX+|PLACEHOLDER)\b|\[\s*(?:insert|add|confirm|check|fill in)\b|"
    # Exempt only complete labels. "[CITE 9th Cir. authority]" and "[cite sealed record]" need review.
    r"\[\s*(?!page\s+\d+\s*\])"
    r"(?!(?:date|name(?:\s+of\s+(?:the\s+)?\w+)?|cite|page|citation)\s+(?:omitted|redacted|withheld|sealed)\s*\])"
    r"(?:date|name|cite|page|citation)\b|"
    # An ordinary question ends "at?" or "page?". A placeholder has a space or a second mark.
    r"_{3,}|\?{3,}|\b(?:J\.?A\.?|App\.|at|page|pp?\.)(?:\s+\?+|\?{2,})|"
    r"error!\s*(?:bookmark not defined|reference source not found)|\{\{[^{}]{1,100}\}\}", re.I)


def local(tool, args, data):
    binary = shutil.which(tool)
    if not binary:
        return None
    try:
        result = subprocess.run([binary, *args], input=data, capture_output=True, check=False, timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return result.stdout.decode("utf-8-sig", errors="replace"), bool(result.stderr.strip())


def read_pdf(data):
    require(b"%PDF-" in data[:1024], "Use the actual PDF export.")
    result = local("pdftotext", ["-layout", "-enc", "UTF-8", "-eol", "unix", "-", "-"], data)
    require(result, "Local pdftotext could not read this file. Check the tool and supply an unlocked PDF.")
    text, warning = result
    pages = text.replace("\r\n", "\n").replace("\r", "\n").split("\f")
    if not pages[-1].strip():
        pages.pop()
    require(pages, "No PDF pages extracted. Inspect the original.")
    return {"pages": [[line.strip() for line in page.splitlines() if line.strip()] for page in pages],
            "warning": warning}


def packet(folder, creating):
    paths = read(folder, "inputs.json")
    fields(paths, ["pdf"], ["draft"])
    if not creating:
        saved = read(folder, "packet.json")
        require(type(saved) is dict and saved.get("inputs") == sha(encoded(paths)),
                "Inputs or packet changed. Start again.")
    hashes = {}
    for role in ("pdf", "draft"):
        if role not in paths:
            continue
        path = Path(prose(paths[role]))
        require(path.is_absolute() and path.is_file(), f"Provide an absolute {role} path.")
        data = path.read_bytes()
        hashes[role] = sha(data)
        if role == "pdf":
            pdf = data
    require(hashes.get("draft") != hashes["pdf"], "The draft and PDF are identical. Check the assignment.")
    if not creating:
        require(hashes == saved.get("hashes"), "The PDF or draft changed. Start a fresh review.")
    info = dict(inputs=sha(encoded(paths)), hashes=hashes, **read_pdf(pdf))
    if creating:
        write_new(folder, {"packet.json": encoded(info)})
    else:
        require(saved == info, "PDF text or extraction changed. Start again.")
    return info, pdf


def normal(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def heading(text):
    return normal(re.sub(r"^(?:[IVXLC]+|[A-Z]|\d+)[.)]\s+", "", text))


def inspect(info, required, add):
    labels, occurrences, headings, contents = {}, defaultdict(list), defaultdict(list), []
    authorities = False
    if info["warning"]:
        add("Inspect", "PDF reader", "The reader reported a warning. Inspect the original for omitted content.")
    for page, lines in enumerate(info["pages"], 1):
        where = f"PDF page {page}"
        joined = " ".join(lines)
        if (len(re.findall(r"[^\W\d_]{2,}", joined)) < 8 or "\ufffd" in joined
                or damaged_symbols("\n".join(lines))):
            add("Inspect", where, "Sparse, blank or damaged text. Check the page visually before relying on it.")
        edges = {i for i in {0, len(lines) - 1} if lines and PAGE.fullmatch(lines[i])}
        # The table of authorities runs until a page with no listing line.
        if authorities and not any(LISTING.search(line) for n, line in enumerate(lines) if n not in edges):
            authorities = False
        found = {PAGE.fullmatch(lines[i])[1].lower() for i in edges}
        if len(found) == 1:
            labels[page] = found.pop()
            occurrences[labels[page]].append(page)
        elif found:
            add("Inspect", where, "Conflicting page labels. Check the printed number.")
        continuation = None
        for n, line in enumerate(lines):
            if PLACEHOLDER.search(line):
                add("Check", where, "Possible placeholder or broken field. Confirm whether it belongs here.", line)
            if n in edges or n == continuation:
                continue
            entry = ENTRY.fullmatch(line) if len(line) < 512 else None
            if not entry and len(line) < 220:
                if AUTHORITIES.fullmatch(heading(line)):
                    # Normalizing a heading discards leader dots. An unfinished or wrapped
                    # TOC row must not hide every remaining entry on the page.
                    following = lines[n + 1] if n + 1 < len(lines) and n + 1 not in edges else ""
                    wrapped = LISTING.fullmatch(following) or PAGE.fullmatch(following)
                    if wrapped or re.search(r"(?:[.·…]\s*){2,}$", line):
                        if wrapped:
                            continuation = n + 1
                        add("Inspect", where, "Check the missing or wrapped contents page number.", line)
                        continue
                    authorities = True
                elif heading(line) in ("contents", "table of contents"):
                    authorities = False
            if entry and authorities:
                continue
            if entry:
                contents.append((page, entry[1].rstrip(".·… "), entry[2].lower()))
            elif len(line) < 220 and heading(line):
                headings[heading(line)].append((page, line))

    for number, pages in occurrences.items():
        if len(pages) > 1:
            add("Inspect", "Pagination", f"Printed {number} repeats on PDF pages {', '.join(map(str, pages))}. "
                "Check for a numbering restart.")
    for page, label in labels.items():
        prior = labels.get(page - 1, "")
        if prior.isdigit() and label.isdigit() and int(label) != int(prior) + 1:
            add("Check", f"PDF page {page}", f"Printed {label} follows {prior}. Confirm the numbering sequence.")

    for title in required:
        if heading(title) not in headings:
            add("Inspect", "Sections", "No standalone heading matched this selected section. "
                "Check for renaming, a wrapped heading or an omission.", title)
    for page, title, pin in contents:
        matches = headings.get(heading(title), ())
        hits = [n for n, _ in matches]
        where = f"PDF page {page} · possible contents entry"
        if len(hits) != 1:
            add("Inspect", where, f"No unique standalone heading found for printed {pin}. Compare with the body.", title)
            continue
        if normal(title) != normal(matches[0][1]):
            add("Inspect", where, f"Check numbering against the heading on PDF page {hits[0]}. "
                f"Body reads “{matches[0][1]}”.", title)
        if hits[0] not in labels or len(occurrences[labels[hits[0]]]) != 1:
            add("Inspect", where, f"Verify printed {pin}. The heading on PDF page {hits[0]} lacks a unique label.", title)
        elif labels[hits[0]] != pin:
            add("Check", where, f"Entry points to {pin}. The matching heading appears on printed {labels[hits[0]]} "
                f"(PDF page {hits[0]}). Check the exported contents.", title)
    if not contents:
        add("Inspect", "Contents", "No entries with recognizable leaders found. Compare any contents manually.")
    return [dict(physical=n, printed=labels.get(n), sample=" ".join(lines)[:115])
            for n, lines in enumerate(info["pages"], 1)]


def points(value):
    require(type(value) in (int, float) and 0 < value < 100000, "Use a positive number of PDF points.")
    return value


def positive(value):
    require(type(value) is int and value > 0, "Use a positive integer for each limit or dimension.")
    return value


def source(entry):
    prose(entry["source"])
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}", prose(entry["date"])), "Use a dated source in YYYY-MM-DD form.")
    try:
        date.fromisoformat(entry["date"])
    except ValueError:
        raise ValueError("Invalid source date.") from None
    return entry["source"] + " · " + entry["date"]


def fingerprint(item, hashes):
    role, digest = item["role"], prose(item["sha256"])
    require(role in ("draft", "pdf") and re.fullmatch(r"[0-9a-f]{64}", digest),
            "Provide the reviewed role and exact SHA-256 fingerprint.")
    if role not in hashes:
        return "No originating draft supplied."
    if hashes[role] != digest:
        return f"Different {role} version. Recheck against the selected copy."
    return ""


def compare(profile, settings, info, pdf, add):
    fields(profile, ["name", "date", "source", "order"],
           ["word_limit", "max_pdf_pages", "page_points", "required_sections", "manual"])
    basis = [prose(profile["name"]), source(profile)]
    if profile["order"] is not None:
        fields(profile["order"], ["date", "source"])
        basis.append("Order · " + source(profile["order"]))
    if "word_limit" in profile:
        limit = positive(profile["word_limit"])
        where = f"Selected limit · {limit:,} words"
        if "editor_count" not in settings:
            add("Inspect", where, "No editor count for this version. Recount with the selected exclusions.")
        else:
            value = settings["editor_count"]
            fields(value, ["words", "basis", "role", "sha256"])
            count = positive(value["words"])
            problem = fingerprint(value, info["hashes"])
            prose(value["basis"])
            if problem:
                add("Inspect", where, "Editor count not compared. " + problem)
            else:
                delta = count - limit
                msg = f"{delta:,} over" if delta > 0 else f"{-delta:,} remaining"
                add("Check" if delta > 0 else "Compared", where,
                    f"Supplied editor count {count:,} · {msg}. Verify exclusions and export identity.",
                    value["basis"])
    else:
        require("editor_count" not in settings, "Editor count comparison requires a selected word limit.")
    pages = len(info["pages"])
    if "max_pdf_pages" in profile:
        limit = positive(profile["max_pdf_pages"])
        add("Check" if pages > limit else "Compared", "Entire PDF",
            f"{pages} physical pages including front matter and attachments. Selected maximum {limit}.")
    if "page_points" in profile:
        dims = array(profile["page_points"])
        require(len(dims) == 2, "Supply width and height in PDF points.")
        width, height = map(points, dims)
        result = local("pdfinfo", ["-f", "1", "-l", str(pages), "-"], pdf)
        sizes = {}
        if result and not result[1]:
            for n, w, h in re.findall(r"(?m)^Page\s+([0-9]+)\s+size:\s+([0-9.]+) x ([0-9.]+) pts", result[0]):
                sizes[int(n)] = (float(w), float(h))
        wrong = []
        if set(sizes) != set(range(1, pages + 1)):
            add("Inspect", "Page size", f"Could not measure all pages. Check {width:g} × {height:g} pt manually.")
        else:
            for n, (w, h) in sizes.items():
                if abs(w - width) > TOLERANCE or abs(h - height) > TOLERANCE:
                    wrong.append(n)
                    add("Check", f"PDF page {n}",
                        f"Observed {w:g} × {h:g} pt. Selected size {width:g} × {height:g} pt.")
            if not wrong:
                add("Compared", "Page size",
                    f"All {pages} pages measured {width:g} × {height:g} pt, within {TOLERANCE:g} pt.")
    for item in array(profile.get("manual", [])):
        add("Inspect", "Selected manual check", prose(item))
    return basis, [prose(t) for t in array(profile.get("required_sections", []))]


def build(info, pdf, settings):
    fields(settings, [], ["prior", "profile", "editor_count"])
    findings = []

    def add(status, where, message, excerpt=""):
        findings.append(dict(status=status, where=where, message=message, excerpt=excerpt))

    for item in array(settings.get("prior", [])):
        fields(item, ["name", "sha256", "role"])
        problem = fingerprint(item, info["hashes"])
        add("Inspect" if problem else "Compared", "Prior review · " + prose(item["name"]),
            problem or f"Same {item['role']} fingerprint. This compares versions only.")
    if "profile" in settings:
        basis, required = compare(settings["profile"], settings, info, pdf, add)
    else:
        require("editor_count" not in settings, "Select a dated profile before comparing counts.")
        basis, required = [], []
    pages = inspect(info, required, add)
    findings.sort(key=lambda row: ("Check", "Inspect", "Compared").index(row["status"]))
    return dict(version=1, hashes=info["hashes"], settings=sha(encoded(settings)), basis=basis, sections=required,
                pages=pages, prior=len(settings.get("prior", [])), findings=findings)


def run(action, folder):
    info, pdf = packet(folder, action == "prepare")
    if action == "prepare":
        return dict(hashes=info["hashes"], pages=len(info["pages"]))
    settings = read(folder, "checks.json") if (folder / "checks.json").exists() else {}
    result = build(info, pdf, settings)
    from filing_html import render
    outputs = {"result.json": encoded(result), "review.html": render(result)}
    if action == "review":
        write_new(folder, outputs)
    else:
        require(action == "validate" and all((folder / name).read_bytes() == data for name, data in outputs.items()),
                "Review or settings changed. Make a fresh copy.")
    return dict(pdf=info["hashes"]["pdf"], pages=len(result["pages"]), items=len(result["findings"]))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "review", "validate"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.action, args.folder)))
    except (OSError, TypeError, KeyError, UnicodeError, json.JSONDecodeError, RecursionError):
        cli.error("Check private inputs, structure and permissions.")
    except ValueError as error:
        cli.error(str(error))


if __name__ == "__main__":
    use_utf8()
    main()

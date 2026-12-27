#!/usr/bin/env python3
"""Build a Cite Check report with a script-written Citation form > Typeface section."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

import draft_typeface as typeface
from extract_cites import note_key, occurs_in_draft
from typeface_as_set import KEY, RESERVED, _esc

PARTS = ("report-before-typeface.md", "report-after-typeface.md")
STAMP = "typeface-report.sha256"
FIELDS = ("location", "find", "problem", "fix")


def read_rows(path):
    if path.exists():
        for number, line in enumerate(path.read_bytes().decode("utf-8").split("\n"), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("expected an object")
            except ValueError as exc:
                raise ValueError(f"{path.name}:{number}: {exc}") from exc
            yield row


def adjudicate(run, mechanical, in_scope, coverage):
    """Require exactly one decision per selected hit, even for duplicate text."""
    path = run / "typeface-dispositions.jsonl"
    keys = {row.get("key") for row in mechanical}
    if len(keys) != len(mechanical) or not all(keys):
        raise ValueError("missing or duplicate mechanical typeface key in extraction.json")
    decisions = {}
    counts = {"confirmed": 0, "likely": 0, "rejected": 0}
    for decision in read_rows(path):
        key, status = decision.get("key"), decision.get("status")
        if not isinstance(key, str) or key not in keys:
            raise ValueError(f"{path.name}: unknown typeface key {key}")
        if key in decisions:
            raise ValueError(f"{path.name}: duplicate disposition for {key}")
        if not isinstance(status, str) or status not in counts:
            raise ValueError(f"{path.name}: invalid status for {key}")
        rationale = decision.get("rationale")
        if status == "rejected" and not (isinstance(rationale, str) and rationale.strip()):
            raise ValueError(f"{path.name}: rejection needs a rationale for {key}")
        decisions[key] = status
    accepted = []
    for finding in mechanical:
        if not in_scope(finding["location"]):
            continue
        key = finding["key"]
        if key not in decisions:
            raise ValueError(f"{path.name}: missing typeface disposition for {key}")
        status = decisions[key]
        counts[status] += 1
        if status != "rejected":
            accepted.append(dict(finding, severity=status))
    if coverage is not None and mechanical:
        coverage["typeface"] = counts
    return accepted


def reserved_rendering(value: str) -> bool:
    # Keep the original field intact. For the check, drop format characters
    # and treat all nonletters (including numbers and _) as separators.
    probe = "".join(c if c.isalpha() or c.isspace() or c == ":" else "-"
                    for c in value if unicodedata.category(c) != "Cf")
    return bool(re.search(r"\bas\W+set\s*:", probe, re.I)) or any(c in RESERVED for c in value)


def reviewed_findings(run, blocks, in_scope):
    path = run / "typeface-findings.jsonl"
    for finding in read_rows(path):
        row = {}
        for key in (*FIELDS, "rule"):
            if key == "rule" and key not in finding:
                continue
            value = finding.get(key)
            if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
                raise ValueError(f"{path.name}: expected a one-line {key}")
            if reserved_rendering(value):
                raise ValueError(f"{path.name}: reserved rendering syntax in {key}")
            row[key] = value
        label = row["location"]
        if label not in blocks:
            raise ValueError(f"{path.name}: unknown location {label}")
        if in_scope(label):
            if not occurs_in_draft(row["find"], blocks[label]):
                raise ValueError(f"{path.name}: find-string absent from draft at {label}")
            yield row


def typeface_rows(run: Path, extraction: dict, manifest: dict, coverage=None) -> list[dict]:
    """Bind in-scope mechanical and reviewed findings to the extractor's own labels."""
    metadata = extraction.get("typeface")
    mechanical = extraction.get("form_checks", {}).get("typeface_findings", [])
    if not metadata:
        if mechanical:
            raise ValueError("mechanical typeface findings lack extraction metadata")
        return []
    notes = {f"n.{note_key(n)}": n for n in extraction["footnotes"]}
    blocks = {f"¶{i}": text for i, text in enumerate(extraction["paragraphs"], 1)}
    blocks.update({label: n["text"] for label, n in notes.items()})
    selected = manifest.get("selected_footnotes")

    def in_scope(label):
        return not selected or (label in notes and notes[label]["number"] in selected)

    candidates = adjudicate(run, mechanical, in_scope, coverage)
    candidates.extend(reviewed_findings(run, blocks, in_scope))
    if not candidates:
        return []
    # Unreferenced notes are outside citation coverage, but their text still
    # counts when checking for another occurrence in an omitted block.
    blocks.update({f"n.{note_key(n)}": n["text"] for n in extraction.get("unreferenced_footnotes", [])})
    omitted = [blocks[label] for label in metadata.get("omitted", [])]
    lines = typeface.read_lines(run, metadata)
    rows = []
    for finding in candidates:
        row = {k: finding[k] for k in FIELDS}
        label, find = row["location"], row["find"]
        note = notes.get(label)
        if note:
            row.update(footnote=note["number"], note_id=note["note_id"])
        else:
            row["paragraph_number"] = int(label[1:])
        if not any(find in text for text in omitted):
            row.update(typeface.as_set(lines, label, find))
        rows.append(dict(row, kind="form", category="typeface", severity=finding.get("severity", "likely"),
                         rule=finding.get("rule"), label=row["fix"]))
    return rows


def typeface_section(rows: list[dict], rejected: int = 0) -> str:
    if not rows and not rejected:
        return ""
    lines = ["### Typeface", ""]
    if any("asSet" in row for row in rows):
        lines.extend([KEY, ""])
    for row in rows:
        anchor = typeface.find_text(row["find"], row)
        lines.append(f"- **{row['location']}** — {anchor} — {_esc(row['problem'])} — {_esc(row['fix'])}")
    if rejected:
        if rows:
            lines.append("")
        subject = "candidate was" if rejected == 1 else "candidates were"
        lines.append(f"{rejected} mechanical typeface {subject} reviewed and set aside.")
    return "\n".join(lines)


def split_report_in_use(run: Path) -> bool:
    return any((run / name).exists() for name in (*PARTS, STAMP))


def assemble(run: Path, rows: list[dict], rejected: int = 0) -> bytes:
    """Compose from separate inputs. No placeholders or edits to finished Markdown."""
    missing = [name for name in PARTS if not (run / name).is_file()]
    if missing:
        raise ValueError("missing report part: " + ", ".join(missing))
    before, after = ((run / name).read_bytes() for name in PARTS)
    section = typeface_section(rows, rejected).encode("utf-8")
    return b"\n\n".join(part for part in (before, section, after) if part)


def write_report(run: Path, data: bytes) -> None:
    report, stamp = run / "report.md", run / STAMP
    if report.exists():
        previous = stamp.read_text(encoding="utf-8").strip() if stamp.is_file() else None
        if hashlib.sha256(report.read_bytes()).hexdigest() != previous:
            raise ValueError("Refusing to overwrite report.md without a matching last assembly. "
                             f"Save your edits in {PARTS[0]} and {PARTS[1]}, "
                             "rename report.md to preserve it, then rerun typeface_report.py.")
    report.write_bytes(data)
    stamp.write_bytes((hashlib.sha256(data).hexdigest() + "\n").encode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    run = parser.parse_args().run_dir
    try:
        extraction = json.loads((run / "extraction.json").read_text(encoding="utf-8"))
        manifest = json.loads((run / "run-manifest.json").read_text(encoding="utf-8"))
        coverage = {}
        rows = typeface_rows(run, extraction, manifest, coverage)
        rejected = coverage.get("typeface", {}).get("rejected", 0)
        write_report(run, assemble(run, rows, rejected))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    raise SystemExit(main())

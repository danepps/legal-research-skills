#!/usr/bin/env python3
"""Build a document-ordered proofreading report from findings and dispositions."""

from __future__ import annotations

import argparse
import os
import re
import sys
from functools import partial
from pathlib import Path

# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

from common import read_json, read_jsonl, report_order, utc_now, write_json, write_jsonl, linked_note_ids
from replacements import bind_audit, effective_finding, resolve_records
from symbol_spacing import symbol_spacing_report
import draft_typeface as typeface
from typeface_as_set import KEY


VISIBLE_STATUSES = {"confirmed", "likely", "query", "fixed", "waived", "style", "prepublication"}
ANCHOR_TARGET_WORDS = 14
ANCHOR_MAX_WORDS = 24


def normalized(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def anchor_occurrences(anchor: str, searchable_texts: list[str]) -> int:
    needle = normalized(anchor).casefold()
    if not needle:
        return 0
    return sum(text.casefold().count(needle) for text in searchable_texts)


def search_anchor(
    row: dict,
    block_by_id: dict[str, dict],
    searchable_texts: list[str],
    note_parent_by_id: dict[str, dict],
    allow_note_fallback: bool = True,
) -> tuple[str, bool]:
    """Return an exact, bounded source span suitable for Ctrl-F in the draft."""
    location = row.get("location", {})
    block_id = str(location.get("block_id") or "")
    block = block_by_id.get(block_id)
    if not block:
        return normalized(row.get("excerpt", "")), False
    text = str(block.get("text", ""))
    start = max(0, min(len(text), int(location.get("char_start", 0) or 0)))
    end = max(start, min(len(text), int(location.get("char_end", start) or start)))
    # Synthetic endnote markers are not searchable Word prose. Bound an anchor
    # to one contiguous side of a marker, retaining its exact source bytes.
    segments, cursor = [], 0
    for marker in re.finditer(r'\[EN#[^\]\r\n]+\]', text):
        segments.append((cursor, marker.start()))
        cursor = marker.end()
    segments.append((cursor, len(text)))
    segments = [(a, b) for a, b in segments if text[a:b].strip()]
    if not segments:
        return '', False
    low, high = min(segments, key=lambda span: max(span[0] - start, start - span[1], 0))
    words = list(re.compile(r"\S+").finditer(text, low, high))
    if not words:
        return '', False
    overlapping = [
        index for index, match in enumerate(words)
        if match.end() > start and match.start() < max(end, start + 1)
    ]
    if overlapping:
        left, right = overlapping[0], overlapping[-1]
    else:
        center = min(range(len(words)), key=lambda index: abs(words[index].start() - start))
        left = right = center
    if right - left + 1 > ANCHOR_MAX_WORDS:
        midpoint = (start + end) // 2
        center = min(range(left, right + 1), key=lambda index: abs(words[index].start() - midpoint))
        left = max(0, center - ANCHOR_TARGET_WORDS // 2)
        right = min(len(words) - 1, left + ANCHOR_TARGET_WORDS - 1)
        left = max(0, right - ANCHOR_TARGET_WORDS + 1)

    expand_left = True
    while right - left + 1 < ANCHOR_TARGET_WORDS and (left > 0 or right + 1 < len(words)):
        if expand_left and left > 0:
            left -= 1
        elif right + 1 < len(words):
            right += 1
        elif left > 0:
            left -= 1
        expand_left = not expand_left

    def current() -> str:
        return normalized(text[words[left].start():words[right].end()])

    while (
        right - left + 1 < ANCHOR_MAX_WORDS
        and anchor_occurrences(current(), searchable_texts) != 1
        and (left > 0 or right + 1 < len(words))
    ):
        if left > 0:
            left -= 1
        if right - left + 1 < ANCHOR_MAX_WORDS and right + 1 < len(words):
            right += 1
    anchor = current()
    if (
        allow_note_fallback
        and block.get("story") in {"footnote", "endnote"}
        and anchor_occurrences(anchor, searchable_texts) != 1
        and block_id in note_parent_by_id
    ):
        parent = note_parent_by_id[block_id]
        parent_row = {"location": {"block_id": parent.get("block_id"), "char_start": 0, "char_end": 0}}
        parent_anchor, _ = search_anchor(
            parent_row, block_by_id, searchable_texts, note_parent_by_id, allow_note_fallback=False
        )
        if parent_anchor:
            return parent_anchor, True
    return anchor, False


def is_typeface(row: dict) -> bool:
    if row.get("category") == "typeface":
        return True
    # Older challenger imports grouped typeface and unrelated formatting.
    return row.get("category") == "formatting" and bool(re.search(
        r"\b(?:typeface|(?:un-?)?italic\w*|(?:small|all)[ -]caps?|roman type|fmt-)",
        " ".join(str(row.get(k, "")) for k in ("rule_id", "message", "suggestion", "report_section")), re.I))


def item_text(
    row: dict,
    disposition: dict,
    raw_to_display: dict[str, str],
    block_by_id: dict[str, dict],
    searchable_texts: list[str],
    note_parent_by_id: dict[str, dict],
    fmt_lines=(),
) -> str:
    location = row.get("location", {})
    block_id = location.get("block_id") or "global"
    block = block_by_id.get(block_id, {})
    body_ids = [key for key, value in block_by_id.items()
                if value.get("story") not in {"footnote", "endnote", "header", "footer"}]
    location_label = str(block.get("story") or "Draft").replace("_", " ").title()
    if block.get('location_label'):
        location_label = block['location_label']
    elif block_id in raw_to_display:
        location_label = f"Note {raw_to_display[block_id]}"
    elif block_id in body_ids:
        progress = round(100 * body_ids.index(block_id) / max(1, len(body_ids) - 1))
        location_label += f", about {progress}% through draft"
    heading = " > ".join(location.get("heading_path", []))
    where = f"{location_label}" + (f" ({heading})" if heading else "")
    suggestion = disposition.get("suggestion") or row.get("suggestion") or "Review manually."
    rationale = disposition.get("rationale") or row.get("message") or ""
    anchor, uses_note_call_site = search_anchor(row, block_by_id, searchable_texts, note_parent_by_id)
    anchor_suffix = " (note call site)" if uses_note_call_site else ""
    find = f"“{anchor}”{anchor_suffix}"
    # A repeated note's call-site anchor belongs to a different block.
    if is_typeface(row) and not uses_note_call_site and anchor:
        fields = typeface.as_set(fmt_lines, block_id, anchor)
        row.update(fields)
        find = typeface.find_text(anchor, fields)
    return (
        f"- **{where} — {row.get('category')}** (`{row.get('finding_id')}`, {row.get('impact')} impact)\n"
        f"  - Find in draft: {find}\n"
        f"  - Draft: “{row.get('excerpt', '')}”\n"
        f"  - Suggested action: {suggestion}\n"
        f"  - Basis: {rationale}"
    )


def section(
    title: str,
    rows: list[tuple[dict, dict]],
    raw_to_display: dict[str, str],
    block_by_id: dict[str, dict],
    searchable_texts: list[str],
    note_parent_by_id: dict[str, dict],
    fmt_lines=(),
    rendered=None,
) -> list[str]:
    lines = [f"## {title}", ""]
    if not rows:
        lines.extend(["None.", ""])
    else:
        order = {block_id: index for index, block_id in enumerate(block_by_id)}
        rows = sorted(rows, key=lambda pair: (
            order.get(pair[0].get('location', {}).get('block_id'), 10**9),
            pair[0].get('location', {}).get('char_start', 0)))
        for row, disposition in rows:
            item = item_text(row, disposition, raw_to_display, block_by_id, searchable_texts,
                             note_parent_by_id, fmt_lines)
            if rendered is not None and "asSet" in row:
                if not rendered:
                    lines[2:2] = [KEY, ""]
                rendered[row["finding_id"]] = {k: row[k] for k in ("asSet", "asSetTagged")}
            lines.extend([item, ""])
    return lines


def citation_form_section(formatting: dict, block_by_id: dict[str, dict]) -> list[str]:
    """Render deterministic citation-form results without model dispositions."""
    summary = formatting.get("citation_form", {})
    if not summary and not formatting.get("citation_form_findings") \
            and not formatting.get("citation_form_conventions"):
        return []
    lines = ["## Citation form", ""]
    if summary.get("status") == "skipped":
        return lines + ["Could not run this check: " + str(summary.get("limitation", "table data was unavailable.")), ""]
    findings = formatting.get("citation_form_findings", [])
    conventions = formatting.get("citation_form_conventions", [])
    if not findings and not conventions:
        return lines + ["No mechanical citation-form findings.", ""]
    for row in findings:
        location = row.get("location", {})
        block = block_by_id.get(str(location.get("block_id")), {}) if isinstance(location, dict) else {}
        where = block.get("location_label") or block.get("story") or "Draft"
        lines.extend([
            "- **%s — citation form** (`%s`)" % (str(where).title(), row.get("rule")),
            "  - Draft: “%s”" % row.get("exact", row.get("find", "")),
            "  - Suggested action: %s" % row.get("fix", "Review the citation form."),
            "  - Basis: %s" % row.get("problem", "Mechanical citation-form check."),
            "",
        ])
    for row in conventions:
        lines.extend([
            "- **Draft-wide citation form — %s**" % row.get("issue", "citation convention"),
            "  - %s" % row.get("dominant", "Repeated pattern"),
            "  - Suggested action: %s" % row.get("recommendation", "Review in one pass."),
            "",
        ])
    return lines


def anchor_inputs(document):
    source_blocks = document.get("blocks", []) + document.get("notes", [])
    order = report_order(document.get('blocks', []), document.get('notes', []))
    source_blocks.sort(key=lambda block: order.get(block.get('block_id'), 10**9))
    block_by_id = {
        str(block.get("block_id")): block
        for block in source_blocks if block.get("block_id")
    }
    note_parent_by_id: dict[str, dict] = {}
    for block in document.get("blocks", []):
        for note_id in linked_note_ids(block):
            note_parent_by_id.setdefault(note_id, block)
    searchable_texts = [normalized(block.get("text", "")) for block in source_blocks]
    return block_by_id, searchable_texts, note_parent_by_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--status", choices=("complete", "complete_with_limits"))
    parser.add_argument("--include-rejected", action="store_true")
    args = parser.parse_args()
    run_dir = args.run_dir.expanduser().resolve()
    manifest = read_json(run_dir / "run-manifest.json")
    document = read_json(run_dir / "document.json")
    symbols = read_json(run_dir / "symbols.json")
    block_by_id, searchable_texts, note_parent_by_id = anchor_inputs(document)
    raw_to_display = {
        block_id: display
        for display, block_id in symbols.get("display_note_to_block", {}).items()
    }
    findings = read_jsonl(run_dir / "findings.jsonl")
    for index, row in enumerate(findings, 1):
        if not row.get("finding_id"):
            parser.error(f"findings.jsonl row {index} needs a finding_id")
    disposition_rows = read_jsonl(run_dir / "dispositions.jsonl")
    if manifest.get("replacements", False):
        finding_by_id = {row.get("finding_id"): row for row in findings}
        for name in ("verifier-audit.jsonl", "rejection-audit.jsonl"):
            audits = read_jsonl(run_dir / name)
            bound = [bind_audit(row, finding_by_id.get(row.get("finding_id"), {}), block_by_id) for row in audits]
            if bound != audits:
                write_jsonl(run_dir / name, bound)
    resolved_findings, resolved_dispositions = resolve_records(
        run_dir, findings, disposition_rows, manifest.get("replacements", False), block_by_id)
    if resolved_dispositions != disposition_rows:
        write_jsonl(run_dir / "dispositions.jsonl", resolved_dispositions)
    # Never use a supplied rendering, including on a rebuilt or revised finding.
    for row in resolved_findings:
        row.pop("asSet", None)
        row.pop("asSetTagged", None)
    rendered = {}
    metadata = document.get("formatting", {}).get("typeface", {})
    fmt_lines = typeface.read_lines(run_dir, metadata)
    draw_section = partial(section, raw_to_display=raw_to_display, block_by_id=block_by_id,
                           searchable_texts=searchable_texts, note_parent_by_id=note_parent_by_id,
                           fmt_lines=fmt_lines, rendered=rendered)
    dispositions = {row.get("finding_id"): row for row in resolved_dispositions}
    groups: dict[str, list[tuple[dict, dict]]] = {name: [] for name in ("confirmed", "likely", "query", "fixed", "waived", "style", "prepublication", "rejected", "pending")}
    for row in resolved_findings:
        disposition = dispositions.get(row.get("finding_id"), {})
        if manifest.get("replacements", False):
            row = effective_finding(row, disposition)
        status = str(disposition.get("status", "pending"))
        groups.setdefault(status, []).append((row, disposition))
    status = args.status or ("complete_with_limits" if groups["query"] or groups["waived"] or groups["pending"] else "complete")
    lines = [
        "# Internal Proofread Report",
        "",
        f"Run status: **{status}**",
        "",
        "## Needs your attention",
        "",
        f"- Confirmed or fixed errors: {len(groups['confirmed']) + len(groups['fixed'])}",
        f"- Likely errors: {len(groups['likely'])}",
        f"- Author queries: {len(groups['query'])}",
        f"- Pre-publication checks: {len(groups['prepublication'])}",
        f"- Style-consistency suggestions: {len(groups['style'])}",
        f"- Unresolved candidates: {len(groups['pending'])}",
        "",
    ]
    lines += draw_section("Confirmed errors", groups["confirmed"] + groups["fixed"])
    lines += draw_section("Likely errors", groups["likely"])
    lines += draw_section("Author queries", groups["query"])
    lines += draw_section("Pre-publication checks", groups["prepublication"])
    lines += draw_section("Style consistency (optional)", groups["style"])
    lines += citation_form_section(document.get('formatting', {}), block_by_id)
    spacing_note = symbol_spacing_report(document.get('formatting', {}))
    if spacing_note:
        lines.extend(["## Document-wide typography", "", spacing_note, ""])
    lines += draw_section("Couldn't check", groups["waived"] + groups["pending"])
    if args.include_rejected:
        lines += draw_section("Rejected candidates", groups["rejected"])
    else:
        lines.extend([
            "## Rejected candidates",
            "",
            f"{len(groups['rejected'])} rejected candidates are retained in `findings.jsonl` and `dispositions.jsonl`; details are omitted from this human-facing report.",
            "",
        ])
    lines.extend(["## Extraction and workflow limitations", ""])
    for limitation in manifest.get("limitations", []):
        lines.append(f"- {limitation}")
    lines.extend([
        "", "---", "",
        f"Draft: `{manifest.get('draft_path')}`  ",
        f"Source SHA-256: `{manifest.get('draft_sha256')}`  ",
        "",
    ])
    for row in resolved_findings:
        row.update(rendered.get(row["finding_id"], {}))
    if resolved_findings != findings:
        write_jsonl(run_dir / "findings.jsonl", resolved_findings)
    (run_dir / "report.md").write_bytes("\n".join(lines).encode("utf-8"))
    manifest["status"] = status
    manifest["updated_at"] = utc_now()
    manifest["counts"].update({
        "findings": len(findings), "confirmed": len(groups["confirmed"]), "fixed": len(groups["fixed"]),
        "likely": len(groups["likely"]), "queries": len(groups["query"]), "rejected": len(groups["rejected"]),
        "style": len(groups["style"]), "prepublication": len(groups["prepublication"]), "pending": len(groups["pending"]),
    })
    write_json(run_dir / "run-manifest.json", manifest)
    print(f"wrote {run_dir / 'report.md'} with status {status}")
    return 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    raise SystemExit(main())

#!/usr/bin/env python3
"""Validate cite-check run structure and enforce report-readiness gates."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

from findings_diff import snapshot, diff, render
from typeface_report import assemble, split_report_in_use
from findings_comparison import read_draft
from extract_cites import note_key, occurs_in_draft
from citation_clauses import internal_notes
from md_render import render_inline
from verify_docx_ooxml import VERIFICATION_METHOD
from prepare_run_options import resolved_selection
from symbol_spacing import validate_symbol_spacing
from quote_matching import parse_pincite


REQUIRED_FILES = (
    "run-manifest.json",
    "extraction.json",
    "prepared-units.jsonl",
    "citation-units.jsonl",
    "source-ledger.jsonl",
    "verdicts.jsonl",
    "verifier-audit.jsonl",
)
HIGH_SEVERITY = {"critical", "high"}
AUDIT_STATUSES = {"confirmed", "revised", "retracted"}
CAPTION_LOCATIONS = {"footnote", "body", "none"}
PAGINATION_CONVENTIONS = {
    "printed_page",
    "star_or_header_precedes",
    "footer_follows",
    "paragraph_number",
    "section_number",
    "unpaginated",
    "unknown",
}
VERIFICATION_BASES = {
    "primary_full_text",
    "authoritative_reproduction",
    "repository_full_text",
    "local_library_full_text",
    "metadata_only",
    "snippet_only",
    "secondary_reproduction",
    "unavailable",
}
FULL_TEXT_BASES = {"primary_full_text", "authoritative_reproduction", "repository_full_text", "local_library_full_text"}
SOURCE_STATUSES = {"retrieved", "metadata_only", "snippet_only", "unavailable", "not_applicable"}
QUOTE_CHECK_STATUSES = {"verbatim", "normalized", "altered", "not_found", "unavailable"}
UNIT_STATUSES = {"verified", "partial", "mismatch", "unverified", "not_applicable"}
SEVERITIES = {"critical", "high", "medium", "low", "info"}
METADATA_RECORD_TYPES = {
    "journal_article_page", "journal_issue_page", "pdf_first_page",
    "publisher_record", "library_catalog_record", "heinonline_record",
    "ssrn_record", "official_case_record",
}
AUTHOR_ORDER_RECORD_TYPES = {"journal_article_page", "pdf_first_page", "publisher_record", "ssrn_record"}
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path, errors: list[str]) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("top level is not an object")
        return value
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"{path.name}: {exc}")
        return {}


def load_jsonl(path: Path, errors: list[str]) -> list[dict]:
    rows = []
    try:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError("row is not an object")
            rows.append(value)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"{path.name}:{number if 'number' in locals() else '?'}: {exc}")
    return rows


def require_fields(rows: list[dict], fields: set[str], label: str, errors: list[str]) -> None:
    for index, row in enumerate(rows, 1):
        missing = sorted(field for field in fields if row.get(field) in (None, "", []))
        if missing:
            errors.append(f"{label} row {index}: missing {', '.join(missing)}")


def nonempty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def page_delta(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        return int(value)
    return None


def confirmed_pin(verdict: dict, pin: object) -> bool:
    record = verdict.get("pincite_verification")
    return (isinstance(record, dict) and record.get("confirmed") is True
            and str(record.get("pincite", "")) == str(pin)
            and record.get("pagination_convention") in PAGINATION_CONVENTIONS - {"unknown", "unpaginated"}
            and nonempty_string(record.get("evidence_location"))
            and nonempty_string(record.get("evidence")))


def validate_review(run, manifest, units, sources, verdicts, corpus, report, final_status, errors):
    """Schema-v6 additions only; preserve the v2-v5 completion contracts."""
    unit_by_id = {u.get("unit_id"): u for u in units}
    external = [v for v in verdicts if v.get("status") != "not_applicable"]
    existence_only = 0
    for verdict in external:
        if not isinstance(verdict.get("identity_confirmed"), bool) or not isinstance(verdict.get("support_read"), bool):
            errors.append("verdicts.jsonl requires boolean identity_confirmed and support_read")
        if verdict.get("identity_confirmed") is True and verdict.get("support_read") is False:
            existence_only += 1
        if verdict.get("support_read") is True and verdict.get("verification_basis") not in FULL_TEXT_BASES:
            errors.append("support_read requires a retrieved full-text basis")
        if verdict.get("category") == "verified_support" and verdict.get("support_read") is not True:
            errors.append("verified_support requires support_read true")
        if verdict.get("status") == "verified" and verdict.get("identity_confirmed") is not True:
            errors.append("verified verdict requires identity_confirmed true")
        if verdict.get("category") == "misattributed" and not nonempty_string(verdict.get("actual_speaker")):
            errors.append("misattributed requires actual_speaker")
    summary = f"Existence-only: {existence_only} of {len(external)} citation instances were confirmed to exist but not read for proposition support."
    if summary not in report:
        errors.append("report.md lacks accurate existence-only summary: " + summary)
    if manifest.get("counts", {}).get("existence_only") != existence_only:
        errors.append("run-manifest.json existence_only count mismatch")
    cases = {s.get("source_id") for s in sources if s.get("source_type") == "case" and s.get("status") != "not_applicable"}
    cases.update(u.get("source_id") for u in units if u.get("source_type") == "case" and u.get("unit_kind") != "internal_reference")
    reviews = load_jsonl(run / "case-review.jsonl", errors)
    ids = [r.get("source_id") for r in reviews]
    if set(ids) != cases or len(ids) != len(set(ids)):
        errors.append("case-review.jsonl requires exactly one row per cited case source")
    if "Subsequent history & treatment" not in report:
        errors.append("report.md lacks Subsequent history & treatment advisory section")
    section = report.split("Subsequent history & treatment", 1)[-1]
    for row in reviews:
        sid = row.get("source_id")
        history, treatment = row.get("history", {}), row.get("treatment", {})
        if not isinstance(history, dict) or not isinstance(treatment, dict):
            errors.append(f"case review {sid}: history/treatment must be objects")
            continue
        disclosure = f"Case review {sid}: history={history.get('status')}; treatment={treatment.get('status')}."
        if disclosure not in section:
            errors.append(f"report.md omits case review coverage: {disclosure}")
        for name, check in (("history", history), ("treatment", treatment)):
            status = check.get("status")
            if status not in {"checked", "partial", "skipped", "unavailable", "not_applicable"}:
                errors.append(f"case review {sid}: invalid {name} status")
            if status == "not_applicable":
                if name != "history" or row.get("court_id") != "scotus" or not nonempty_string(row.get("court_identity_evidence")):
                    errors.append(f"case review {sid}: only identified Supreme Court history may be not_applicable")
            if status in {"partial", "skipped", "unavailable"}:
                if final_status != "complete_with_limits":
                    errors.append("unchecked case review requires complete_with_limits")
                if not nonempty_string(check.get("reason")) or not nonempty_string(check.get("unlock_path")):
                    errors.append(f"case review {sid}: {name} requires reason and unlock_path")
                for key in ("reason", "unlock_path"):
                    if check.get(key) and check[key] not in section:
                        errors.append(f"report.md omits {sid} {name} {key}")
            routes = check.get("routes", [])
            if not isinstance(routes, list) or any(not isinstance(route, dict) for route in routes):
                errors.append(f"case review {sid}: routes must be objects")
                continue
            if status == "checked":
                required = {"graph", "name"} if name == "treatment" else {"docket", "later_opinions"}
                if not required <= {r.get("route") for r in routes if r.get("status") == "checked"}:
                    errors.append(f"case review {sid}: checked {name} lacks required routes")
            for route in routes:
                if route.get("status") == "checked" and any(not route.get(k) for k in ("query", "checked_at", "evidence")):
                    errors.append(f"case review {sid}: checked route requires query, checked_at, evidence")
                if status == "checked" and (route.get("status") != "checked" or route.get("truncated") is True):
                    errors.append(f"case review {sid}: incomplete/truncated route must remain partial")
        findings = row.get("findings")
        if not isinstance(findings, list) or any(not isinstance(f, dict) for f in findings):
            errors.append(f"case review {sid}: findings must be a list of objects (empty if none)")
            continue
        for finding in findings:
            unit = unit_by_id.get(finding.get("unit_id"), {})
            if unit.get("source_id") != sid:
                errors.append(f"case review {sid}: finding references unrelated citation unit")
            if not occurs_in_draft(finding.get("find"), corpus):
                errors.append(f"case review {sid}: finding find-string absent from draft")
            if finding.get("kind") not in {"history", "treatment"} or not all(finding.get(k) for k in ("verdict", "label", "evidence")):
                errors.append(f"case review {sid}: incomplete advisory finding")
            if finding.get("verdict") == "omitted_required_history" and not finding.get("rule_basis"):
                errors.append(f"case review {sid}: required-history finding needs applicable Rule 10.7 basis")
    try:
        expected = snapshot(run)
        actual = load_json(run / "findings.json", errors)
        if actual != expected:
            errors.append("findings.json is stale or differs from the final ledgers; regenerate it")
        # Use the freshly derived rows, never the saved JSON. Pre-v6 runs
        # have no findings export or generated typeface report contract.
        rows = [r for r in expected["items"] if r.get("kind") == "form" and r.get("category") == "typeface"]
        rejected = expected["coverage"]["form"].get("typeface", {}).get("rejected", 0)
        if rows or rejected or split_report_in_use(run):
            try:
                assembled = assemble(run, rows, rejected)
                if (run / "report.md").read_bytes() != assembled:
                    errors.append("report.md differs from the generated typeface report. "
                                  "Preserve any edits in the part files and rerun typeface_report.py.")
            except (OSError, ValueError) as exc:
                errors.append(f"cannot reconcile report parts: {exc}")
        previous = run / "previous-findings.json"
        if previous.exists() or manifest.get("previous_findings_sha256"):
            if not previous.is_file() or file_sha256(previous) != manifest.get("previous_findings_sha256"):
                errors.append("previous-findings.json missing or hash differs from manifest")
            else:
                prior = load_json(previous, errors)
                draft = read_draft(manifest.get("draft_path"), expected, prior)
                block = render(prior, expected, diff(prior, expected, draft)).strip()
                if block not in report.split("Needs your attention", 1)[0]:
                    errors.append("report.md must open with the current findings diff before Needs your attention")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        errors.append(f"cannot reconcile findings.json: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--require-ready", action="store_true")
    parser.add_argument("--mark-complete", action="store_true")
    parser.add_argument(
        "--require-docx", action="store_true",
        help="separately check the optional DOCX after Markdown is ready; never required for Markdown publication",
    )
    args = parser.parse_args()
    if args.mark_complete and not args.require_ready:
        parser.error("--mark-complete requires --require-ready")
    if args.require_docx and not args.require_ready:
        parser.error("--require-docx requires --require-ready")
    errors: list[str] = []
    for name in REQUIRED_FILES:
        if not (args.run_dir / name).is_file():
            errors.append(f"missing {name}")
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    manifest = load_json(args.run_dir / "run-manifest.json", errors)
    extraction = load_json(args.run_dir / "extraction.json", errors)
    errors.extend(validate_symbol_spacing(extraction.get('form_checks', {})))
    if manifest.get("run_options_sha256"):
        try:
            options_path = args.run_dir / "run-options.json"
            if file_sha256(options_path) != manifest["run_options_sha256"]:
                errors.append("run-options.json changed since initialization")
            options = json.loads(options_path.read_text(encoding="utf-8"))
            chosen = resolved_selection(options, manifest.get("draft_sha256"))
            expected_scope = "focused" if chosen["footnotes"] is not None else chosen["depth"]
            expected_support = ({"enabled": False} if chosen["support"] == "off" else
                                {"enabled": True, "scope": chosen["support"]})
            if (manifest.get("scope") != expected_scope
                    or manifest.get("review_depth") != chosen["depth"]
                    or manifest.get("selected_footnotes") != chosen["footnotes"]
                    or manifest.get("support_pass") != expected_support):
                errors.append("run manifest differs from the resolved scope/depth/support choices")
            if manifest.get("library_access") != options.get("library_access"):
                errors.append("run manifest differs from the resolved library choice")
            if manifest.get("source_access") != options.get("source_access"):
                errors.append("run manifest differs from the resolved source-folder choice")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"cannot validate run options: {exc}")
    prepared = load_jsonl(args.run_dir / "prepared-units.jsonl", errors)
    units = load_jsonl(args.run_dir / "citation-units.jsonl", errors)
    sources = load_jsonl(args.run_dir / "source-ledger.jsonl", errors)
    verdicts = load_jsonl(args.run_dir / "verdicts.jsonl", errors)
    audits = load_jsonl(args.run_dir / "verifier-audit.jsonl", errors)
    schema_version = manifest.get("schema_version")
    if schema_version not in {2, 3, 4, 5, 6, 7}:
        errors.append("run-manifest.json: unsupported schema_version")
        schema_version = 2
    quote_check_path = args.run_dir / "quote-checks.jsonl"
    quote_checks: list[dict] = []
    support_enabled = manifest.get("support_pass", {}).get("enabled") is True
    if support_enabled and schema_version != 7:
        errors.append("support pass requires schema_version 7")
    if schema_version >= 3:
        if not quote_check_path.is_file():
            errors.append("missing quote-checks.jsonl")
        else:
            quote_checks = load_jsonl(quote_check_path, errors)
    coverage: list[dict] = []
    if schema_version >= 4:
        coverage = load_jsonl(args.run_dir / "footnote-coverage.jsonl", errors)
    body_coverage = load_jsonl(args.run_dir / "body-coverage.jsonl", errors) if schema_version >= 5 else []
    if extraction.get("schema_version") != 1:
        errors.append("extraction.json: unsupported schema_version")
    if manifest.get("draft_sha256") != extraction.get("input_sha256"):
        errors.append("manifest and extraction draft hashes differ")
    draft_path = Path(str(manifest.get("draft_path", "")))
    if not draft_path.is_file():
        errors.append("draft snapshot/source file is missing")
    elif file_sha256(draft_path) != manifest.get("draft_sha256"):
        errors.append("draft changed after extraction; re-extract before completion")

    corpus = "\n".join(
        [str(value) for value in extraction.get("paragraphs", [])]
        + [str(row.get("text", "")) for row in extraction.get("footnotes", [])]
    )

    if manifest.get("cache_recovery_version") not in (None, 1):
        errors.append("unsupported cache_recovery_version")
    if manifest.get("case_identity_version") not in (None, 1):
        errors.append("unsupported case_identity_version")

    if args.require_ready:
        for issue in extraction.get("blocking_issues", []):
            errors.append(f"extraction is blocked: {issue}")
        if not units:
            errors.append("citation-units.jsonl is empty")
        if not sources:
            errors.append("source-ledger.jsonl is empty")
        if not verdicts:
            errors.append("verdicts.jsonl is empty")
        allowed_statuses = {"ready_for_validation", "complete", "complete_with_limits"}
        if manifest.get("status") not in allowed_statuses:
            errors.append(
                "run-manifest.json status must be ready_for_validation, complete, or complete_with_limits"
            )
        completion_target = manifest.get("completion_target")
        if manifest.get("status") == "ready_for_validation" and completion_target not in {
            "complete",
            "complete_with_limits",
        }:
            errors.append("ready_for_validation manifest lacks valid completion_target")
        final_status = (
            completion_target if manifest.get("status") == "ready_for_validation"
            else manifest.get("status")
        )
        expected_counts = {
            status: sum(1 for row in verdicts if row.get("status") == status)
            for status in ("verified", "partial", "mismatch", "unverified")
        }
        for status, expected in expected_counts.items():
            if manifest.get("counts", {}).get(status) != expected:
                errors.append(f"run-manifest.json count mismatch for {status}: expected {expected}")
        if manifest.get("counts", {}).get("prepared_units") != len(prepared):
            errors.append("run-manifest.json prepared_units count mismatch")
        if schema_version >= 3 and manifest.get("counts", {}).get("quote_checks") != len(quote_checks):
            errors.append("run-manifest.json quote_checks count mismatch")
        require_fields(
            units,
            {
                "unit_id",
                "source_id",
                "source_type",
                "draft_citation_text",
                "resolved_source_label",
                "draft_find_string",
                "caption_in_draft",
            },
            "citation-units.jsonl",
            errors,
        )
        require_fields(
            sources,
            {"source_id", "source_type", "canonical_citation", "status", "verification_basis"},
            "source-ledger.jsonl",
            errors,
        )
        require_fields(
            verdicts,
            {
                "verdict_id",
                "unit_id",
                "status",
                "severity",
                "category",
                "verification_basis",
                "evidence",
                "suggested_action",
            },
            "verdicts.jsonl",
            errors,
        )
        for index, source in enumerate(sources, 1):
            if source.get("status") not in SOURCE_STATUSES:
                errors.append(f"source-ledger.jsonl row {index}: invalid status")
            if source.get("verification_basis") not in VERIFICATION_BASES:
                errors.append(f"source-ledger.jsonl row {index}: invalid verification_basis")
        for index, unit in enumerate(units, 1):
            if unit.get("caption_in_draft") not in CAPTION_LOCATIONS:
                errors.append(f"citation-units.jsonl row {index}: invalid caption_in_draft")
            if not occurs_in_draft(unit.get("draft_find_string"), corpus):
                errors.append(f"citation-units.jsonl row {index}: draft_find_string not found in draft")
            if unit.get("location") == "body":
                paragraph = unit.get("paragraph_number")
                paragraphs = extraction.get("paragraphs", [])
                if not isinstance(paragraph, int) or isinstance(paragraph, bool) or not 1 <= paragraph <= len(paragraphs):
                    errors.append(f"citation-units.jsonl row {index}: invalid body paragraph_number")
                    context = ""
                else:
                    context = paragraphs[paragraph - 1]
                    if unit.get("body_context") != context:
                        errors.append(f"citation-units.jsonl row {index}: body_context must equal the extracted paragraph")
                if unit.get("footnote_number") is not None or unit.get("note_id") is not None:
                    errors.append(f"citation-units.jsonl row {index}: body unit must not name a footnote")
            else:
                context = str(unit.get("full_footnote", ""))
                if note_key(unit) is None or not context:
                    errors.append(f"citation-units.jsonl row {index}: missing footnote_number/note_id or full_footnote")
            if not occurs_in_draft(unit.get("draft_citation_text"), context):
                errors.append(
                    f"citation-units.jsonl row {index}: draft_citation_text not found in its draft location"
                )

        for index, verdict in enumerate(verdicts, 1):
            if verdict.get("status") not in UNIT_STATUSES:
                errors.append(f"verdicts.jsonl row {index}: invalid status")
            if verdict.get("severity") not in SEVERITIES:
                errors.append(f"verdicts.jsonl row {index}: invalid severity")
            if verdict.get("verification_basis") not in VERIFICATION_BASES:
                errors.append(f"verdicts.jsonl row {index}: invalid verification_basis")
            if verdict.get("category") == "fabricated":
                errors.append(f"verdicts.jsonl row {index}: use not_found_in_sources_checked")
            resolutions = verdict.get("identity_resolutions", {})
            year_finding = (isinstance(resolutions, dict) and isinstance(resolutions.get("year"), dict)
                            and resolutions["year"].get("disposition") == "finding")
            if (verdict.get("category") == "metadata_error" or year_finding) and verdict.get("status") == "mismatch":
                if verdict.get("verification_basis") in {"snippet_only", "unavailable", "secondary_reproduction"}:
                    errors.append(f"verdicts.jsonl row {index}: metadata correction cannot rest on snippets, secondary reproductions, or unavailable evidence")
                record = verdict.get("metadata_record")
                if not isinstance(record, dict):
                    errors.append(f"verdicts.jsonl row {index}: metadata_error lacks metadata_record")
                else:
                    if record.get("opened") is not True or record.get("exact_work_checked") is not True:
                        errors.append(f"verdicts.jsonl row {index}: metadata record must be opened and match the exact work/part")
                    if record.get("record_type") not in METADATA_RECORD_TYPES:
                        errors.append(f"verdicts.jsonl row {index}: unsupported metadata record type")
                    if not isinstance(record.get("location"), str) or not record["location"].strip():
                        errors.append(f"verdicts.jsonl row {index}: metadata record lacks location")
                    location = str(record.get("location", ""))
                    parsed_url = urlparse(location)
                    if parsed_url.scheme in {"http", "https"} and (
                        re.search(r"(?:^|/)(?:search|results)(?:/|$)", parsed_url.path, re.IGNORECASE)
                        or (parsed_url.hostname in {"google.com", "www.google.com", "bing.com", "www.bing.com", "duckduckgo.com"}
                            and parse_qs(parsed_url.query))
                    ):
                        errors.append(f"verdicts.jsonl row {index}: metadata record must be a direct record, not search results")
                    fields = record.get("fields")
                    if not isinstance(fields, list) or not fields or any(
                        not isinstance(field, str) or not field.strip() for field in fields
                    ):
                        errors.append(f"verdicts.jsonl row {index}: metadata record must identify corrected fields")
                    elif "author_order" in fields and record.get("record_type") not in AUTHOR_ORDER_RECORD_TYPES:
                        errors.append(f"verdicts.jsonl row {index}: author-order correction requires a title or landing page")
                    elif year_finding and "year" not in fields:
                        errors.append(f"verdicts.jsonl row {index}: year mismatch metadata record must identify year")
            adverse = verdict.get("status") in {"mismatch", "unverified", "partial"}
            if adverse and not occurs_in_draft(verdict.get("draft_find_string"), corpus):
                errors.append(f"verdicts.jsonl row {index}: adverse draft_find_string not found in draft")
            if verdict.get("category") == "pincite_error":
                if "page_delta" in verdict and page_delta(verdict["page_delta"]) is None:
                    errors.append(f"verdicts.jsonl row {index}: page_delta must be an integer")
                convention = verdict.get("pagination_convention")
                if convention not in PAGINATION_CONVENTIONS or convention == "unknown":
                    errors.append(
                        f"verdicts.jsonl row {index}: pincite_error lacks identified pagination_convention"
                    )
        unit_ids = {row.get("unit_id") for row in units}
        verdict_unit_ids = {row.get("unit_id") for row in verdicts}
        for unit_id in sorted(str(value) for value in unit_ids - verdict_unit_ids):
            errors.append(f"citation unit lacks verdict: {unit_id}")
        for unit_id in sorted(str(value) for value in verdict_unit_ids - unit_ids):
            errors.append(f"verdict references unknown citation unit: {unit_id}")
        source_ids = [row.get("source_id") for row in sources]
        if len(source_ids) != len(set(source_ids)):
            errors.append("source-ledger.jsonl contains duplicate source_id rows")
        unit_source_ids = {row.get("source_id") for row in units}
        for source_id in sorted(str(value) for value in unit_source_ids - set(source_ids)):
            errors.append(f"citation unit references unknown source: {source_id}")
        unit_id_list = [row.get("unit_id") for row in units]
        if len(unit_id_list) != len(set(unit_id_list)):
            errors.append("citation-units.jsonl contains duplicate unit_id rows")
        verdict_ids = [row.get("verdict_id") for row in verdicts]
        if len(verdict_ids) != len(set(verdict_ids)):
            errors.append("verdicts.jsonl contains duplicate verdict_id rows")
        verdict_units = [row.get("unit_id") for row in verdicts]
        if len(verdict_units) != len(set(verdict_units)):
            errors.append("verdicts.jsonl must contain exactly one verdict per citation unit")

        if schema_version >= 4:
            notes = {note_key(row): row for row in extraction.get("footnotes", [])}
            selected = manifest.get("selected_footnotes")
            if selected is not None and (
                not isinstance(selected, list)
                or any(not isinstance(n, int) or isinstance(n, bool) or n not in notes for n in selected)
            ):
                errors.append("run-manifest.json selected_footnotes must name extracted footnotes")
                selected = []
            expected_notes = set(notes) if selected is None else set(selected)
            covered_notes: set[int | str] = set()
            for index, row in enumerate(coverage, 1):
                number = note_key(row)
                if isinstance(number, bool) or number not in expected_notes:
                    errors.append(f"footnote-coverage.jsonl row {index}: unknown or out-of-scope footnote")
                    continue
                if number in covered_notes:
                    errors.append(f"footnote-coverage.jsonl: duplicate footnote {number}")
                covered_notes.add(number)
                ids = row.get("unit_ids")
                if not isinstance(ids, list) or any(not isinstance(value, str) for value in ids):
                    errors.append(f"footnote-coverage.jsonl row {index}: unit_ids must be a string list")
                    continue
                expected_ids = {unit.get("unit_id") for unit in units if unit.get("location") != "body" and note_key(unit) == number}
                if len(ids) != len(set(ids)) or set(ids) != expected_ids:
                    errors.append(f"footnote-coverage.jsonl row {index}: unit_ids do not reconcile with citation units")
                if row.get("status") == "reviewed":
                    if not ids:
                        errors.append(f"footnote-coverage.jsonl row {index}: reviewed footnote lacks citation units")
                elif row.get("status") == "no_citations":
                    if ids or not nonempty_string(row.get("reason")):
                        errors.append(f"footnote-coverage.jsonl row {index}: no_citations requires a reason and no units")
                else:
                    errors.append(f"footnote-coverage.jsonl row {index}: footnote has not been reviewed")
            for number in sorted(expected_notes - covered_notes, key=str):
                errors.append(f"footnote lacks coverage review: {number}")
            for index, unit in enumerate(units, 1):
                if unit.get("location") == "body":
                    if selected is not None:
                        errors.append(f"citation-units.jsonl row {index}: body unit outside focused footnote scope")
                    continue
                number = note_key(unit)
                if number not in expected_notes:
                    errors.append(f"citation-units.jsonl row {index}: unknown or out-of-scope footnote")
                elif unit.get("full_footnote") != notes[number].get("text"):
                    errors.append(f"citation-units.jsonl row {index}: full_footnote differs from extraction")
                elif unit.get("note_id") is not None and unit["note_id"] != notes[number].get("note_id"):
                    errors.append(f"citation-units.jsonl row {index}: note_id differs from extraction")

        if schema_version >= 5:
            expected_paragraphs = set(range(1, len(extraction.get("paragraphs", [])) + 1)) if manifest.get("selected_footnotes") is None else set()
            seen_paragraphs = set()
            for row in body_coverage:
                number = row.get("paragraph_number")
                if not isinstance(number, int) or isinstance(number, bool) or number not in expected_paragraphs or number in seen_paragraphs:
                    errors.append("body-coverage.jsonl: unknown, duplicate, or out-of-scope paragraph")
                    continue
                seen_paragraphs.add(number)
                ids = row.get("unit_ids")
                expected_ids = {u["unit_id"] for u in units if u.get("location") == "body" and u.get("paragraph_number") == number}
                if not isinstance(ids, list) or any(not isinstance(v, str) for v in ids) or len(ids) != len(set(ids)) or set(ids) != expected_ids:
                    errors.append(f"body-coverage.jsonl paragraph {number}: unit_ids do not reconcile")
                if row.get("status") == "reviewed":
                    if not ids:
                        errors.append(f"body-coverage.jsonl paragraph {number}: reviewed paragraph lacks units")
                elif row.get("status") != "no_citations" or ids or not nonempty_string(row.get("reason")):
                    errors.append(f"body-coverage.jsonl paragraph {number}: review or reason required")
            for number in sorted(expected_paragraphs - seen_paragraphs):
                errors.append(f"body paragraph lacks coverage review: {number}")
            # Indentation alone is ambiguous. Record the lead's decision instead of
            # silently treating every indented paragraph as a source quotation.
            for number in extraction.get("block_quote_candidates", []):
                if number not in expected_paragraphs:
                    continue
                row = next((r for r in body_coverage if r.get("paragraph_number") == number), {})
                decision = row.get("block_quote_review")
                if decision not in {"quotation", "not_quotation"} or not nonempty_string(row.get("block_quote_reason")):
                    errors.append(f"body paragraph {number}: indented block needs block_quote_review and block_quote_reason")
                elif decision == "quotation" and not any(r.get("paragraph_number") == number and r.get("block_quote") is True for r in prepared):
                    errors.append(f"body paragraph {number}: confirmed block quotation lacks a prepared block unit")

        unit_by_id_for_basis = {row.get("unit_id"): row for row in units}
        source_by_id = {row.get("source_id"): row for row in sources}
        unchecked_units = []
        support_eligible_ids = set()
        if support_enabled:
            from prepare_support_units import build_support_units
            from support_validation import read_overstatement
            support_eligible_ids = {row['unit_id'] for row in build_support_units(
                extraction, units, quote_checks, manifest['support_pass'].get('scope', 'pincited'))}
        for verdict in verdicts:
            unit = unit_by_id_for_basis.get(verdict.get("unit_id"), {})
            source = source_by_id.get(unit.get("source_id"), {})
            status = verdict.get("status")
            if status == "not_applicable":
                target = unit.get("internal_target")
                target_number = target.get("paragraph_number") if isinstance(target, dict) else None
                paragraphs = extraction.get("paragraphs", [])
                target_valid = (isinstance(target_number, int) and not isinstance(target_number, bool)
                                and 1 <= target_number <= len(paragraphs)
                                and target.get("text") == paragraphs[target_number - 1]
                                and not (unit.get("location") == "body" and unit.get("paragraph_number") == target_number))
                pointer = render_inline(unit.get("draft_citation_text"))
                targets = internal_notes(pointer)
                internal_syntax = re.fullmatch(
                    r"\s*(?:see\s+)?(?:infra|supra)\s+(?:part|section|§|appendix)\s+[\w.()-]+\.?\s*",
                    pointer, re.IGNORECASE,
                )
                if targets:
                    # A note pointer is internal only when every destination exists
                    # and the recorded paragraph actually anchors the first target.
                    anchors = {n.get("number"): (n.get("anchor") or {}).get("paragraph_number")
                               for n in extraction.get("footnotes", []) if not n.get("unreferenced")}
                    internal_syntax = (anchors.get(targets[0]) == target_number
                                       and all(anchors.get(n) and n != unit.get("footnote_number")
                                               for n in targets))
                if (unit.get("unit_kind") != "internal_reference"
                        or not nonempty_string(verdict.get("reason"))
                        or not target_valid or not internal_syntax
                        or source.get("status") != "not_applicable"
                        or any(c.get("unit_id") == unit.get("unit_id") for c in quote_checks)):
                    errors.append(f"not_applicable is restricted to explained internal references without quotations: {unit.get('unit_id')}")
            elif source.get("status") == "not_applicable":
                errors.append(f"external citation has a not_applicable source: {unit.get('unit_id')}")
            if status == "verified":
                has_quote = any(c.get("unit_id") == unit.get("unit_id") for c in quote_checks)
                if (has_quote or unit.get("pincite") or verdict.get("category") not in {"verified_identity", "identity_correct", "metadata_correct"}) and (
                    verdict.get("verification_basis") not in FULL_TEXT_BASES
                    or source.get("verification_basis") not in FULL_TEXT_BASES
                    or source.get("status") != "retrieved"
                ):
                    errors.append(f"verified quotation, support, or pincite requires retrieved full text: {unit.get('unit_id')}")
                if verdict.get("verification_basis") == "snippet_only" or source.get("verification_basis") == "snippet_only" or source.get("status") == "snippet_only":
                    errors.append(f"snippet-only evidence cannot fully verify a unit: {unit.get('unit_id')}")
                # A v7 support judgment can rest on a nearby passage while
                # disclosing the locator difference. It does not certify the pin.
                support = verdict.get("support", {})
                support_locator_note = (support_enabled and isinstance(support, dict)
                                        and support.get("verdict") in {"supported", "supported_qualified"}
                                        and nonempty_string(support.get("locator_read")))
                if unit.get("pincite") and not has_quote and not support_locator_note and not confirmed_pin(verdict, unit["pincite"]):
                    errors.append(f"verified nonquotation unit requires pincite_verification: {unit.get('unit_id')}")
            unavailable_source = source.get("status") == "unavailable" or source.get("verification_basis") == "unavailable"
            # An unavailable sibling-source check does not erase a successful
            # assigned-source match. Unavailable assigned-source checks do.
            unavailable_assigned = any(c.get("unit_id") == unit.get("unit_id") and c.get("source_id") == unit.get("source_id") and c.get("status") == "unavailable" for c in quote_checks)
            if (status in {"unverified", "partial"} and not (support_enabled and read_overstatement(verdict, support_eligible_ids))) or verdict.get("verification_basis") == "unavailable" or unavailable_source or unavailable_assigned:
                unchecked_units.append(verdict)
        unavailable_sources = [row for row in sources if row.get("status") == "unavailable" or row.get("verification_basis") == "unavailable"]
        if (unchecked_units or unavailable_sources) and final_status != "complete_with_limits":
            errors.append("unchecked items require completion_target/status complete_with_limits")
        for row in unchecked_units:
            if not nonempty_string(row.get("unlock_path")):
                errors.append(f"unchecked citation unit lacks unlock_path: {row.get('unit_id')}")
            if row.get("status") == "verified":
                errors.append(f"verified citation unit has unavailable evidence: {row.get('unit_id')}")
        for row in unavailable_sources:
            if not any(nonempty_string(row.get(field)) for field in ("reason", "retrieval_notes")):
                errors.append(f"unavailable source lacks reason or retrieval_notes: {row.get('source_id')}")
            if not nonempty_string(row.get("unlock_path")):
                errors.append(f"unavailable source lacks unlock_path: {row.get('source_id')}")
        if schema_version >= 3:
            prepared_by_id: dict[str, dict] = {}
            for index, row in enumerate(prepared, 1):
                prepared_id = row.get("prepared_unit_id")
                if not isinstance(prepared_id, str) or not prepared_id.strip():
                    errors.append(f"prepared-units.jsonl row {index}: missing prepared_unit_id")
                elif prepared_id in prepared_by_id:
                    errors.append(f"prepared-units.jsonl has duplicate prepared_unit_id: {prepared_id}")
                else:
                    prepared_by_id[prepared_id] = row

            unit_by_id = {
                str(row.get("unit_id")): row
                for row in units
                if isinstance(row.get("unit_id"), str) and row.get("unit_id")
            }
            source_id_set = {
                str(row.get("source_id"))
                for row in sources
                if isinstance(row.get("source_id"), str) and row.get("source_id")
            }
            verdict_by_unit = {
                str(row.get("unit_id")): row
                for row in verdicts
                if isinstance(row.get("unit_id"), str) and row.get("unit_id")
            }
            checks_by_prepared: dict[str, list[dict]] = {}
            quote_check_ids: set[str] = set()
            for index, check in enumerate(quote_checks, 1):
                check_id = check.get("quote_check_id")
                if not isinstance(check_id, str) or not check_id.strip():
                    errors.append(f"quote-checks.jsonl row {index}: missing quote_check_id")
                elif check_id in quote_check_ids:
                    errors.append(f"quote-checks.jsonl has duplicate quote_check_id: {check_id}")
                else:
                    quote_check_ids.add(check_id)
                prepared_id = check.get("prepared_unit_id")
                unit_id = check.get("unit_id")
                source_id = check.get("source_id")
                if not isinstance(prepared_id, str) or not prepared_id.strip():
                    errors.append(
                        f"quote-checks.jsonl row {index}: missing prepared_unit_id"
                    )
                elif prepared_id not in prepared_by_id:
                    errors.append(
                        f"quote-checks.jsonl row {index}: unknown prepared_unit_id {prepared_id!r}"
                    )
                else:
                    checks_by_prepared.setdefault(prepared_id, []).append(check)
                    if check.get("quote") != prepared_by_id[prepared_id].get("quote"):
                        errors.append(
                            f"quote-checks.jsonl row {index}: quote differs from prepared unit"
                        )
                if not isinstance(unit_id, str) or not unit_id.strip():
                    errors.append(f"quote-checks.jsonl row {index}: missing unit_id")
                elif unit_id not in unit_by_id:
                    errors.append(f"quote-checks.jsonl row {index}: unknown unit_id {unit_id!r}")
                if not isinstance(source_id, str) or not source_id.strip():
                    errors.append(f"quote-checks.jsonl row {index}: missing source_id")
                elif source_id not in source_id_set:
                    errors.append(f"quote-checks.jsonl row {index}: unknown source_id {source_id!r}")
                status = check.get("status")
                if status not in QUOTE_CHECK_STATUSES:
                    errors.append(f"quote-checks.jsonl row {index}: invalid status {status!r}")
                    continue
                if check.get("inline_hyphen_candidate") and (
                    status != "not_found" or check.get("requires_judgment") is not True
                    or check.get("pinJudgment") != "not_judged" or check.get("pincite_ok") is not None
                ):
                    errors.append(f"quote-checks.jsonl row {index}: inline hyphen candidate cannot verify text or page")
                if status == "unavailable":
                    if not nonempty_string(check.get("reason")):
                        errors.append(
                            f"quote-checks.jsonl row {index}: unavailable check lacks reason"
                        )
                    if not nonempty_string(check.get("unlock_path")):
                        errors.append(
                            f"quote-checks.jsonl row {index}: unavailable check lacks unlock_path"
                        )
                    continue
                source_path_value = check.get("source_path")
                source_hash = check.get("source_sha256")
                if not isinstance(source_path_value, str) or not source_path_value.strip():
                    errors.append(f"quote-checks.jsonl row {index}: missing source_path")
                    continue
                if not isinstance(source_hash, str) or not SHA256.fullmatch(source_hash):
                    errors.append(f"quote-checks.jsonl row {index}: invalid source_sha256")
                    continue
                source_text_path = Path(source_path_value).expanduser()
                if not source_text_path.is_absolute():
                    source_text_path = args.run_dir / source_text_path
                if not source_text_path.is_file():
                    errors.append(
                        f"quote-checks.jsonl row {index}: source text file does not exist"
                    )
                elif file_sha256(source_text_path) != source_hash:
                    errors.append(
                        f"quote-checks.jsonl row {index}: source text hash is stale"
                    )

            for prepared_id, prepared_row in prepared_by_id.items():
                checks = checks_by_prepared.get(prepared_id, [])
                if not checks:
                    errors.append(f"prepared quotation lacks quote check: {prepared_id}")
                    continue
                mapped_units = {
                    str(check.get("unit_id"))
                    for check in checks
                    if isinstance(check.get("unit_id"), str)
                }
                if len(mapped_units) != 1:
                    errors.append(
                        f"prepared quotation {prepared_id} must map to exactly one citation unit"
                    )
                    continue
                unit_id = next(iter(mapped_units))
                verdict = verdict_by_unit.get(unit_id)
                if verdict is None:
                    continue
                if ((prepared_row.get("primary_inferred_from_paragraph") or prepared_row.get("attribution_review_required"))
                        and verdict.get("status") == "verified"
                        and unit_by_id.get(unit_id, {}).get("attribution_reviewed") is not True):
                    errors.append(f"uncertain attribution needs explicit review: {unit_id}")
                adequate_matches = [
                    check
                    for check in checks
                    if check.get("source_id") == unit_by_id.get(unit_id, {}).get("source_id")
                    and (
                        check.get("status") in {"verbatim", "normalized"}
                        or (
                            check.get("status") == "altered"
                            and check.get("alteration_reviewed") is True
                        )
                    )
                ]
                if verdict.get("status") == "verified" and not adequate_matches:
                    errors.append(
                        f"verified quotation unit {unit_id} lacks a deterministic match"
                    )
                unit_pin = unit_by_id.get(unit_id, {}).get("pincite")
                from local_lookup import quote_without_pin
                local_source = source_by_id.get(unit_by_id.get(unit_id, {}).get("source_id"), {})
                pin_not_judged = quote_without_pin(verdict, local_source)
                if unit_pin and pin_not_judged:
                    if final_status != "complete_with_limits":
                        errors.append(f"unjudged local pincite requires complete_with_limits: {unit_id}")
                    if not (args.run_dir / "report.md").is_file() or verdict["pincite_verification"]["reason"] not in (args.run_dir / "report.md").read_text(encoding="utf-8"):
                        errors.append(f"report.md omits reason for unjudged local pincite: {unit_id}")
                if unit_pin and verdict.get("status") == "verified" and not pin_not_judged:
                    pin_checks = [
                        check
                        for check in adequate_matches
                        if str(check.get("pincite", "")) == str(unit_pin)
                    ]
                    parsed_pin = parse_pincite(unit_pin)
                    if confirmed_pin(verdict, unit_pin):
                        pass
                    elif parsed_pin and parsed_pin.has_note:
                        errors.append(f"verified quotation unit {unit_id} needs explicit footnote verification")
                    elif not pin_checks:
                        errors.append(
                            f"verified quotation unit {unit_id} lacks a check for its pincite"
                        )
                    elif all(check.get("pincite_ok") is not True for check in pin_checks):
                        errors.append(
                            f"verified quotation unit {unit_id} lacks a confirmed pincite match"
                        )
        audit_by_verdict = {row.get("verdict_id"): row for row in audits}
        verdict_by_id = {row.get("verdict_id"): row for row in verdicts}
        audit_ids = [row.get("verdict_id") for row in audits]
        if len(audit_ids) != len(set(audit_ids)):
            errors.append("verifier-audit.jsonl contains duplicate verdict_id rows")
        for index, audit in enumerate(audits, 1):
            if audit.get("verdict_id") not in set(verdict_ids):
                errors.append(f"verifier-audit.jsonl row {index}: unknown verdict_id")
            if audit.get("audit_status") not in AUDIT_STATUSES:
                errors.append(f"verifier-audit.jsonl row {index}: invalid audit_status")
            if audit.get("evidence") in (None, "", []):
                errors.append(f"verifier-audit.jsonl row {index}: missing evidence")
            verdict = verdict_by_id.get(audit.get("verdict_id"))
            # Support audits have their own stricter transition contract below.
            if verdict is None or (support_enabled and isinstance(verdict.get("support"), dict)):
                continue
            if audit.get("audit_status") == "retracted" and verdict.get("status") not in {"verified", "not_applicable"}:
                errors.append(f"retracted audit must clear the final verdict: {audit.get('verdict_id')}")
            if audit.get("audit_status") == "revised":
                fields = ("status", "category", "severity", "suggested_action")
                initial, final = audit.get("initial_verdict"), audit.get("final_verdict")
                if not all(isinstance(value, dict) and all(nonempty_string(value.get(key)) for key in fields)
                           for value in (initial, final)):
                    errors.append(f"revised audit requires initial_verdict and final_verdict: {audit.get('verdict_id')}")
                    continue
                if any(final[key] != verdict.get(key) for key in fields):
                    errors.append(f"revised audit conflicts with final verdict: {audit.get('verdict_id')}")
                if all(initial[key] == final[key] for key in fields):
                    errors.append(f"revised audit must change the finding: {audit.get('verdict_id')}")
                if (initial["status"] not in {"mismatch", "partial", "unverified"}
                        or initial["severity"] not in SEVERITIES
                        or final["status"] not in {"mismatch", "partial", "unverified"}):
                    errors.append(f"revised audit must retain a corrected adverse finding; use retracted to clear it: {audit.get('verdict_id')}")
        for verdict in verdicts:
            adverse = verdict.get("status") in {"mismatch", "unverified", "partial"}
            exact_one_page = (
                verdict.get("category") == "pincite_error"
                and page_delta(verdict.get("page_delta")) in {-1, 1}
            )
            unknown_page_delta = (
                verdict.get("category") == "pincite_error"
                and verdict.get("pagination_convention") in {
                    "printed_page", "star_or_header_precedes", "footer_follows"
                }
                and page_delta(verdict.get("page_delta")) is None
            )
            needs_audit = (
                (adverse and verdict.get("severity") in HIGH_SEVERITY)
                or verdict.get("category") == "not_found_in_sources_checked"
                or exact_one_page
                or unknown_page_delta
                or (support_enabled and verdict.get("category") in {"support_mismatch", "support_contradicted"})
            )
            if needs_audit:
                audit = audit_by_verdict.get(verdict.get("verdict_id"))
                if not audit or audit.get("audit_status") not in AUDIT_STATUSES:
                    errors.append(
                        f"verdict lacks required verifier audit: {verdict.get('verdict_id')}"
                    )
        report = args.run_dir / "report.md"
        errors.extend(validate_symbol_spacing(
            extraction.get('form_checks', {}), report.read_text(encoding='utf-8') if report.is_file() else ''))
        if not report.is_file() or not report.read_text(encoding="utf-8").strip():
            errors.append("missing nonempty report.md")
        elif "Needs your attention" not in report.read_text(encoding="utf-8"):
            errors.append("report.md lacks Needs your attention section")
        elif not any(
            heading in report.read_text(encoding="utf-8")
            for heading in ("Couldn't check", "Couldn’t check")
        ):
            errors.append("report.md lacks Couldn't check section")
        else:
            report_text = report.read_text(encoding="utf-8")
            for field in ("Created by: Codex", "Model:", "Generated:", "Elapsed:", "Tokens:"):
                if field not in report_text:
                    errors.append(f"report.md lacks provenance field: {field}")
            model_lines = [line for line in report_text.splitlines() if line.startswith("Model:")]
            if model_lines and (not model_lines[0][len("Model:"):].strip() or "<" in model_lines[0]):
                errors.append("report.md Model field must contain the exact lead model label")
            # These are mechanical presence checks. The lead still must ensure
            # the limitation description accurately explains what was unchecked.
            limit_section = re.split(r"Couldn['’]t check", report_text, maxsplit=1)[-1]
            for row in unchecked_units + unavailable_sources:
                item_id = str(row.get("unit_id", row.get("source_id", "")))
                if item_id and not re.search(r"(?<![\w-])" + re.escape(item_id) + r"(?![\w-])", limit_section):
                    errors.append(f"report.md Couldn't check section omits unchecked item: {item_id}")
                unlock = str(row.get("unlock_path", "")).strip()
                if unlock and unlock not in limit_section:
                    errors.append(f"report.md Couldn't check section omits unlock_path for: {item_id}")

        from local_lookup import validate_local_sources
        errors.extend(validate_local_sources(args.run_dir, manifest, sources, units, verdicts,
                      report.read_text(encoding="utf-8") if report.is_file() else ""))

        identity_path = args.run_dir / "case-identity-checks.jsonl"
        if (schema_version >= 6 and manifest.get("case_identity_version") == 1) or identity_path.exists():
            from identity_validation import validate_identity
            identity_rows = load_jsonl(identity_path, errors)
            validate_identity(manifest, units, verdicts, identity_rows, corpus,
                              report.read_text(encoding="utf-8") if report.is_file() else "", errors)

        if schema_version >= 6 and manifest.get("cache_recovery_version") == 1:
            from cache_recovery import validate_recovery
            errors.extend(validate_recovery(args.run_dir, report.read_text(encoding="utf-8") if report.is_file() else ""))

        if schema_version >= 6:
            validate_review(args.run_dir, manifest, units, sources, verdicts, corpus,
                            report.read_text(encoding="utf-8") if report.is_file() else "", final_status, errors)

        if support_enabled:
            from support_validation import validate_support
            validate_support(manifest, extraction, units, quote_checks,
                             load_jsonl(args.run_dir / "support-units.jsonl", errors), verdicts, audits, sources,
                             report.read_text(encoding="utf-8") if report.is_file() else "", errors)

        publication_policy = manifest.get("publication_policy", "markdown_only")
        if publication_policy not in {"matched_pair", "markdown_only", "docx_only"}:
            errors.append("run-manifest.json has invalid publication_policy")
        # Derivative failure must not block the canonical Markdown gate, even
        # for older manifests that requested a matched pair or DOCX output.
        if args.require_docx:
            docx = args.run_dir / "report.docx"
            verification_record_path = args.run_dir / "docx-verification.json"
            if not docx.is_file() or docx.stat().st_size == 0:
                errors.append("missing nonempty report.docx")
            if not verification_record_path.is_file():
                errors.append("missing docx-verification.json")
            else:
                verification = load_json(verification_record_path, errors)
                if verification.get("status") != "passed":
                    errors.append("docx-verification.json status must be passed")
                if verification.get("verification_method") != VERIFICATION_METHOD:
                    errors.append("docx-verification.json has the wrong verification method")
                if not isinstance(verification.get("substantive_sync"), dict) or verification["substantive_sync"].get("status") != "passed":
                    errors.append("docx-verification.json lacks passed substantive synchronization screening")
                if verification.get("visual_verification") != "not_performed":
                    errors.append("docx-verification.json must disclose that visual verification was not performed")
                if verification.get("office_application_launched") is not False:
                    errors.append("docx-verification.json must show that no office application was launched")
                if not isinstance(verification.get("xml_parts_parsed"), int) or verification.get("xml_parts_parsed", 0) < 1:
                    errors.append("docx-verification.json xml_parts_parsed must be positive")
                if not isinstance(verification.get("extracted_text_characters"), int) or verification.get("extracted_text_characters", 0) < 1:
                    errors.append("docx-verification.json extracted_text_characters must be positive")
                if report.is_file() and verification.get("markdown_sha256") != file_sha256(report):
                    errors.append("docx-verification.json markdown hash does not match report.md")
                if docx.is_file() and verification.get("docx_sha256") != file_sha256(docx):
                    errors.append("docx-verification.json docx hash does not match report.docx")

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if args.mark_complete:
        if manifest.get("status") == "ready_for_validation":
            manifest["status"] = manifest["completion_target"]
            manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
            (args.run_dir / "run-manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    print("cite-check run validation passed")
    return 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    raise SystemExit(main())


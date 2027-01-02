#!/usr/bin/env python3
"""Save content-keyed findings or compare two cite-check snapshots (offline).

Create: findings_diff.py --run-dir RUN --output RUN/findings.json
Compare: findings_diff.py PREVIOUS.json CURRENT.json [--draft SNAPSHOT] [--json] [--output FILE]
Numbering and run-local IDs never form part of a finding key. Duplicate occurrences
are retained together. An incomplete/narrower rerun cannot silently resolve issues.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)
import findings_comparison as comparison
from md_render import render_inline
from quotation_coverage import collect, named_quote, place_of, text_hash
from supra import read_supras
from typeface_report import typeface_rows


def norm(value):
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", str(value or "")).casefold()).strip()


def without_note_number(value):
    return re.sub(r"\b(supra|infra)\s+notes?\s+\d+(?:\s*[-–,]\s*\d+)*", r"\1 note", value or "", flags=re.I)


def key_of(item):
    # Recompute; trusting a stale caller-supplied key would hide content changes.
    kind = item.get("kind", "")
    if kind in {"metadata", "metadata-confirm", "supra", "case-metadata"}:
        return comparison.key_of({k: v for k, v in item.items() if k != "key"})
    if kind == "support":
        fields = [item.get("category"), item.get("resolved_source_label", item.get("source")), item.get("claim"), item.get("verdict")]
    elif kind == "quote":
        fields = [kind, text_hash(item.get("quote") or ""), item.get("source"), item.get("verdict")]
    elif kind == "form":
        fields = [kind, without_note_number(item.get("find")), item.get("source"), item.get("problem")]
    elif kind in {"existence", "history", "treatment", "secondary"}:
        fields = [kind, item.get("cite") or item.get("source"), item.get("verdict"), item.get("problem")]
    else:
        fields = [kind, item.get("source"), item.get("quote"), without_note_number(item.get("find")), item.get("verdict"), item.get("problem")]
    return hashlib.sha256(json.dumps([norm(v) for v in fields], ensure_ascii=False).encode()).hexdigest()


def index_items(items):
    groups = {}
    for item in items:
        key = key_of(item)
        if key not in groups:
            groups[key] = dict(item, key=key, occurrences=[])
        groups[key]["occurrences"].append({k: item.get(k) for k in ("footnote", "note_id", "paragraph_number", "unit_id")})
    return groups


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def support_coverage(run, verdicts):
    """Preserve actual checked claims, including unread duplicate occurrences."""
    from prepare_support_units import claim_bases
    by_unit = {v.get('unit_id'): v for v in verdicts}
    coverage = []
    for row in read_rows(run / 'support-units.jsonl'):
        verdict = by_unit.get(row['unit_id'], {})
        support = verdict.get('support') or {}
        candidates = sorted({text for values in claim_bases(row).values() for text in values if text})
        coverage.append({
            'unit_id': row['unit_id'], 'source': row.get('resolved_source_label'), 'signal': row.get('signal', ''),
            'claims': candidates, 'checked_claim': support.get('claim'),
            'read': not row.get('unread_reason') and verdict.get('support_read') is True
                    and support.get('verdict') in {'supported', 'supported_qualified', 'overstated', 'not_supported', 'contradicted'},
        })
    return coverage


def support_rechecked(item, current):
    if current.get('support_pass', {}).get('enabled') is not True:
        return False
    source = norm(item.get('resolved_source_label', item.get('source')))
    claim = norm(item.get('claim'))
    matching = [row for row in current.get('support_coverage', [])
                if norm(row.get('source')) == source and claim in [norm(c) for c in row.get('claims', [])]
                and ('signal' not in item or row.get('signal') == item['signal'])]
    # All duplicate occurrences must have been read for this claim; one read
    # instance cannot silently clear another skipped instance of the same finding.
    return (len(matching) >= len(item.get('occurrences', [item]))
            and bool(matching) and all(row.get('read') is True and norm(row.get('checked_claim')) == claim for row in matching))


def snapshot(run):
    manifest = json.loads((run / "run-manifest.json").read_text(encoding="utf-8"))
    units = {u["unit_id"]: u for u in read_rows(run / "citation-units.jsonl")}
    sources = {s["source_id"]: s for s in read_rows(run / "source-ledger.jsonl")}
    checks = read_rows(run / "quote-checks.jsonl")
    prepared_path = run / "prepared-units.jsonl"
    prepared = read_rows(prepared_path) if prepared_path.exists() else None
    verdicts = read_rows(run / "verdicts.jsonl")
    verdicts_by_unit = {v["unit_id"]: v for v in verdicts}
    occurrences, verified, by_unit = collect(prepared, checks, units, sources, verdicts_by_unit)
    # Retain every locating quote even in old ledgers that cannot prove which
    # occurrence an adverse unit verdict describes. These words supply no coverage.
    locating = {}
    for check in checks:
        uid = check.get("unit_id")
        if uid in units and check.get("source_id") in {None, units[uid]["source_id"]} and check.get("quote"):
            locating.setdefault(uid, set()).add(check["quote"])
    extraction = run / "extraction.json"
    extracted = json.loads(extraction.read_text(encoding="utf-8")) if extraction.exists() else {}
    notes = {n.get("number"): n.get("text") for n in extracted.get("footnotes", [])}
    refs = extracted.get("supra_refs")
    selected = manifest.get("selected_footnotes")
    given = isinstance(refs, list)
    refs = [r for r in refs or [] if not selected or r["footnote"] in selected]
    unread = sum(r["status"] in {"unread", "ambiguous", "title-unconfirmed"} for r in refs)
    whole = (manifest["scope"] in {"standard", "deep"} and not manifest.get("selected_footnotes")
             and manifest.get("completion_target", manifest.get("status")) in {"complete", "complete_with_limits"})
    coverage = {"partial": not whole, "footnotes": manifest.get("selected_footnotes"),
                "metadata": {"verified": verified, "occurrences": occurrences},
                "quote": {"all": whole and occurrences is not None and all(q["assessed"] for qs in by_unit.values() for q in qs),
                          "checked": [q for qs in by_unit.values() for q in qs if q["matched"]]},
                "identity": [], "existence": {"checked": []}, "secondary": {"checked": []},
                "case-metadata": {"all": False, "checked": []},
                "supra": {"all": whole and given and not unread, "unread": unread,
                          "checked": [{"footnote": r["footnote"], "name": r["name"]} for r in refs if r["status"] == "right"]}, "form": {"all": False}}
    history_cases = []
    items = []
    coverage["metadata"]["checked"] = []
    coverage["metadata"]["compared"] = []
    screens_path = run / "case-identity-checks.jsonl"
    screens = {r["unit_id"]: r for r in read_rows(screens_path)} if screens_path.exists() else {}
    compared_cases = set()

    for verdict in verdicts:
        unit = units[verdict["unit_id"]]
        reported_dimensions = set()
        screen = screens.get(unit["unit_id"], {})
        if screen.get("lookup_state") == "matched" and screen.get("source_id") == unit["source_id"]:
            checked = {"cite": screen.get("lookup_citation")}
            for dim, field in (("caption", "name"), ("year", "year")):
                reading = screen.get("identity_comparison", {}).get(dim, {})
                value = reading.get("draft")
                if value and reading.get("result") in {"match", "mismatch"}:
                    checked[field] = value
                    resolution = (verdict.get("identity_resolutions") or {}).get(dim, {})
                    if resolution.get("disposition") == "finding":
                        reported_dimensions.add(resolution.get("category"))
                        items.append(dict(unit_id=unit["unit_id"], find=verdict.get("draft_find_string"),
                                          identity_resolutions=verdict.get("identity_resolutions"),
                                          kind="case-metadata", cite=checked["cite"], field=field, draft=value,
                                          label=resolution.get("reason"), **place_of(unit)))
            if len(checked) > 1:
                coverage["case-metadata"]["checked"].append(checked)
                compared_cases.add(unit["unit_id"])
        if verdict.get("identity_confirmed") is True and verdict["status"] == "verified":
            source = sources[unit["source_id"]]["canonical_citation"]
            coverage["identity"].append(dict(source=source, **place_of(unit)))
            kind = "existence" if unit.get("source_type") == "case" else "secondary"
            coverage[kind]["checked"].append(source)
            record = verdict.get("metadata_record") or {}
            if record.get("opened") is True and record.get("exact_work_checked") is True and isinstance(record.get("compared_fields"), list):
                if record["compared_fields"]:
                    coverage["metadata"]["checked"].append(source)
                coverage["metadata"]["compared"].append({"source": source, "fields": record["compared_fields"]})
        if verdict["status"] not in {"mismatch", "partial", "unverified"} and verdict.get("category") != "support_qualified":
            continue
        source = sources[unit["source_id"]]["canonical_citation"]
        if isinstance(verdict.get("support"), dict):
            support = verdict["support"]
            items.append({"kind": "support", "category": verdict["category"],
                          "resolved_source_label": unit["resolved_source_label"], "source": source,
                          "claim": support["claim"], "verdict": support["verdict"], "signal": support.get("signal", ""),
                          "label": verdict["suggested_action"], "unit_id": unit["unit_id"],
                          "footnote": unit.get("footnote_number"), "note_id": unit.get("note_id"),
                          "paragraph_number": unit.get("paragraph_number")})
            continue
        category = verdict["category"]
        if category in reported_dimensions:
            continue
        loc = place_of(unit)
        common = dict(source=source, cite=source, sourceKey=source, verdict=category, problem=category,
                      find=verdict.get("draft_find_string"), label=verdict["suggested_action"],
                      unit_id=unit["unit_id"], note_id=unit.get("note_id"), paragraph_number=unit.get("paragraph_number"), **loc)
        if category in {"unverified_identity", "not_found_in_sources_checked"} and unit.get("source_type"):
            common["identityKind"] = "existence" if unit["source_type"] == "case" else "secondary"
        if "identity_resolutions" in verdict:
            common["identity_resolutions"] = verdict["identity_resolutions"]
        group = by_unit.get(unit["unit_id"], [])
        if category == "broken_cross_reference":
            refs_here = [r for r in read_supras(render_inline(unit.get("draft_citation_text") or common["find"] or "")) if r["read"] == "read"]
            if len(refs_here) == 1:
                ref = refs_here[0]
                number = ref["notes"][0]
                target = re.sub(r"\b(notes?|nn?\.)\s*\d+(?:\s*(?:[–—,&-]|and)\s*\d+)*", r"\1 #", render_inline(notes.get(number) or ""), flags=re.I)
                items.append(dict(common, kind="supra", claims=ref["name"], supraNote=number, targetHash=text_hash(target)))
                continue
        if category in {"form", "form_error"}:
            location = verdict.get("location") or loc.get("location")
            found_note = comparison._fn({"location": location}) if location else ""
            items.append(dict(common, kind="form", location=location, footnote=int(found_note) if found_note else loc["footnote"]))
            continue
        if category in {"metadata_error", "pincite_error", "pincite_off"}:
            field = verdict.get("field") or ("pin" if category in {"pincite_error", "pincite_off"} else "")
            pin_issue = field in {"pin", "pincite"}
            fields = (verdict.get("metadata_record") or {}).get("fields", [])
            if not field and len(fields) == 1:
                field = fields[0]
                pin_issue = field in {"pin", "pincite"}
            common.update(field="pin" if pin_issue else field)
            common["pass"] = "verify" if pin_issue else "existence"
            if pin_issue:
                named = named_quote(verdict.get("evidence", ""), group)
                if named:
                    common.update({k: v for k, v in named.items() if k in {"quote", "quoteHash", "pin", "footnote", "location"}})
                else:
                    common.update(footnote=None, location=None, note_id=None, paragraph_number=None)
            kind = "quote"
            if category == "metadata_error":
                kind = "metadata" if verdict["status"] == "mismatch" else "metadata-confirm"
            items.append(dict(common, kind=kind))
            continue
        if group:
            # A unit verdict does not identify one of several quotations unless it says which.
            named = named_quote(verdict.get("evidence", ""), group)
            if named:
                items.append({**common, **{k: named[k] for k in ("quote", "quoteHash", "pin", "footnote")},
                              "kind": "quote", "location": named.get("location")})
                continue
        quotes = sorted(locating.get(unit["unit_id"], ()))
        if quotes:
            items.append(dict(common, kind="quote", quote="\n".join(quotes), quotes=quotes))
        else:
            items.append(dict(common, kind="citation"))
    coverage["case-metadata"]["all"] = whole and all(u["unit_id"] in compared_cases for u in units.values() if u.get("source_type") == "case")
    for item in items:
        if item["kind"] == "quote":
            unit = units[item["unit_id"]]
            item["ledgerKey"] = unit.get("lookup_citation") or sources[unit["source_id"]]["canonical_citation"]
            verdict = verdicts_by_unit[unit["unit_id"]]
            if not comparison.is_pin_complaint(item) and verdict.get("sourceText") and (len(item.get("quotes", [])) == 1 or item.get("quoteHash")):
                item["sourceText"] = verdict["sourceText"]
    reviews = run / "case-review.jsonl"
    if reviews.exists():
        for row in read_rows(reviews):
            history_cases.append({
                "cite": sources[row["source_id"]]["canonical_citation"],
                **{k + "Checked": row.get(k, {}).get("status") == "checked" for k in ("history", "treatment")}})
            for finding in row.get("findings", []):
                unit = units[finding["unit_id"]]
                source = sources[row["source_id"]]["canonical_citation"]
                items.append({**finding, "source": source, "cite": source,
                              "footnote": unit.get("footnote_number"), "note_id": unit.get("note_id"),
                              "paragraph_number": unit.get("paragraph_number")})
    items.extend(typeface_rows(run, extracted, manifest, coverage["form"]))
    coverage["reported_kinds"] = sorted({item["kind"] for item in items})
    for item in items:
        item["key"] = key_of(item)
    support = {}
    if manifest.get("support_pass", {}).get("enabled") is True:
        rows = support_coverage(run, verdicts)
        read = [{"source": sources[units[row["unit_id"]]["source_id"]]["canonical_citation"],
                 "claim": row["checked_claim"]} for row in rows if row["read"]]
        support = {"support_pass": manifest["support_pass"], "support_coverage": rows,
                   "support": {"ran": True, "complete": whole and all(r["read"] for r in rows), "read": read}}
    return {"schema_version": 2, "coverage": coverage, "history": {"cases": history_cases}, "snapshotSha256": manifest["draft_sha256"],
            "date": manifest.get("created_at"), "scope": manifest["scope"],
            **support,
            "coverage_complete": manifest.get("completion_target", manifest.get("status")) == "complete"
                and manifest["scope"] in {"standard", "deep"},
            "items": items}


def canonical(item):
    row = dict(item)
    if row.get("verdict") == "broken_cross_reference" and row.get("kind") == "citation":
        name = re.search(r"([^,;]+),\s*supra\s+note\s+(\d+)", row.get("find") or "", re.I)
        if name:
            row.update(kind="supra", claims=name[1].strip(), supraNote=int(name[2]))
    if row.get("verdict") == "pincite_error":
        row.update(kind="quote", verdict="pincite_off")
    if not row.get("location"):
        if row.get("footnote") is None and row.get("note_id"):
            row["location"] = row["note_id"]
        elif row.get("paragraph_number") and row.get("footnote") is None:
            row["location"] = f"¶{row['paragraph_number']}"
    if row.get("kind") == "form" and not row.get("footnote") and comparison._fn(row):
        row["footnote"] = int(comparison._fn(row))
    row["key"] = key_of(row)
    return row


def comparison_groups(snapshot, previous=False):
    hard, confirm = {}, {}
    for item in snapshot.get("items", []):
        row = canonical(item)
        if row["kind"] == "supra" and not row.get("targetHash"):
            # A note number in a legacy export cannot identify its target.
            row["key"] = ("previous:" if previous else "current:") + row["key"]
        group = confirm if row["kind"] == "metadata-confirm" else hard
        group.setdefault(row["key"], []).append(row)
    return hard, confirm


def diff(previous, current, draft=None):
    before, _ = comparison_groups(previous, previous=True)
    after, confirm = comparison_groups(current)
    cov = current.get("coverage") or {}
    def rechecked(item, moves):
        kind = item["kind"]
        if kind == "support" and "support_coverage" in current:
            if "support" in current:
                source = norm(item.get("source") or item.get("resolved_source_label"))
                read = current["support"].get("read") or []
                return (any(norm(r.get("source")) == source and norm(r.get("claim")) == norm(item.get("claim")) for r in read)
                        and support_rechecked(dict(item, occurrences=before[item["key"]]), current))
            return (previous.get("coverage_complete") is True and current.get("coverage_complete") is True
                    and support_rechecked(dict(item, occurrences=before[item["key"]]), current))
        if kind == "metadata" and comparison.meta_pass(item) == "existence":
            if "compared" not in cov.get("metadata", {}):
                return None
            return item.get("sourceKey") in cov["metadata"].get("checked", []) and any(row.get("source") == item.get("sourceKey") and (not item.get("field") or item["field"] in row.get("fields", []))
                       for row in cov.get("metadata", {}).get("compared", []))
        if kind == "quote" and not comparison.is_pin_complaint(item):
            occurrences = cov.get("metadata", {}).get("occurrences")
            quote_coverage = cov.get("quote")
            if not isinstance(quote_coverage, dict):
                return None
            checked = quote_coverage.get("checked")
            if not isinstance(checked, list):
                return None
            if any(isinstance(row, dict) and row.get("quote") for row in checked):
                return None  # Current receipts explicitly identify the checked words and source.
            if not isinstance(occurrences, list) or not comparison.place(item) or not any(
                    row.get("quoteHash") for row in checked if isinstance(row, dict)):
                return None
            quote_hash = item.get("quoteHash") or text_hash(item.get("quote", ""))
            def same_occurrence(row):
                return (isinstance(row, dict) and quote_hash and row.get("quoteHash") == quote_hash
                        and row.get("source") == item.get("source") and comparison.place(row) == comparison.place(item)
                        and comparison.pin_id(row.get("pin")) == comparison.pin_id(item.get("pin")))
            occurrences_here = sum(bool(same_occurrence(row)) for row in occurrences)
            checked_here = sum(1 for row in checked
                               if same_occurrence(row) and (not row.get("pin") or row.get("judgment") == "confirmed"))
            if occurrences_here:
                return checked_here == occurrences_here
            return None if item.get("sourceText") else False
        if kind == "citation":
            if item.get("verdict") in {"unverified_identity", "not_found_in_sources_checked"}:
                # Older native exports used the generic finding kind for both identity checks.
                kinds = [item["identityKind"]] if item.get("identityKind") else ["existence", "secondary"]
                source = norm(item.get("source"))
                return bool(source) and any(norm(checked) == source for k in kinds for checked in cov.get(k, {}).get("checked", []))
            return False
        return None
    changes = comparison.diff(before, after, previous, current, confirm, draft=draft, unit_rechecked=rechecked)
    return changes


def render(previous, current, changes):
    return comparison.render(previous, current, changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--draft", nargs="?", const="", help="current checked draft for the text-absence check")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.run_dir:
        if args.files:
            parser.error("use --run-dir or two findings files, not both")
        try:
            text = json.dumps(snapshot(args.run_dir), ensure_ascii=False, indent=2) + "\n"
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    else:
        if len(args.files) != 2:
            parser.error("supply PREVIOUS.json CURRENT.json")
        previous, current = [json.loads(p.read_text(encoding="utf-8")) for p in args.files]
        draft = comparison.read_draft(args.draft, current, previous) if args.draft is not None else None
        changes = diff(previous, current, draft)
        check = changes.get("drop_check")
        if check and not check["ran"]:
            print("findings_diff: no finding was dropped as gone from the draft: " + check["reason"], file=sys.stderr)
        if args.json:
            changes.pop("dropped_words", None)
            counts = {k: len(rows) for k, rows in changes.items() if isinstance(rows, list)}
            text = json.dumps({"counts": counts, **changes}, ensure_ascii=False, indent=2) + "\n"
        else:
            text = render(previous, current, changes)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    raise SystemExit(main())


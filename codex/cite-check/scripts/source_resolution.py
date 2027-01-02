"""Structural safeguards for source grouping; never infer an antecedent by name."""
import re
from collections import Counter

from citation_clauses import internal_notes, outer_supras
from md_render import render_inline
from supra import LEADING_ID

SHORT = re.compile(r"^(?:(?:see(?:\s+also)?|cf\.)\s+)?(?:id|ibid)\b|\bsupra(?:\s+(?:note|at)\b|[.,;]?\s*$)", re.I)


def short_reference(text):
    shown = render_inline(text).strip()
    return bool(LEADING_ID.match(shown) or SHORT.search(shown) or any(r["notes"] for r in outer_supras(shown)))


def resolution_errors(units, sources, verdicts=()):
    errors = []
    by_id = {u.get("unit_id"): u for u in units}
    by_source = {s.get("source_id"): s for s in sources}
    note_numbers = {u['note_id']: u['footnote_number'] for u in units
                    if u.get('note_id') and u.get('footnote_number') is not None}
    def note_of(unit):
        number = unit.get("footnote_number")
        return number if number is not None else note_numbers.get(unit.get("note_id"))

    # The reviewer may split a range into several individual citation units.
    # Each unit must repeat the reference or transcribe a slice naming its
    # assigned target. Another Id. in the same note is not part of the range.
    def location(unit):
        return note_of(unit) or unit.get("note_id"), unit.get("paragraph_number")

    resolved_notes = {}
    for unit in units:
        target = by_id.get(unit.get("antecedent_unit_id"))
        where = location(unit)
        if target and unit.get("xref_status") == "resolved" and where != (None, None):
            piece = render_inline(unit.get("draft_citation_text")).strip()
            if piece and not LEADING_ID.match(piece):
                resolved_notes.setdefault(where, []).append((note_of(target), piece))

    def reviewed_targets(unit, shown):
        return {n for n, piece in resolved_notes.get(location(unit), [])
                if piece == shown or (piece in shown and re.search(rf"(?<!\d){n}(?!\d)", piece))}

    counts = Counter(u.get("source_id") for u in units)
    statuses = {v.get("unit_id"): v.get("status") for v in verdicts}
    for u in units:
        uid, sid = u.get("unit_id"), u.get("source_id")
        state = u.get("xref_status")
        labels = (u.get("resolved_source_label"), by_source.get(sid, {}).get("canonical_citation"))
        pointer = (u.get("unit_kind") == "internal_reference"
                   and by_source.get(sid, {}).get("status") == "not_applicable"
                   and (uid not in statuses or statuses[uid] == "not_applicable")
                   and internal_notes(render_inline(u.get("draft_citation_text"))))
        if not pointer and any(short_reference(label) for label in labels) and state != "unresolved":
            errors.append(f"{uid}: short reference is not a resolved source identity")
        if state == "unresolved":
            if counts[sid] != 1:
                errors.append(f"{uid}: unresolved reference must have its own source_id")
            if statuses.get(uid) == "verified":
                errors.append(f"{uid}: unresolved reference cannot be verified")
        if (not pointer and short_reference(u.get("draft_citation_text"))
                and state not in {"resolved", "recovered", "unresolved"}):
            errors.append(f"{uid}: cross-reference needs explicit resolution status")
        if state not in {"resolved", "recovered"}:
            continue
        current, visited = u, set()
        while current.get("xref_status") in {"resolved", "recovered"}:
            cid = current.get("unit_id")
            if cid in visited:
                errors.append(f"{uid}: cross-reference cycle")
                break
            visited.add(cid)
            target = current.get("antecedent_unit_id")
            if current.get("xref_status") == "recovered":
                recovery = current.get("xref_recovery") or {}
                target = recovery.get("candidate_unit_id")
                if recovery.get("identity_confirmed") is not True or not str(recovery.get("evidence") or "").strip():
                    errors.append(f"{cid}: recovered reference needs confirmed identity and evidence")
            if target not in by_id:
                errors.append(f"{cid}: cross-reference needs an existing antecedent unit")
                break
            if current.get("xref_status") == "resolved":
                shown = render_inline(current.get("draft_citation_text")).strip()
                refs = outer_supras(shown)
                cited = {n for ref in refs for n in ref["notes"]}
                if cited and note_of(by_id[target]) not in cited:
                    errors.append(f"{cid}: supra target does not match cited note; confirm and disclose recovery or leave unresolved")
                elif len(cited) > 1 and not cited <= reviewed_targets(current, shown):
                    errors.append(f"{cid}: multiple supra targets need a reviewed antecedent for each note or an unresolved reference")
            current = by_id[target]
            if current.get("source_id") != sid or current.get("xref_status") == "unresolved":
                errors.append(f"{uid}: cross-reference chain does not establish the assigned source")
                break
    return errors


def recovery_lines(units):
    return [f"Cross-reference {u['unit_id']}: stale reference; recovered source {u['source_id']}."
            for u in units if u.get("xref_status") == "recovered"]

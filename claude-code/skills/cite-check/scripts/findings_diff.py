#!/usr/bin/env python3
"""Diff two cite-check runs of the same draft so a re-run after edits leads with what changed.

The workflow returns a structured `findings` block alongside the report; SKILL.md saves it as
`<draft> — Cite Check (Claude) findings.json` next to the report. On the next run, this script compares
the previous file with the new one and prints a Markdown "Since the last report" block:
findings that are NEW, findings STILL OPEN (unchanged), and findings RESOLVED (no longer
reported). Dispositions carry forward by a stable key built from the finding's own content
(the draft quote, the source, the verdict; the find-string and problem for a form finding;
the cite for an existence or history item; the field, reporter cite and the draft's own value
for a case name or year that differs from the lookup; the claim, source and verdict for a support
item), never from the footnote number, which renumbers
every time the author adds a note.

Usage:
    python3 findings_diff.py PREVIOUS.json CURRENT.json        # Markdown block on stdout
    python3 findings_diff.py PREVIOUS.json CURRENT.json --json # machine-readable

Both files are the workflow's `findings` object: {"snapshotSha256": ..., "date": ...,
"support": {"ran": bool, "scope": "pincited"|"all", "complete": bool, "read": [{"source", "claim"}, ...]},
"items": [{"kind": ..., "footnote": ..., "key": ..., "label": ...}, ...]}. A support finding
absent from the current run is "resolved" only if the current run actually read a unit
with the same source and claim (the `read` list); otherwise it is listed as "not
rechecked", never as resolved. `history.cases` exports {cite, historyChecked,
treatmentChecked, limitations} per citation. Absent history/treatment findings resolve only
with an explicit true for the corresponding check; older exports without coverage leave them
not rechecked. `key` is computed
by the workflow (and recomputed here if absent) so the two sides agree. Stdlib only.

Every other kind (1.6.38) follows `coverage`, which the current run exports beside `support`
and `history`: {"partial": bool, "footnotes": [n, ...]|null, "<kind>": {"all": bool,
"checked": [...]}, ...}. An absent finding is resolved only if the current run checked that
thing again: `all` true (the pass covered the whole draft and everything it was given reached a
verdict) or a `checked` entry with the same identity, independent of the footnote number. The
entries are, by kind: quote {quote, source} (normalised, as in the key, without the verdict);
existence and secondary, the cite or source key; case-metadata {cite, name?, year?} (the draft's
own name or year that was compared). supra, form and metadata carry `all` alone, so on a
partial pass their absent findings are not rechecked. A current file without `coverage` (every
file written before 1.6.38) is unknown coverage: its absent findings of these kinds are listed
as not rechecked, never resolved. The previous file needs no coverage.

Items to confirm (kind `metadata-confirm`, 1.6.40) are skipped when a file is loaded, so they are
never new, still open, resolved or not rechecked: their text is the agents' own wording, which
differs from run to run. A finding counts as moved to another footnote only when both files give
it a footnote.
"""
import hashlib
import json
import re
import sys


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def key_of(item):
    """Stable identity of a finding, independent of footnote numbering."""
    if item.get("key"):
        return item["key"]
    kind = item.get("kind") or ""
    if kind == "quote":
        basis = f"{norm(item.get('quote'))[:160]}|{norm(item.get('source'))[:80]}|{item.get('verdict') or ''}"
    elif kind == "form":
        basis = f"{norm(item.get('find'))}|{norm(item.get('problem'))[:60]}"
    elif kind in ("existence", "history", "treatment", "secondary"):
        basis = f"{kind}|{norm(item.get('cite') or item.get('source'))}"
    elif kind == "case-metadata":
        # a case name or year that differs from what the reporter cite resolves to (2026-11-23):
        # one item per field, keyed by the cite and the draft's own value, so fixing the year
        # resolves the year item and a renumbered note changes nothing
        basis = f"case-metadata|{item.get('field') or ''}|{norm(item.get('cite'))}|{norm(item.get('draft'))}"
    elif kind == "supra":
        basis = f"supra|{norm(item.get('claims'))}|{item.get('supraNote')}"
    elif kind in ("support", "support-confirm"):
        # a support verdict is about (claim, source, verdict); the footnote number is not identity
        basis = f"{kind}|{norm(item.get('source'))[:80]}|{norm(item.get('claim'))[:160]}|{item.get('verdict') or ''}"
    else:
        basis = f"{kind}|{norm(item.get('label'))[:160]}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def load(path):
    obj = json.load(open(path, encoding="utf-8"))
    items = obj.get("items") if isinstance(obj, dict) else obj
    out = {}
    for it in items or []:
        if isinstance(it, dict) and it.get("kind") == "metadata-confirm":
            continue  # items to confirm are not compared (1.6.40; see the module docstring)
        k = key_of(it)
        it = dict(it, key=k)
        out.setdefault(k, it)
    return obj if isinstance(obj, dict) else {}, out


SUPPORT_KINDS = ("support", "support-confirm")


def _q(s, width):
    return norm(s)[:width].strip()


def covered(coverage, item):
    """Was this earlier finding checked again by the current run? (1.6.38)

    `coverage` is the current findings file's `coverage` export: per kind, `all` (the pass covered
    the whole draft and everything it was given reached a verdict) and, where a finding of the
    kind has a per-item identity, `checked` (what reached a verdict, keyed like key_of without
    the verdict). No coverage export (a file written before 1.6.38), a kind it does not name, or
    an item not in `checked` means not rechecked: such a finding is never called resolved."""
    if not coverage:
        return False
    kind = item.get("kind") or ""
    cov = coverage.get(kind)
    if not isinstance(cov, dict):
        return False
    if cov.get("all") is True:
        return True
    checked = cov.get("checked")
    if not isinstance(checked, list):
        return False
    if kind == "quote":
        quote, source = _q(item.get("quote"), 160), _q(item.get("source"), 80)
        return bool(quote) and any(isinstance(c, dict) and _q(c.get("quote"), 160) == quote
                                   and _q(c.get("source"), 80) == source for c in checked)
    if kind in ("existence", "secondary"):
        cite = norm(item.get("cite") or item.get("source"))
        return bool(cite) and any(isinstance(c, str) and norm(c) == cite for c in checked)
    if kind == "case-metadata":
        field, cite, draft = item.get("field") or "", norm(item.get("cite")), norm(item.get("draft"))
        return bool(cite) and field in ("name", "year") and any(
            isinstance(c, dict) and norm(c.get("cite")) == cite and c.get(field) is not None
            and norm(str(c.get(field))) == draft for c in checked)
    return False


def diff(prev, cur, prev_meta=None, cur_meta=None):
    """Use per-unit support, per-citation history/treatment and (1.6.38) per-kind `coverage`
    to decide whether an absent finding was rechecked. Missing coverage is unknown, including
    in older exports, so the finding is not rechecked; support retains its legacy scope fallback."""
    cs = (cur_meta or {}).get("support") or {}
    ps = (prev_meta or {}).get("support") or {}
    read = cs.get("read") if isinstance(cs.get("read"), list) else None
    # Per item when the current run exported what it read: the prior finding was rechecked
    # only if a unit with the same source and claim was actually read this run. Without that
    # list (older findings files), fall back to "pass ran, same scope, and complete".
    fallback = bool(cs.get("ran")) and (not ps or cs.get("scope") == ps.get("scope")) and cs.get("complete", True) is not False

    coverage = (cur_meta or {}).get("coverage")
    coverage = coverage if isinstance(coverage, dict) else None

    def rechecked(item):
        if item.get("kind") in ("history", "treatment"):
            cases = ((cur_meta or {}).get("history") or {}).get("cases") or []
            field = "historyChecked" if item["kind"] == "history" else "treatmentChecked"
            cite = norm(item.get("cite") or item.get("source"))
            return bool(cite) and any(norm(c.get("cite")) == cite and c.get(field) is True for c in cases)
        if item.get("kind") not in SUPPORT_KINDS:
            return covered(coverage, item)
        if read is None:
            return fallback
        src, claim = norm(item.get("source"))[:80], norm(item.get("claim"))[:160]
        return any(norm(r.get("source"))[:80] == src and norm(r.get("claim"))[:160] == claim for r in read)

    new = [cur[k] for k in cur if k not in prev]
    still = [cur[k] for k in cur if k in prev]
    absent = [prev[k] for k in prev if k not in cur]
    resolved = [i for i in absent if rechecked(i)]
    not_rechecked = [i for i in absent if not rechecked(i)]
    # a finding moved only when both files give it a footnote (1.6.40): a metadata finding written
    # before 1.6.40 has none, and its first footnote is not a move
    moved = [(prev[k], cur[k]) for k in cur if k in prev
             and prev[k].get("footnote") not in (None, "") and cur[k].get("footnote") not in (None, "")
             and prev[k].get("footnote") != cur[k].get("footnote")]
    return {"new": new, "still_open": still, "resolved": resolved, "not_rechecked": not_rechecked, "renumbered": moved}


def line(it):
    fn = it.get("footnote")
    loc = f"n.{fn}" if fn not in (None, "") else (it.get("location") or "?")
    return f"- {loc} [{it.get('kind')}{(': ' + it['verdict']) if it.get('verdict') else ''}] {(it.get('label') or '')[:160]}"


def render(prev_meta, cur_meta, d):
    out = ["## Since the last report", ""]
    pd, cd = prev_meta.get("date") or "?", cur_meta.get("date") or "?"
    out.append(f"Previous report: {pd} (draft SHA-256 {str(prev_meta.get('snapshotSha256') or '?')[:12]}); "
               f"this report: {cd} (draft SHA-256 {str(cur_meta.get('snapshotSha256') or '?')[:12]}).")
    out.append(f"{len(d['new'])} new, {len(d['still_open'])} still open, {len(d['resolved'])} resolved. "
               "Identity is by content (quote, source, verdict, find-string, cite), not by footnote number, "
               f"so a renumbered draft does not reset the count{'; ' + str(len(d['renumbered'])) + ' finding(s) moved to a different footnote' if d['renumbered'] else ''}.")
    if d.get("not_rechecked"):
        out.append(f"{len(d['not_rechecked'])} finding(s) from the last report were NOT rechecked "
                   "(the current run did not establish coverage for those checks); they are neither resolved nor still open.")
        cov = cur_meta.get("coverage") if isinstance(cur_meta.get("coverage"), dict) else None
        if cov is None:
            out.append("The current findings file does not record what this run checked (it was written before "
                       "1.6.38), so no finding other than a support, history or treatment item can be called resolved.")
        elif cov.get("partial") and cov.get("footnotes"):
            out.append("This run was a partial pass (footnotes " + ", ".join(str(n) for n in cov["footnotes"]) +
                       "): a finding it did not check again is listed as not rechecked, not as resolved.")
        out.append("")
    sections = [("New since last report", d["new"]), ("Still open", d["still_open"]), ("Resolved (checked again, no longer reported)", d["resolved"])]
    if d.get("not_rechecked"):
        sections.append(("Not rechecked (coverage not established)", d["not_rechecked"]))
    for title, items in sections:
        out.append(f"### {title}")
        out.extend([line(i) for i in items] or ["- none"])
        out.append("")
    return "\n".join(out)


def main(argv):
    if len(argv) < 2:
        print(__doc__.split("Usage:")[1], file=sys.stderr)
        return 2
    want_json = "--json" in argv
    args = [a for a in argv if not a.startswith("--")]
    prev_meta, prev = load(args[0])
    cur_meta, cur = load(args[1])
    d = diff(prev, cur, prev_meta, cur_meta)
    if want_json:
        json.dump({"counts": {k: len(v) for k, v in d.items()}, **d}, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        sys.stdout.write(render(prev_meta, cur_meta, d))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

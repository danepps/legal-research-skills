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
item; for a citation-metadata finding or item to confirm, the cited source it is about, the same
for both kinds, 1.6.43), never from the footnote number, which renumbers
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
own name or year that was compared). supra and form carry `all` alone, so on a partial pass
their absent findings are not rechecked. metadata (1.6.43) carries `all` and `checked`, the source
keys whose citation the existence pass compared with the source's own record on the web this run: an
existence-pass metadata finding (its `pass` is 'existence', or it has no `pass` and its label
opens with its source key in brackets) is rechecked only when that list holds its source key, on a
whole-draft run as on a partial one; a file without the list (written before it) falls back to
`all`. A verify-pass metadata finding (a pin, a parenthetical) is rechecked only when
`metadata.verified` (the ledger keys of the sources the verify pass read this run) holds its
source key; a file without that list falls back to `all`. On a partial pass, a finding whose
footnote the run did not read is not rechecked, whatever the kind's list says, unless another
finding both files report shows that its note is now one the run read (a renumbered draft); an
item with no footnote is judged by its kind's list alone. A current file without `coverage` (every
file written before 1.6.38) is unknown coverage: its absent findings of these kinds are listed
as not rechecked, never resolved. The previous file needs no coverage.

A metadata finding (1.6.43) is identified by the cited source it is about and the pass that
reported it, not by its label, which is the agents' own wording and differs from run to run: its
`sourceKey`, else the source key its label opens with in brackets ("[<key>] ...", not a
"[source: ...]" tag), else its `find`; an item with none of these keeps the label rule. An
existence-pass item's key is the one an older bracketed-prefix finding already had; a verify-pass
item's is a different one, so a pincite outside an article and a wrong year on the same article
are two findings. Several findings can share a key (two problems with one source's year and
author): every one is kept, each with its own text, and they take the key's outcome together
(still open if the current run reports the key, resolved only if each was rechecked). When the
current run reports the key with fewer items than the earlier file had, each current item (an
item to confirm on the key included) stands for one earlier item at its footnote and location
(the same label first, else the one whose words it shares most, else the first in file order),
or, with none there, for one with its label (a finding renumbered), and every other earlier
item is listed as resolved if it was checked again and as not rechecked if not (on a partial
pass, an item whose footnote the run did not read was not), the two together at most as many as
the difference. A file that holds the same finding twice (the same key, label, footnote and location) counts it
once.

A metadata finding that one side gives without naming its source (no sourceKey and no bracketed
prefix: a verify-pass finding written before 1.6.43, or one whose ledger match failed in one of
the two runs) and that matches nothing by its key is compared again by the key the old code gave
(the label cut at 200 characters, normalised, cut at 160), with each current metadata finding and
item to confirm that no earlier finding matched by key; a match is one finding, still open, and
each current item is claimed by one earlier finding at most. If the wording differs it does not
match, which is no worse than before 1.6.43. The fallback is never used between two items that
both name their source.

Items to confirm (kind `metadata-confirm`, 1.6.40) are left out of the comparison when a file is
loaded, so on their own they are never new, still open, resolved or not rechecked. One exception
(1.6.43): an item to confirm on the key of an earlier `metadata` finding stands for one earlier
finding, paired as a current finding is (above): that finding is still open, shown by the item to
confirm, and each other earlier finding on the key is resolved or not rechecked on its own (an
author confirmation leaves an earlier year finding to the coverage, and does not resolve the
author finding beside a year finding raised again). A finding counts as moved to another
footnote only when both files give it a footnote; every moved pair is listed.

A saved `key` is used as it is, except a metadata key that is the label hash the code before
1.6.43 wrote (1.6.41 saved keys explicitly) on an item that names its source: that item is keyed
again as it would be now, so an identical finding is not both new and resolved.
"""
import hashlib
import json
import re
import sys


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


PREFIX = re.compile(r"\[([^\]]*)\] ")


def label_prefix(item):
    """The source key an existence-pass metadata label opens with ("[<source key>] <text>"),
    normalised; '' when the label does not open that way or opens with a "[source: ...]" tag."""
    m = PREFIX.match(str(item.get("label") or ""))
    if not m or m.group(1).strip().lower().startswith("source:"):
        return ""
    return norm(m.group(1))


def meta_source(item):
    """The cited source a metadata finding is about (1.6.43): the item's sourceKey, else the
    bracketed prefix of its label, else its find-string; normalised, '' when there is none. Not
    the item's `source`, which is the record the agent consulted and differs from run to run."""
    return norm(item.get("sourceKey")) or label_prefix(item) or norm(item.get("find"))


def names_source(item):
    """Does a metadata item name the cited source it is about, by sourceKey or bracketed prefix?"""
    return bool(norm(item.get("sourceKey")) or label_prefix(item))


def is_legacy(item):
    """A metadata finding written before 1.6.43 that names no source: no sourceKey and no
    bracketed prefix (a verify-pass finding; an existence-pass label has always had the prefix).
    Such a finding is identified only by its label."""
    return item.get("kind") == "metadata" and not names_source(item)


def meta_pass(item):
    """The pass a metadata item came from: its `pass`, else 'existence' when its label opens with
    its source key in brackets (every existence-pass label has), else 'verify'."""
    p = item.get("pass")
    if p in ("existence", "verify"):
        return p
    return "existence" if label_prefix(item) else "verify"


def legacy_key(item):
    """The key the code before 1.6.43 gave a metadata finding: its label as exported before 1.6.40
    (cut at 200 characters), normalised and cut at 160. Computed the same way for an item to
    confirm, so that an earlier finding raised again only as one can match it."""
    basis = f"metadata|{norm(str(item.get('label') or '')[:200])[:160]}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def key_of(item):
    """Stable identity of a finding, independent of footnote numbering. A saved key is used as it
    is, except a metadata key the code before 1.6.43 wrote from the label (legacy_key) on an item
    that names its source: that item is keyed again as it would be now, so a file saved by 1.6.41
    with explicit keys and a current file with the same finding agree."""
    kind = item.get("kind") or ""
    if item.get("key") and not (kind in ("metadata", "metadata-confirm") and meta_source(item) and item["key"] == legacy_key(item)):
        return item["key"]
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
    elif kind in ("metadata", "metadata-confirm") and meta_source(item):
        # one identity per cited source and pass (1.6.43), the same for a finding and an item to
        # confirm: the label is the agent's own sentence, which is worded differently on every run.
        # An existence-pass item keeps the bare form, which is the key an older existence-pass
        # finding (bracketed prefix) already had; a verify-pass item (a pincite outside the work,
        # a caption read from the opinion) is a different finding about the same source.
        src = meta_source(item)
        basis = f"metadata|{src}" if meta_pass(item) == "existence" else f"metadata|verify|{src}"
    else:
        basis = f"{kind}|{norm(item.get('label'))[:160]}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def _add(groups, k, it):
    """Put an item in its key's list, unless the list already holds the same finding (the same
    label, footnote and location): a file that carries an item forward twice counts it once."""
    where = lambda a: (str(a.get("footnote") or ""), str(a.get("location") or ""))
    same = lambda a: norm(a.get("label")) == norm(it.get("label")) and where(a) == where(it)
    group = groups.setdefault(k, [])
    if not any(same(a) for a in group):
        group.append(it)


def load(path, confirm=None):
    """(the file's object, its findings by key: a list per key). Every item is kept, in file
    order (1.6.43): several findings can share a key (two problems with one source's metadata),
    and each is listed with the key's outcome. Items to confirm are left out of the findings; given
    a dict as `confirm`, they are put there by key, the same way."""
    obj = json.load(open(path, encoding="utf-8"))
    items = obj.get("items") if isinstance(obj, dict) else obj
    out = {}
    for it in items or []:
        if not isinstance(it, dict):
            continue
        k = key_of(it)
        if it.get("kind") == "metadata-confirm":
            # items to confirm are not compared (1.6.40; see the module docstring), except to
            # stand for an earlier metadata finding on the same source (1.6.43)
            if confirm is not None:
                _add(confirm, k, dict(it, key=k))
            continue
        _add(out, k, dict(it, key=k))
    return obj if isinstance(obj, dict) else {}, out


def _groups(d):
    """{key: [items]} from what load gives or from a plain {key: item} (older callers)."""
    return {k: (list(v) if isinstance(v, list) else [v]) for k, v in (d or {}).items()}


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
    if kind == "metadata":
        # An existence-pass finding (1.6.43) is about a secondary source. The workflow lists in
        # coverage.metadata.checked the sources whose citation the existence pass actually compared
        # with the source's own record on the web this run (not a source not found or
        # unconfirmed, nor one matched to a local copy, which compares only year and volume, or
        # only to a Zotero record): the finding was
        # checked again only if its source is there, on a whole-draft run as on a partial one.
        # Without that list (a file written before it), `all` decides, as before. A verify-pass
        # finding (a pin, a parenthetical) was checked again only if the verify pass read its
        # source this run: coverage.metadata.verified lists those sources' ledger keys (Codex
        # review of the merge: a run that only re-checked an unquoted article's existence
        # exported metadata.all true and resolved the earlier out-of-range-pin finding). Without
        # that list (a file written before it), `all` decides, as before.
        checked = cov.get("checked")
        key = norm(item.get("sourceKey")) or label_prefix(item)
        if meta_pass(item) == "existence" and isinstance(checked, list):
            return bool(key) and any(isinstance(c, str) and norm(c) == key for c in checked)
        verified = cov.get("verified")
        if meta_pass(item) == "verify" and isinstance(verified, list):
            return bool(key) and any(isinstance(c, str) and norm(c) == key for c in verified)
        return cov.get("all") is True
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


def diff(prev, cur, prev_meta=None, cur_meta=None, cur_confirm=None):
    """Use per-unit support, per-citation history/treatment and (1.6.38) per-kind `coverage`
    to decide whether an absent finding was rechecked. Missing coverage is unknown, including
    in older exports, so the finding is not rechecked; support retains its legacy scope fallback.
    `cur_confirm` (1.6.43) holds the current file's items to confirm by key: an earlier metadata
    finding that is absent from `cur` but has an item to confirm with its key is still open."""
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

    P, C, CF = _groups(prev), _groups(cur), _groups(cur_confirm)
    # an earlier metadata finding raised again this run only as an item to confirm is the same
    # finding, still open, shown by the current item (1.6.43)
    as_confirm = [k for k in P if k not in C and k in CF and any(i.get("kind") == "metadata" for i in P[k])]
    # A metadata finding that one side gives without naming its source (written before 1.6.43,
    # or a verify-pass item whose ledger match failed this run) and that matches nothing by its key
    # is compared again by the label key the old code gave, with each current metadata finding and
    # item to confirm that no earlier finding matched by key; each current item is claimed at most
    # once, and the fallback is never used between two items that both name their source (1.6.43).
    pool = [it for k in C if k not in P for it in C[k] if it.get("kind") == "metadata"]
    pool += [it for k in CF if k not in P and k not in C for it in CF[k]]
    claimed, by_legacy, matched = set(), [], set()
    for pk, group in P.items():
        if pk in C or pk in as_confirm:
            continue
        for p in group:
            if p.get("kind") != "metadata":
                continue
            lk = legacy_key(p)
            hit = next((it for it in pool if id(it) not in claimed and legacy_key(it) == lk
                        and not (names_source(p) and names_source(it))), None)
            if hit is not None:
                claimed.add(id(hit))
                matched.add(id(p))
                by_legacy.append((p, hit))
    new = [it for k in C if k not in P for it in C[k] if id(it) not in claimed]
    # every current item of a key the earlier run had is listed, each with its own text, so a
    # second problem with a source that already had one shows (under still open); an item to
    # confirm is listed when it stands for an earlier finding (paired below)
    still = [it for k in C if k in P for it in C[k]]
    still += [it for _, it in by_legacy]
    resolved, not_rechecked = [], []
    # A key both files give, where the earlier file holds more of its findings than the current one:
    # a partial re-run reads one place (note 10) and reports that finding again, and the same
    # finding at a place it did not read (note 20) must not vanish. Each current item of the key is
    # paired with one earlier item at its footnote and location (the same label first, else file
    # order), or, with none there, with one that has its label, else one of the rest in file order;
    # that earlier item is shown by it (still open) and listed nowhere else. Every earlier
    # item left unpaired, at another place or a second one at the same place (two problems on one
    # source in note 8, one reported again), is resolved if it was checked again (compared again
    # and not reported, on a whole-draft run as on a partial one) and goes to not_rechecked if not;
    # the two together are at most as many as the earlier file has over the current one, so a
    # finding the run reports again under a new footnote number is not carried or resolved as a
    # second one. On a partial pass, an item whose footnote is not among the footnotes the run read
    # was not checked again, whatever the kind's list says (a quotation's coverage names the words
    # and the source, not the footnote).
    where = lambda a: (str(a.get("footnote") or ""), str(a.get("location") or ""))
    read_notes = coverage.get("footnotes") if coverage and coverage.get("partial") else None
    read_notes = {str(n) for n in read_notes} if isinstance(read_notes, list) else None
    # On a partial pass, a finding whose footnote the run did not read was not checked again,
    # whether or not the current file still reports its key (Codex review of the merge: a
    # quotation at note 20 was resolved by a run of note 4 that checked the same words).
    # (An item with no footnote, a metadata finding written before 1.6.40, cannot be placed; its
    # source's coverage decides, as before.)
    # (seen_again is defined below the pairing, once it is known where each earlier note is now.)
    # The words a label holds, less its bracketed source key, its [source: ...] tag and the
    # common words, to tell which of two earlier findings at one place a reworded current item
    # (or an item to confirm) is about: 'confirm: a catalogue lists the author as ...' shares
    # 'author' with the earlier author finding and nothing with the year finding.
    STOP = {"the", "a", "an", "of", "and", "or", "as", "is", "in", "on", "to", "for", "by", "its", "it", "this", "that",
            "draft", "gives", "says", "page", "source", "record", "s", "confirm", "not", "but", "with", "from", "at"}
    words = lambda a: set(norm(re.sub(r"\[source:[^\]]*\]", " ", re.sub(r"^\[[^\]]*\] ", "", str(a.get("label") or "")), flags=re.I)).split()) - STOP
    pairs, handled, leftover = {}, set(), []
    # Each current item of a key the earlier file gives, and each item to confirm on such a key
    # (it stands for an earlier finding as a finding does), is paired with one earlier item: at its
    # footnote and location, the one with the same label, else the one whose label shares the most
    # words with it, else the first there in file order; with none at its place, one with its label
    # (a finding renumbered); then one of the rest, in file order, after those resolved or carried.
    # Every earlier item left over, as many as the earlier file has over the current items, is
    # resolved when it was checked again and not rechecked when not; a current item no earlier item
    # is left for is unpaired (a finding is new or still open as above; an item to confirm is
    # listed nowhere).
    for k in P:
        hard = C.get(k, []) if k in C else []
        soft = [it for it in CF.get(k, ()) if id(it) not in claimed] if any(i.get("kind") == "metadata" for i in P[k]) else []
        group = hard + soft
        if not group:
            continue
        handled.add(k)
        surplus = max(0, len(P[k]) - len(group))
        paired, pair = set(), {}
        for c in group:
            there = [p for p in P[k] if id(p) not in paired and where(p) == where(c)]
            if not there:
                continue
            same = [p for p in there if norm(p.get("label")) == norm(c.get("label"))]
            best = max((len(words(p) & words(c)) for p in there), default=0)
            near = [p for p in there if best and len(words(p) & words(c)) == best]
            pair[id(c)] = (same or near or there)[0]
            paired.add(id(pair[id(c)]))
        for c in group:
            named = [p for p in P[k] if id(c) not in pair and id(p) not in paired and norm(p.get("label")) == norm(c.get("label"))]
            if named:
                pair[id(c)] = named[0]
                paired.add(id(named[0]))
        left = [p for p in P[k] if id(p) not in paired]
        leftover.extend(left[:surplus])
        rest = iter(left[surplus:])
        for c in group:
            if id(c) not in pair:
                pair[id(c)] = next(rest, None)
        still.extend(c for c in soft if pair.get(id(c)) is not None)
        pairs.update({i: (c, p) for c in group for i, p in [(id(c), pair.get(id(c)))] if p is not None})
    # Where each earlier note is now: a finding both files report, at note f before and g now,
    # says note f became note g (a note inserted in front renumbers the draft). An earlier item is
    # placed at the note its footnote became when every such finding agrees, else at its own.
    note_of = lambda a: str(a.get("footnote") or "") or (lambda m: m.group(1) if m else "")(re.match(r"n\.?\s*(\d+)\b", str(a.get("location") or "")))
    became = {}
    for p, c in [(p, c) for c, p in pairs.values()] + list(by_legacy):
        if note_of(p) and note_of(c):
            became.setdefault(note_of(p), set()).add(note_of(c))
    now_at = lambda f: next(iter(became[f])) if len(became.get(f, ())) == 1 else f
    seen_again = lambda p: rechecked(p) and (read_notes is None or not where(p)[0] or now_at(where(p)[0]) in read_notes)
    for p in leftover:
        (resolved if seen_again(p) else not_rechecked).append(p)
    for k in P:
        if k in handled:
            continue
        rest = [i for i in P[k] if id(i) not in matched]
        # one outcome per key: resolved only if every finding with the key was checked again
        if rest:
            (resolved if all(seen_again(i) for i in rest) else not_rechecked).extend(rest)
    # a finding moved only when both files give it a footnote (1.6.40): a metadata finding written
    # before 1.6.40 has none, and its first footnote is not a move. Every current item is compared
    # with the earlier item it stands for (above), so two findings of one key moved from notes 10
    # and 20 to 11 and 21 are two moves.
    fn = lambda a: a.get("footnote") not in (None, "")
    moved = [(p, c) for c, p in pairs.values() if fn(p) and fn(c) and p.get("footnote") != c.get("footnote")]
    moved += [(p, it) for p, it in by_legacy if fn(p) and fn(it) and p.get("footnote") != it.get("footnote")]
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
    cur_confirm = {}
    cur_meta, cur = load(args[1], cur_confirm)
    d = diff(prev, cur, prev_meta, cur_meta, cur_confirm)
    if want_json:
        json.dump({"counts": {k: len(v) for k, v in d.items()}, **d}, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        sys.stdout.write(render(prev_meta, cur_meta, d))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

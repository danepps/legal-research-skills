"""Occurrence matching and draft readings adapted from the 1.6.45 findings comparison."""
from collections import Counter
import hashlib
import html
import io
import json
import os
import re
import sys
import shutil
import subprocess
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import md_render  # noqa: E402  (Markdown as a reader sees it; shared with extract_cites.py)
from quotation_coverage import WORD_VERDICTS

# Raise when an earlier item would come out in no list, or in two (diff's conservation check). The
# tests set it; in use, such an item is carried as not rechecked instead.
STRICT = bool(os.environ.get("FINDINGS_DIFF_STRICT"))


def norm(s):
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", str(s or "")).casefold()).strip()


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


def label_key_141(item):
    """The key 1.6.41 and earlier wrote for a metadata item (findings_diff.py at 356f4f0, which
    1.6.41 saved in the file): the item's kind and its whole label, normalised, cut at 160."""
    basis = f"{item.get('kind') or ''}|{norm(item.get('label'))[:160]}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def key_of(item):
    """Stable identity of a finding, independent of footnote numbering. A saved key is used as it
    is, except a metadata key the code before 1.6.43 wrote from the label (label_key_141, the
    function 1.6.41 used, or legacy_key) on an item that names its source: that item is keyed
    again as it would be now, so a file saved by 1.6.41 with explicit keys and a current file with
    the same finding agree, whatever the label's length."""
    kind = item.get("kind") or ""
    if item.get("key") and not (kind in ("metadata", "metadata-confirm") and meta_source(item)
                                and item["key"] in (legacy_key(item), label_key_141(item))):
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
        # (sixth review) the target is identified by its own text (targetHash, the workflow's hash
        # of the target note's words with 'note N' numbers blanked), not by its number, which an
        # inserted note changes while the reference still points at the same wrong note. A file
        # written before targetHash keys by the number; such an item never pairs with a current
        # one, and the comparison then declines (supra_rivals below).
        th = hash_id(item.get("targetHash"))
        basis = f"supra|{norm(item.get('claims'))}|t:{th}" if th else f"supra|{norm(item.get('claims'))}|{item.get('supraNote')}"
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


def _body(a):
    """An item's fields but `key`, as one comparable string (fourth review: a set of these makes
    loading linear; comparing each item with its whole group had made it quadratic)."""
    return json.dumps({f: v for f, v in a.items() if f != "key"}, sort_keys=True, ensure_ascii=False, default=repr)


def _add(groups, k, it, seen=None):
    """Put an item in its key's list, unless the list already holds the same item, every field
    alike but `key` (which the app strips from the items it carries forward): a file that carries
    an item forward twice counts it once. Two items that differ in anything, a pin for one, are
    both kept (third review of the merge: two pins under one label at one note had become one).
    `seen` (a dict the caller keeps) holds the bodies already in each list."""
    group = groups.setdefault(k, [])
    bodies = (seen if seen is not None else {}).setdefault(k, set() if seen is not None else {_body(a) for a in group})
    b = _body(it)
    if b not in bodies:
        bodies.add(b)
        group.append(it)


def load(path, confirm=None):
    """(the file's object, its findings by key: a list per key). Every item is kept, in file
    order (1.6.43): several findings can share a key (two problems with one source's metadata),
    and each is listed with the key's outcome. Items to confirm are left out of the findings; given
    a dict as `confirm`, they are put there by key, the same way."""
    obj = json.load(open(path, encoding="utf-8"))
    items = obj.get("items") if isinstance(obj, dict) else obj
    out, seen_out = {}, {}
    seen_conf = {k: {_body(a) for a in v} for k, v in confirm.items()} if confirm else {}
    for it in items or []:
        if not isinstance(it, dict):
            continue
        k = key_of(it)
        if it.get("kind") == "metadata-confirm":
            # items to confirm are not compared (1.6.40; see the module docstring), except to
            # stand for an earlier metadata finding on the same source (1.6.43)
            if confirm is not None:
                _add(confirm, k, dict(it, key=k), seen_conf)
            continue
        _add(out, k, dict(it, key=k), seen_out)
    return obj if isinstance(obj, dict) else {}, out


def _groups(d):
    """{key: [items]} from what load gives or from a plain {key: item} (older callers)."""
    return {k: (list(v) if isinstance(v, list) else [v]) for k, v in (d or {}).items()}


SUPPORT_KINDS = ("support", "support-confirm")


def _q(s, width):
    return norm(s)[:width].strip()


# ---- pin complaints (fourth review) ----------------------------------------------------------
DASHES = re.compile(r"[‐-―−﹘﹣－-]")


def pin_id(s):
    """A pin as identity: lower case, spaces taken out, every dash written '-', every other
    character kept. '105, 107' (two pages) is not '105–107' (a range), and '105.107' is neither;
    '105 – 107' and '105-107' are '105–107'. `norm` had made all of them '105 107'."""
    return DASHES.sub("-", re.sub(r"\s+", "", str(s or "").lower()))


def hash_id(s):
    """A quotation hash as identity: the workflow writes it in hex; compared case-blind."""
    return str(s or "").strip().lower()


def pins_agree(p, c):
    """Two items that both give a pin, or both a quotation hash, are the same complaint only if
    those agree (third review of the merge: a pin finding at 804 is not the one at 105)."""
    for f, ident in (("pin", pin_id), ("quoteHash", hash_id)):
        a, b = ident(p.get(f)), ident(c.get(f))
        if a and b and a != b:
            return False
    return True


def _conflict(p, c):
    """The conservation check's own test of a pair (written apart from pins_agree, so that a
    pairing rule gone wrong cannot also vouch for itself): a pin or hash both give and differ."""
    pa, pb, ha, hb = pin_id(p.get("pin")), pin_id(c.get("pin")), hash_id(p.get("quoteHash")), hash_id(c.get("quoteHash"))
    return bool((pa and pb and pa != pb) or (ha and hb and ha != hb))


def is_pin_complaint(item):
    """A complaint about one quotation's pin: a verify-pass metadata finding (a pin past the last
    page, a parenthetical) or a pincite_off quotation finding. Both are resolved on the same
    evidence, an entry in coverage.metadata.verified (fourth review: the quotation finding had
    fallen through to whole-draft quotation coverage, so a run that could not read the pin
    resolved it while the metadata finding about the same pin stayed not rechecked)."""
    kind = item.get("kind")
    return (kind == "metadata" and meta_pass(item) == "verify") or (kind == "quote" and item.get("verdict") == "pincite_off")


def triple(item):
    """(source key, pin, quotation hash) of an item that gives all three, else None. A metadata
    item's source is its sourceKey (else its bracketed prefix); a quotation finding's, its sourceKey."""
    src = norm(item.get("sourceKey")) or (label_prefix(item) if str(item.get("kind") or "").startswith("metadata") else "")
    t = (src, pin_id(item.get("pin")), hash_id(item.get("quoteHash")))
    return t if all(t) else None


def entry_triple(v):
    """The same for a coverage.metadata.verified entry {source, footnote, pin, quoteHash}."""
    if not isinstance(v, dict):
        return None
    t = (norm(str(v.get("source") or "")), pin_id(v.get("pin")), hash_id(v.get("quoteHash")))
    return t if all(t) else None


def _verified(meta):
    cov = (meta or {}).get("coverage")
    m = cov.get("metadata") if isinstance(cov, dict) else None
    v = m.get("verified") if isinstance(m, dict) else None
    return v if isinstance(v, list) else None


def _occurrences(meta):
    """coverage.metadata.occurrences (fifth review): every quotation occurrence the run extracted,
    {source, footnote, pin, quoteHash}, judged or not; None when the file gives no complete list."""
    cov = (meta or {}).get("coverage")
    m = cov.get("metadata") if isinstance(cov, dict) else None
    o = m.get("occurrences") if isinstance(m, dict) else None
    if not isinstance(o, list):
        return None
    for row in o:
        if (not isinstance(row, dict) or not isinstance(row.get("source"), str) or not row["source"].strip()
                or not isinstance(row.get("quoteHash"), str) or not row["quoteHash"].strip()
                or "pin" not in row or not place(row)):
            return None
    return o


NOTE_LOC = re.compile(r"\s*n\.?\s*(\d{1,6})\s*")


def _fn(a):
    """The footnote an item is at: its `footnote`, else (sixth review) the note its `location`
    names. The workflow's form export put the note in `location` ('n.8') alone, and a partial run
    paired form complaints across notes because only `footnote` was read; '' when neither says."""
    if not isinstance(a, dict):
        return ""
    f = a.get("footnote")
    if f not in (None, ""):
        return str(f)
    m = NOTE_LOC.fullmatch(str(a.get("location") or ""))
    return str(int(m.group(1))) if m else ""


def place(a):
    """Where an item is, for the may_cross rule: its footnote; else, when it gives a location that
    names no footnote (a body paragraph '¶3', or anything the rule cannot read), that location as
    written, so two different such places are two places, never 'no place' (sixth review: unread
    is not absent); '' only when the item gives neither. (seventh review) The location is kept as
    written but for runs of spaces: 'fn. A' and 'fn. a' are two places, not one after lowercasing."""
    fn = _fn(a)
    if fn:
        return fn
    loc = re.sub(r"\s+", " ", str(a.get("location") or "")).strip() if isinstance(a, dict) else ""
    return "@" + loc if loc else ""


def where(a):
    """(footnote, any other location) of an item: an item at 'n.1' and one at footnote 1 are at
    one place."""
    loc = str(a.get("location") or "")
    return (_fn(a), "" if NOTE_LOC.fullmatch(loc) else loc)


def judged_right(v):
    """A verified entry whose judgment is that the pin is right (fifth review: the workflow's
    structured pinJudgment 'confirmed'). An entry judged 'elsewhere' shows the pin was judged WRONG,
    and an entry without a judgment (written before the field, from the agent's words) shows
    nothing; neither resolves a pin complaint."""
    return isinstance(v, dict) and v.get("judgment") == "confirmed"


def judged_at_all(v):
    return isinstance(v, dict) and v.get("judgment") in ("confirmed", "elsewhere")


class Moves:
    """What may stand at another footnote number between the two files (fifth review), built once
    per comparison from both files' occurrence lists, never from the verified lists alone:
      triples: the (source, pin, hash) that stand at exactly one footnote of each DRAFT, where each
        run judged that occurrence (a verified entry with a judgment, or a pin complaint on it);
      quotations: the (source, hash) that stand exactly once in each draft (any pin);
    both only when both files give the occurrence and verified lists and both runs read the whole
    draft. An occurrence the ledger matched to no source ('' source) with the same words counts as
    another occurrence of every source's quotation with those words (and that pin, for a triple).
    `partial` is the current run's; `prev_occ`/`cur_occ` the lists, for the same-footnote rule."""

    def __init__(self, prev_items=(), cur_items=(), prev_meta=None, cur_meta=None, triples=None):
        cov = (cur_meta or {}).get("coverage")
        pcov = (prev_meta or {}).get("coverage")
        self.partial = not isinstance(cov, dict) or bool(cov.get("partial"))
        self.prev_occ, self.cur_occ = _occurrences(prev_meta), _occurrences(cur_meta)
        self.unique_legacy_labels = set()
        if isinstance(cov, dict) and cov.get("partial") is False:
            before_labels = Counter(norm(it.get("label")) for it in prev_items)
            after_labels = Counter(norm(it.get("label")) for it in cur_items)
            self.unique_legacy_labels = {label for label, count in before_labels.items()
                                         if re.search(r"\d", label) and count == after_labels[label] == 1}
        self.current_by_triple = {}
        for row in self.cur_occ or ():
            self.current_by_triple.setdefault(entry_triple(row), []).append(row)
        self.triples, self.quotations = set(), set()
        if triples is not None:          # an older caller's set of triples
            self.triples = set(triples)
            return
        pv, cv = _verified(prev_meta), _verified(cur_meta)
        whole = (isinstance(cov, dict) and cov.get("partial") is False and isinstance(pcov, dict) and pcov.get("partial") is False)
        if not whole or pv is None or cv is None or self.prev_occ is None or self.cur_occ is None:
            return
        before, now = self._index(self.prev_occ), self._index(self.cur_occ)
        judged_b, judged_n = self._judged(prev_items, pv), self._judged(cur_items, cv)
        # a footnote where an item or a verified entry places the triple counts too, so a file
        # whose lists disagree never makes a triple look unique
        extra_b, extra_n = {}, {}
        for src_, extra in (((list(prev_items), pv), extra_b), ((list(cur_items), cv), extra_n)):
            for a in src_[0]:
                if triple(a):
                    extra.setdefault(triple(a), set()).add(_fn(a))
            for v in src_[1]:
                if entry_triple(v):
                    extra.setdefault(entry_triple(v), set()).add(_fn(v))
        for t in {entry_triple(o) for o in self.prev_occ} - {None}:
            nb, nn = self._notes_t(before, t) | extra_b.get(t, set()), self._notes_t(now, t) | extra_n.get(t, set())
            if self._rows_q(before, (t[0], t[2])) == self._rows_q(now, (t[0], t[2])) == 1 and len(nb) == 1 and len(nn) == 1 and (t, next(iter(nb))) in judged_b and (t, next(iter(nn))) in judged_n:
                self.triples.add(t)
        for t in {entry_triple(o) for o in self.prev_occ} - {None}:
            q = (t[0], t[2])
            if self._rows_q(before, q) == 1 and self._rows_q(now, q) == 1:
                self.quotations.add(q)

    @staticmethod
    def _index(occ):
        """The occurrences by quotation: 'keyed' {(src, hash): [(pin, fn), ...]} and 'loose'
        {hash: [...]} (no source), and the same again by pin ({pin: {fn}}) and by footnote
        ({fn: [pin]}), built once (sixth review: each pin had rescanned the quotation's rows)."""
        keyed, loose, by_pin, by_fn = {}, {}, {}, {}
        for o in occ:
            src, pin, h = norm(str(o.get("source") or "")), pin_id(o.get("pin")), hash_id(o.get("quoteHash"))
            if not h:
                continue
            k = (src, h) if src else ("", h)
            (keyed.setdefault((src, h), []) if src else loose.setdefault(h, [])).append((pin, _fn(o)))
            by_pin.setdefault(k, {}).setdefault(pin, set()).add(_fn(o))
            by_fn.setdefault(k, {}).setdefault(_fn(o), []).append(pin)
        return {"keyed": keyed, "loose": loose, "by_pin": by_pin, "by_fn": by_fn}

    @staticmethod
    def _notes_t(ix, t):
        bp = ix["by_pin"]
        return bp.get((t[0], t[2]), {}).get(t[1], set()) | bp.get(("", t[2]), {}).get(t[1], set())

    @staticmethod
    def _rows_q(ix, q):
        return len(ix["keyed"].get(q, [])) + len(ix["loose"].get(q[1], []))

    def rows_at(self, which, q, fn):
        """The pins of the (source, hash) occurrences at footnote fn in one file, or None."""
        occ = self.prev_occ if which == "prev" else self.cur_occ
        if occ is None:
            return None
        cache = self.__dict__.setdefault("_ix", {})
        if which not in cache:
            cache[which] = self._index(occ)
        bf = cache[which]["by_fn"]
        return bf.get(q, {}).get(fn, []) + (bf.get(("", q[1]), {}).get(fn, []) if q[0] else [])

    @staticmethod
    def _judged(items, entries):
        out = set()
        for it in items:
            t = triple(it)
            if t and is_pin_complaint(it):
                out.add((t, _fn(it)))
        for v in entries:
            t = entry_triple(v)
            if t and judged_at_all(v):
                out.add((t, _fn(v)))
        return out


def free_triples(prev_items, cur_items, prev_meta, cur_meta):
    """The (source, pin, hash) triples whose footnote number may differ (see Moves): kept for
    callers of the fourth-review name."""
    return Moves(prev_items, cur_items, prev_meta, cur_meta).triples


def is_existence_meta(a):
    return str(a.get("kind") or "").startswith("metadata") and meta_pass(a) == "existence"


def may_cross(p, c, ctx, by="triple"):
    """THE rule (fifth review) for whether an earlier complaint `p` and a current one `c` (an item,
    an item to confirm, or a verified entry made into an item) at DIFFERENT footnote numbers may be
    the same complaint. Every pairing path and the footnote-independent resolution ask it; items
    at the same footnote, or with no footnote on either side, are not its business (True).
      - an existence-pass metadata complaint is about a source, and its footnote is only where the
        run first met the source: yes;
      - otherwise never on a partial current run (an earlier note it did not read is not rechecked);
      - a pin complaint (verify-pass metadata, pincite_off): only the same (source, pin, hash), and
        only when that triple stands at one footnote of each draft and each run judged it
        (Moves.triples); by='quotation' (a changed pin): the same (source, hash), once in each draft
        (Moves.quotations); two legacy complaints can remain open by a unique, identical
        page-specific label when neither gives the pin, hash or source;
      - any other kind: only when the current run's pass of that kind covered the whole draft
        (ctx.complete(kind)).
    No context (an older caller): no.
    Sixth review: a place is a footnote, read from `footnote` or from a `location` naming one
    ('n.8', as the form export writes it), else any other location as written (place()); two
    items at different places of either sort are at different places."""
    fp, fc = place(p), place(c)
    if fp == fc:
        return True
    if ctx is None:
        return False
    if (not fp or not fc) and not ctx.partial:
        return True
    if ctx.partial and (not fp or not fc):
        return False
    if is_existence_meta(p) and is_existence_meta(c):
        return True
    if ctx.partial or not fp or not fc:
        return False
    if is_pin_complaint(p) or is_pin_complaint(c) or str(p.get("kind") or "").startswith("metadata"):
        tp, tc = triple(p), triple(c)
        if by == "quotation":
            return bool(tp and tc and (tp[0], tp[2]) == (tc[0], tc[2]) and (tp[0], tp[2]) in ctx.quotations)
        if tp:
            return tc == tp and tp in ctx.triples
        if is_legacy(p) and is_legacy(c) and not any(row.get(k) for row in (p, c) for k in ("pin", "quoteHash")):
            # Two old complaints may stay open by their unique, page-specific label.
            # This pairing supplies no confirmed pin or resolution evidence.
            return norm(p.get("label")) == norm(c.get("label")) in ctx.unique_legacy_labels
        return False
    complete = getattr(ctx, "complete", None)
    return bool(complete and complete(p.get("kind")))


_VIDX = {}


def _verified_index(verified):
    """The verified list by (source, pin, hash) and by (source, hash), built once per list (fifth
    review: each complaint had scanned the whole list)."""
    hit = _VIDX.get("last")
    if hit and hit[0] is verified and hit[1] == len(verified):
        return hit[2], hit[3]
    by_t, by_q = {}, {}
    for v in verified:
        t = entry_triple(v)
        if t:
            by_t.setdefault(t, []).append(v)
            by_q.setdefault((t[0], t[2]), []).append(v)
    _VIDX["last"] = (verified, len(verified), by_t, by_q)
    return by_t, by_q


def _as_item(item, v):
    """A verified entry as an item of the complaint's kind at the entry's place, for may_cross."""
    return dict(item, footnote=v.get("footnote"), pin=v.get("pin"), quoteHash=v.get("quoteHash"))


def changed_pin_ok(item):
    """A complaint about the pin itself (a pincite_off finding, or a verify-pass metadata finding
    whose field is the pin), whose fix is a changed pin."""
    return (item.get("kind") == "quote" and item.get("verdict") == "pincite_off") or (
        item.get("kind") == "metadata" and str(item.get("field") or "").strip().lower() == "pin")


def pin_verified(coverage, item, at=None, free=()):
    """Was this pin complaint's quotation judged again, and judged RIGHT? Only an entry in
    coverage.metadata.verified with the same source, pin and quotation hash and the judgment
    'confirmed' (fifth review: an entry judged 'elsewhere' had resolved a pin still wrong), at the
    finding's footnote, or at another when may_cross allows it. Also (fifth review, the ordinary
    rerun) a complaint about the pin itself is acted on when the same quotation of the same source,
    standing once at its footnote in each file (once in each whole draft if the footnote differs),
    now cites another pin and that pin was confirmed: the cited pin changed and the new one is
    right. A finding without all three, or a file without the list, is never resolved. `free` is a
    Moves (diff passes one) or, from an older caller, a set of triples."""
    m = coverage.get("metadata") if isinstance(coverage, dict) else None
    verified = m.get("verified") if isinstance(m, dict) else None
    t = triple(item)
    fn = str(at if at is not None else item.get("footnote") or "")
    if not t or not fn or not isinstance(verified, list):
        return False
    ctx = free if isinstance(free, Moves) else Moves(cur_meta={"coverage": coverage}, triples=free or ())
    if not isinstance(free, Moves):
        ctx.partial = bool(coverage.get("partial"))
    by_t, by_q = _verified_index(verified)
    here = dict(item, footnote=fn)
    if ctx.partial or ctx.cur_occ is None:
        return False
    entries = by_t.get(t, ())
    occurrences = ctx.current_by_triple.get(t, ())
    # Each occurrence needs its own confirmed receipt. Old rows without unit IDs
    # can establish one occurrence per place only.
    at_place = Counter(place(o) for o in occurrences)
    def occurrence_key(row):
        location = place(row)
        unit = (row.get("unit") or "") if at_place[location] > 1 else ""
        return location, unit
    if occurrences and entries and all(judged_right(v) for v in entries):
        counts = Counter(map(occurrence_key, occurrences))
        if (all(n == 1 for n in counts.values()) and counts == Counter(map(occurrence_key, entries))
                and any(may_cross(here, _as_item(item, v), ctx) for v in entries)):
            return True
    if not changed_pin_ok(item):
        return False
    q = (t[0], t[2])
    for v in by_q.get(q, ()):
        if (not judged_right(v) or pin_id(v.get("pin")) == t[1]
                or len(by_t.get(entry_triple(v), ())) != 1):
            continue
        vf = _fn(v)
        if vf == fn:
            # (sixth review) the same number is not the same note: an inserted note quoting the
            # same words takes the number while the original, still at the old pin and not judged,
            # moves on. The quotation must stand once in each whole draft (Moves.quotations), as
            # at another number; a partial run, or a file without the lists, declines.
            before, now = ctx.rows_at("prev", q, fn), ctx.rows_at("cur", q, fn)
            if q in ctx.quotations and before == [t[1]] and now == [pin_id(v.get("pin"))]:
                return True
        elif may_cross(here, _as_item(item, v), ctx, by="quotation"):
            if ctx.rows_at("prev", q, fn) == [t[1]] and ctx.rows_at("cur", q, vf) == [pin_id(v.get("pin"))]:
                return True
    return False


def covered(coverage, item, at=None, free=()):
    """Was this earlier finding checked again by the current run? (1.6.38)

    `coverage` is the current findings file's `coverage` export: per kind, `all` (the pass covered
    the whole draft and everything it was given reached a verdict) and, where a finding of the
    kind has a per-item identity, `checked` (what reached a verdict, keyed like key_of without
    the verdict). No coverage export (a file written before 1.6.38), a kind it does not name, or
    an item not in `checked` means not rechecked: such a finding is never called resolved.
    Seventh review: every kind needs positive evidence (see the branches); `all` only ever
    narrows. `free` (diff's Moves) also carries `cur_quotes`, `cur_cm` and `present`."""
    if not coverage:
        return False
    if is_pin_complaint(item):
        # fourth review: one rule for a pin complaint in either list
        return pin_verified(coverage, item, at, free)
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
        # Without that list the finding is not rechecked. A verify-pass
        # finding (a pin, a parenthetical) is about one quotation: it was checked again only if the
        # verify pass judged that quotation's pin again this run (coverage.metadata.verified:
        # {source, footnote, pin, quoteHash}; a Zotero or local sweep match is never in it).
        # A file without that list resolves no verify-pass finding (second review of the merge:
        # metadata.all, and then a source-level list, had resolved a pin no one compared again).
        # (a verify-pass finding is a pin complaint, judged above by pin_verified: the entry must
        # be the same quotation, not only the same place; third review of the merge)
        # (seventh review) the list is required: a file without it resolves no existence-pass
        # finding (metadata.all had stood in for it, an absence-based answer)
        checked = cov.get("checked")
        key = norm(item.get("sourceKey")) or label_prefix(item)
        return isinstance(checked, list) and bool(key) and any(isinstance(c, str) and norm(c) == key for c in checked)
    # Seventh review: positive evidence for every kind. `all` (the pass covered the whole draft)
    # no longer resolves anything by itself: a whole-draft pass that simply does not mention a
    # complaint has not shown that it looked at that thing and found it right (an italicised
    # 'supra' the extractor missed had resolved an unchanged complaint that way).
    whole = cov.get("all") is True and not coverage.get("partial")
    checked = cov.get("checked")
    checked = checked if isinstance(checked, list) else []
    if kind == "quote":
        # the same words of the same source judged again; or, for a complaint about the words, on a
        # whole-draft pass, the source's own words at that place (the finding's sourceText) judged
        # as a quotation of the same source, with no complaint about that quotation now: the
        # misquotation was corrected to what the source says
        quote, source = norm(item.get("quote")), norm(item.get("source"))
        if not quote or not source:
            return False
        if any(isinstance(c, dict) and norm(c.get("quote")) == quote and norm(c.get("source")) == source for c in checked):
            return True
        said = norm(item.get("sourceText"))
        if not (whole and said and item.get("verdict") != "pincite_off"):
            return False
        busy = getattr(free, "cur_quotes", set())
        return any(isinstance(c, dict) and norm(c.get("source")) == source and len(norm(c.get("quote"))) >= 20
                   and norm(c.get("quote")) in said and (norm(c.get("quote")), source) not in busy for c in checked)
    if kind in ("existence", "secondary"):
        cite = norm(item.get("cite") or item.get("source"))
        return bool(cite) and any(isinstance(c, str) and norm(c) == cite for c in checked)
    if kind == "case-metadata":
        # the same cite's field compared again with the draft's same value; or, on a whole-draft
        # pass, compared with another value (the draft was corrected) and no complaint about that
        # cite's field now
        field, cite, draft = item.get("field") or "", norm(item.get("cite")), norm(item.get("draft"))
        if not cite or field not in ("name", "year"):
            return False
        mine = [c for c in checked if isinstance(c, dict) and norm(c.get("cite")) == cite and c.get(field) is not None]
        if any(norm(str(c.get(field))) == draft for c in mine):
            return True
        return bool(whole and mine) and (cite, field) not in getattr(free, "cur_cm", set())
    if kind == "supra":
        # a whole-draft run that read every supra reference (`all`: none it could not read) and
        # read one by this name and judged its target right (`checked`); diff also holds back any
        # complaint while the current run reports one about the same name (supra_rival)
        name = norm(item.get("claims"))
        return bool(whole and name and not cov.get("unread")) and any(isinstance(c, dict) and norm(c.get("name")) == name for c in checked)
    if kind == "form":
        # a whole-draft linter pass (every note read, nothing cut off) over a draft that still
        # holds the find-string: the linter read that text and no longer complains of it. Without
        # the draft (--draft) whether the text is still there is unknown, so not rechecked; text
        # that is gone is the drop check's business, never 'resolved'.
        present = getattr(free, "present", None)
        find = str(item.get("find") or "")
        return bool(whole and present and len(compact(find)) >= 8 and present(find))
    return False


# ---- findings whose text is gone from the draft (2026-12-11) -------------------------------------
FN_MARK = re.compile(r"\[\[FN:[^\]]*\]\]")
# words that locate nothing on their own: signals, short-form words, articles
GENERIC = {"id", "ibid", "supra", "infra", "note", "notes", "at", "see", "cf", "e", "g", "eg", "accord", "also",
           "but", "compare", "with", "and", "the", "of", "a", "an", "in", "on", "to", "for", "by", "contra",
           "generally", "n", "nn", "p", "pp", "hereinafter", "et", "al", "v", "vs"}
# a reporter-style citation: volume, an abbreviation that starts with a capital, page. Fifth review:
# each piece of the abbreviation must end at a period, a space or a digit, so a run of letters is
# one piece and cannot be split many ways (with re.I, '2024 ' and a 48-letter token had taken 0.7 s).
# Sixth review: every run of spaces inside the abbreviation is taken whole ('(?=\S)' after it), so
# the spaces before the page cannot be shared out between two quantifiers ('2024 Arbor', 3,200
# spaces and '!' had taken time growing with the square of the spaces).
_CORE = r"(?<![\w.])(\d{1,4})\s+((?:[A-Z][A-Za-z&']*(?:\.\s*(?=\S)|\s+(?=\S)|(?=\d))(?:\d[a-z]{1,2}\.?\s*(?=\S))?){1,8}?)\s*(\d{1,6})(?!\w)"
CORE = re.compile(_CORE)
CORE_ANYCASE = re.compile(_CORE, re.I)
WINDOW = 4


def _fold(s):
    s = unicodedata.normalize("NFKD", FN_MARK.sub(" ", str(s or "")))
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def compact(s):
    """`norm` with the spaces taken out (accents folded first): the form both sides are compared in."""
    return "".join(ch for ch in _fold(s).casefold() if ch.isalnum())


def _tokens(s):
    return norm(_fold(s)).split()


def _substance(tokens):
    return [t for t in tokens if t not in GENERIC and (len(t) >= 3 or (t.isdigit() and len(t) >= 2))]


def qualifies(anchor):
    """Is this enough text for its absence to prove the finding's text is gone? A reporter-style
    citation is (or a lower-case source key that is one whole: '34 yale lj 7'); otherwise at least
    12 letters and digits and two words of substance."""
    if not str(anchor or "").strip():
        return False
    if CORE.search(_fold(anchor)) or CORE_ANYCASE.fullmatch(_fold(anchor).strip()):
        return True
    return len(compact(anchor)) >= 12 and len(_substance(_tokens(anchor))) >= 2


def probes(anchor):
    """The compact strings any one of which, found in the draft, shows this text is still there:
    the whole of it; every run of WINDOW consecutive words with two of substance; each
    reporter-style citation in it and its short form ('<vol> <reporter> at')."""
    out = set()
    whole = compact(anchor)
    if whole:
        out.add(whole)
    toks = _tokens(anchor)
    for i in range(0, max(0, len(toks) - WINDOW) + 1):
        w = toks[i:i + WINDOW]
        if len(w) == WINDOW and len(_substance(w)) >= 2:
            out.add("".join(w))
    for m in CORE_ANYCASE.finditer(_fold(anchor)):
        vol, rep, page = compact(m.group(1)), compact(m.group(2)), compact(m.group(3))
        if vol and rep and page:
            out.add(vol + rep + page)
            out.add(vol + rep + "at")
    return out


def drop_anchors(item):
    """The locating texts that must all be gone before this finding is dropped, or None when the
    finding cannot be dropped (a kind the rule does not cover, or too little text to look for)."""
    kind = item.get("kind") or ""
    s = lambda f: str(item.get(f) or "").strip()
    find = [s("find")] if s("find") else []
    if kind == "quote":
        # the quoted words and the citation of the source; `source` is the agent's description of
        # the source, so only a reporter-style citation in it is evidence of the citation's absence.
        # Seventh review: when it holds none (the agent named the source by a URL), the ledger key
        # of the source as the draft cites it ('40 example l j 200', the workflow's `ledgerKey`, or
        # `sourceKey`) stands in, if it is a reporter-style key; otherwise never dropped, as before.
        if not qualifies(s("quote")):
            return None
        if CORE.search(_fold(s("source"))):
            return [s("quote"), s("source")] + find
        key = s("ledgerKey") or s("sourceKey")
        if key and CORE_ANYCASE.fullmatch(_fold(key).strip()):
            return [s("quote"), key] + find
        return None
    if kind == "citation":
        return [s("source")] + find if find and qualifies(find[0]) and qualifies(s("source")) else None
    if kind == "form":
        return find if find and qualifies(find[0]) else None
    if kind in ("existence", "history", "treatment", "case-metadata"):
        return [s("cite")] + find if qualifies(s("cite")) else None
    if kind == "secondary":
        return [s("source")] + find if qualifies(s("source")) else None
    if kind == "supra":
        claims = s("claims")
        if item.get("supraNote") in (None, "") or len(compact(claims)) < 4 or not _substance(_tokens(claims)):
            return None
        # (sixth review) 'Name, supra note' without the number: an inserted note renumbers the
        # reference ('supra note 2' becomes 'supra note 3') while it still points at the same
        # wrong target, so the old number's absence proves nothing
        return ["%s supra" % _substance(_tokens(claims))[-1]] + find
    if kind in SUPPORT_KINDS:
        return [s("claim"), s("source")] + find if qualifies(s("claim")) and qualifies(s("source")) else None
    if kind == "metadata":
        src = str(item.get("sourceKey") or "").strip() or label_prefix(item)
        return [src] + find if qualifies(src) else None
    return None


def find_all(hay, needles, visible=None):
    """The needles that occur in `hay`, found in ONE pass over it (Aho-Corasick; seventh review: each
    distinct probe had searched the whole draft, so the time grew with the draft times the probes).
    Time is linear in the draft plus the needles' total length. An empty needle is never found."""
    goto, fail, out = [{}], [0], [None]
    for n in set(needles):
        if not n:
            continue
        s = 0
        for ch in n:
            nxt = goto[s].get(ch)
            if nxt is None:
                goto.append({})
                fail.append(0)
                out.append(None)
                nxt = len(goto) - 1
                goto[s][ch] = nxt
            s = nxt
        out[s] = n
    # breadth-first fail links; `link[s]` is the nearest state on s's fail chain that ends a needle
    link = [0] * len(goto)
    queue = list(goto[0].values())
    for s in queue:
        fail[s] = 0
    qi = 0
    while qi < len(queue):
        r = queue[qi]
        qi += 1
        for ch, s in goto[r].items():
            queue.append(s)
            f = fail[r]
            while f and ch not in goto[f]:
                f = fail[f]
            fail[s] = goto[f].get(ch, 0) if goto[f].get(ch, 0) != s else 0
            link[s] = fail[s] if out[fail[s]] is not None else link[fail[s]]
    found, seen = set(), [False] * len(goto)
    s = 0
    first_reading = True
    for ch in hay:
        if ch == "|":
            first_reading = False
        while s and ch not in goto[s]:
            s = fail[s]
        s = goto[s].get(ch, 0)
        t = s if out[s] is not None else link[s]
        while t and not seen[t]:
            seen[t] = True
            found.add(out[t])
            if visible is not None and first_reading:
                visible.add(out[t])
            t = link[t]
    return found


def locating_texts(item):
    anchors = drop_anchors(item)
    if not anchors:
        return None
    if item.get("kind") == "supra":
        # The target work can remain in its own note after this reference disappears.
        return anchors
    if "quotes" in item:
        if not isinstance(item["quotes"], list):
            return None
        anchors.extend(item["quotes"])
    for field in ("find", "quote", "cite", "sourceKey", "resolved_source_label", "claim", "source"):
        value = item.get(field)
        if value and value not in anchors:
            anchors.append(value)
    return anchors


ELLIPSIS = re.compile(r"…|\.\s*\.\s*\.")


def word_probes(item):
    """Saved wording of one quotation. Every substantial part must disappear."""
    if item.get("kind") != "quote" or item.get("verdict") not in WORD_VERDICTS:
        return set()
    quote = item.get("quote")
    if not isinstance(quote, str) or ("quotes" in item and item["quotes"] != [quote]):
        # Legacy Codex units can join several candidate quotations in the quote field.
        return set()
    whole = compact(quote)
    if len(whole) < 20 or len(_substance(_tokens(quote))) < 2:
        return set()
    return {part for part in map(compact, ELLIPSIS.split(quote)) if len(part) >= 12}


def item_probes(item):
    """Every locating text and word probe for the shared draft search."""
    out = word_probes(item)
    for a in locating_texts(item) or ():
        if not isinstance(a, str):
            continue
        out |= probes(a) | {compact(a)}
    out.discard("")
    return out


def text_gone(item, hay, cache=None):
    """True only when the finding has enough locating text and none of it is in the draft. `hay`
    is the compact draft (its readings joined by '|', which no probe contains); `cache` (a dict the
    caller keeps) remembers each probe's answer, so a probe shared by many findings is searched for
    once (fifth review: the check had searched the whole draft for every probe of every finding).
    Seventh review: diff fills the cache for every probe of every finding in one find_all pass."""
    anchors = locating_texts(item)
    if not anchors:
        return False
    cache = {} if cache is None else cache
    for a in anchors:
        if not isinstance(a, str) or not compact(a):
            return False
        whole = compact(a)
        for p in [whole] + sorted(probes(a) - {whole}, key=len, reverse=True):
            if not p:
                continue
            if p not in cache:
                cache[p] = p in hay
            if cache[p]:
                return False
    return True


W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_texts(data):
    """The draft's body, footnotes and endnotes read two ways (fifth review), each a string:
      shown: what a reader sees, w:t of runs not hidden (w:vanish), field RESULTS included, field
        INSTRUCTIONS (w:instrText, w:delInstrText; a w:fldSimple's instruction is an attribute) and
        tracked deletions left out: 'supra note ' REF _Ref7098 \\h '2' had read as
        'note REF _Ref7098 h 2', and the finding about 'supra note 2' was dropped;
      with_deleted: shown plus tracked deletions. A deletion not yet accepted is still in the
        document, struck through, so a finding about text that survives only as a tracked deletion
        stays not rechecked, never dropped (the conservative choice).
      original (sixth review): the text before the pending changes, tracked insertions
        (w:ins, w:moveTo) left out and deletions (w:delText, w:moveFrom) kept. Replacing 'Arbor'
        by 'Birch' under Track Changes had read 'ArborBirch, supra note 2' in with_deleted and
        'Birch, supra note 2' in shown, so 'Arbor, supra note 2' looked gone while the deletion
        was still pending.
    Instructions and hidden text are in none. The text counts as present if it is in any
    reading. Raises on anything unreadable."""
    W = W_NS
    z = zipfile.ZipFile(io.BytesIO(data))
    names = set(z.namelist())
    if "word/document.xml" not in names:
        raise ValueError("no word/document.xml")
    shown, deleted, original = [], [], []
    INS = (W + "ins", W + "moveTo")

    styles, defaults = {}, {}
    default_hidden = False
    def on(prop):
        return prop is not None and str(prop.get(W + "val", "true")).lower() not in ("0", "false", "off")
    if "word/styles.xml" in names:
        style_doc = ET.fromstring(z.read("word/styles.xml"))
        default_hidden = on(style_doc.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr/{W}vanish"))
        for style in style_doc.findall(W + "style"):
            key = style.get(W + "styleId")
            styles[key] = style
            if style.get(W + "default") in {"1", "true", "on"}:
                defaults[style.get(W + "type")] = key

    def styled_hidden(hidden, properties, tag, kind):
        ref = properties.find(W + tag) if properties is not None else None
        key = ref.get(W + "val") if ref is not None else defaults.get(kind)
        seen = set()
        while key and key in styles:
            if key in seen:
                raise ValueError("cyclic Word style")
            seen.add(key)
            style = styles[key]
            if on(style.find(f"{W}rPr/{W}vanish")):
                hidden = not hidden  # toggle in styles; direct formatting below is absolute
            parent = style.find(W + "basedOn")
            key = parent.get(W + "val") if parent is not None else None
        return hidden

    def walk(el, hidden, inserted=False, removed=False):
        tag = el.tag
        if tag == W + "altChunk":
            raise ValueError("unsupported embedded draft content")
        inserted = inserted or tag in INS
        removed = removed or tag in (W + "del", W + "moveFrom", W + "delText")
        if tag == W + "p":
            hidden = styled_hidden(default_hidden, el.find(W + "pPr"), "pStyle", "paragraph")
        if tag == W + "r":
            rpr = el.find(W + "rPr")
            hidden = styled_hidden(hidden, rpr, "rStyle", "character")
            direct = rpr.find(W + "vanish") if rpr is not None else None
            if direct is not None:
                hidden = on(direct)
        value = ""
        if tag in (W + "t", W + "delText"):
            value = el.text or ""
        elif tag in (W + "p", W + "tab", W + "br", W + "cr"):
            value = " "
        elif tag == W + "noBreakHyphen":
            value = "-"
        if value and not hidden:
            deleted.append(value)
            if not removed:
                shown.append(value)
            if not inserted:
                original.append(value)
        for ch in el:
            walk(ch, hidden, inserted, removed)

    stories = sorted(name for name in names if re.fullmatch(r"word/(?:header|footer)\d+\.xml", name))
    for part in ["word/document.xml", "word/footnotes.xml", "word/endnotes.xml", *stories]:
        if part in names:
            walk(ET.fromstring(z.read(part)), False, False)
    return ["".join(shown), "".join(deleted), "".join(original)]


# Markdown as rendered (fifth review): a link shows its words, not its address; a reference
# definition, an HTML comment or tag and a footnote marker show nothing. Emphasis marks and other
# punctuation are already dropped by `compact`. Bounded patterns, one pass each.
MD_RENDER = [
    (re.compile(r"<!--.{0,2000}?-->", re.S), " "),
    (re.compile(r"^[ ]{0,3}\[(?!\^)[^\]\n]{1,200}\]:[ \t]*\S[^\n]{0,500}$", re.M), " "),
    (re.compile(r"\]\(\s*<?[^()\s<>]{0,2000}>?(?:\s+(?:\"[^\"\n]{0,300}\"|'[^'\n]{0,300}'|\([^()\n]{0,300}\)))?\s*\)"), "]"),
    (re.compile(r"\]\[[^\]\n]{0,200}\]"), "]"),
    (re.compile(r"\[\^[^\]\s]{1,50}\]:?"), " "),
    (re.compile(r"</?[A-Za-z][A-Za-z0-9-]{0,20}(?:\s[^<>\n]{0,300})?/?>"), " "),
]


def _md_texts(text):
    """The Markdown draft as rendered: what a reader sees (a link destination is not seen, so words
    left only in an address keep nothing). Seventh review: the first reading is md_render's, the
    one function the extractor uses too (links with parentheses or angle brackets in the address,
    emphasis, code spans, escapes, entities; tested against Pandoc). The earlier readings are kept
    after it, since a reading can only add presence, never take it away."""
    shown = text
    for rx, rep in MD_RENDER:
        shown = rx.sub(rep, shown)
    # (sixth review) a character entity renders as its character: 'supra note&nbsp;2' shows a
    # no-break space, and '&nbsp;' had compared as the letters 'nbsp'. The reading as written is
    # kept too (a reading can only add presence, never take it away).
    readings = [md_render.render_document(text), html.unescape(shown), shown]
    # The simple reading omits note calls. Use the GFM reader as well so literal
    # syntax inside code, nested links and escaped punctuation stay visible.
    pandoc = shutil.which("pandoc")
    if pandoc:
        rendered = subprocess.run([pandoc, "--sandbox", "--from=gfm", "--to=plain", "--wrap=none"],
                                  input=text, text=True, encoding="utf-8", capture_output=True, check=True)
        readings.insert(0, rendered.stdout)
    elif re.search(r"[\\\\`~]|^ {4}|^\\t", text, re.M):
        # Where the lightweight reader cannot interpret literal syntax, its
        # presence in the source is enough to keep the earlier finding.
        readings.append(html.unescape(text))
    return readings


def read_draft(path, cur_meta, prev_meta=None):
    """{"text": the draft's text, or None, "reason": why the check will not run, or None}. The
    draft must be the one the current run checked: its SHA-256 is the current file's
    snapshotSha256. It must also differ from the previous report's draft."""
    refuse = lambda why: {"text": None, "reason": why}
    if not path:
        return refuse("no draft path was given")
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        return refuse("the draft could not be read (%s)" % e.__class__.__name__)
    expected = str((cur_meta or {}).get("snapshotSha256") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        return refuse("the current findings file gives no draft SHA-256 to check the draft against")
    if hashlib.sha256(data).hexdigest() != expected:
        return refuse("the draft given is not the one this run checked (its SHA-256 differs)")
    previous = str((prev_meta or {}).get("snapshotSha256") or "").strip().lower()
    unchanged = previous == expected if re.fullmatch(r"[0-9a-f]{64}", previous) else None
    low = str(path).lower()
    try:
        if low.endswith(".docx"):
            texts = _docx_texts(data)
        elif low.endswith((".md", ".markdown")):
            texts = _md_texts(data.decode("utf-8"))
        elif low.endswith(".txt"):
            texts = [data.decode("utf-8")]
        else:
            return refuse("the draft is not a .docx, .md or .txt file")
    except Exception as e:  # a damaged file of any kind: drop nothing
        return refuse("the draft could not be read (%s)" % e.__class__.__name__)
    if not compact(texts[0]):
        return refuse("the draft has no text")
    # text: what a reader sees; texts: every reading, any one of which keeps a finding (fifth review)
    return {"text": texts[0], "texts": texts, "reason": None, "unchanged": unchanged}


def draft_hay(draft):
    """The compact form of every reading of the draft, joined by '|' (no probe holds one)."""
    if not isinstance(draft, dict):
        return ""
    texts = draft.get("texts")
    if not isinstance(texts, list) or not texts:
        texts = [draft.get("text") or ""]
    return "|".join(c for c in (compact(t) for t in texts) if c)


def _own_texts(groups):
    """Every text the current run itself reported (a quotation's words, a find-string) long enough
    to look for (8 letters and digits), in file order."""
    out = []
    for group in groups:
        for items in group.values():
            for it in items:
                for f in (("quote", "find") if it.get("kind") == "quote" else ("find",)):
                    t = str(it.get(f) or "")
                    if len(compact(t)) >= 8:
                        out.append(t)
    return out


def _own_text_missing(groups, hay):
    """The first text the current run itself reported (a quotation's words, a find-string) that is
    not in the draft, or None. Such text came from the draft the run read, so its absence means
    this is not that draft, or this script did not read all of it. (diff searches for them all in
    one find_all pass; this is kept for callers.)"""
    own = _own_texts(groups)
    found = find_all(hay, {compact(t) for t in own})
    return next((t for t in own if compact(t) not in found), None)


def diff(prev, cur, prev_meta=None, cur_meta=None, cur_confirm=None, draft=None, unit_rechecked=None):
    """Use per-unit support, per-citation history/treatment and (1.6.38) per-kind `coverage`
    to decide whether an absent finding was rechecked. Missing coverage is unknown, including
    in older exports, so the finding is not rechecked; support retains its legacy scope fallback.
    `cur_confirm` (1.6.43) holds the current file's items to confirm by key: an earlier metadata
    finding that is absent from `cur` but has an item to confirm with its key is still open.
    `draft` (2026-12-11) is read_draft's result, or None: given, an earlier finding that would be
    not rechecked and whose text is gone from the draft is listed under `dropped_gone` instead,
    and `drop_check` says whether the check ran; None leaves the result exactly as before."""
    cs = (cur_meta or {}).get("support") or {}
    ps = (prev_meta or {}).get("support") or {}
    read = cs.get("read") if isinstance(cs.get("read"), list) else None
    # Per item when the current run exported what it read: the prior finding was rechecked
    # only if a unit with the same source and claim was actually read this run. Without that
    # list (older findings files) it is not rechecked (seventh review: the fallback "pass ran,
    # same scope, and complete" rested on absence alone).

    coverage = (cur_meta or {}).get("coverage")
    coverage = coverage if isinstance(coverage, dict) else None

    def rechecked(item):
        if unit_rechecked is not None:
            answer = unit_rechecked(item, free)
            if answer is not None:
                return answer
        if item.get("kind") in ("history", "treatment"):
            cases = ((cur_meta or {}).get("history") or {}).get("cases") or []
            field = "historyChecked" if item["kind"] == "history" else "treatmentChecked"
            cite = norm(item.get("cite") or item.get("source"))
            return bool(cite) and any(norm(c.get("cite")) == cite and c.get(field) is True for c in cases)
        if item.get("kind") not in SUPPORT_KINDS:
            return covered(coverage, item, free=free)
        if read is None:
            # (seventh review) without the list of units read, nothing shows this unit was read:
            # the legacy 'pass ran, same scope, complete' fallback resolved on absence alone
            return False
        src, claim = norm(item.get("source")), norm(item.get("claim"))
        return bool(src and claim) and any(norm(r.get("source")) == src and norm(r.get("claim")) == claim for r in read)

    P, C, CF = _groups(prev), _groups(cur), _groups(cur_confirm)
    # (fifth review) what may stand at another footnote number, and the one rule that says so
    # (may_cross): the triples and quotations unique in both drafts (Moves), whether the current
    # run was partial, which labels are boilerplate (shared by two or more items in either file),
    # and whether the current run's pass of a kind covered the whole draft
    prev_all = [p for k in P for p in P[k]]
    cur_all = [c for g in (C, CF) for k in g for c in g[k]]
    free = Moves(prev_all, cur_all, prev_meta, cur_meta)
    if coverage is None:
        free.partial = True
    def complete(kind):
        if coverage and not coverage.get("partial", True) and kind in coverage.get("reported_kinds", []):
            return True  # the whole run explicitly reported this complaint again
        if kind in SUPPORT_KINDS:
            return bool(cs.get("ran")) and cs.get("complete") is True and read is not None
        cov_k = (coverage or {}).get(kind)
        return isinstance(cov_k, dict) and cov_k.get("all") is True
    free.complete = complete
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
            # (fourth review) the same label is not enough when both give a pin or a quotation
            # hash and they differ: those are two complaints, each with its own outcome
            hit = next((it for it in pool if id(it) not in claimed and legacy_key(it) == lk
                        and not (names_source(p) and names_source(it)) and pins_agree(p, it)
                        and may_cross(p, it, free)), None)
            if hit is not None:
                claimed.add(id(hit))
                matched.add(id(p))
                by_legacy.append((p, hit))
    resolved, not_rechecked = [], []
    read_notes = coverage.get("footnotes") if coverage and coverage.get("partial") else None
    read_notes = {str(n) for n in read_notes} if isinstance(read_notes, list) else None
    # Which earlier item a current one is (second review of the merge): only an identity the
    # files state, never a guess. A current item of a key the earlier file gives (a finding, or an
    # item to confirm on an earlier metadata finding's key) is the earlier item
    #   - at its footnote and location with the same label;
    #   - else at its footnote and location with the same `field` (the bibliographic element the
    #     workflow says the complaint is about: year, author, pin, ...), when it is the only earlier
    #     and the only current item there with that field;
    #   - else (fourth review) the earlier item with the same source, pin and quotation hash at
    #     another footnote, when that triple stands at one footnote in each file (free_triples) and
    #     it is the only earlier and the only current item of the key with it, fields not differing;
    #   - else an earlier item with its label at another place (one complaint, word for word, at
    #     notes 10 and 20 then 11 and 21: in file order, as many as both sides have).
    # Two items whose pins (or quotation hashes) differ never pair (third review of the merge).
    # Words in common and file order alone never pair anything. An earlier item left unpaired in a
    # key that still has an unpaired current item (a finding reworded with no field to say what it
    # is about, an item to confirm) is not rechecked: the current item may be that complaint, so it
    # is neither resolved nor shown by the current item; only a current item whose field differs
    # from the earlier item's leaves it to be judged. Otherwise an unpaired earlier item is
    # resolved when it was checked again and not rechecked when not. A current finding is still
    # open only when it pairs with an earlier one; one that pairs with none is new, even when its
    # key was there before (fourth review). An item to confirm is listed only when paired.
    field = lambda a: str(a.get("field") or "").strip().lower()

    def same_label(p, c):
        # the same words; or an earlier label of exactly 200 characters that is the current label
        # cut there (the export before 1.6.40 cut every metadata label at 200)
        lp, lc = str(p.get("label") or ""), str(c.get("label") or "")
        return pins_agree(p, c) and (norm(lp) == norm(lc) or (len(lp) == 200 and len(lc) > 200 and norm(lc[:200]) == norm(lp)))

    # an unpaired current item may be any earlier item of its key, unless both name their field and
    # the fields differ (a translator to confirm is not the earlier year finding) or both give a pin
    # or quotation hash and they differ
    could_be = lambda p, c: pins_agree(p, c) and not (field(c) and field(p) and field(c) != field(p))

    pairs, handled, leftover, blocked = {}, set(), [], []
    for k in P:
        hard = C.get(k, []) if k in C else []
        soft = [it for it in CF.get(k, ()) if id(it) not in claimed] if any(i.get("kind") == "metadata" for i in P[k]) else []
        group = hard + soft
        if not group:
            continue
        handled.add(k)
        paired, pair = set(), {}
        if not any(p.get("kind") == "metadata" for p in P[k]):
            # Any other kind's key is the complaint itself (the same words, source and verdict; the
            # same find-string and problem): every item of it is the same finding, so the items
            # pair at their place first and then in file order.
            for c in group:
                there = [p for p in P[k] if id(p) not in paired and where(p) == where(c) and pins_agree(p, c)]
                if there:
                    pair[id(c)] = there[0]
                    paired.add(id(there[0]))
            for c in group:
                if id(c) not in pair:
                    p = next((p for p in P[k] if id(p) not in paired and pins_agree(p, c) and may_cross(p, c, free)), None)
                    if p is not None:
                        pair[id(c)] = p
                        paired.add(id(p))
            # (fifth review) an earlier item the rule kept from a current item of its key at
            # another note may be that item: not rechecked, never resolved
            loose_k = [c for c in group if id(c) not in pair]
            for p in (p for p in P[k] if id(p) not in paired):
                (blocked if any(pins_agree(p, c) for c in loose_k) else leftover).append(p)
            pairs.update({id(c): (c, pair[id(c)]) for c in group if id(c) in pair})
            continue
        for c in group:
            same = [p for p in P[k] if id(p) not in paired and where(p) == where(c) and same_label(p, c)]
            if same:
                pair[id(c)] = same[0]
                paired.add(id(same[0]))
        for c in group:
            f = field(c)
            if id(c) in pair or not f:
                continue
            there = [p for p in P[k] if id(p) not in paired and where(p) == where(c) and field(p) == f and pins_agree(p, c)]
            rivals = [x for x in group if id(x) not in pair and where(x) == where(c) and field(x) == f]
            if len(there) == 1 and len(rivals) == 1:
                pair[id(c)] = there[0]
                paired.add(id(there[0]))
        for c in group:
            t = triple(c)
            if id(c) in pair or t not in free.triples:
                continue
            there = [p for p in P[k] if id(p) not in paired and triple(p) == t and could_be(p, c) and may_cross(p, c, free)]
            rivals = [x for x in group if id(x) not in pair and triple(x) == t]
            if len(there) == 1 and len(rivals) == 1:
                pair[id(c)] = there[0]
                paired.add(id(there[0]))
        labels = {}
        for c in group:
            if id(c) not in pair:
                labels.setdefault(norm(c.get("label")), []).append(c)
        for lab, cs_ in labels.items():
            for c in cs_:
                p = next((p for p in P[k] if id(p) not in paired and same_label(p, c) and may_cross(p, c, free)), None)
                if p is not None:
                    pair[id(c)] = p
                    paired.add(id(p))
        loose = [c for c in group if id(c) not in pair]
        # (fifth review) a current item at another note that the footnote rule says cannot be this
        # pin complaint does not hold it back: such a complaint is resolved only on an entry for its
        # own quotation at its own note (or one may_cross allows), which is direct evidence
        blocks = lambda p, c: could_be(p, c) and (not triple(p) or _fn(p) == _fn(c) or not _fn(p) or not _fn(c) or may_cross(p, c, free))
        for p in (p for p in P[k] if id(p) not in paired):
            (blocked if any(blocks(p, c) for c in loose) else leftover).append(p)
        pairs.update({id(c): (c, pair[id(c)]) for c in group if id(c) in pair})
    # (fifth review) Pin complaints of either kind (a verify-pass metadata finding, a pincite_off
    # quotation finding) about the same source, pin and quotation hash are one complaint, whatever
    # their keys: an earlier metadata complaint now reported as pincite_off (or the reverse) is
    # still open, not resolved and new. Only items no key paired, each the only one of its side
    # with that triple at that footnote (or, at another footnote, the only one of its side with the
    # triple, as may_cross allows); a metadata side must be about the pin (field 'pin' or none),
    # and the fields must not differ.
    xpaired = set()
    pin_side = lambda a: is_pin_complaint(a) and triple(a) and field(a) in ("", "pin")
    cand_p = [p for p in leftover if pin_side(p)]
    cand_p += [p for k in P if k not in handled for p in P[k] if id(p) not in matched and pin_side(p)]
    cand_c = [c for k in C for c in C[k] if id(c) not in pairs and id(c) not in claimed and pin_side(c)]
    if cand_p and cand_c:
        by_tp, by_tc = {}, {}
        for p in cand_p:
            by_tp.setdefault(triple(p), []).append(p)
        for c in cand_c:
            by_tc.setdefault(triple(c), []).append(c)
        for t, ps in by_tp.items():
            cs2 = by_tc.get(t, [])
            for p in ps:
                here_p = [x for x in ps if _fn(x) == _fn(p)]
                here_c = [c for c in cs2 if _fn(c) == _fn(p) and id(c) not in pairs]
                if len(here_p) == 1 and len(here_c) == 1 and could_be(p, here_c[0]):
                    c = here_c[0]
                elif len(ps) == 1 and len(cs2) == 1 and id(cs2[0]) not in pairs and could_be(p, cs2[0]) and may_cross(p, cs2[0], free):
                    c = cs2[0]
                else:
                    continue
                pairs[id(c)] = (c, p)
                xpaired.add(id(p))
        if xpaired:
            leftover = [p for p in leftover if id(p) not in xpaired]
            matched |= xpaired
    # Conservation, part one (fourth review): a pair is one complaint only if no pin or quotation
    # hash that both give differs, checked here apart from the pairing rules, so that a wrong
    # pairing cannot satisfy the check below. Under STRICT a breach raises; in use the pair is
    # undone and the current item is new; the earlier item of a pair by key is not rechecked, and
    # one matched by its legacy key is judged on its own with its key's other items, below.
    wrong = [cid for cid, (c, p) in pairs.items() if _conflict(p, c)] + [i for i, (p, c) in enumerate(by_legacy) if _conflict(p, c)]
    if wrong:
        if STRICT:
            raise AssertionError("findings_diff conservation: %d pair(s) join two different pins or quotations" % len(wrong))
        print("findings_diff: %d pair(s) joined two different pins or quotations and were undone" % len(wrong), file=sys.stderr)
        for cid in [cid for cid, (c, p) in pairs.items() if _conflict(p, c)]:
            not_rechecked.append(pairs.pop(cid)[1])
        for p, c in [x for x in by_legacy if _conflict(*x)]:
            by_legacy.remove((p, c))
            claimed.discard(id(c))
            matched.discard(id(p))
    # every current finding that stands for an earlier item is still open, each with its own text;
    # one that stands for none is new (fourth review), whether or not its key was there before
    new = [it for k in C for it in C[k] if id(it) not in claimed and id(it) not in pairs]
    still = [it for k in C for it in C[k] if id(it) in pairs] + [it for _, it in by_legacy]
    still += [c for k in CF for c in CF[k] if id(c) in pairs]
    # No renumbering is inferred (third review of the merge). A draft that repeats one complaint at
    # several notes need not repeat it in either report, so findings that appear to have moved
    # alike prove nothing about where an earlier note went: an earlier finding is judged at its own
    # footnote number, and on a partial pass one whose note the run did not read is not rechecked.
    # On a partial pass, a finding whose footnote the run did not read was not checked again,
    # whether or not the current file still reports its key (Codex review of the merge). An item
    # with no footnote (a metadata finding written before 1.6.40) is judged by its kind's coverage.
    visible = set()
    hay, reason, found, needles = "", None, set(), set()
    if draft is not None:
        hay = draft_hay(draft)
        reason = (draft.get("reason") if isinstance(draft, dict) else None) or (None if hay else "no draft text")
        if reason is None:
            own = _own_texts((C, CF))
            needles = {compact(t) for t in own}
            for p in prev_all:
                needles |= item_probes(p)
                if p.get("kind") == "form":
                    needles.add(compact(p.get("find")))
            needles.discard("")
            found = find_all(hay, needles, visible)
            missing = next((t for t in own if compact(t) not in found), None)
            if missing is not None:
                reason = "the draft lacks text the current run reported (%s)" % missing[:60]
    free.present = (lambda s: bool(compact(s)) and compact(s) in visible) if draft is not None and reason is None else None
    free.cur_quotes = {(norm(c.get("quote")), norm(c.get("source"))) for c in cur_all if c.get("kind") == "quote"}
    free.cur_cm = {(norm(c.get("cite")), c.get("field") or "") for c in cur_all if c.get("kind") == "case-metadata"}
    def seen_again(p):
        if coverage and coverage.get("partial") and not is_existence_meta(p):
            if not read_notes or where(p)[0] not in read_notes:
                return False
        return rechecked(p)
    # (sixth review) A supra complaint left unpaired while the current run reports an unpaired
    # complaint about the same name is not rechecked, never resolved: the current one may be the
    # same reference renumbered (an earlier file without targetHash keys by the number) or pointing
    # at a target whose text was edited. Only no current complaint about that name resolves it.
    supra_open = {norm(c.get("claims")) for k in C for c in C[k] if c.get("kind") == "supra" and id(c) not in pairs}
    supra_rival = lambda p: p.get("kind") == "supra" and norm(p.get("claims")) in supra_open
    for p in leftover:
        (resolved if seen_again(p) and not supra_rival(p) else not_rechecked).append(p)
    not_rechecked.extend(blocked)
    may_drop = set()  # not rechecked, and the current run reports nothing of the key
    for k in P:
        if k in handled:
            continue
        rest = [i for i in P[k] if id(i) not in matched]
        # one outcome per key: resolved only if every finding with the key was checked again
        if rest and any(supra_rival(i) for i in rest):
            not_rechecked.extend(rest)
        elif rest:
            if all(seen_again(i) for i in rest):
                resolved.extend(rest)
            else:
                not_rechecked.extend(rest)
                # (a key the current run reports is handled above, so this holds today; it is kept
                # so that no later change can drop a finding the current run may have reported)
                if k not in C and k not in CF:
                    may_drop.update(id(i) for i in rest)
    # Findings whose text is gone (2026-12-11): only with a draft that read_draft accepted, only
    # an item that would be not rechecked with no current item of its key, and only when every
    # locating text it carries is absent from the draft (text_gone).
    dropped, dropped_words, drop_check = [], [], None
    if draft is not None:
        if isinstance(draft, dict) and draft.get("unchanged") and reason is None:
            reason = "the draft is unchanged since the previous report"
        if reason is None:
            probe_cache = {n: n in found for n in needles}
            quote_coverage = (coverage or {}).get("quote")
            # An agent's echo can silently differ from a live misquotation. Only a
            # whole pass judging every quote would report that complaint again.
            check_words = (draft.get("unchanged") is False and (coverage or {}).get("partial") is False
                           and isinstance(quote_coverage, dict) and quote_coverage.get("all") is True)
            for item in not_rechecked:
                if id(item) not in may_drop:
                    continue
                if text_gone(item, hay, probe_cache):
                    dropped.append(item)
                elif check_words:
                    parts = word_probes(item)
                    if parts and parts.isdisjoint(found):
                        dropped.append(item)
                        dropped_words.append(item)
            gone = {id(p) for p in dropped}
            not_rechecked = [p for p in not_rechecked if id(p) not in gone]
        drop_check = {"ran": reason is None, "reason": reason}
    # a finding moved only when both files give it a footnote (1.6.40): a metadata finding written
    # before 1.6.40 has none, and its first footnote is not a move. Every current item is compared
    # with the earlier item it stands for (above), so two findings of one key moved from notes 10
    # and 20 to 11 and 21 are two moves.
    # (sixth review: the footnote as _fn reads it, from `footnote` or a 'n.N' location)
    moved = [(p, c) for c, p in pairs.values() if _fn(p) and _fn(c) and _fn(p) != _fn(c)]
    moved += [(p, it) for p, it in by_legacy if _fn(p) and _fn(it) and _fn(p) != _fn(it)]
    # Conservation (third review of the merge): every earlier item is in exactly one place, shown
    # by the current item it pairs with, matched by its legacy key, resolved, or not rechecked.
    # Under STRICT (the tests) a breach raises; otherwise a missing item is carried as not rechecked
    # and an item listed twice is kept once, so nothing earlier ever silently vanishes.
    seen = {}
    for p in [p for _, p in pairs.values()] + [p for p, _ in by_legacy] + resolved + not_rechecked + dropped:
        seen[id(p)] = seen.get(id(p), 0) + 1
    earlier = [p for k in P for p in P[k]]
    missing = [p for p in earlier if id(p) not in seen]
    twice = [p for p in earlier if seen.get(id(p), 0) > 1]
    if missing or twice:
        if STRICT:
            raise AssertionError("findings_diff conservation: %d earlier item(s) missing, %d listed twice" % (len(missing), len(twice)))
        print("findings_diff: %d earlier item(s) had no outcome and are listed as not rechecked" % len(missing), file=sys.stderr)
        not_rechecked.extend(missing)
        # an item in two lists keeps the safer one: shown or not rechecked before resolved
        once = {id(p) for _, p in pairs.values()} | {id(p) for p, _ in by_legacy}
        not_rechecked = [p for p in not_rechecked if not (id(p) in once or once.add(id(p)))]
        dropped = [p for p in dropped if not (id(p) in once or once.add(id(p)))]
        resolved = [p for p in resolved if not (id(p) in once or once.add(id(p)))]
    out = {"new": new, "still_open": still, "resolved": resolved, "not_rechecked": not_rechecked, "renumbered": moved}
    if drop_check is not None:
        out["dropped_gone"] = dropped
        out["drop_check"] = drop_check
        out["dropped_words"] = dropped_words  # Markdown line detail, excluded from --json
    return out


# Keep the Markdown helpers identical to the Claude plugin's findings_diff.py.
MD_ESCAPE = frozenset("\\`*_[]<>&|~$^#\"'")
MD_RUNS = {"-": 2, ".": 3}
_MD_WS = re.compile(r"\s+")
# explicit bidirectional controls: unseen, they reorder how the rest of the line displays
_MD_BIDI = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_MD_LIVE = re.compile(r"://|www\.|mailto:|xmpp:|\[\^", re.I)
_MD_LIST = re.compile(r"\d{1,9}[.)]")


def _md_code(word):
    """`word` as a code span, which every reader shows as it is and never links."""
    fence = "`" * (max((len(r) for r in re.findall(r"`+", word)), default=0) + 1)
    pad = " " if word.startswith("`") or word.endswith("`") else ""
    return fence + pad + word + pad + fence


def _md_word(word, first):
    """`word` (no white space) with a backslash before each character Markdown would read."""
    lead = _MD_LIST.match(word) if first else None
    marker = lead.end() - 1 if lead else -1
    out, i = [], 0
    while i < len(word):
        c = word[i]
        if c in MD_RUNS:
            j = i
            while j < len(word) and word[j] == c:
                j += 1
            esc = j - i >= MD_RUNS[c] or i == marker or (first and i == 0 and c == "-")
            out.append(("\\" + c if esc else c) * (j - i))
            i = j
            continue
        esc = c in MD_ESCAPE or i == marker or (first and i == 0 and c == "+")
        out.append("\\" + c if esc else c)
        i += 1
    return "".join(out)


def md_text(value, limit=None):
    """A value from findings.json as Markdown that shows exactly its text, bidirectional controls
    removed and white space folded: every run of white space one space, the ends trimmed, cut at
    `limit` characters; a word holding an address or a footnote mark as a code span, every other
    word escaped. An '@' with any character after it makes a code span even at the word's start:
    line() writes 'n.' right before a footnote value, and 'n.@evil.example' is an e-mail address
    to a GFM reader. A word starting with '^' is a code span too: line() writes '[' right before
    a kind."""
    s = _MD_WS.sub(" ", _MD_BIDI.sub("", "" if value is None else str(value))).strip()
    if limit is not None:
        s = s[:limit].rstrip()
    if not s:
        return ""
    return " ".join(_md_code(w) if _MD_LIVE.search(w) or "@" in w[:-1] or w.startswith("^")
                    else _md_word(w, k == 0)
                    for k, w in enumerate(s.split(" ")))


def line(it):
    fn = it.get("footnote")
    loc = f"n.{md_text(fn)}" if fn not in (None, "") else (md_text(it.get("location")) or "?")
    verdict = (": " + md_text(it["verdict"])) if it.get("verdict") else ""
    return f"- {loc} [{md_text(str(it.get('kind')))}{verdict}] {md_text(it.get('label') or '', 160)}"


def not_comparable(item):
    if item.get("kind") != "quote":
        return ""
    if is_pin_complaint(item):
        if triple(item):
            return ""
        return "not comparable. It was saved without its source key, pin and quotation hash. Check the pin by hand."
    if norm(item.get("sourceText")):
        return ""
    note = ("not comparable. It was saved without the source's words, as in Claude Code plugin 1.6.44 or earlier. "
            "A corrected quotation cannot be matched to this finding.")
    if word_probes(item):
        note += " A whole-draft re-run given the draft (--draft) that judges every quotation drops it once the saved words are gone."
    return note


def render(prev_meta, cur_meta, d):
    out = ["## Since the last report", ""]
    details = {id(item): not_comparable(item) for item in d.get("not_rechecked", [])}
    pd, cd = md_text(prev_meta.get("date")) or "?", md_text(cur_meta.get("date")) or "?"
    ps, cs = (md_text(m.get("snapshotSha256"), 12) or "?" for m in (prev_meta, cur_meta))
    out.append(f"Previous report: {pd} (draft SHA-256 {ps}); this report: {cd} (draft SHA-256 {cs}).")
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
            out.append("This run was a partial pass (footnotes " + ", ".join(md_text(n) for n in cov["footnotes"]) +
                       "): a finding it did not check again is listed as not rechecked, not as resolved.")
        stuck = sum(bool(note) for note in details.values())
        if stuck:
            out.append(f"{stuck} of them cannot be resolved by this comparison from a correction alone. "
                       "Their entries below explain what was missing from the saved finding.")
        out.append("")
    if d.get("dropped_gone"):
        out.append(f"{len(d['dropped_gone'])} earlier finding(s) were dropped because the text they were about is no longer "
                   "in the draft; they are not carried forward.")
        out.append("")
    sections = [("New since last report", d["new"]), ("Still open", d["still_open"]), ("Resolved (checked again, no longer reported)", d["resolved"])]
    if d.get("not_rechecked"):
        sections.append(("Not rechecked (coverage not established)", d["not_rechecked"]))
    if d.get("dropped_gone"):
        sections.append(("Dropped (text no longer in the draft)", d["dropped_gone"]))
    for item in d.get("dropped_words", []):
        details[id(item)] = ("the quoted words, as saved, are no longer in the draft. "
                             "The source was not compared with them again.")
    for title, items in sections:
        out.append(f"### {title}")
        for item in items:
            detail = details.get(id(item))
            out.append(line(item) + (f" — {detail}" if detail else ""))
        if not items:
            out.append("- none")
        out.append("")
    return "\n".join(out)

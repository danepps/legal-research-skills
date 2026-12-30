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
    python3 findings_diff.py PREVIOUS.json CURRENT.json --draft SNAPSHOT.docx  # drop findings whose text is gone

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
thing again: a `checked` entry with the same identity, independent of the footnote number
(before the seventh review, `all` true, the pass covered the whole draft, was enough by itself;
it no longer is: see 'Seventh review' below). The
entries are, by kind: quote {quote, source} (normalised, as in the key, without the verdict);
existence and secondary, the cite or source key; case-metadata {cite, name?, year?} (the draft's
own name or year that was compared). supra carries `all` and (seventh review) `checked`; form
carries `all` alone; on a partial pass their absent findings are not rechecked. metadata (1.6.43) carries `all` and `checked`, the source
keys whose citation the existence pass compared with the source's own record on the web this run: an
existence-pass metadata finding (its `pass` is 'existence', or it has no `pass` and its label
opens with its source key in brackets) is rechecked only when that list holds its source key, on a
whole-draft run as on a partial one; a file without the list (written before it) resolves none
(seventh review; it had fallen back to `all`). A verify-pass metadata finding (a pin, a parenthetical) is about one place the source is
cited: it is rechecked only when `metadata.verified` holds that quotation, {source, footnote,
pin, quoteHash, judgment}: the same quotation (its words hashed) at that footnote, whose pin a
verify agent judged RIGHT this run (fifth review: judgment 'confirmed', from the verify schema's
structured pinJudgment; 'elsewhere' is a pin judged wrong, and an entry without a judgment shows
nothing; a local or Zotero sweep match judges no pin and is never there). A complaint about the
pin itself is also resolved when the same (source, quoteHash), once at its footnote in each file,
now cites another pin that was confirmed: the pin was corrected (fifth review, 804 to 106).
A finding with no footnote, source key, pin or quoteHash is never rechecked; a file without the
list resolves no verify-pass finding (second and third reviews of the merge). A pincite_off
quotation finding is the same kind of complaint and follows the same rule, never the quotation
coverage (fourth review): the workflow gives it the quotation's sourceKey, pin and quoteHash, and
one without them is never resolved. Pins are compared with their punctuation (pin_id: spaces out,
every dash '-'), so '105, 107' is not '105–107'. Whether an earlier and a current complaint at
different footnote numbers may be one is decided by may_cross alone, for every pairing path and
for the resolution above (fifth review): never on a partial current run; for a pin complaint, only
when the triple (source, pin, quoteHash) stands at exactly one footnote of each DRAFT, judged
there by each run (Moves: both files' coverage.metadata.occurrences and verified lists, both runs
whole; fourth review had counted the verified list, which holds only what was judged); for any
other kind, only when the current run's pass of that kind covered the whole draft. Pin
complaints of the two kinds about one triple are one complaint. On a partial
pass, a finding whose footnote the run did not read is not rechecked, whatever the kind's list
says; no renumbering is inferred, so that is its own footnote number. An item with no footnote is
judged by its kind's list alone. A current file without `coverage` (every
file written before 1.6.38) is unknown coverage: its absent findings of these kinds are listed
as not rechecked, never resolved. The previous file needs no coverage.

A metadata finding (1.6.43) is identified by the cited source it is about and the pass that
reported it, not by its label, which is the agents' own wording and differs from run to run: its
`sourceKey`, else the source key its label opens with in brackets ("[<key>] ...", not a
"[source: ...]" tag), else its `find`; an item with none of these keeps the label rule. An
existence-pass item's key is the one an older bracketed-prefix finding already had; a verify-pass
item's is a different one, so a pincite outside an article and a wrong year on the same article
are two findings. Several findings can share a key (two problems with one source's year and
author): every one is kept, each with its own text. When the current run reports the key, each
current item (an item to confirm on an earlier metadata finding's key included) stands for an
earlier item only by an identity the files state, never by shared words or file order (second
review of the merge): the one at its footnote and location with the same label (or the label the
pre-1.6.40 export cut at 200 characters); else the one there with the same `field` (the element
the workflow says the line is about: year, author, pin, ...), when it is the only one on each
side; else the one with the same source, pin and quoteHash at another note, under the uniqueness
rule above, when it is the only one on each side and the fields do not differ; else one with its
label at another note. An item to confirm with no field thus stands for
an earlier finding only when it has that finding's words. Two items that both give a pin, or both
a quoteHash, never pair when those differ (third review), and a conservation check of its own
refuses any pair that does (fourth review). A current item that pairs with no earlier one is new,
even when its key was there before (fourth review). An earlier item left unpaired while a
current item of the key that could be it is unpaired too is not rechecked, unless both name
their field and the fields differ or their pins differ; otherwise it is resolved if it was
checked again and not rechecked if not. Every other kind's key is the complaint itself, so its
items pair at their place and then in file order, at another footnote only as may_cross allows
(an earlier item kept from a current one of its key that way is not rechecked). No renumbering is inferred (third review): a
draft that repeats a complaint at several notes need not repeat it in either report, so a
finding is judged at its own footnote number; a pair at two footnotes is listed as moved, and
that is all. A file that holds the same item twice (every field alike but `key`) counts it once;
two items that differ in anything, a pin for one, are two. At the end every earlier item is in
exactly one list (shown by a current item, resolved, or not rechecked); an item that would be in
none is listed as not rechecked (FINDINGS_DIFF_STRICT makes that an error, for the tests).

A metadata finding that one side gives without naming its source (no sourceKey and no bracketed
prefix: a verify-pass finding written before 1.6.43, or one whose ledger match failed in one of
the two runs) and that matches nothing by its key is compared again by the key the old code gave
(the label cut at 200 characters, normalised, cut at 160), with each current metadata finding and
item to confirm that no earlier finding matched by key; a match is one finding, still open, and
each current item is claimed by one earlier finding at most. If the wording differs it does not
match, which is no worse than before 1.6.43. The fallback is never used between two items that
both name their source, nor between two that both give a pin, or both a quoteHash, that differ
(fourth review): the earlier item then has its own outcome and the current one is new.

Items to confirm (kind `metadata-confirm`, 1.6.40) are left out of the comparison when a file is
loaded, so on their own they are never new, still open, resolved or not rechecked. One exception
(1.6.43): an item to confirm on the key of an earlier `metadata` finding that pairs with one
earlier finding (above) shows that finding, still open; one that pairs with none is listed
nowhere, and the earlier findings it might be are not rechecked (unless their field differs from
its own). A finding counts as moved to another footnote only when both files give it a footnote;
every pair at two footnotes is listed.

A saved `key` is used as it is, except a metadata key that is a label hash the code before
1.6.43 wrote (1.6.41 saved keys explicitly: its kind and whole label, normalised, cut at 160; or
the label cut at 200 first) on an item that names its source: that item is keyed again as it
would be now, so an identical finding is not both new and resolved.

Findings whose text is gone (2026-12-11). With `--draft PATH` (the snapshot the current run
checked: .docx, or a .md/.txt draft), an earlier finding that would be listed as not rechecked is
instead dropped, listed under `dropped_gone`, when the text it was about is positively gone from
that draft. Without `--draft` the output is exactly as before (no new key, no new line). Gone
means every locating text the finding carries is absent from the draft as a reader sees it
(fifth review): the w:t text of runs not hidden, field results but not field instructions, with
tracked deletions still counted as present (not yet accepted), footnotes and endnotes too; a
Markdown draft as rendered (link words without the address, no reference definitions, HTML tags
or comments, footnote markers); compared with the same
normalising as `norm` (lower case, letters and digits only, accents folded) and with the spaces
taken out, so a word split differently still counts as present. A locating text is present when
the whole of it, any four consecutive words of it with two of substance, any reporter-style
citation in it ('123 F.3d 456') or that citation's short form ('123 F.3d at') occurs. What must
be absent, by kind: a quotation finding, the quoted words and its source's citation (a source with
no reporter-style citation to look for, and no reporter-style ledger key, is never dropped);
form, its find-string; existence, history, treatment and case-metadata, the cite (and find-string
if any); secondary, the source key; supra, the name's last word and 'supra' (sixth review: an
inserted note renumbers the reference; seventh: any note word); support, the claim sentence and the source; metadata, its
source key (sourceKey or bracketed prefix) and find-string. Nothing is dropped: for any other
kind or a metadata finding naming no source; when a required locating text is empty or too short
or generic to prove anything (under 12 letters and digits or fewer than two words of substance,
unless it is a reporter citation); when the current run reports any item of the finding's key
(an item to confirm included) or the finding was matched by its legacy key; when the draft cannot
be read, is in another format, is empty, its SHA-256 is not the current file's `snapshotSha256`
(or that is missing), it is the same draft as the previous report's, or it lacks text the current
run itself reported (a quotation's words or a find-string), which would mean the draft or this
script's reading of it is not what the run checked. A partial run reads the whole snapshot, so it
drops a finding the same way. Dropped findings are not in `not_rechecked`, so the app (which
carries that list forward) does not carry them; the conservation check counts them.

Sixth review (2026-12-12). A finding's footnote is its `footnote`, else the note its `location`
names ('n.8', all the form export gave before); any other location is a place of its own (place),
so a partial run never pairs items at two places. A supra finding is keyed by the name and its
target note's text identity (`targetHash`), not the target's number; an earlier supra finding left
unpaired while the current run reports an unpaired one about the same name is not rechecked. The
corrected-pin rule at the same footnote number needs the quotation once in each whole draft, as at
another number. A legacy metadata item without source, pin or hash crosses notes only to a current
item giving none of them. The drop check also reads a Word draft as before its pending tracked
changes, and a Markdown draft with character entities decoded.

Seventh review (2026-12-12). 'Resolved' rests on positive evidence that the current run examined
the same thing and found it right, for every kind; `all` (a whole-draft pass) only ever narrows,
and an absent finding the run is merely silent about is not rechecked. By kind (covered): quote,
the same words and source in `quote.checked`, or, on a whole-draft run, the finding's own
`sourceText` (the source's words) holding a checked quotation of the same source (20 characters at
least) that no current item complains of; existence and secondary, `checked`; case-metadata, the
same cite's field compared with the same draft value, or (whole-draft run) with another value
and no current complaint about that cite's field; supra, `supra.all` (a whole-draft run given
the extractor's supraRefs, none unread) and a `supra.checked` entry {footnote, name} with the
claimed name, and no unpaired current complaint about the name; form, a whole-draft linter pass
and, with --draft, the find-string still in the draft; existence-pass metadata,
`metadata.checked` (no `all` fallback); support, `support.read` (no 'pass ran, same scope'
fallback); history and treatment, the per-cite true flags, as before. A pin complaint at its own
footnote needs every occurrence of its (source, pin, hash) in the current whole draft judged
right (Moves.all_judged), so a partial run or a file without occurrences resolves none. A place
is compared as written but for spaces; an item with no place is not at another's place on a
partial run. The drop check reads Markdown through md_render (shared with extract_cites.py); a
supra probe is '<name's last word> supra'; a quotation whose source is a URL is probed by its
`ledgerKey` (or `sourceKey`) when that is a reporter-style key; every probe is found in one
find_all pass (Aho-Corasick), linear in the draft plus the probes.

Not comparable (2026-12-12, after the seventh review). A quotation finding saved by plugin 1.6.44
or earlier holds only its kind, footnote, verdict, severity, the draft's words, the agent's
description of the source and a label: nothing says what the source says, so no later run can show
that a corrected quotation is that finding corrected, and a `pincite_off` finding has no source
key, pin or hash for pin_verified. The rule is not loosened for them. Instead, in the Markdown
block, the 'Not rechecked' line of a quotation finding without `sourceText` (or, for `pincite_off`,
without the triple) says it is not comparable and why, and the count paragraph says how many such
findings there are; a re-run that carries them forward (the app does) lists them again each time.
The --json output is unchanged.

Dropped when the quoted words are gone (follow-up, 2026-12-12). A complaint about the quoted words
(verdict mismatch or not_found_in_sources; not pincite_off, misattributed, syllabus_quote or
superseded_source) is also dropped, with --draft, when the words it saved are positively absent
from the draft, whether or not the source's citation is still there: the thing complained of no
longer exists. The saved `quote` is the resolve agent's echo of the quotation ('echoed (short)'),
not the extractor's text, so: it must hold at least 20 letters and digits and two words of
substance; an echo cut short is a run of the draft's words and is probed whole; an echo elided
with an ellipsis is probed by each part of 12 letters and digits or more, all of which must be
gone (none that long: never dropped this way). And only on a whole-draft run whose quotation pass
judged every quotation (`coverage.quote.all`): such a run reports the complaint again if it still
stands, even when the echo was not the draft's exact words ('&' echoed 'and', words left out
unmarked), while a partial run of other notes would drop a complaint still in the draft and report
nothing. Everything else of the drop check applies as before (the draft's SHA-256, its readings
with tracked deletions and the text before pending changes, no current item of the key, the
draft holding every text the current run reported). The Dropped line of such a finding says the
quoted words as saved are gone and the source was not compared with them again. --json lists it
under `dropped_gone` like any other dropped finding.

Text from the files is shown as text (2026-12-29). The lead agent writes findings.json, so a
finding's label (or any other value the block prints) could hold a line break, a link or a forged
heading or list, and the block would carry it as the app's own. In the Markdown block every value
taken from either file (a finding's label, location, footnote, kind and verdict; each file's date
and SHA-256; the partial run's footnote list) goes through md_text: the explicit bidirectional
controls (U+061C, U+200E, U+200F, U+202A to U+202E, U+2066 to U+2069) are removed, since unseen
they reorder how the rest of the line, the script's own text included, displays; every run of
white space (line breaks included) becomes one space and the ends are trimmed; the label is then
cut at 160 characters, the SHA-256 at 12, as before; then each word (the text between spaces) is
written so that a CommonMark/GFM reader, with smart punctuation on or off, shows exactly its
characters and nothing in it is live. A word holding an address or a footnote mark (`://`,
`www.`, `mailto:` or `xmpp:`, in any case, `[^`, or an `@` with a character after it, even at the
word's start, since 'n.' is written right before a footnote value), and a word starting with '^'
(the script writes its own '[' right before a kind, and '[\\^1]' is a footnote mark to a reader that
drops the backslash before reading footnotes) is a code span, fenced with one backtick more than
its longest run of backticks and padded with a space inside each fence when it starts or ends
with a backtick: an escape keeps none of these from being linked by every reader, a code span
does. In every other word a backslash goes before each of
\\ ` * _ [ ] < > & | ~ $ ^ # " ' and before every character of a run of two or more '-' or three
or more '.'; in the first word of a value, also before a leading '+' or '-', and before the '.'
or ')' after leading digits. The --json output is unchanged.
"""
import hashlib
import html
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import md_render  # noqa: E402  (Markdown as a reader sees it; shared with extract_cites.py)

# Raise when an earlier item would come out in no list, or in two (diff's conservation check). The
# tests set it; in use, such an item is carried as not rechecked instead.
STRICT = bool(os.environ.get("FINDINGS_DIFF_STRICT"))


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
    return [x for x in o if isinstance(x, dict)] if isinstance(o, list) else None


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
        self.partial = bool(cov.get("partial")) if isinstance(cov, dict) else True
        self.prev_occ, self.cur_occ = _occurrences(prev_meta), _occurrences(cur_meta)
        self.triples, self.quotations = set(), set()
        if triples is not None:          # an older caller's set of triples
            self.triples = set(triples)
            return
        pv, cv = _verified(prev_meta), _verified(cur_meta)
        whole = (isinstance(cov, dict) and not cov.get("partial") and isinstance(pcov, dict) and not pcov.get("partial"))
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
            if len(nb) == 1 and len(nn) == 1 and (t, next(iter(nb))) in judged_b and (t, next(iter(nn))) in judged_n:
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

    def all_judged(self, t, fn, right_at):
        """(seventh review) Was every occurrence of the triple in the CURRENT whole draft judged
        right? Each footnote where the occurrence list places it must hold it once and have a
        confirmed entry (`right_at`, the footnotes with one), and fn must be among them. Then the
        complaint's occurrence, wherever the edits put it, was judged right; otherwise an inserted
        note repeating the words and pin may be what was judged while the original, moved on, was
        not. A partial run, or a file without the occurrence list, declines."""
        if self.partial or self.cur_occ is None or not t:
            return False
        cache = self.__dict__.setdefault("_ix", {})
        if "cur" not in cache:
            cache["cur"] = self._index(self.cur_occ)
        notes = self._notes_t(cache["cur"], t)
        q = (t[0], t[2])
        return fn in notes and all(n in right_at and self.rows_at("cur", q, n).count(t[1]) == 1 for n in notes)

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
        (Moves.quotations); a legacy item with neither pin nor hash: only when its label is not
        boilerplate shared by other items (ctx.boiler); anything else at another note: no;
      - any other kind: only when the current run's pass of that kind covered the whole draft
        (ctx.complete(kind)).
    No context (an older caller): no.
    Sixth review: a place is a footnote, read from `footnote` or from a `location` naming one
    ('n.8', as the form export writes it), else any other location as written (place()); two
    items at different places of either sort are at different places. A legacy item without pin
    or hash crosses only to a current item that gives neither and names no source either: against
    one that does, what the legacy item was about cannot be compared, so it declines.
    Seventh review: an item that gives no place is not at the place the other item gives (an
    earlier 'appendix ?' and a current item with no location had paired on a partial run as one
    complaint); only two items that both give no place are not this rule's business. On a
    whole-draft current run an item with no place (a metadata finding written before 1.6.40) may
    still be any item of its key, as before: every note was read, and the rules below apply."""
    fp, fc = place(p), place(c)
    if fp == fc:
        return True
    if ctx is None:
        return False
    if (not fp or not fc) and not ctx.partial:
        return True
    if is_existence_meta(p) and is_existence_meta(c):
        return True
    if ctx.partial:
        return False
    if is_pin_complaint(p) or is_pin_complaint(c) or str(p.get("kind") or "").startswith("metadata"):
        tp, tc = triple(p), triple(c)
        if by == "quotation":
            return bool(tp and tc and (tp[0], tp[2]) == (tc[0], tc[2]) and (tp[0], tp[2]) in ctx.quotations)
        if tp:
            return tc == tp and tp in ctx.triples
        if is_legacy(p) and not pin_id(p.get("pin")) and not hash_id(p.get("quoteHash")):
            if pin_id(c.get("pin")) or hash_id(c.get("quoteHash")) or names_source(c):
                return False
            return norm(p.get("label")) not in getattr(ctx, "boiler", set())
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
    right_at = {_fn(v) for v in by_t.get(t, ()) if judged_right(v)}
    for v in by_t.get(t, ()):
        if not judged_right(v):
            continue
        if _fn(v) == fn:
            # (seventh review) at the same number only when the occurrence judged must be the
            # complaint's: every occurrence of the triple in the current whole draft judged right
            # (Moves.all_judged)
            if ctx.all_judged(t, fn, right_at):
                return True
        elif may_cross(here, _as_item(item, v), ctx):
            return True
    if not changed_pin_ok(item):
        return False
    q = (t[0], t[2])
    for v in by_q.get(q, ()):
        if not judged_right(v) or pin_id(v.get("pin")) == t[1]:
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
        # Without that list (a file written before it), `all` decides, as before. A verify-pass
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
        quote, source = _q(item.get("quote"), 160), _q(item.get("source"), 80)
        if not quote:
            return False
        if any(isinstance(c, dict) and _q(c.get("quote"), 160) == quote and _q(c.get("source"), 80) == source for c in checked):
            return True
        said = norm(item.get("sourceText"))
        if not (whole and said and item.get("verdict") != "pincite_off"):
            return False
        busy = getattr(free, "cur_quotes", set())
        return any(isinstance(c, dict) and _q(c.get("source"), 80) == source and len(_q(c.get("quote"), 160)) >= 20
                   and _q(c.get("quote"), 160) in said and (_q(c.get("quote"), 160), source) not in busy for c in checked)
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
        return bool(whole and name) and any(isinstance(c, dict) and norm(c.get("name")) == name for c in checked)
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
    return re.sub(r"[^a-z0-9]+", "", _fold(s).lower())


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
        # (sixth review) without the number: an inserted note renumbers the reference ('supra note
        # 2' becomes 'supra note 3') while it still points at the same wrong target, so the old
        # number's absence proves nothing. (seventh review) 'Name supra' alone, the name's last
        # word of substance: the note word may be spelt 'n.', 'nn.', 'fn.' or 'note', and a link or
        # emphasis around the name or 'supra' must not make the reference look gone.
        last = _substance(_tokens(claims))
        return ["%s supra" % last[-1]] if last else None
    if kind in SUPPORT_KINDS:
        return [s("claim"), s("source")] if qualifies(s("claim")) and qualifies(s("source")) else None
    if kind == "metadata":
        src = str(item.get("sourceKey") or "").strip() or label_prefix(item)
        return [src] + find if qualifies(src) else None
    return None


def find_all(hay, needles):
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
    for ch in hay:
        while s and ch not in goto[s]:
            s = fail[s]
        s = goto[s].get(ch, 0)
        t = s if out[s] is not None else link[s]
        while t and not seen[t]:
            seen[t] = True
            found.add(out[t])
            t = link[t]
    return found


# (follow-up to the seventh review, 2026-12-12) A complaint about the quoted WORDS: the words differ
# from the source (mismatch), or are in none of the sources cited (not_found_in_sources). Not a pin
# complaint (pincite_off), and not a complaint about which source or part of it the words come
# from (misattributed, syllabus_quote, superseded_source), which changing the words need not cure.
WORD_VERDICTS = ("mismatch", "not_found_in_sources")
ELLIPSIS = re.compile(r"…|\.\s*\.\s*\.")
WORD_MIN = 20     # letters and digits of the saved quotation, as the sourceText rule's minimum
WORD_PART = 12    # letters and digits of a part between ellipses, as qualifies() asks of a locator


def word_probes(item):
    """The compact texts whose absence from the draft shows that the words a complaint about the
    words was about are gone, or an empty set when this finding cannot be dropped that way. The
    saved `quote` is the resolve agent's echo of the quotation ('echoed (short)'), so it may be cut
    short or elided with an ellipsis: a text cut short is still a run of the draft's words (its
    absence proves theirs); an elided one is probed by each part between ellipses of at least
    WORD_PART letters and digits, every one of which must be gone. Too short (under WORD_MIN, or
    without two words of substance), or elided with no part long enough: none."""
    if item.get("kind") != "quote" or item.get("verdict") not in WORD_VERDICTS:
        return set()
    q = str(item.get("quote") or "")
    if len(compact(q)) < WORD_MIN or not qualifies(q):
        return set()
    parts = [compact(s) for s in ELLIPSIS.split(q)]
    if len(parts) == 1:
        return {compact(q)}
    long_parts = {p for p in parts if len(p) >= WORD_PART}
    return long_parts | {compact(q)} if long_parts else set()


def words_gone(item, found):
    """True when the finding has word probes and none of them is in the draft (`found`: the probes
    find_all found)."""
    ps = word_probes(item)
    return bool(ps) and not (ps & found)


def item_probes(item):
    """Every probe text_gone or words_gone may look for on behalf of this finding (for one batch
    search)."""
    out = set()
    for a in drop_anchors(item) or ():
        out |= probes(a) | {compact(a)}
    out |= word_probes(item)
    out.discard("")
    return out


def text_gone(item, hay, cache=None):
    """True only when the finding has enough locating text and none of it is in the draft. `hay`
    is the compact draft (its readings joined by '|', which no probe contains); `cache` (a dict the
    caller keeps) remembers each probe's answer, so a probe shared by many findings is searched for
    once (fifth review: the check had searched the whole draft for every probe of every finding).
    Seventh review: diff fills the cache for every probe of every finding in one find_all pass."""
    anchors = drop_anchors(item)
    if not anchors:
        return False
    cache = {} if cache is None else cache
    for a in anchors:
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

    def add(s, to_shown, to_del, inserted):
        if to_shown:
            shown.append(s)
        if to_shown or to_del:
            deleted.append(s)
            if not inserted:
                original.append(s)

    def walk(el, hidden, inserted):
        tag = el.tag
        if tag in INS:
            inserted = True
        if tag == W + "r":
            rpr = el.find(W + "rPr")
            v = rpr.find(W + "vanish") if rpr is not None else None
            hidden = hidden or (v is not None and str(v.get(W + "val", "true")).lower() not in ("0", "false", "off"))
        if tag == W + "t":
            add(el.text or "", not hidden, False, inserted)
        elif tag == W + "delText":
            add(el.text or "", False, not hidden, inserted)
        elif tag in (W + "instrText", W + "delInstrText"):
            pass
        elif tag in (W + "tab", W + "br", W + "cr"):
            add(" ", True, True, False)
        elif tag == W + "noBreakHyphen":
            add("-", not hidden, True, inserted)
        elif tag == W + "p":
            add(" ", True, True, False)
        for ch in el:
            walk(ch, hidden, inserted)

    for part in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml"):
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
    return [md_render.render_document(text), html.unescape(shown), shown]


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
    if str((prev_meta or {}).get("snapshotSha256") or "").strip().lower() == expected:
        return refuse("the draft is unchanged since the previous report")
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
    return {"text": texts[0], "texts": texts, "reason": None}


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


def diff(prev, cur, prev_meta=None, cur_meta=None, cur_confirm=None, draft=None):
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
        src, claim = norm(item.get("source"))[:80], norm(item.get("claim"))[:160]
        return any(norm(r.get("source"))[:80] == src and norm(r.get("claim"))[:160] == claim for r in read)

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
    counts_b, counts_n = {}, {}
    for items_, counts_ in ((prev_all, counts_b), (cur_all, counts_n)):
        for it in items_:
            lab = norm(it.get("label"))
            if lab:
                counts_[lab] = counts_.get(lab, 0) + 1
    free.boiler = {lab for cnts in (counts_b, counts_n) for lab, n in cnts.items() if n > 1}

    def complete(kind):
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
    # (seventh review) The draft is read, and every text the comparison may look for in it (each
    # earlier finding's drop probes, each form find-string, each text the current run reported) is
    # searched for in one pass (find_all), before any finding is judged: a form complaint is
    # resolved only with its find-string still in the draft (covered), and the drop check below
    # reads the same answers.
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
            found = find_all(hay, needles)
            missing = next((t for t in own if compact(t) not in found), None)
            if missing is not None:
                reason = "the draft lacks text the current run reported (%s)" % missing[:60]
    free.present = (lambda s: bool(compact(s)) and compact(s) in found) if draft is not None and reason is None else None
    free.cur_quotes = {(_q(c.get("quote"), 160), _q(c.get("source"), 80)) for c in cur_all if c.get("kind") == "quote"}
    free.cur_cm = {(norm(c.get("cite")), c.get("field") or "") for c in cur_all if c.get("kind") == "case-metadata"}
    seen_again = lambda p: rechecked(p) and (read_notes is None or not where(p)[0] or where(p)[0] in read_notes)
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
    # (follow-up to the seventh review) A complaint about the quoted words is also dropped when the
    # words it saved are gone (words_gone), whether or not the source's citation is: only on a
    # whole-draft run whose quotation pass judged every quotation (`coverage.quote.all`). The saved
    # words are the resolve agent's echo, not the extractor's text, so they may not be the draft's
    # exact words; a run that judged every quotation now in the draft reports the complaint again
    # if it still stands, while a partial run of other notes would lose it.
    dropped, drop_check, dropped_words = [], None, []
    cov_q = (coverage or {}).get("quote")
    words_ok = bool(coverage) and not coverage.get("partial") and isinstance(cov_q, dict) and cov_q.get("all") is True
    if draft is not None:
        if reason is None:
            probe_cache = {p: p in found for p in needles}
            for p in not_rechecked:
                if id(p) not in may_drop:
                    continue
                if text_gone(p, hay, probe_cache):
                    dropped.append(p)
                elif words_ok and words_gone(p, found):
                    dropped.append(p)
                    dropped_words.append(p)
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
        # which of them were dropped because their quoted words are gone, for render's line (main
        # leaves it out of --json, whose keys the app reads)
        kept = {id(x) for x in dropped}
        out["dropped_words"] = [p for p in dropped_words if id(p) in kept]
    return out


# Text from the files, shown as text (2026-12-29; see the docstring). The escaped set is the one
# legal-research/typeface_as_set.py uses for the same reader, with its smart-punctuation runs.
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


# (2026-12-12, after the seventh review) A quotation finding that lacks what the comparison needs
# to resolve it. The 1.6.44 export (and every earlier one) gave a quotation finding only its kind,
# footnote, verdict, severity, the DRAFT's words (`quote`), the agent's description of the source
# and a label: no `sourceText`, no source key, pin or quotation hash, and no field saying what the
# source says. So a misquotation the author corrected to the source's words cannot be shown to be
# that finding corrected (only the same words judged again resolve it), and a pin complaint
# without the triple is never resolved (pin_verified). A re-run that carries such a finding
# forward lists it as not rechecked every time; its line says why, so the reader can check it by
# hand. The --json items are not changed (the app carries them as they are).
NOTE_WORDS = ("not comparable: it was saved without the source's words, as every quotation finding saved by plugin "
              "1.6.44 or earlier was, so a corrected quotation cannot be matched to it. Check it by hand.")
NOTE_PIN = ("not comparable: it was saved without its source key, pin and quotation hash, as every quotation finding "
            "saved by plugin 1.6.44 or earlier was, so it can never be marked resolved. Check the pin by hand.")


def not_comparable(it):
    """Why the comparison cannot resolve this earlier quotation finding however the draft is
    corrected, or '': a pin complaint (`pincite_off`) without source key, pin and quotation hash;
    any other quotation finding without `sourceText`."""
    if it.get("kind") != "quote":
        return ""
    if is_pin_complaint(it):
        return "" if triple(it) else NOTE_PIN
    if norm(it.get("sourceText")):
        return ""
    # (follow-up) a complaint about the words with words long enough to look for is dropped once
    # they are gone, but only by a whole-draft run given the draft
    return NOTE_WORDS + (" " + NOTE_WORDS_DROP if word_probes(it) else "")


NOTE_WORDS_DROP = ("A whole-draft re-run that is given the draft (--draft) and judges every quotation drops it once "
                   "these words are gone from the draft.")
NOTE_GONE = ("the quoted words, as saved, are no longer in the draft. The source was not compared with them again; "
             "this whole-draft run judged every quotation now in the draft, so a problem with the new wording is listed "
             "above.")


def nr_line(it):
    """A 'Not rechecked' line: line(), and when the finding is not comparable, why."""
    why = not_comparable(it)
    return line(it) + (f" — {why}" if why else "")


def render(prev_meta, cur_meta, d):
    out = ["## Since the last report", ""]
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
        stuck = sum(1 for i in d["not_rechecked"] if not_comparable(i))
        if stuck:
            out.append(f"{stuck} of them cannot be resolved by this comparison, however the draft is corrected: they were "
                       "saved without the source's words or the pin's identity, as every quotation finding saved by plugin "
                       "1.6.44 or earlier was. Each is marked 'not comparable' below and is listed here again on every re-run "
                       "that carries it forward. Check those by hand.")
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
    by_words = {id(i) for i in d.get("dropped_words") or ()}
    gone_line = lambda i: line(i) + (f" — {NOTE_GONE}" if id(i) in by_words else "")
    for title, items in sections:
        out.append(f"### {title}")
        fmt = nr_line if title.startswith("Not rechecked") else gone_line if title.startswith("Dropped") else line
        out.extend([fmt(i) for i in items] or ["- none"])
        out.append("")
    return "\n".join(out)


def main(argv):
    if len(argv) < 2:
        print(__doc__.split("Usage:")[1], file=sys.stderr)
        return 2
    want_json = "--json" in argv
    # --draft PATH or --draft=PATH (2026-12-11): the snapshot the current run checked; absent, the
    # comparison is exactly as before
    draft_path, args, i = None, [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--draft":
            nxt = argv[i + 1] if i + 1 < len(argv) else ""
            draft_path = "" if nxt.startswith("--") else nxt
            i += 1 if nxt.startswith("--") else 2
            continue
        if a.startswith("--draft="):
            draft_path = a[len("--draft="):]
        elif not a.startswith("--"):
            args.append(a)
        i += 1
    if len(args) < 2:
        print(__doc__.split("Usage:")[1], file=sys.stderr)
        return 2
    prev_meta, prev = load(args[0])
    cur_confirm = {}
    cur_meta, cur = load(args[1], cur_confirm)
    draft = read_draft(draft_path, cur_meta, prev_meta) if draft_path is not None else None
    d = diff(prev, cur, prev_meta, cur_meta, cur_confirm, draft=draft)
    check = d.pop("drop_check", None)
    if check is not None and not check["ran"]:
        print("findings_diff: no finding was dropped as gone from the draft: %s" % check["reason"], file=sys.stderr)
    if want_json:
        extra = {"drop_check": check} if check is not None else {}
        d.pop("dropped_words", None)   # render's alone: the --json keys are the app's contract
        json.dump({"counts": {k: len(v) for k, v in d.items()}, **d, **extra}, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        sys.stdout.write(render(prev_meta, cur_meta, d))
    return 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main(sys.argv[1:]))

"""Finish a memo's links against the source ledger. All offsets refer to decoded Markdown."""
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from memo_authorities import (ADDRESS, Authorities, address_key, clause_before, context_after,
                              host_of, link_dest, named_works, no_address, unlisted_count)
from memo_markdown import EMAIL, URL_ATTRS, Scan, bare_dest, decode_entities, decode_md, delink, reachable_notes
from memo_receipt import digest_json

HEADER = "**Links to sources.**"
MARKER = "Recount-text-after-the-block-7f3a2c"
REMOVED = "[address removed: not from this run's sources]"
CAVEAT = ("A link is counted as linking an authority only where its words and the citation after them name "
          "that authority alone and the run holds the link's address for it; the check does not establish "
          "that the page at an address is the right one for the source, or that the address still answers.")


def canonical_dest(url):
    return re.sub(r"&(?=#?[A-Za-z0-9]{1,32};)", r"\\&", link_dest(url).replace(" ", "%20").replace("<", "%3C").replace(">", "%3E").replace("\\", "%5C"))


def address_label(label):
    text = delink(label).translate(str.maketrans("", "", "*_<>")).strip()
    return re.fullmatch(r"(?:[a-z][a-z0-9+.-]*:|//|www\.)\S+|(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:/\S*)?", text, re.I) and not re.search(r"\s", text)


def dest_kind(url):
    if not url or url.startswith("#"):
        return "anchor", url
    if re.match(r"[a-z][a-z0-9+.-]*:", url, re.I):
        return "address", url
    if url.startswith("//"):
        return "address", "https://"+url.lstrip("/")
    return "relative", url


def one_line(text, limit):
    text = " ".join(text.split())
    # Receipt strings use the original writer's UTF-16 length limit.
    raw = text.encode("utf-16-le", errors="surrogatepass")
    return raw[:2*limit].decode("utf-16-le", errors="surrogatepass")+"…" if len(raw) > 2*limit else text


def preceding(text, pos):
    s = no_address(text[max(0, pos-2000):pos])
    s = re.sub(r"-{3,}|#{1,6}|\|", " ", re.sub(r"\[\^[^\]]*\]", "", s))
    s = " ".join(s.translate(str.maketrans("", "", "\\*_`[]<>")).split())
    if len(s) <= 40:
        return s
    tail = s[-40:]
    return re.sub(r"^\S*\s*", "", tail) if not s[-41].isspace() and not tail[0].isspace() else tail.strip()


def address_lengths(raw):
    end = 0
    for ch in raw:
        if raw.startswith("[^", end):
            break
        if not (ch.isalnum() or ch in "-._~:/?#[]@!$&'()*+,;=%" or unicodedata.category(ch).startswith("M")):
            break
        end += 1
    # Only the final hyphen run can be followed entirely by letters and closing punctuation.
    start = raw.index("://")+3 if "://" in raw else 4 if raw.lower().startswith("www.") else 0
    cut = None
    for m in re.compile(r"-{2,}").finditer(raw, start, end):
        cut = m
    if cut:
        pos = cut.end()
        while pos < end:
            if raw[pos].isalpha():
                pos += 1
            elif raw[pos] in "'’" and pos > cut.end() and raw[pos-1].isalpha() and pos+1 < end and raw[pos+1].isalpha():
                pos += 1
            else:
                break
        if any(ch not in ".,:;!?'\" )]*_~" for ch in raw[pos:end]):
            cut = None

    def trimmed(stop):
        extra = {")": raw.count(")", 0, stop)-raw.count("(", 0, stop),
                 "]": raw.count("]", 0, stop)-raw.count("[", 0, stop)}
        while stop > 1:
            c = raw[stop-1]
            if extra.get(c, 0) > 0:
                extra[c] -= 1
            elif c not in ".,:;!?'\"*_~":
                break
            stop -= 1
        return stop

    return trimmed(end), trimmed(cut.start()) if cut else None


@dataclass
class Decision:
    edits: tuple = ()
    record: tuple = None
    kept: tuple = None  # Destination, rendered words, and the work they identify.


def decide(t, ledger, text):
    """Judge a scanned token and return edits in the token's own unit coordinates."""
    u, a, b = t.unit, t.start, t.end
    c = u.text

    def replace(value, record=None, keep=None):
        return Decision(((a, b, value),) if value != c[a:b] else (), record, keep)

    def held(url):
        k = address_key(url)
        return k if k in ledger.owners else None

    def tie(k, label, end):
        return ledger.tie(k, label, context_after(u, end), clause_before(c, a))

    def remove(url, pos):
        return "removed", {"url": url, "before": preceding(text, u.at(pos))}

    if t.kind == "comment":
        return replace("")
    if t.kind in {"link", "image"}:
        label = t.label
        dest = decode_md(bare_dest(t.dest)).strip()
        kind, url = dest_kind(dest)
        edits = ((a, t.label_start, ""), (t.label_end, b, ""))

        def canonical(url):
            words = host_of(url) if t.kind == "link" and address_label(label) else label.replace("\n", " ")
            return ("!" if t.kind == "image" else "")+f"[{words}]({canonical_dest(url)})"

        if kind == "anchor":
            return replace(canonical(url), keep=(url, no_address(label), None))
        if kind == "relative":
            return Decision(edits, ("relative", {"d": dest}))
        k = held(url)
        if not k:
            return Decision(edits, remove(dest, t.label_end))
        if t.kind == "image":
            kept = (url, no_address(label), None)
            return replace(canonical(url), keep=kept) if t.definition else Decision(kept=kept)
        if u.kind == "heading":
            return Decision(edits)
        identified = tie(k, label, b)
        if identified == "other":
            return Decision(edits, ("other", {"url": dest, "words": one_line(no_address(label), 80) or preceding(text, u.at(a))}))
        words = no_address(host_of(url) if address_label(label) else label)
        return replace(canonical(url), keep=(url, words, identified))
    if t.kind == "def":
        dest = decode_md(bare_dest(t.dest)).strip()
        kind, url = dest_kind(dest)
        if t.definition.used and (kind == "anchor" or held(url)):
            return Decision()
        if not t.definition.used and kind in {"relative", "anchor"}:
            at = c.index("[", a, b)
            return Decision(((at, at, "\\"),))
        return replace("")
    if t.kind == "tag":
        attrs = []
        anchor = t.name == "a"
        for name, value in t.attrs:
            if name not in ({"href"} if anchor else URL_ATTRS):
                continue
            value = decode_entities(value).strip()
            values = [part.split()[0] for part in value.split(",") if part.strip()] if name == "srcset" else [value]
            attrs.extend((v, *dest_kind(v)) for v in values)
            if anchor:
                break
        alt = next((decode_entities(v) for k, v in t.attrs if k == "alt"), "") if t.name == "img" else ""
        edits = ((a, b, alt),) + (((t.close.start, t.close.end, ""),) if t.close else ())
        for v, kind, url in attrs:
            if kind == "address" and not held(url):
                return Decision(edits, remove(v, a))
        for v, kind, url in attrs:
            if kind == "relative":
                return Decision(edits, ("relative", {"d": v}))
        if anchor and attrs and attrs[0][1] == "address":
            url = attrs[0][2]
            raw = c[b:t.close.start] if t.close else ""
            shown = " ".join(decode_entities(re.sub(r"<!--[\s\S]*?-->|<[^<>]*>", "", raw)).split())
            if t.close and shown and not re.search(r"[\[\]\n]", shown) and u.kind != "heading":
                identified = tie(held(url), shown, t.close.end)
                if identified == "other":
                    return Decision(edits, ("other", {"url": url, "words": shown}))
                if identified:
                    return Decision(((a, t.close.end, f"[{shown}]({canonical_dest(url)})"),), ("html", {"url": url, "words": shown}))
        return Decision(edits) if anchor or t.name == "img" else Decision()
    if t.kind in {"autolink", "ext"}:
        url, end, dashed = t.dest, b, None
        k = held(url)
        if not k and t.kind == "ext":
            raw = c[a:b]
            full, dashed = address_lengths(raw)
            if full < len(raw):
                end = a+full
                url = ("http://" if t.www else "") + raw[:full]
                k = held(url)
            if not k and dashed is not None:
                end = a+dashed
        tail = c[end:b]
        shown = t.email or (url.removeprefix("http://") if t.www else url)
        if not k:
            if dashed is not None and not held(("http://" if t.www else "")+c[a:end]):
                shown = c[a:end]
            return replace(REMOVED+tail, remove(shown, a))
        if ledger.tie(k, "", context_after(u, end, bare=True)) == "other":
            return replace(REMOVED+tail, ("other", {"url": shown, "words": preceding(text, u.at(a))}))
        return replace(f"[{host_of(url)}]({canonical_dest(url)})"+tail)
    if t.kind == "email":
        return Decision(((t.label_end, t.label_end, "\\"),))
    return Decision()


def plain_addresses(unit, ledger):
    c = unit.text
    mask = unit.mask
    for t in unit.tokens:
        mask[t.start:t.end] = b"\1" * (t.end-t.start)
    decoded = []
    if "&" in c or "\\" in c:
        for m in re.compile(r"[^\s<>]+").finditer(c, unit.start):
            if not ("&" in m[0] or "\\" in m[0]) or mask.find(1, *m.span()) >= 0:
                continue
            new = decode_md(m[0])
            was, now = ADDRESS.search(m[0]), ADDRESS.search(new)
            if now and (not was or was[2] != now[2]):
                decoded.append(Decision(((*m.span(), new),)))
    if decoded:
        yield from decoded
        return
    for m in ADDRESS.finditer(c):
        raw, a = m[2], m.start(2)
        excess = raw.count(")")-raw.count("(")
        end = len(raw)
        while end:
            ch = raw[end-1]
            if ch == ")" and excess > 0:
                excess -= 1
            elif ch not in ".,;:!?'\"*_~”’":
                break
            end -= 1
        if a < unit.start or not end or mask.find(1, a, a+end) >= 0:
            continue
        v = raw[:end]
        if address_key("http://"+v if v.lower().startswith("www.") else v) not in ledger.owners:
            yield Decision(((a, a+end, REMOVED),), ("removed", {"url": v}) if unit.renders else None)


def splice(text, edits):
    """Apply disjoint edits together. In a nested rewrite the rightmost start has priority."""
    if not edits:
        return text
    by_start = defaultdict(list)
    present = bytearray(len(text)+1)
    for start, end, replacement in edits:
        by_start[start].append((end, replacement))
        present[start] = 1
    parts = []
    stop = len(text)
    start = present.rfind(1)
    while start >= 0:
        # A replacement and an insertion may start at the same position.
        for end, replacement in sorted(by_start[start], reverse=True):
            if end <= stop:
                parts.extend((text[end:stop], replacement))
                stop = start
        start = present.rfind(1, 0, start)
    parts.append(text[:stop])
    return "".join(reversed(parts))


def held_links(text, ledger):
    scan = Scan(text)
    occupied = bytearray(len(text))
    for a, b in scan.code:
        occupied[a:b] = b"\1" * (b-a)
    for t in scan.tokens:
        a, b = t.unit.at(t.start), t.unit.at(t.end-1)+1
        occupied[a:b] = b"\1" * (b-a)
    insert = []
    for w in ledger.works:
        cite = w.citation
        if not w.urls or not cite or re.search(r"[\[\]\n]", cite):
            continue
        for u in scan.units:
            if u.renders and u.kind in {"para", "cell"}:
                pos = u.text.find(cite, u.start)
                if pos < 0 or pos and u.text[pos-1].isalnum():
                    continue
                end = pos+len(cite)
                a, b = u.at(pos), u.at(end-1)+1
                if occupied.find(1, a, b) < 0 and text[a:b] == cite and ledger.identify(cite, u.text[end:])[0] is w:
                    insert.append((a, b, f"[{cite}]({canonical_dest(next(iter(w.urls.values())))})"))
                    occupied[a:b] = b"\1" * (b-a)
                    break
    return splice(text, insert)


def run_check(text, ledger):
    if re.search(r"[\ue000-\ue003]", text):
        raise ValueError("reserved Markdown scanner character in memo")
    records = defaultdict(list)
    for _ in range(40):
        scan = Scan(text)
        phases = [[], []]
        kept = []
        for t in scan.tokens:
            decision = decide(t, ledger, text)
            if decision.kept:
                if not t.unit.renders:
                    continue
                kept.append((t, decision.kept))
            if decision.edits:
                phase = int(t.kind in {"autolink", "ext", "email"})
                phases[phase].append((t.end-t.start, t.unit, decision))
        by_length = defaultdict(list)
        for size, u, decision in phases[0] or phases[1]:
            by_length[size].append((size, u, decision))
        # Token widths are bounded by the length of the input. Visit each bucket just once.
        chosen = [item for size in range(max(by_length, default=-1)+1) for item in by_length.get(size, ())]
        if not phases[0]:
            chosen.extend((0, u, d) for u in scan.units for d in plain_addresses(u, ledger))
        if not chosen:
            return text, scan, records, kept
        # Inner tokens take priority. A span occupies its interior boundaries, so insertions
        # may touch either end but cannot split a previously accepted replacement.
        occupied = bytearray(2*len(text)+1)
        edits = []
        for _, u, d in chosen:
            spans = [(u.at(a), u.at(b-1)+1 if b > a else u.at(a), value) for a, b, value in d.edits]
            ranges = [(2*a+1, 2*b) if a < b else (2*a, 2*a+1) for a, b, _ in spans]
            if any(occupied.find(1, a, b) >= 0 for a, b in ranges):
                continue
            for a, b in ranges:
                occupied[a:b] = b"\1" * (b-a)
            edits.extend(spans)
            if u.renders and d.record:
                kind, record = d.record
                records[kind].append(record)
        text = splice(text, edits)
    raise ValueError("link syntax did not stabilize after 40 passes")


def body_units(scan, text):
    end = len(text)
    for u in scan.units:
        if u.note:
            continue
        title = u.text.strip()
        if ((u.kind == "heading" and re.match(r"^(?:\*\*|__)?[ \t]*Table of Authorities\b", title, re.I))
                or u.kind == "para" and re.fullmatch(r"(?:\*\*|__)[ \t]*Table of Authorities[ \t]*:?[ \t]*(?:\*\*|__)[ \t]*:?", title, re.I)):
            end = text.rfind("\n", 0, u.offset)+1
            break
    marker = text.find(MARKER)

    def in_body(u):
        return u.renders and (u.offset < end or 0 <= marker < u.offset)

    live = reachable_notes(scan.refs, in_body)
    return [u for u in scan.units if u.renders and (u.note in live if u.note else in_body(u))]


def block_text(s):
    return re.sub(r"([\[\]<>])", r"\\\1", no_address(s))


def code_span(url):
    s = re.sub(r"[\s\x00-\x1f\x7f]+", "", url)
    n = max((len(m[0]) for m in re.finditer(r"`+", s)), default=0)
    fence = "`"*(n+1)
    return f"{fence} {s} {fence}" if n else f"{fence}{s}{fence}"


def unlinked_row(w):
    reason = ("excluded" if w.excluded_only else "not-used" if w.urls else
              "local-file" if re.match(r"(?:/|~/|file:|[A-Za-z]:[\\/])", w.location.strip()) else
              "zotero-only" if w.zotero else "no-address")
    return {"citation": no_address(one_line(delink(w.citation), 300)), "reason": reason, "url": next(iter(w.urls.values()), "")}


def row_text(row):
    url = row["url"]
    reasons = {"no-address": "the run holds no address for it.", "local-file": "a local file.",
               "excluded": "the settings exclude the sites where the run found this authority.",
               "zotero-only": "known from the Zotero library's record only, which gives no address.",
               "not-used": f"not linked in the text; the run's address for it is [{host_of(url)}]({link_dest(url)})."}
    return f"- {block_text(row['citation'])}: {reasons[row['reason']]}"


def validate_rows(block, ledger):
    known = {row_text(unlinked_row(w)) for w in ledger.works}
    # Generated rows may contain a literal email or other markup that was escaped on delivery.
    for raw in list(known):
        if any(ch in raw for ch in "@[<"):
            sample = HEADER+" Not linked:\n"+raw
            known.add(neutralise(sample, sample, ledger).split("\n", 1)[1])
    kind = None
    for line in block.split("\n"):
        if not line.startswith("- "):
            if line.endswith(" Not linked:"):
                kind = "not-linked"
            elif line.endswith(("vouches for it:", "vouches for them:")):
                kind = "after"
            elif line.endswith(("for a different source:", "as linking any authority:")):
                kind = "on"
            else:
                kind = None
            continue
        if kind == "not-linked" and line in known:
            continue
        m = re.fullmatch(r"- (`+)(.*?)\1(?: \((on|after): .*\))?", line)
        if m and kind in {"after", "on"} and (not m[3] or m[3] == kind):
            value = m[2][1:-1] if len(m[1]) > 1 else m[2]
            if value and code_span(value) == m[1]+m[2]+m[1]:
                category, url = dest_kind(value)
                if category != "address" and re.match(r"www\.", value, re.I):
                    category, url = "address", "http://"+value
                elif category != "address" and EMAIL.fullmatch("<"+value+">"):
                    category, url = "address", "mailto:"+value
                if category == "address" and ((address_key(url) in ledger.owners) == (kind == "on")):
                    continue
        raise ValueError("link-check row does not belong to this run: "+line)

def block_body(cited, linked, missing, unlinked, records, untied, has_links):
    vouch = "Each link kept in the text has an address in this run's source ledger" if has_links else ""
    removed, other, html, relative = (records[k] for k in ("removed", "other", "html", "relative"))
    if not any((removed, other, untied, missing, relative, html)):
        if not cited:
            return HEADER+" This memo cites no authority listed in the run's source ledger."
        if linked == cited:
            subject = "The one authority this memo cites is" if cited == 1 else f"All {cited} authorities this memo cites are"
            return f"{HEADER} {subject} linked in its text. {vouch}; a script compared every address in the memo with those and found none that the run does not hold. {CAVEAT}"

    def one(n, singular, plural):
        return singular if n == 1 else plural

    count = ""
    if cited:
        count = f"Of the {cited} {one(cited, 'authority', 'authorities')} this memo cites, {linked} {one(linked, 'is', 'are')} linked in its text."
    elif missing:
        count = "This memo cites no authority listed in this run's source ledger."
    unlisted = ""
    if missing:
        unlisted = (f"{missing} {one(missing, 'citation', 'citations')} in the text {one(missing, 'matches', 'match')} no authority listed in this run's source ledger, "
                    f"so {one(missing, 'it is', 'they are')} not in that count and {one(missing, 'was', 'were')} not checked for a link.")
    head = " ".join(filter(None, [HEADER, count, unlisted, vouch+"." if vouch else "", CAVEAT]))
    if unlinked:
        head += " Not linked:\n"+"\n".join(map(row_text, unlinked))
    sections = [head]

    def bullets(rows, field, label):
        return "\n".join("- "+code_span(r["url"])+(f" ({label}: {block_text(r[field])})" if r.get(field) else "") for r in rows)

    def links(n):
        return f"{n} {one(n, 'link was', 'links were')}"

    if other:
        n = len(other)
        sections.append(f"{links(n)} taken out of the memo because {one(n, 'its words name', 'their words name')} an authority listed for this run and "
                        f"the run does not hold {one(n, 'its address', 'their addresses')} for that authority: it holds {one(n, 'it', 'them')} for a different source:\n"
                        + bullets(other, "words", "on"))
    if removed:
        n = len(removed)
        sections.append(f"{links(n)} taken out of the memo because {one(n, 'its address is not one', 'their addresses are not ones')} this run holds. "
                        f"{one(n, 'It', 'They')} may be right; nothing in the run's record vouches for {one(n, 'it', 'them')}:\n"+bullets(removed, "before", "after"))
    if untied:
        n = len(untied)
        sections.append(f"{links(n)} kept that the check could not tie to a listed source: "
                        f"{one(n, 'its words and the citation after them name', 'their words and the citations after them name')} no authority listed for this run, "
                        f"or leave a doubt which one, or the run holds {one(n, 'its address', 'their addresses')} for no source. "
                        f"{one(n, 'It is', 'They are')} not counted as linking any authority:\n"+bullets(untied, "words", "on"))
    if html:
        n = len(html)
        sections.append(f"{links(n)} written as an HTML anchor to an address the run holds and {one(n, 'was', 'were')} rewritten as a Markdown link, judged like any other.")
    if relative:
        n = len(relative)
        dest = one(n, "its destination is a relative path", "their destinations are relative paths")
        sections.append(f"{links(n)} reduced to {one(n, 'its', 'their')} words because {dest}, which a published memo has no base address to resolve against. "
                        f"{one(n, 'It is', 'They are')} not in the lists above.")
    return "\n\n".join(sections)


LINE_PREFIX = re.compile(r"[ \t]+|[>+*-]|\d{1,9}[.)]|#{1,6}(?=[ \t])")


def neutralise(text, block, ledger):
    """Escape potential reader-created links outside code and canonical kept destinations."""
    def kept_spans(scan):
        block_at = text.rfind(block)
        for t in scan.tokens:
            if t.kind not in {"image", "link"}:
                continue
            if block_at >= 0 and t.unit.at(t.start) >= block_at:
                _, url = dest_kind(decode_md(bare_dest(t.dest)).strip())
                if (t.kind != "link" or t.definition or t.title or address_key(url) not in ledger.owners
                        or t.label != host_of(url)):
                    continue
            else:
                decision = decide(t, ledger, text)
                if not decision.kept or not t.unit.renders:
                    continue
                url = decision.kept[0]
            raw = t.unit.text[t.start:t.end]
            label = (host_of(url) if t.kind == "link" and address_label(t.label) else t.label).replace("\n", " ")
            replacement = raw.replace("\n", " ") if t.kind == "image" and not t.definition else f"{'!' if t.kind == 'image' else ''}[{label}]({canonical_dest(url)})"
            yield t, replacement if raw != replacement else None

    scan = Scan(text)
    kept = list(kept_spans(scan))
    edits = [(t.unit.at(t.start), t.unit.at(t.end-1)+1, value) for t, value in kept if value is not None]
    if edits:
        text = splice(text, edits)
        scan = Scan(text)
        kept = list(kept_spans(scan))
    shield = bytearray(len(text)+1)
    for a, b in scan.code:
        shield[a:b] = b"\1"*(b-a)
    for t, _ in kept:
        for a, b in ((t.start, t.label_start), (t.label_end, t.end)):
            for i in range(a, b):
                shield[t.unit.at(i)] = 1
    for m in re.finditer(r"\\+", text):
        if len(m[0]) % 2 and m.end() < len(text):
            # Mark an already escaped character separately, even if it is inside a kept span.
            shield[m.end()] |= 2
    line_content = set()
    for m in re.finditer("(?m)^", text):
        pos = m.start()
        while (prefix := LINE_PREFIX.match(text, pos)):
            pos = prefix.end()
        line_content.add(pos)
    escapes = bytearray(len(text))
    bracket = -1
    for m in re.finditer(r"[\[\]]|<(?=[A-Za-z/!?])|(?<=[A-Za-z0-9._+-])@(?=[A-Za-z0-9])", text):
        at = m.start()
        ch = m[0]
        if ch == "[":
            if not shield[at] & 2:
                bracket = at
            continue
        if ch == "]":
            start = bracket
            if not shield[at] & 2:
                bracket = -1
            next_ch = text[at+1:at+2]
            if next_ch not in ("(", "[", ":"):
                continue
            note = ""
            if start >= 0 and at-start <= 1000 and text.startswith("[^", start):
                value = text[start+2:at]
                if re.fullmatch(r"[^\]\s]+", value):
                    note = value.lower()
            if note in scan.notes and next_ch != "[":
                continue
            if next_ch == ":" and (note or start not in line_content or at-start > 1000):
                continue
        if not shield[at]:
            escapes[at] = 1
    for pattern, back in ((r"[A-Za-z][A-Za-z0-9+.-]{0,31}://", 3), (r"(?<![A-Za-z0-9_])[wW]{3}\.", 1)):
        for m in re.finditer(pattern, text):
            pos = m.end()-back
            if not shield[pos]:
                escapes[pos] = 1
    return splice(text, [(m.start(), m.start(), "\\") for m in re.finditer(b"\1", escapes)])


def check_memo(text, ledger, identity, note="", add_links=False):
    text = text.rstrip("\n")
    if add_links:
        text = held_links(text, ledger)
    text, scan, records, kept = run_check(text, ledger)
    units = body_units(scan, text)
    body = set(units)
    plain = no_address("\n\n#\n\n".join(u.text for u in units))
    works = list(named_works(ledger, plain))
    links = [(t, url, words, w) for t, (url, words, w) in kept if t.kind == "link" and re.match(r"https?:", url, re.I)]
    tied = {w for t, _, _, w in links if t.unit in body and w}
    untied = [{"url": url, "how": "opened", "words": one_line(words, 80)} for _, url, words, w in links if not w]
    unlinked = [unlinked_row(w) for w in works if w not in tied]
    missing = unlisted_count(ledger, plain)
    cited, linked = len(works), len(works)-len(unlinked)
    core = block_body(cited, linked, missing, unlinked, records, untied, bool(links))
    ref = digest_json([identity, text, records["removed"], records["other"], note])
    block = "\n\n".join(filter(None, (core, note, f"Link check reference: {ref}.")))
    finished = neutralise(text+"\n\n"+block, block, ledger).rstrip("\n")+"\n"
    counts = dict(sourcesCited=cited, sourcesLinked=linked, sourcesUnlinked=len(unlinked), linksRemoved=len(records["removed"]),
                  linksOther=len(records["other"]), linksUntied=len(untied), linksRelative=len(records["relative"]), citationsUnlisted=missing)
    # Bind the exact published block, including any neutralised punctuation in source prose.
    start = finished.rfind("\n"+HEADER)
    if start < 0:
        raise ValueError("could not locate the issued link-check block")
    return dict(memo=finished, block=finished[start+1:].rstrip("\n"), ref=ref, counts=counts,
                unlinked=unlinked, removed=records["removed"]+records["other"], draft_block=block)

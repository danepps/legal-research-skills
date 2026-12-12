"""Select public source addresses and strip unverified links from delivery prose."""
import html
import re
import unicodedata
from urllib.parse import quote, urlsplit, urlunsplit

from citation_identity import candidate_matches, emphasis, render
from citation_vocab import HISTORY, PIN, REPORTER, WL

ADDRESS = re.compile(r"(?:\b[a-z][a-z0-9]{0,31}://|://|(?<![\w/:])//(?=[\w-]+\.)|\bwww\.|\b(?:mailto|xmpp|javascript|vbscript|data|file|zotero|tel|sms):)"
                     r"(?:(?!\[\^)[\w\-./~:?#\[\]@!$&'()*+,;=%\u0300-\u036f])*", re.I)
LINK = re.compile(r"!?\[([^\]\n]{0,256})\]\(\s*(<?(?:[^()<>\s]|\([^()\s]*\))+>?)\s*\)")
EMAIL = re.compile(r"[\w.%+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,31}", re.ASCII)
ENTITY = re.compile(r"(?<!\\)&(?=#?[a-zA-Z0-9]{1,32};)")
ESCAPE = re.compile(r"\\([!-%'-/:-@\[-`{-~])")
TAG = re.compile(r"</?(?:a|abbr|address|area|article|aside|audio|b|base|bdi|bdo|blockquote|body|br|button|canvas|caption|cite|code|col|colgroup|data|datalist|dd|del|details|dfn|dialog|div|dl|dt|em|embed|fieldset|figcaption|figure|font|footer|form|frame|frameset|h[1-6]|head|header|hr|html|i|iframe|img|input|ins|kbd|label|legend|li|link|main|map|mark|math|meta|meter|nav|noscript|object|ol|optgroup|option|output|p|param|picture|pre|progress|q|rp|rt|ruby|s|samp|script|section|select|small|source|span|strike|strong|style|sub|summary|sup|svg|table|tbody|td|template|textarea|tfoot|th|thead|time|title|tr|track|u|ul|var|video|wbr)\b(?:\s+[^<>]{0,2000})?\s*/?>", re.I)
DASH_SUFFIX = re.compile(r"(?:[^\W\d_]+(?:['’][^\W\d_]+)*)?[.,:;!?'\")\]*_~]*$")
ENDING = ".,:;!?'\u0022*_~"
PART_END = " \t.,;:!?)]'\"’”"
GENERIC = set("here|link|this link|link here|click here|available here|available at|available online|online|full text|text|pdf|html|web|website|web page|webpage|download|url|source".split("|"))
INTRO = r"(?:(?:(?:(?:available|archived|accessible|retrievable|obtainable)(?: online)?|retrieved|reproduced) (?:at|from)|available online|online at|at):?\s*)?"
SIGNAL = re.compile(r"(?:^|[\s,;(*_])(?:see(?:\s+also|\s+generally)?|cf\.?|accord|compare|contra|but\s+see|e\.g\.)(?!\w)(?!\s+v\.)", re.I)
QUOTING = re.compile(r"\([ *_]{0,4}(?:quoting|citing|quoted in|cited in|cited with approval in|in turn quoting|reviewing|construing|interpreting|applying|adopting|overruling|abrogating|superseding|following|discussing|distinguishing|criticizing|disapproving)\b", re.I)
PAREN = re.compile(r"(?:plurality opinion|per curiam|en banc|mem\.?|memorandum(?: opinion| decision)?|table(?: decision)?|unpublished(?: table)?(?: decision| opinion| order)?|slip op(?:\.|inion)?|order|[\w'. -]+, (?:C\. ?)?J\.(?:J\.)?, (?:dissenting|concurring|respecting)[^()]{0,80}|(?:statement|opinion) of [\w.' -]+(?:, (?:C\. ?)?J\.)?|(?:emphasis|alterations?|brackets?) (?:added|omitted|in original)|(?:internal )?(?:quotation marks?|citations?|footnotes?)(?:(?:,| and) (?:internal )?(?:quotation marks?|citations?|footnotes?|alterations?)){0,3} omitted|last (?:visited|accessed|updated|modified) [^()]{1,40}|on file with [^()]{1,80}|(?:repealed|expired|rescinded|effective)(?: [^()]{0,40})? (?:1[5-9]|20)\d\d|" + INTRO + r"\x01+[.,:!?)\]'\"’”]*)", re.I)


def dash_end(s):
    last = None
    for run in re.finditer(r"-{2,}", s):
        last = run
    return last if last and DASH_SUFFIX.fullmatch(s, last.end()) else None


def address_end(s, dash=True):
    cut = dash_end(s) if dash else None
    end = cut.start() if cut else len(s)
    extra = {")": s.count(")", 0, end) - s.count("(", 0, end),
             "]": s.count("]", 0, end) - s.count("[", 0, end)}
    while end and (s[end-1] in ENDING or extra.get(s[end-1], 0) > 0):
        if s[end-1] in extra:
            extra[s[end-1]] -= 1
        end -= 1
    return end, bool(cut)


def strip_addresses(s, gone="(address removed)"):
    def remove(m):
        return gone + m[0][address_end(m[0])[0]:]
    def active(t):
        return any(rx.search(t) for rx in (ADDRESS, TAG, EMAIL, ENTITY, ESCAPE)) or "](" in t or "][" in t
    for _ in range(8):
        if not active(s):
            break
        s = ENTITY.sub(r"\\&", ESCAPE.sub(r"\1", s))
        s = LINK.sub(lambda m: m[1] if ADDRESS.search(m[2]) or EMAIL.search(m[2]) else m[0], s)
        s = TAG.sub("", s.replace("](", "] (").replace("][", "] ["))
        s = ADDRESS.sub(remove, s)
        s = EMAIL.sub(lambda m: gone + (m[0][d.start():] if (d := dash_end(m[0])) else ""), s)
        s = " ".join(re.sub(r"<\s*((?:\(address removed\))?)\s*>", r"\1", s).split())
    if active(s):
        raise ValueError("ambiguous nested link syntax in free text")
    return re.sub(r"[<>]", r"\\\g<0>", s)


def one_line(s, gone="(address removed)"):
    return strip_addresses(" ".join(s.split()), gone)


def word_key(s):
    return " ".join(re.findall(r"[^\W_]+", emphasis(LINK.sub(r"\1", s)).lower()))


def end_paren(s, pos):
    depth = 0
    for i in range(pos, len(s)):
        if s[i] == "(":
            depth += 1
        elif s[i] == ")":
            depth -= 1
            if not depth:
                return i + 1
    return len(s)


def top_level(s):
    parts = []
    start = pos = 0
    while pos < len(s):
        if s[pos] not in "(,;":
            pos += 1
            continue
        if s[start:pos].strip():
            parts.append((start, pos, "text"))
        if s[pos] == "(":
            end = end_paren(s, pos)
            parts.append((pos, end, "paren"))
            pos = end
        else:
            if s[pos] == ";":
                parts.append((pos, pos+1, "semi"))
            pos += 1
        start = pos
    if s[start:].strip():
        parts.append((start, len(s), "text"))
    return parts


def link_kind(s, m, v, search):
    label = m[1].strip()
    key = word_key(label)
    if ADDRESS.fullmatch(label) or key in GENERIC:
        return "own"
    titles = [v.get("title", "")] if v["kind"] in {"book","article","note"} else []
    if v["kind"] == "case":
        rep = LINK.sub(r"\1", v["reporterCite"])
        titles = [v["caseName"], rep, *(x[0] for rx in (REPORTER, WL) for x in rx.finditer(rep))]
    if key and any(key == word_key(t) for t in titles):
        return "own"
    if v["kind"] == "other" and key:
        before, after = s[:m.start()].rstrip(" *_"), s[m.end():].lstrip(" *_")
        if not before or (before.endswith(",") and (not after or after[0] in ",(;.")
                          and f" {key} " in f" {word_key(search)} "):
            return "own"
        if re.fullmatch(f"(?:{REPORTER.pattern}|{WL.pattern})(?:,? (?:at )?\\*?\\d+)?", emphasis(label)):
            return "cite"
    return "other"


def mask_addresses(s, v, search):
    spans = []
    for m in LINK.finditer(s):
        dest = m[2].strip("<>")
        if ADDRESS.fullmatch(dest):
            end, unclear = address_end(dest)
            spans.append((m.start(), m.end(), dest[:end], unclear, link_kind(s, m, v, search)))
    links = spans[:]
    j = 0
    for m in ADDRESS.finditer(s):
        while j < len(links) and links[j][1] <= m.start():
            j += 1
        if j < len(links) and links[j][0] < m.end():
            continue
        a, b = m.start(), m.start() + address_end(m[0], False)[0]
        opening = re.search(r"<[ \t]{0,8}$", s[max(0,a-9):a])
        closing = re.match(r"[ \t]{0,8}>", s[b:b+9])
        if opening and closing:
            a -= len(opening[0])
            b += len(closing[0])
        end, unclear = address_end(m[0])
        spans.append((a,b,m[0][:end],unclear,"own"))
    mask, last = [], 0
    for a,b,_,_,kind in sorted(spans):
        mask.extend((s[last:a], {"own":"\1","cite":"\3","other":"\2"}[kind] * (b-a)))
        last = b
    return "".join(mask) + s[last:], sorted(spans)


def source_parts(v, search=""):
    text = render(dict(v, subsequentHistory="")).replace("’", "'").replace("‘", "'")
    if v["kind"] in {"case","other"}:
        pos, chunks = 0, []
        while (m := QUOTING.search(text, pos)):
            chunks.append(text[pos:m.start()])
            pos = end_paren(text, m.start())
        text = "".join(chunks) + text[pos:]
    mask, spans = mask_addresses(text, v, search)
    if v["kind"] not in {"case", "other"}:
        return text, [r for r in spans if r[-1] == "own"], "other_authority" if spans else ""
    elements = [(a,k,mask[a:b].strip()) for a,b,k in top_level(mask)]
    while elements and not elements[-1][2].strip(PART_END):
        elements.pop()
    def source_paren(s):
        return all(PAREN.fullmatch(t.strip()) for t in s[1:-1].split(";"))
    def signed(k,s):
        if k == "semi":
            return True
        if k == "paren" and source_paren(s):
            return False
        return (SIGNAL.search(s) or HISTORY.search(s) or
                k == "paren" and (re.search(r"[\1-\3;]",s) or REPORTER.search(s) or WL.search(s)))
    def dated(k,s):
        return k=="paren" and re.search(r"\b(?:1[5-9]|20)\d\d\.?\)$", s) and not signed(k,s)
    date = None
    for i,(a,k,s) in enumerate(elements):
        if signed(k,s) or "\2" in s:
            break
        if dated(k,s) and not source_paren(s):
            date = i
            break
    cut = len(text)
    for i in range(1 if date is None else date+1,len(elements)):
        a,k,s = elements[i]
        body = re.sub(r"(?<=\x01)\[\^[^\]\s]+\]$", "", s).rstrip(PART_END)
        if k == "text":
            if not body or re.fullmatch(INTRO + r"\x01+", body, re.I) or PIN.fullmatch(body):
                continue
            stop = re.match(INTRO + r"\x01+[.!?]+(?=\s)", s, re.I)
            if stop:
                cut = a + (len(mask[a:])-len(mask[a:].lstrip())) + stop.end()
                break
            if (REPORTER.fullmatch(body) or WL.fullmatch(body)) and not (i+1<len(elements) and dated(*elements[i+1][1:])):
                continue
        if k == "paren" and source_paren(s):
            continue
        cut = a
        break
    own = [r for r in spans if r[1] <= cut and (r[-1] == "own" or
           r[-1] == "cite" and date is not None and r[1] <= elements[date][0])]
    if own or not spans:
        return text[:cut], own, ""
    second = any(signed(k,s) for _,k,s in elements) or sum(len(rx.findall(mask)) for rx in (REPORTER, WL)) + len(re.findall(r"\x03+",mask)) > 1
    if any(r[3] and re.fullmatch(INTRO, mask[cut:r[0]].strip(" ,"), re.I) for r in spans):
        return text[:cut], [], "address_end_unclear"
    if date is not None or not second and all(r[-1] != "own" for r in spans):
        return text[:cut], [], "other_authority"
    if second or "\2" in mask:
        return text[:cut], [], "source_part_unclear"
    return text[:cut], [r for r in spans if r[-1] == "own"], ""


HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)
ENGINE = re.compile(r"(?:www\.)?(?:google\.[a-z.]+|bing\.com|(?:html\.)?duckduckgo\.com|search\.(?:yahoo|brave)\.com|yandex\.[a-z]+|baidu\.com|ecosia\.org|startpage\.com)")
UNRESERVED = re.compile(r"%([a-f0-9]{2})", re.I)


def unreserved(s):
    def decode(m):
        c = chr(int(m[1],16))
        return c if c.isascii() and (c.isalnum() or c in "._~-") else m[0]
    return UNRESERVED.sub(decode,s)


def web_address(raw, doi=False):
    bad = ("", "not_web_address")
    if not isinstance(raw,str) or len(raw.strip()) > 2000:
        return bad
    raw = raw.strip()
    if doi:
        raw = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", raw, flags=re.I)
        if not re.fullmatch(r"10\.\d{4,9}/[^?#\s]+",raw) or re.search(r"(?:^|/)\.\.?(?:/|$)",unreserved(raw)):
            return bad
        raw = "https://doi.org/" + raw
    raw = re.sub(r"&(?:#\d{1,7}|#[xX][0-9A-Fa-f]{1,6}|amp|lt|gt|quot|apos|nbsp);", lambda m: html.unescape(m[0]),raw)
    if re.search(r"&#?[a-zA-Z0-9]{1,32};|[\s<>\"\\`]",raw) or any(unicodedata.category(c).startswith("C") for c in raw):
        return bad
    try:
        u = urlsplit(raw)
        host = (u.hostname or "").rstrip(".")
        if (u.scheme not in {"http","https"} or not u.netloc.isascii() or not HOST.fullmatch(host)
                or not re.fullmatch(r"[^:@]+(?::[0-9]{1,5})?",u.netloc) or u.port == 0):
            return bad
        port = u.port
    except ValueError:
        return bad
    stack = []
    for part in (u.path or "/").split("/")[1:]:
        decoded = unreserved(part)
        if decoded == "..":
            if stack:
                stack.pop()
        elif decoded != ".":
            stack.append(part)
    path = "/" + "/".join(stack)
    if u.path and unreserved(u.path.split("/")[-1]) in (".","..") and not path.endswith("/"):
        path += "/"
    p, q = unreserved(path).lower(), unreserved(u.query)
    court = host == "courtlistener.com" or host.endswith(".courtlistener.com")
    if court and re.match(r"^/+api(?:/|$)",p):
        return bad
    if ((court and p=="/" and re.search(r"(?:^|&)q=",q))
        or (re.fullmatch(r"scholar\.google\.[a-z.]+",host) and (p=="/scholar" or p=="/" and q))
        or (ENGINE.fullmatch(host) and (re.fullmatch(r"/(?:search|url|webhp|html)/?",p) or p=="/" and q or host.startswith("search.") or "duckduckgo" in host))
        or (q and re.fullmatch(r"(?:search|searchresults?|results?|lucenesearch)(?:\.[a-z]+)?",p.rstrip("/").split("/")[-1]))):
        return "", "search_page"
    netloc = u.hostname + (f":{port}" if port and port != {"http":80,"https":443}[u.scheme] else "")
    safe = "/%:;=@!$&+,~"
    return urlunsplit((u.scheme,netloc,quote(path,safe=safe+"'"),quote(u.query,safe=safe+"?"),quote(u.fragment,safe=safe+"?'"))), ""


def choose_link(v, search, opened, cleaned):
    own, spans, refused = source_parts(v, search.get("citation",""))
    candidates = []
    text, url, rec = [v.get(k) for k in ("textUrl","url","recordUrl")]
    if opened:
        candidates.append(("text",text or url))
    elif text:
        candidates.append(("unopened_text",None))
    candidates.extend([("record",rec), ("record",url if not opened else "")])
    urls = {r[2] for r in spans}
    if len(urls)>1:
        candidates.append(("two_addresses",None))
    elif urls:
        candidates.append(("address_end_unclear",None) if any(r[3] for r in spans) else ("record",next(iter(urls))))
    elif refused:
        candidates.append((refused,None))
    if v["kind"] != "case":
        candidates.append(("doi",v.get("doi","")))
    if search.get("url"):
        candidates.append(("search",search["url"]) if candidate_matches(search.get("citation",""),v,cleaned) else ("other_citation",None))
    reasons = []
    for kind,raw in candidates:
        if raw is None and kind not in {"text","record","doi"}:
            reasons.append(kind)
        elif raw:
            address, reason = web_address(raw,kind=="doi")
            if address:
                record = web_address(rec)[0] if kind=="text" else ""
                if record.split("#")[0].rstrip("/") == address.split("#")[0].rstrip("/"):
                    record = ""
                return kind,address,record,""
            reasons.append(reason)
    return "none","","",next(iter(reasons),"none_returned")

"""Render verified bibliographic fields and match them to a search result."""
import re
import unicodedata

from citation_vocab import EDITOR_STOP, JOURNAL, PARTICLES

FIELDS = "caseName reporterCite courtYear subsequentHistory authors title volume journal firstPage year edition citationText opinionAuthor".split()
REQUIRED = {"case": "caseName reporterCite courtYear", "book": "authors title year",
            "note": "title volume journal firstPage year", "article": "authors title volume journal firstPage year",
            "other": "citationText"}


def citation_parts(v):
    """Keep the verified name or title separate from the legacy Markdown delimiters."""
    k = v.get("kind")
    if not isinstance(k, str) or k not in REQUIRED or any(not isinstance(v.get(f), str) or not v[f].strip() for f in REQUIRED[k].split()):
        raise ValueError("incomplete verified citation fields")
    if any(not isinstance(v.get(key, ""), str) for key in FIELDS):
        raise ValueError("verified citation fields must be text")
    f = {key: v.get(key, "").strip() for key in FIELDS}
    if k == "case":
        tail = ", {reporterCite} ({courtYear})".format(**f)
        part = v.get("opinionPart")
        if part == "plurality":
            tail += " (plurality opinion)"
        if part in {"concurrence", "dissent"} and f["opinionAuthor"]:
            tail += " (%s, J., %s)" % (f["opinionAuthor"], "dissenting" if part == "dissent" else "concurring")
        if f["subsequentHistory"]:
            tail += ", " + f["subsequentHistory"].rstrip(".,;")
        return [{"text": f["caseName"], "italic": True}, {"text": tail, "italic": False}]
    if k == "book":
        date = " ".join(filter(None, (f["edition"], f["year"])))
        tail = f" ({date})"
    elif k in {"article", "note"}:
        if k == "note" and not re.search(r"\b(?:Note|Comment)\b", f["authors"]):
            f["authors"] = (f["authors"] + ", " if f["authors"] else "") + "Note"
        tail = ", {volume} {journal} {firstPage} ({year})".format(**f)
    else:
        return [{"text": f["citationText"], "italic": False}]
    return [{"text": f["authors"] + ", ", "italic": False},
            {"text": f["title"], "italic": True}, {"text": tail, "italic": False}]


def render(v):
    return "".join("*" + p["text"] + "*" if p["italic"] else p["text"] for p in citation_parts(v))


def emphasis(s):
    return re.sub(r"[*_]+", lambda m: m[0] if s[m.start()-1:m.start()].isalnum()
                  and s[m.end():m.end()+1].isalnum() else "", s)


def citation_key(s):
    s = emphasis(unicodedata.normalize("NFC", s))
    s = re.sub("[‘’‚‛′]", "'", re.sub('[“”„‟″]', '"', re.sub("[‐-―−]", "-", s)))
    s = " ".join(s.split()).removesuffix(".")
    start = re.search(r"(?<![^\W_])\d", s)
    if not start:
        return s.lower()
    pieces = re.split(r"(\([^()\s]{1,16}\))", s[start.start():])
    return s[:start.start()].lower() + "".join(x if i % 2 else x.lower() for i, x in enumerate(pieces))


def tokens(s):
    s = emphasis("".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)))
    s = re.sub("['‘’ʼ‐-―−-]", "", s.replace("&", " and ").replace(";", ","))
    return re.findall(r"[\w*]+|[,()]", s)


YEAR = re.compile(r"(?:1[5-9]|20)\d\d")
NOUN = {"ed", "eds", "edn", "edns", "edition", "editions", "edicion", "edizione", "edicao"}
ORDINAL = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split()
QUALIFIERS = set("rev expanded enlarged updated new abridged unabridged international student concise special".split())


def qualifier(word):
    if YEAR.fullmatch(word):
        return "year " + word
    ordinal = re.fullmatch(r"(\d{1,3})(?:st|nd|rd|th|d|e|er|re|eme)", word)
    if ordinal:
        return str(int(ordinal[1]))
    if word in ORDINAL:
        return str(ORDINAL.index(word) + 1)
    word = {"revised": "rev", "abr": "abridged"}.get(word, word)
    return word if word in QUALIFIERS else None


def edition_parts(parts, field=False):
    found = []
    segment = []
    for token in [*parts, None]:
        if token not in {",", "(", ")", None}:
            segment.append(token)
            continue
        words = [w.lower() for w in segment]
        if NOUN.intersection(words):
            names = segment[:-1]
            editor = (token == "," and words[-1] in {"ed", "eds"} and sum(w[:1].isupper() for w in names) >= 2
                      and all((w[:1].isupper() or w.lower() in PARTICLES or w == "and") and
                              not re.search(r"\d", w) and w.lower() not in EDITOR_STOP | NOUN
                              and qualifier(w.lower()) is None for w in names))
            if not editor:
                if YEAR.fullmatch(words[-1]):
                    words.pop()
                quals = [qualifier(w) for w in words[:-1]]
                if words and words[-1] in {"ed", "edn", "edition"} and quals and all(quals):
                    found.append(tuple(quals))
                else:
                    found.append(("unread", *(("edition" if w in NOUN else qualifier(w) or w) for w in (words[:-1] if words[-1] in NOUN else words))))
        segment = []
    if field and parts and not found and not NOUN.intersection(w.lower() for w in parts):
        vals = [qualifier(w.lower()) for w in parts]
        found.append(tuple(vals) if all(vals) else ("unread", *(q or w.lower() for q, w in zip(vals, parts))))
    return found


def people(words):
    s = re.sub(r"\( (?:eds?|editors?|trans|translators?) \)", ",", " ".join(words).lower())
    if "(" in s or ")" in s:
        return None
    etc = bool(re.search(r"\bet al\b", s))
    groups = []
    for person in re.split(r",|\band\b", re.sub(r"\bet al\b", "", s)):
        names = [w for w in person.split() if w not in {"jr","sr","ii","iii","iv","ed","eds","editor","editors","trans","translator","translators"}]
        if len(names) == 1:
            return None
        if names:
            groups.append(names)
    return (groups, etc) if groups else None


def same_book(s, v):
    t = tokens(s)
    title = [",", *tokens(v["title"])]
    if not t or t[-1] != ")" or "(" not in t or any(x in title for x in "()"):
        return False
    par = len(t) - 1 - t[::-1].index("(")
    before, tail = t[:par], t[par+1:-1]
    if [w.lower() for w in before[-len(title):]] != [w.lower() for w in title] or ")" in tail:
        return False
    years = [w for w in tail if YEAR.fullmatch(w)]
    if len(years) != 1 or years != [w for w in tokens(v["year"]) if YEAR.fullmatch(w)]:
        return False
    editions, verified = edition_parts(tail), edition_parts(tokens(v.get("edition", "")), field=True)
    if editions and verified and any([e] != verified for e in editions):
        return False
    authors = before[:-len(title)]
    volumes = [tail[i+1] for i, w in enumerate(tail[:-1]) if re.fullmatch(r"vol(?:s|umes?)?", w, re.I)]
    if authors and authors[0].isdigit():
        volumes.append(authors.pop(0))
    if any(x != v.get("volume") for x in volumes):
        return False
    a, b = people(authors), people(tokens(v["authors"]))
    if not a or not b or a[1] != b[1] or len(a[0]) != len(b[0]):
        return False
    return all(p[-1] == q[-1] and all(x == y or (min(len(x), len(y)) == 1 and x[0] == y[0])
               for x, y in zip(p[:-1], q[:-1])) for p, q in zip(a[0], b[0]))


SMALL = {"of", "the", "and", "&", "on", "for", "in", "at"}
SHORT = {v for forms in JOURNAL.values() for v in forms}


def journal_parts(s):
    words, gaps = [], [[]]
    for w in re.sub(r"[.,]", " ", s).split():
        if w in SMALL:
            gaps[-1].append("and" if w == "&" else w)
        else:
            words.append(w)
            gaps.append([])
    return words, gaps, bool(re.search(r"[^\W\d_]\.", s) or SHORT.intersection(words))


def omits(short, long):
    pos = 0
    for w in long:
        if pos < len(short) and w == short[pos]:
            pos += 1
        elif w not in {"of", "the", "at", "in"}:
            return False
    return pos == len(short)


def candidate_matches(searched, raw, cleaned):
    s = citation_key(searched)
    if s == citation_key(render(raw)):
        return True
    if not s or len(searched) > 1000 or cleaned:
        return False
    if raw["kind"] == "book":
        return same_book(searched, raw)
    if raw["kind"] not in {"article", "note"}:
        return False
    pre, post = citation_key(render(dict(raw, journal="\0"))).split("\0")
    if not s.startswith(pre) or not s.endswith(post):
        return False
    a, ga, ab = journal_parts(s[len(pre):-len(post)])
    b, gb, bb = journal_parts(citation_key(raw["journal"]))
    return (bool(a) and len(a) == len(b)
            and all(x == y or x in JOURNAL.get(y, ()) or y in JOURNAL.get(x, ()) for x,y in zip(a,b))
            and all(x == y or (ab or bb) and (omits(x,y) or omits(y,x)) for x,y in zip(ga,gb)))

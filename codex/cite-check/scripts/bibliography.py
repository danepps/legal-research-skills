"""Bibliographic fields used by Cite-check's local and Zotero lookups."""
from __future__ import annotations

import re
import unicodedata

from md_render import render_inline

SIGNAL_RE = re.compile(
    r"^(?:(?:see|cf\.|but|compare|with|accord|contra|also|generally|e\.g\.|sources cited in|citing)[,.;\s]+)+",
    re.I)
HEREINAFTER_RE = re.compile(r"\s*\[hereinafter[^\]]*\]", re.I)
PAREN_RE = re.compile(r"\s*\((?![^)]*\b(?:1[6-9]|20)\d{2}\))[^()]*\)")  # parentheticals without a year
ET_AL_RE = re.compile(r",?\s+et\s+al\.?", re.I)
# "Author, Chapter Title, in Book Title 575 (eds., 2020)": the chapter is the cited work.
IN_BOOK_RE = re.compile(r",\s+in\s+(?=[A-Z0-9])")
YEAR_RE = re.compile(r"\b((?:1[6-9]|20)\d{2})\b")
ARTICLE_RE = re.compile(
    r"^(?P<authors>.+?),\s+(?P<title>.+?),\s+(?P<vol>\d+)\s+(?P<journal>[A-Z][A-Za-z.&'’\-\s]+?)\s+"
    r"(?P<first>\d+)(?:,\s*(?P<pin>[\d,\s–\-]+?))?\s*\((?P<year>(?:1[6-9]|20)\d{2})\)")
BOOK_RE = re.compile(
    r"^(?P<authors>.+?),\s+(?P<title>.+?)(?:\s+(?P<page>\d+(?:[–\-]\d+)?))?\s*\((?P<edparen>[^)]*?)\b(?P<year>(?:1[6-9]|20)\d{2})\)")


# ---- cite parsing -----------------------------------------------------------------------
def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()


def tokens(s: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", fold(s)) if t]


def clean_cite(cite: str) -> str:
    s = render_inline(cite or "").strip()
    s = HEREINAFTER_RE.sub("", s)
    s = SIGNAL_RE.sub("", s).strip()
    return re.sub(r"\s+", " ", s).strip().rstrip(".;,")


def last_names(authors: str) -> list[str]:
    out = []
    authors = ET_AL_RE.sub("", authors or "")
    for a in re.split(r"\s*(?:&|\band\b|,)\s*", authors or ""):
        a = re.sub(r"\b(?:jr|sr|ii|iii|iv|ed|eds|trans)\.?$", "", a.strip(), flags=re.I).strip()
        if not a:
            continue
        parts = tokens(a)
        if parts:
            out.append(parts[-1])
    return out


def parse_cite(cite: str, kind: str = "") -> dict:
    """Best-effort fields from a footnote cite. Never raises; missing fields are ''."""
    s = clean_cite(cite)
    years = YEAR_RE.findall(s)
    f = {"text": s, "authors": "", "title": "", "container": "", "volume": "", "first": "", "journal": "",
         "year": years[-1] if years else "", "lastNames": [], "pattern": ""}
    m = ARTICLE_RE.match(s)
    if m and kind in ("article", "other", ""):
        f.update(authors=m.group("authors"), title=m.group("title"), volume=m.group("vol"),
                 journal=m.group("journal").strip(), first=m.group("first"), year=m.group("year"),
                 pattern="article")
    else:
        m = BOOK_RE.match(s)
        if m:
            f.update(authors=m.group("authors"), title=m.group("title"), year=m.group("year"),
                     first=m.group("page") or "", pattern="book")
    # Parentheses in a title can distinguish works, e.g. "(Part II)".
    # Strip explanatory parentheticals only outside the parsed citation.
    end = m.end() if m else 0
    tail = s[end:]
    while (shorter := PAREN_RE.sub("", tail)) != tail:
        tail = shorter
    f["text"] = (s[:end] + tail).strip().rstrip(".;,")
    if f["pattern"] == "book" and IN_BOOK_RE.search(f["title"]):
        # 2026-11-12: "Author, Chapter Title, in The Oxford Handbook of ..." parsed the
        # whole tail as the title and matched the Handbook's own record (no PDF) instead of the
        # chapter's (with one). The chapter title is the title; the book is its container.
        chapter, container = IN_BOOK_RE.split(f["title"], 1)
        f.update(title=chapter.strip(), container=container.strip(), pattern="chapter")
    if f["authors"] and len(tokens(f["authors"])) > 12:
        # the first comma was inside the title; treat everything as title text
        f["title"] = f["authors"] + ", " + f["title"]
        f["authors"] = ""
    f["lastNames"] = last_names(f["authors"])
    f["etAl"] = bool(ET_AL_RE.search(f["authors"]))
    return f

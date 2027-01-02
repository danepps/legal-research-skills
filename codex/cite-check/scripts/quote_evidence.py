"""Rules for recognizing the quotation and source checked in a later run."""
import re
import unicodedata


def words(text):
    parts = re.split(r"([^\w]+|_+)", unicodedata.normalize("NFKC", text).casefold())
    for i in range(1, len(parts), 2):
        if parts[i-1][-1:].isdigit() and parts[i+1][:1].isdigit():
            # Whitespace can separate two figures. "1 2" is different from
            # "12", as is "1, 234" from "1,234". Only fold dash variants.
            parts[i] = re.sub(r"[‐-―−﹘﹣－]", "-", parts[i])
        else:
            parts[i] = " "
    return " ".join("".join(parts).split())


def quote_pair(row):
    """Retain all the words, including significant punctuation between digits."""
    return words(row.get("quote") or ""), words(row.get("source") or "")


def quote_rechecked(item, checked, whole, busy, *, legacy_excerpts=False):
    """A checked passage must identify the words and source, even on a whole-draft run."""
    quote, source = quote_pair(item)
    if not quote or not source:
        return False
    said = words(item.get("sourceText") or "") if whole and item.get("verdict") != "pincite_off" else ""
    for row in checked:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in ("quote", "source")):
            continue
        # Claude through 1.6.65 cut normalized text at 160/80 then trimmed a
        # possible trailing space. A boundary-length value may only be a prefix.
        if legacy_excerpts and (len(row["quote"]) >= 159 or len(row["source"]) >= 79):
            continue
        current, work = quote_pair(row)
        if source != work:
            continue
        if current == quote:
            return True
        # The misquotation was corrected to words the old finding documented
        # in the source. A current complaint about those words keeps it open.
        if (said and len(current) >= 20 and f" {current} " in f" {said} "
                and (current, source) not in busy):
            return True
    return False

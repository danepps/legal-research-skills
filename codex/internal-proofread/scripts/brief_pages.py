"""Optional TOC page cache for clean, searchable exports with printed page labels."""

import re

from brief_review import require
from filing_review import PAGE, read_pdf


_LEADER = re.compile(r"(?:[.·…]\s*){2,}([0-9]+|[ivxlcdm]+)?$", re.I)
_ROMAN = re.compile(r"M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", re.I)


def _scan(pdf, titles, expected=None):
    info = read_pdf(pdf)
    require(not info["warning"], "PDF extraction reported a warning. Check the export manually.")
    titles = [" ".join(t.split()) for t in titles]
    require(titles and all(titles) and len(set(titles)) == len(titles), "Use distinct, nonempty headings.")
    seen, headings, rows = set(), [], []
    leaders = 0
    for page, raw in enumerate(info["pages"]):
        lines = [" ".join(line.split()) for line in raw if line.strip()]
        require(lines and not any("\ufffd" in s for s in lines), "Blank or unreadable PDF page.")
        edges = {}
        for i in {0, len(lines) - 1}:
            match = PAGE.fullmatch(lines[i])
            if match and (match[1].isdigit() or _ROMAN.fullmatch(match[1])):
                edges[i] = match[1]
        require(len(set(edges.values())) <= 1, "Conflicting printed page labels.")
        label = next(iter(edges.values()), "")
        if label:
            require(label.lower() not in seen, "Repeated printed page label.")
            seen.add(label.lower())
        lines = [line for i, line in enumerate(lines) if i not in edges]
        for start, line in enumerate(lines):
            # A sentence ending in an ellipsis alone is not an extra contents row.
            if expected is not None and line[-1].isalnum() and _LEADER.search(line):
                leaders += 1
            for title in titles:
                text, end = line, start
                while title.startswith(text + " ") and end + 1 < len(lines):
                    end += 1
                    text += " " + lines[end]
                if not text.startswith(title):
                    continue
                suffix = text[len(title):].strip()
                if not suffix and end + 1 < len(lines) and _LEADER.fullmatch(lines[end + 1]):
                    suffix = lines[end + 1]
                if not suffix:
                    require(label, "Heading has no printed page label.")
                    headings.append((title, label, (page, start), (page, end)))
                elif row := _LEADER.fullmatch(suffix):
                    rows.append((title, row[1], (page, end)))
    require([h[0] for h in headings] == titles and
            all(a[3] < b[2] for a, b in zip(headings, headings[1:])),
            "Missing, repeated, overlapping or out-of-order headings. Check the export manually.")
    actual = [h[1] for h in headings]
    if expected is not None:
        require(actual == expected, "Printed heading pages changed. Refresh the table of contents.")
        require(leaders == len(rows) and [r[:2] for r in rows] == list(zip(titles, actual))
                and rows[-1][2] < headings[0][2],
                "Contents rows do not match the headings and printed labels in order.")
    return actual


def printed_pages(pdf: bytes, titles: list[str]) -> list[str]:
    """Return only labels read from the pages bearing the supplied headings."""
    return _scan(pdf, titles)


def check_entries(pdf: bytes, titles: list[str], labels: list[str]) -> None:
    """Verify the second export's displayed contents and recheck all heading pages."""
    require(isinstance(labels, list), "Supply the printed labels from the first export.")
    _scan(pdf, titles, labels)

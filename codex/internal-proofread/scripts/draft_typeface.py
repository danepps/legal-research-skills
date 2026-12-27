"""DOCX typeface evidence shared by the independently installed Codex skills."""
from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import re

import bluebook_form as form
import typeface_as_set as renderer

FILENAME = "fulltext_fmt.txt"
W = form.W


def runs(paragraph, styles, note_labels=None):
    """Use the existing extractor's note calls, without editing the source tree.

    Proofread leaves calls out. Cite Check keeps [[FN:display]] and both
    readers keep the custom glyph. Adapt references before measuring offsets.
    """
    if paragraph.find(".//" + W + "footnoteReference") is not None:
        paragraph = deepcopy(paragraph)
        for ref in paragraph.iter(W + "footnoteReference"):
            if note_labels is None:
                ref.tag = W + "footnoteRef"
            else:
                raw = ref.get(W + "id", "")
                ref.set(W + "id", str(note_labels.get(raw, raw)))
                ref.attrib.pop(W + "customMarkFollows", None)
    style = paragraph.find(W + "pPr/" + W + "pStyle")
    return form.runs_spans(paragraph, styles, style.get(W + "val") if style is not None else None)


def clean(runs):
    # clean_spans joins like spans across a one-character gap. Keep a
    # one-character roman run (especially punctuation) from acquiring italics.
    roman = frozenset({"roman"})
    text, spans = form.clean_spans([(t, props or roman) for t, props in runs])
    return text, [(a, b, props) for a, b, props in spans if props != roman]


class MarkedDraft:
    """One labeled line per aligned block. Never substitute plain text on failure."""

    def __init__(self):
        self.lines = []
        self.omitted = []
        self.findings = []

    def add(self, label, plain, formatted, *, in_note=None):
        if formatted is not None:
            text, spans = formatted
            tagged = form.render_marked(text, spans)
            line = f"[{label}] {tagged}"
            if (text == plain and renderer.strip_tags(tagged) == plain
                    and renderer.fmt_lines(line) == [(label, tagged)]
                    and renderer.parse(tagged) is not None):
                self.lines.append(line)
                if in_note is not None:
                    for row in form.typeface_lint(text, spans, label, in_note):
                        # _ctx adds display ellipses on long lines. Choose a
                        # literal draft slice for a new finding's search anchor.
                        context = row["find"]
                        if context not in text:
                            context = context.removeprefix("…").removesuffix("…")
                        if "[[FN:" in context or "[EN#" in context or context not in text:
                            context = row["exact"]
                        row["find"] = context.strip()
                        self.findings.append(row)
                return True
        self.omitted.append(label)
        return False

    def save(self, directory: Path | None, limitations: list[str]) -> dict:
        data = "".join(line + "\n" for line in self.lines).encode("utf-8")
        if directory is not None:
            directory.mkdir(parents=True, exist_ok=True)
            # A standalone --output may point into a populated folder.
            # Never truncate a neighbor, even if it appeared during extraction.
            try:
                with (directory / FILENAME).open("xb") as stream:
                    stream.write(data)
            except FileExistsError as exc:
                raise FileExistsError(f"{directory / FILENAME} already exists. "
                                      "Choose a fresh output folder.") from exc
        if self.omitted:
            limitations.append(f"Typeface evidence was unavailable for {len(self.omitted)} blocks "
                               "that could not be matched to a single, unambiguous line of draft text.")
        return {"file": FILENAME, "sha256": hashlib.sha256(data).hexdigest(),
                "block_count": len(self.lines), "omitted_count": len(self.omitted),
                "omitted": self.omitted}


def read_lines(directory: Path, metadata: dict):
    """Legacy runs and missing or altered copies supply no formatting evidence."""
    if not metadata:
        return []
    try:
        data = (directory / FILENAME).read_bytes()
        if hashlib.sha256(data).hexdigest() != metadata.get("sha256"):
            return []
        lines = renderer.fmt_lines(data.decode("utf-8"))
        # A known omitted block is not an unknown label. Do not let its
        # finding pick up an apparently unique occurrence in a different block.
        lines.extend((label, "") for label in metadata.get("omitted", []))
        return lines
    except (OSError, UnicodeError):
        return []


def as_set(lines, label, anchor):
    """Only the extractor's tagged passage can supply these optional fields."""
    status, tagged = renderer.locate(lines, label, anchor)
    if status != "ok" or renderer.strip_tags(tagged) != anchor:
        return {}
    segments = renderer.parse(tagged)
    if segments is None:
        return {}
    markdown = renderer.render_markdown(segments)
    if markdown is None:
        return {}
    return {"asSet": markdown, "asSetTagged": tagged}


def code_span(text):
    """Keep literal backticks and significant spaces inside the find string."""
    fence = "`" * (1 + max((len(run) for run in re.findall(r"`+", text)), default=0))
    pad = " " if text.startswith("`") or text.endswith("`") or (
        text.startswith(" ") and text.endswith(" ") and text.strip(" ")) else ""
    return fence + pad + text + pad + fence


def find_text(anchor, fields):
    span = code_span(anchor)
    return span + (" — as set: " + fields["asSet"] if "asSet" in fields else "")

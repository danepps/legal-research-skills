"""Read-only passage view for length suggestions. Never use these offsets to edit OOXML."""

import io
import re
import zipfile
import zlib
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
NOTES = {"footnote": "F", "endnote": "E"}
MARKERS = {W + name for name in ("bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd",
                                 "permStart", "permEnd", "proofErr")}
CONTEXT = re.compile(r"quot|extract|heading|title|^toc|^toa|table of (contents|authorities)", re.I)


def _add(out, identity, location, text, editable, style=""):
    line = " ".join(text.split())
    if line:
        item = dict(id=identity, location=location, text=line, editable=editable)
        if style:
            item["style"] = style
        out.append(item)


def _plain(data, markdown):
    source = data.decode("utf-8-sig")
    if "\0" in source:
        raise ValueError
    passages, lines = [], []
    fenced = ""
    protected = False
    for line in [*source.splitlines(), ""]:
        if not line.strip():
            if lines:
                index = len(passages) + 1
                _add(passages, f"B{index}", f"Paragraph {index}", " ".join(lines), not protected)
                lines, protected = [], False
            continue
        if markdown:
            marker = re.match(r"^\s*(`{3,}|~{3,})", line)
            if fenced or marker or re.match(r"^\s*(>|#|\||---|===)|^(    |\t)", line):
                protected = True
            if marker:
                if not fenced:
                    fenced = marker[1]
                elif line.strip().startswith(fenced) and not line.strip().strip(fenced[0]):
                    fenced = ""
        lines.append(line)
    return passages, ["Markdown is read as text. Check formatting and block boundaries."] if markdown else []


def _property(node, path):
    child = node.find(path)
    return child.get(W + "val", "") if child is not None else ""


def _hidden(node):
    return any(flag.get(W + "val", "1").lower() not in ("0", "false", "off")
               for flag in node.findall(f"{W}rPr/*")
               if flag.tag in (W + "vanish", W + "specVanish", W + "webHidden"))


def _word(archive):
    names = archive.namelist()
    passages, limits = [], set()
    calls = {kind: {} for kind in NOTES}

    def xml(name):
        if names.count(name) != 1 or archive.getinfo(name).file_size > 32 * 1024 * 1024:
            raise ValueError
        raw = archive.read(name)
        if b"<!DOCTYPE" in raw.replace(b"\0", b""):
            raise ValueError
        return ET.fromstring(raw)

    document = xml("word/document.xml")
    body = document.find(W + "body")
    if body is None:
        raise ValueError
    if any(n.startswith(("word/header", "word/footer", "word/comments")) for n in names):
        limits.add("Headers, footers and comments are outside the passage review.")
    styles = {}
    if "word/styles.xml" in names:
        styles = {s.get(W + "styleId"): s for s in xml("word/styles.xml").findall(W + "style")}

    def style_flags(identity):
        seen, hidden, context = set(), False, False
        while identity and identity not in seen:
            seen.add(identity)
            style = styles.get(identity)
            context |= bool(CONTEXT.search(identity))
            if style is None:
                break
            hidden |= _hidden(style)
            context |= bool(CONTEXT.search(_property(style, W + "name")))
            identity = _property(style, W + "basedOn")
        return hidden, context

    def story(container, label, location):
        # Field instructions and results can span paragraphs. Keep only visible
        # results for context and never mark a paragraph inside a field editable.
        fields = []
        index = 0
        for p in container:
            if p.tag != W + "p":
                # An empty bookmark, comment, permission or proofing marker holds no text.
                if p.tag != W + "sectPr" and not (p.tag in MARKERS and not len(p)):
                    limits.add("Tables, block content controls and other non-paragraph blocks are omitted.")
                continue
            index += 1
            style = _property(p, f"{W}pPr/{W}pStyle")
            invisible, context = style_flags(style)
            protected = bool(fields) or context
            pieces = []

            def visit(node):
                nonlocal protected
                tag = node.tag
                if tag in (W + "del", W + "moveFrom", W + "ins", W + "moveTo", W + "delText"):
                    limits.add("Revised paragraphs are context only. Deleted text is omitted.")
                    protected = True
                    if tag not in (W + "ins", W + "moveTo"):
                        return
                if tag in (W + "drawing", W + "object", W + "pict", W + "txbxContent", W + "sdt",
                           W + "sym") or not tag.startswith(W):
                    protected = True
                    limits.add("Embedded objects, text boxes, symbols and unsupported inline content are omitted.")
                    return
                if tag == W + "r":
                    hidden, quoted = style_flags(_property(node, f"{W}rPr/{W}rStyle"))
                    protected |= quoted
                    if invisible or hidden or _hidden(node):
                        protected = True
                        limits.add("Hidden runs are omitted. Affected paragraphs are context only.")
                        # Field delimiters remain structural even on hidden runs.
                        for delimiter in node.findall(W + "fldChar"):
                            visit(delimiter)
                        return
                if tag in (W + "fldSimple", W + "fldChar", W + "instrText"):
                    protected = True
                    limits.add("Field results are context only. Field instructions are excluded.")
                    if tag == W + "fldChar":
                        action = node.get(W + "fldCharType")
                        if action == "begin":
                            fields.append(False)
                        elif action == "separate" and fields:
                            fields[-1] = True
                        elif action == "end" and fields:
                            fields.pop()
                        else:
                            limits.add("Check unmatched field boundaries.")
                        return
                    if tag == W + "instrText":
                        return
                if tag in (W + "rPr", W + "pPr"):
                    if any(n.tag.endswith("Change") or n.tag in (W + "del", W + "ins") for n in node.iter()):
                        protected = True
                        limits.add("Revised paragraphs are context only. Deleted text is omitted.")
                    return
                if tag == W + "t":
                    if all(fields):
                        pieces.append(node.text or "")
                    return
                if tag in (W + "br", W + "tab", W + "cr", W + "noBreakHyphen"):
                    pieces.append("‑" if tag == W + "noBreakHyphen" else " ")
                    return
                if tag in (W + "footnoteReference", W + "endnoteReference"):
                    if not all(fields):
                        return
                    kind = "footnote" if tag == W + "footnoteReference" else "endnote"
                    key = node.get(W + "id")
                    if not key or label != "B":
                        protected = True
                        limits.add("An invalid or nested note reference could not be resolved.")
                        return
                    marker = calls[kind].setdefault(key, f"{NOTES[kind]}{len(calls[kind]) + 1}")
                    pieces.append(f"⟦{marker}⟧")
                    return
                for child in node:
                    visit(child)

            visit(p)
            ident = f"B{index}" if label == "B" else label
            if label != "B" and index > 1:
                ident += f".{index}"
            _add(passages, ident, f"{location} ¶{index}", "".join(pieces), not protected, style)
        if fields:
            limits.add("Check unmatched field boundaries.")

    story(body, "B", "Body")
    for kind, requested in calls.items():
        if not requested:
            continue
        limits.add("Note labels follow first references in reviewed body paragraphs. Printed numbers can differ.")
        part = f"word/{kind}s.xml"
        notes = {}
        if part in names:
            for note in xml(part).findall(W + kind):
                key = note.get(W + "id")
                if note.get(W + "type", "normal") == "normal":
                    notes[key] = note if key not in notes else None
        for order, (key, label) in enumerate(requested.items(), 1):
            if notes.get(key) is None:
                limits.add(f"Missing or ambiguous {kind} at reference {label}.")
            else:
                story(notes[key], label, f"{kind.title()} {order} by reference order")
    return passages, sorted(limits)


def extract(data: bytes, suffix: str) -> tuple[list[dict], list[str]]:
    """Use an immutable input. Never include document text or archive paths in errors."""
    if suffix.lower() not in (".txt", ".md", ".docx"):
        raise ValueError("Use a DOCX, UTF-8 Markdown or plain-text draft.")
    try:
        if suffix.lower() != ".docx":
            return _plain(data, suffix.lower() == ".md")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return _word(archive)
    except (ValueError, ET.ParseError, zipfile.BadZipFile, zlib.error, RuntimeError, OSError, LookupError, EOFError):
        raise ValueError("Cannot read this draft. Check the file format, encoding and Word package.") from None

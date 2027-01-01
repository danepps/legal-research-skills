"""Read visible passages for Reply review. Locations refer to the supplied snapshot."""

import re
import shutil
import subprocess

import length_passages


def _pdf(data):
    decoder = shutil.which("pdftotext")
    if not decoder:
        raise ValueError("Local pdftotext is unavailable. Supply a text or Word copy.")
    try:
        result = subprocess.run([decoder, "-enc", "UTF-8", "-eol", "unix", "-", "-"],
                                input=data, capture_output=True, timeout=90, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Local PDF extraction failed or timed out.") from None
    if result.returncode:
        raise ValueError("Cannot read this PDF. Supply a searchable, unlocked copy.")
    limits = ["PDF page numbers are physical. Check reading order, notes, images and printed labels. No OCR ran."]
    partial = bool(result.stderr.strip())
    if partial:
        limits.append("The PDF reader reported a warning. Check the original for missing text.")
    # Split binary output before any whitespace normalization. Keep internal and
    # trailing blank pages. Poppler emits a form feed even after the final page.
    pages = result.stdout.split(b"\f")
    if not pages[-1].strip():
        pages.pop()
    passages, symbols = [], []
    for number, raw in enumerate(pages, 1):
        text = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        damaged = re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f\ufffd]", text)
        # A symbol font yields private-use characters, most often for list bullets.
        # A few do not make the page unreadable. More than one in twenty does.
        private = len(re.findall(r"[\ue000-\uf8ff]", text))
        if private * 20 > len(re.findall(r"\S", text)):
            damaged = True
        elif private:
            symbols.append(number)
        words = re.findall(r"[^\W\d_]{2,}", text)
        if not words or re.fullmatch(r"\s*(?:page\s*)?\d+(?:\s+of\s+\d+)?\s*", text, re.I):
            limits.append(f"PDF page {number} has no readable prose. Inspect it manually.")
            partial = True
            continue
        if damaged or len(words) < 10:
            limits.append(f"PDF page {number} contains sparse or damaged text. Inspect the original.")
            partial = True
        for index, block in enumerate(re.split(r"\n[ \t]*\n+", text.strip()), 1):
            line = " ".join(block.split())
            if line:
                passages.append(dict(id=f"P{number}.{index}", location=f"PDF page {number}, block {index}",
                                     text=line))
    if symbols:
        limits.append("Symbol-font characters with no standard meaning, often list bullets, appear on PDF page"
                      f"{'s' if len(symbols) > 1 else ''} {', '.join(map(str, symbols))}. "
                      "Check them in the original.")
    return passages, limits, partial


def extract(data: bytes, suffix: str) -> dict:
    if type(suffix) is not str or suffix.lower() not in (".docx", ".md", ".txt", ".pdf"):
        raise ValueError("Supply DOCX, searchable PDF, UTF-8 Markdown or plain text.")
    if suffix.lower() == ".pdf":
        passages, limits, partial = _pdf(data)
    else:
        blocks, limits = length_passages.extract(data, suffix)
        passages = [{key: b[key] for key in ("id", "location", "text")} for b in blocks]
        # Review the visible body and notes, including visible field results.
        # Captions in page furniture and comments are outside that assignment.
        # Missing substantive blocks or unknown limitations default to partial.
        outside = {"Headers, footers and comments are outside the passage review.",
                   "Field results are context only. Field instructions are excluded."}
        partial = any(note not in outside and not note.startswith(
            ("Note labels follow ", "Markdown is read as text.")) for note in limits)
    if not passages:
        raise ValueError("No readable passages. Supply searchable text or a verified OCR copy.")
    return dict(passages=passages, limitations=limits, partial=partial)

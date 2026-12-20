#!/usr/bin/env python3
"""Hard-capped page fetcher for legal-research read agents.

Enforces in CODE what the prompts can only ask for: a byte cap, a timeout, and
a character cap on extracted text — so one giant PDF or page can never blow up
an agent's context (the v2 spiral / built-in deep-research hang failure mode).

Usage:
    python3 fetch_page.py <url>              # capped text to stdout (context-safe)
    python3 fetch_page.py <url> --out FILE   # full text to FILE (for file-side
                                             # tools like cite-check's verify_quotes.py)

Behavior (stdout mode — the caps protect agent context):
  - Downloads at most MAX_BYTES; refuses (exit 1) anything larger.
  - HTML: strips script/style/nav chrome, prints plain text.
  - PDF: extracts text via `pdftotext` (first 60 pages) if installed;
    otherwise refuses with instructions to find an HTML version.
  - Output truncated to MAX_CHARS with an explicit [TRUNCATED] marker.

--out mode: the text goes to disk, never into context, so the limits are
generous instead (25 MB download, 400 PDF pages, no char truncation) and
stdout gets only a one-line summary (chars, page count, sha256). Do NOT cat
the file into context — read it with targeted tools.

PDF coverage is always stated: the summary reports pages extracted out of
the PDF's total (via pdfinfo, or a probe for a page past the cap when pdfinfo
is absent). When the cap dropped pages, BOTH modes say PARTIAL, the text ends
with a [TRUNCATED ...] marker, and "full text" is never claimed — a quote not
found in a partial extraction may simply be on an unextracted page.

Exit codes: 0 = text delivered; 1 = fetch refused/failed (treat as a failed
attempt and move to the next fallback); 2 = usage error.

Stdlib only (pdftotext optional). Part of the legal-research skill.
"""
import hashlib
import html.parser
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

MAX_BYTES = 2_500_000
TIMEOUT = 45
MAX_CHARS = 40_000
PDF_MAX_PAGES = 60
# --out mode: text lands on disk for file-side tools, not in agent context.
FILE_MAX_BYTES = 25_000_000
FILE_PDF_MAX_PAGES = 400

class TextExtractor(html.parser.HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "header", "footer", "nav", "aside"}
    BLOCK = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag in self.BLOCK:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif tag in self.BLOCK:
            self.chunks.append("\n")

    def handle_data(self, data):
        if not self.skip_depth:
            self.chunks.append(data)


def pdf_pages_in(text):
    """Pages in pdftotext output (it ends every page, the last included, with
    a form feed, so a bare count is one too many)."""
    text = text.rstrip("\f\n\r\t ")
    return text.count("\f") + 1 if text else 0


def pdf_page_count(path, cap, pages_extracted):
    """Total pages of the PDF at `path`: pdfinfo when installed; otherwise
    probe one page past `cap` with pdftotext — a page-range error means the
    document ends within the cap (total = pages_extracted), output means it
    does not (count unknown). Returns an int, or None when undeterminable."""
    if shutil.which("pdfinfo"):
        try:
            info = subprocess.run(["pdfinfo", "-enc", "UTF-8", path], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=30)
            m = re.search(r"^Pages:\s*(\d+)\s*$", info.stdout, re.M)
            if info.returncode == 0 and m:
                return int(m.group(1))
        except (subprocess.TimeoutExpired, OSError):
            pass
    try:
        probe = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", "-f", str(cap + 1), "-l", str(cap + 1), path, "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if probe.returncode != 0 and "page range" in (probe.stderr or "").lower():
        # pdftotext refuses a first page past the last one: the document has
        # at most `cap` pages, so the extraction covered all of it.
        return pages_extracted
    return None


def coverage_note(pages_extracted, total_pages, cap, partial):
    if not partial:
        if total_pages is not None:
            return "%d page(s), complete (%d of %d)" % (pages_extracted, pages_extracted, total_pages)
        return "%d page(s)" % pages_extracted
    if total_pages is not None:
        return ("PARTIAL: %d of %d page(s) extracted — pages %d–%d NOT extracted (%d-page cap)"
                % (pages_extracted, total_pages, pages_extracted + 1, total_pages, cap))
    return ("PARTIAL: first %d page(s) extracted; total page count unknown, more pages exist "
            "beyond the %d-page cap" % (pages_extracted, cap))


def main(argv):
    args = list(argv)
    out_path = None
    if "--out" in args:
        i = args.index("--out")
        if i + 1 >= len(args):
            print("usage: fetch_page.py <url> [--out FILE]", file=sys.stderr)
            return 2
        out_path = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        print("usage: fetch_page.py <url> [--out FILE]", file=sys.stderr)
        return 2
    url = args[0]
    max_bytes = FILE_MAX_BYTES if out_path else MAX_BYTES
    pdf_pages = FILE_PDF_MAX_PAGES if out_path else PDF_MAX_PAGES

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh) legal-research-skill/1.0",
            "Accept": "text/html,application/xhtml+xml,application/pdf,*/*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            body = resp.read(max_bytes + 1)
    except Exception as e:
        print(f"FETCH FAILED: {e}", file=sys.stderr)
        return 1

    if len(body) > max_bytes:
        print(
            f"FETCH REFUSED: response exceeds the {max_bytes:,}-byte cap — treat this "
            "attempt as failed and look for a smaller or HTML version of the source.",
            file=sys.stderr,
        )
        return 1

    is_pdf = "pdf" in ctype or body[:5] == b"%PDF-"
    total_pages = None          # PDF page count, or None when unknowable
    pages_extracted = None
    partial = False
    if is_pdf:
        if not shutil.which("pdftotext"):
            print(
                "FETCH REFUSED: source is a PDF and pdftotext is not installed — "
                "find an HTML version (CourtListener/LII for cases, digital commons "
                "for articles) instead.",
                file=sys.stderr,
            )
            return 1
        # A closed file that pdftotext and pdfinfo can open: on Windows a file still held
        # open by NamedTemporaryFile cannot be opened by another process.
        fd, pdf_path = tempfile.mkstemp(suffix=".pdf")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(body)
            try:
                proc = subprocess.run(
                    ["pdftotext", "-enc", "UTF-8", "-l", str(pdf_pages), pdf_path, "-"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=60,
                )
            except subprocess.TimeoutExpired:
                print("PDF extraction timed out — treat as fetch failure.", file=sys.stderr)
                return 1
            if proc.returncode == 0:
                pages_extracted = pdf_pages_in(proc.stdout)
                total_pages = pdf_page_count(pdf_path, pdf_pages, pages_extracted)
        finally:
            try:
                os.remove(pdf_path)
            except OSError:
                pass
        if proc.returncode != 0:
            print(f"PDF extraction failed: {proc.stderr[:300]}", file=sys.stderr)
            return 1
        text = proc.stdout
        # Partial when the PDF is known to be longer than the cap, or when the
        # cap was reached and the total could not be determined.
        partial = (total_pages is not None and total_pages > pdf_pages) or \
                  (total_pages is None and pages_extracted >= pdf_pages)
    else:
        parser = TextExtractor()
        try:
            parser.feed(body.decode("utf-8", "replace"))
        except Exception:
            pass
        text = "".join(parser.chunks)

    text = re.sub(r"[ \t]+", " ", text)
    # Keep page boundaries (\f, as pdftotext emits) through the blank-line
    # collapse — cite-check's verify_quotes.py derives printed pages from them.
    text = text.replace("\f", "\n\ue000\n")
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    text = re.sub("\n?\ue000\n?", "\f", text).strip()
    if not text:
        print("FETCH REFUSED: no extractable text at this URL.", file=sys.stderr)
        return 1
    if is_pdf and partial:
        text += (
            "\n\n[TRUNCATED by fetch_page.py: %s. A quotation or pincite not found above "
            "may be on an unextracted page — report it as NOT CHECKED, never as missing "
            "from the source]" % coverage_note(pages_extracted, total_pages, pdf_pages, True)
        )
    if out_path:
        try:
            # newline="\n": the file's bytes are the text that is hashed below. Without it,
            # Windows writes \r\n and the printed sha256 no longer names the file.
            with open(out_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        except OSError as e:
            print(f"FETCH FAILED: cannot write --out file: {e}", file=sys.stderr)
            return 1
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if is_pdf:
            pages_note = coverage_note(pages_extracted, total_pages, pdf_pages, partial)
        else:
            pages_note = "%d page(s)" % (text.count("\f") + 1)
        if partial:
            print(
                f"WROTE {out_path}: {len(text):,} chars, {pages_note}, sha256 {digest}. "
                "INCOMPLETE SOURCE TEXT (page cap) — the file ends with a [TRUNCATED] "
                "marker; do not cat it into context; run file-side tools (e.g. "
                "verify_quotes.py) against it and treat a quote not found as unchecked, "
                "not missing."
            )
        else:
            print(
                f"WROTE {out_path}: {len(text):,} chars, {pages_note}, sha256 {digest}. "
                "Full text, not truncated — do not cat it into context; run file-side "
                "tools (e.g. verify_quotes.py) against it."
            )
        return 0
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + (
            f"\n\n[TRUNCATED at {MAX_CHARS:,} chars by fetch_page.py — quote and "
            "pincite only from the text above this marker]"
        )
    if is_pdf:
        print("[fetch_page.py: PDF coverage — %s]"
              % coverage_note(pages_extracted, total_pages, pdf_pages, partial), file=sys.stderr)
    print(text)
    return 0


if __name__ == "__main__":
    # python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
    import os
    import sys
    _here = os.path.dirname(os.path.realpath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main(sys.argv[1:]))

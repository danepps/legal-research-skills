#!/usr/bin/env python3
"""A single roman character between two italic stretches stays roman (2026-12-29).

citeform.clean_spans joins two stretches with the same formatting across a gap of one character,
which is right for the space between two italic words ('Smith v. Jones' set word by word) but
wrong for a roman character there: '<i>Alder</i>,<i>Vale</i>' came out as '<i>Alder,Vale</i>', so
the marked-up copy (fulltext_fmt.txt), the 'as set' text and the typeface checks all treated a roman
comma as italic. The Codex packages' draft_typeface.clean has kept it roman since Codex 1.7.21:
a run with no formatting is passed to clean_spans as its own 'roman' stretch, which breaks the
join, and is then left out. citeform.clean_typeface_spans does the same, and both extractors
(cite-check's extract_cites.py, proofread's extract_proof.py) read the typeface through it.

Checked here: the function on its own, and both extractors on a small .docx, run as programs
with -I. Stdlib only.
"""
import os
import subprocess
import sys
import tempfile
import zipfile
from xml.sax.saxutils import escape as esc

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import citeform  # noqa: E402

SKILLS = os.path.dirname(HERE)
EXTRACT_CITES = os.path.join(SKILLS, "cite-check", "scripts", "extract_cites.py")
EXTRACT_PROOF = os.path.join(SKILLS, "proofread", "scripts", "extract_proof.py")
fails = 0


def check(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails += 1


I, SC, ROMAN = frozenset({"i"}), frozenset({"smallCaps"}), frozenset()


def marked(spans, fn=citeform.clean_typeface_spans):
    text, sp = fn(spans)
    return citeform.render_marked(text, sp)


print("the function")
check(marked([("Alder", I), (",", ROMAN), ("Vale", I)]) == "<i>Alder</i>,<i>Vale</i>",
      "a roman comma between two italic stretches stays roman")
check(marked([("Alder", I), (",", ROMAN), ("Vale", I)], citeform.clean_spans) == "<i>Alder,Vale</i>",
      "(clean_spans itself still joins them: it is shared with the Codex copies and is unchanged)")
check(marked([("Smith", I), (" ", ROMAN), ("Jones", I)]) == "<i>Smith Jones</i>",
      "a roman space between two italic words is still joined, as before")
check(marked([("Smith", I), ("\t\n ", ROMAN), ("Jones", I)]) == "<i>Smith Jones</i>",
      "white space of any kind, collapsed to one space, is still joined")
check(marked([("Id", I), (".", ROMAN), ("at", I)]) == "<i>Id</i>.<i>at</i>", "a roman full stop stays roman")
check(marked([("A", SC), ("&", ROMAN), ("B", SC)]) == "<sc>A</sc>&<sc>B</sc>",
      "the same for small capitals")
check(marked([("Alder", I), ("v", SC), ("Vale", I)]) == "<i>Alder</i><sc>v</sc><i>Vale</i>",
      "a one-character stretch of other formatting was never joined, and is not now")
check(marked([("x", ROMAN), ("Alder", I), (", ", ROMAN), ("Vale", I), (".", ROMAN)]) == "x<i>Alder</i>, <i>Vale</i>.",
      "longer roman gaps and roman text at the ends are unchanged")
for spans in ([("Alder", I), (",", ROMAN), ("Vale", I)], [("a ", ROMAN), ("b", I), ("  c", ROMAN)], [("", I), (" x ", ROMAN)]):
    check(citeform.clean_typeface_spans(spans)[0] == citeform.clean_spans(spans)[0],
          "the plain text is clean_spans' own (%r)" % "".join(t for t, _ in spans))
check(citeform.clean_typeface_spans([("Alder", I), (",", ROMAN), ("Vale", I)])[1] == [(0, 5, I), (6, 10, I)],
      "the offsets of the two italic stretches")

print("both extractors, on a .docx")
WNS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def r(text, props=""):
    rpr = "<w:rPr>%s</w:rPr>" % props if props else ""
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, esc(text))


ITAL, SMALL = "<w:i/>", "<w:smallCaps/>"
BODY = ("<w:p>" + r("In ") + r("Alder", ITAL) + r(",") + r("Vale", ITAL) + r(" the court cited ")
        + r("Smith", ITAL) + r(" ") + r("Jones", ITAL) + r(" and ") + r("A", SMALL) + r("&") + r("B", SMALL)
        + r(" at length.")
        + '<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr><w:footnoteReference w:id="1"/></w:r></w:p>')
NOTE = ('<w:p><w:pPr><w:pStyle w:val="FootnoteText"/></w:pPr>'
        '<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr><w:footnoteRef/></w:r>'
        + r(" See ") + r("Roe", ITAL) + r(";") + r("Doe", ITAL) + r(" at 5.") + "</w:p>")
DOCUMENT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s><w:body>%s</w:body></w:document>'
            % (WNS, BODY))
FOOTNOTES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes %s>'
             '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
             '<w:footnote w:id="1">%s</w:footnote></w:footnotes>' % (WNS, NOTE))
STYLES = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles %s></w:styles>' % WNS
CONTENT_TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                 '<Default Extension="xml" ContentType="application/xml"/>'
                 '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                 '<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>'
                 '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                 '</Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>')
DOC_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>')

WANT_BODY = "In <i>Alder</i>,<i>Vale</i> the court cited <i>Smith Jones</i> and <sc>A</sc>&<sc>B</sc> at length."
WANT_NOTE = "<i>Roe</i>;<i>Doe</i> at 5."


def fmt_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split("\n")


with tempfile.TemporaryDirectory() as td:
    docx = os.path.join(td, "draft.docx")
    with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (("[Content_Types].xml", CONTENT_TYPES), ("_rels/.rels", RELS),
                           ("word/document.xml", DOCUMENT), ("word/_rels/document.xml.rels", DOC_RELS),
                           ("word/footnotes.xml", FOOTNOTES), ("word/styles.xml", STYLES)):
            z.writestr(name, data)

    cite_dir = os.path.join(td, "cite")
    os.mkdir(cite_dir)
    proc = subprocess.run([sys.executable, "-I", "-B", EXTRACT_CITES, docx, os.path.join(cite_dir, "extract.json")],
                          capture_output=True, text=True, encoding="utf-8")
    check(proc.returncode == 0, "cite-check: extract_cites.py exits 0" + ("" if proc.returncode == 0 else ": " + proc.stderr[-400:]))
    fmt_path = os.path.join(cite_dir, "fulltext_fmt.txt")
    lines = fmt_lines(fmt_path) if os.path.exists(fmt_path) else []
    body = [ln for ln in lines if ln.startswith("[¶")]
    note = [ln for ln in lines if ln.startswith("[n.1] ")]
    check(len(body) == 1 and WANT_BODY in body[0], "cite-check: the body line keeps the comma and the ampersand roman (%r)" % body)
    check(len(note) == 1 and WANT_NOTE in note[0], "cite-check: the note keeps the semicolon roman (%r)" % note)

    proof_dir = os.path.join(td, "proof")
    proc = subprocess.run([sys.executable, "-I", "-B", EXTRACT_PROOF, docx, proof_dir],
                          capture_output=True, text=True, encoding="utf-8")
    check(proc.returncode == 0, "proofread: extract_proof.py exits 0" + ("" if proc.returncode == 0 else ": " + proc.stderr[-400:]))
    fmt_path = os.path.join(proof_dir, "fulltext_fmt.txt")
    lines = fmt_lines(fmt_path) if os.path.exists(fmt_path) else []
    body = [ln for ln in lines if ln.startswith("[¶")]
    note = [ln for ln in lines if ln.startswith("[n.1] ")]
    check(len(body) == 1 and WANT_BODY in body[0], "proofread: the body line keeps the comma and the ampersand roman (%r)" % body)
    check(len(note) == 1 and WANT_NOTE in note[0], "proofread: the note keeps the semicolon roman (%r)" % note)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

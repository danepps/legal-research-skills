#!/usr/bin/env python3
"""Offline DOCX extraction, search and report tests across both installed packages."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree
from xml.sax.saxutils import escape
import zipfile

ROOT = Path(__file__).resolve().parent
PROOF = ROOT / "internal-proofread/scripts"
CITE = ROOT / "cite-check/scripts"
sys.path.insert(0, str(PROOF))
import bluebook_form
import build_report
import draft_typeface as face
import ingest_challenger
import typeface_as_set as renderer
from utf8_stdio import use_utf8
import validate_run as proof_validation

sys.path.insert(0, str(CITE))
import test_case_review
import typeface_report
sys.path.insert(0, str(ROOT.parent))
import run_tests

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
CASE = 'Arden v. Moss, 1 U.S. 2. Id. Vale Rev.'
MARKED = '<i>Arden v. Moss,</i> 1 U.S. 2. <i>Id</i>. <sc>Vale Rev.</sc>'
SHOWN = '*Arden v. Moss*⟨italic: ,⟩ 1 U.S. 2. *Id*. ⟨small caps: Vale Rev.⟩'
SPECIAL = r"""`x` * _ [ ] < > & | ~ $ ^ # \ "it's"--..."""
ESCAPED = r"""\`x\` \* \_ \[ \] \< \> \& \| \~ \$ \^ \# \\ \"it\'s\"\-\-\.\.\."""


def run(text, props=""):
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(contents):
    return f"<w:p>{contents}</w:p>"


def draft(path):
    styles = f"""<w:styles {NS}>
    <w:style w:type="character" w:styleId="I"><w:rPr><w:i/></w:rPr></w:style>
    <w:style w:type="character" w:styleId="Em"><w:basedOn w:val="I"/></w:style>
    <w:style w:type="paragraph" w:styleId="P"><w:rPr><w:i/><w:caps/></w:rPr></w:style>
    <w:style w:type="paragraph" w:styleId="Sub"><w:basedOn w:val="P"/></w:style>
    </w:styles>"""
    italic = '<w:rStyle w:val="Em"/>'
    body = (
        para(run("A citation.") + '<w:r><w:footnoteReference w:id="49"/></w:r>') +
        para('<w:pPr><w:pStyle w:val="Sub"/></w:pPr>' + run("Styled") +
             run(" plain", '<w:i w:val="0"/><w:caps w:val="off"/>') +
             run(" Both", '<w:i w:val="false"/><w:smallCaps/>')) +
        para(run("Echo", italic) + run(" Echo")) +
        para(run("Other words", italic)) + para(run("Other words")) +
        para(run("⟦as set 1⟧")) + para(run(SPECIAL)) +
        para(run("Id", italic) + run(".") + run("Next", italic)) +
        para(run("literal <i>tags</i>")) +
        para(run("Same", italic) + run(" and ") + run("Same", italic)) +
        para(run("Missing", italic) + '<w:moveFrom>' + run(" old") + '</w:moveFrom>') +
        para(run("At the call.") + '<w:r><w:footnoteReference w:id="81"/></w:r>')
    )
    note = (run("Arden v. Moss", italic) + run(",", "<w:i/>") + run(" 1 U.S. 2. ") +
            run("Id", "<w:i/>") + run(". ") + run("Vale Rev.", "<w:smallCaps/>"))
    notes = ('<w:footnote w:id="49">' + para(note) + '</w:footnote>' +
             '<w:footnote w:id="81">' + para(run("One", italic)) + para(run("Two")) + '</w:footnote>')
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/styles.xml", styles)
        archive.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
        archive.writestr("word/footnotes.xml", f"<w:footnotes {NS}>{notes}</w:footnotes>")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def save_rows(path, records):
    path.write_bytes("".join(json.dumps(row) + "\n" for row in records).encode("utf-8"))


class TypefaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "Invented $5 ` draft.docx"
        draft(self.source)

    def invoke(self, package, name, *args, mode="-I"):
        return subprocess.run([sys.executable, mode, "-B", str(package / name), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True, encoding="utf-8")

    def call(self, package, name, *args, mode="-I"):
        proc = self.invoke(package, name, *args, mode=mode)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def initialize(self, package, *flags):
        folder = self.root / package.parent.name
        self.call(package, "init_run.py", self.source, "--run-dir", folder, *flags)
        return folder

    def decide(self, folder, status="likely"):
        mechanical = read(folder / "extraction.json")["form_checks"]["typeface_findings"]
        decisions = [dict(key=r["key"], status=status, rationale="Checked in context.") for r in mechanical]
        save_rows(folder / "typeface-dispositions.jsonl", decisions)
        return decisions

    def test_deep_based_on_chain_is_an_extraction_error(self):
        # Derived style first. Base-first XML would exercise the cache instead.
        styles = "".join(f'<w:style w:styleId="S{i}"><w:basedOn w:val="S{i+1}"/></w:style>'
                         for i in range(3000))
        with zipfile.ZipFile(self.source, "w") as archive:
            archive.writestr("word/styles.xml", f"<w:styles {NS}>{styles}</w:styles>")
            body = para('<w:pPr><w:pStyle w:val="S0"/></w:pPr>' + run("Deep"))
            archive.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
        for package, script in ((CITE, "extract_cites.py"), (PROOF, "extract_draft.py")):
            for name, flag in ((script, "--output"), ("init_run.py", "--run-dir")):
                with self.subTest(package=package, name=name):
                    result = self.invoke(package, name, self.source, flag, self.root / (package.parent.name + flag))
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertIn("basedOn", result.stderr)

    def test_based_on_hop_limit(self):
        def chain(hops):
            links = "".join(f'<w:style w:styleId="S{i}"><w:basedOn w:val="S{i+1}"/></w:style>'
                            for i in range(hops))
            base = f'<w:style w:styleId="S{hops}"><w:rPr><w:i/></w:rPr></w:style>'
            return ElementTree.fromstring(f"<w:styles {NS}>{links}{base}</w:styles>")

        self.assertTrue(bluebook_form.parse_styles(chain(255))["S0"]["i"])
        with self.assertRaisesRegex(ValueError, "basedOn chain reached the limit of 256 hops"):
            bluebook_form.parse_styles(chain(256))

    def test_extractors_protect_existing_marked_file(self):
        for package, script in ((CITE, "extract_cites.py"), (PROOF, "extract_draft.py")):
            with self.subTest(package=package):
                marked = self.root / face.FILENAME
                marked.write_bytes(b"unrelated contents")
                result = self.invoke(package, script, self.source, "--output", self.root / "out.json")
                self.assertEqual(marked.read_bytes(), b"unrelated contents")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(face.FILENAME, result.stderr)
                result = self.invoke(package, script, self.source, "--output", marked)
                self.assertIn("reserved", result.stderr)
                self.assertEqual(marked.read_bytes(), b"unrelated contents")

    def test_resolver_parity_permits_only_the_depth_guard(self):
        self.assertEqual(run_tests.check_bluebook_form_parity(), [])
        read_text = Path.read_text
        for old, new in (("len(seen) >= 256", "len(seen) >= 255"),
                         ("limit of 256 hops", "limit of 255 hops"),
                         ("props[p] = v", "props[p] = False")):
            def changed(path, *, encoding):
                text = read_text(path, encoding=encoding)
                if path in (PROOF / "bluebook_form.py", CITE / "bluebook_form.py"):
                    return text.replace(old, new, 1)
                return text

            with self.subTest(change=new), patch.object(Path, "read_text", changed), patch("builtins.print"):
                self.assertEqual(run_tests.check_bluebook_form_parity(),
                                 ["bluebook_form.py: parse_styles differs from citeform.py"])

    def test_omitted_label_cannot_fall_back_to_another_block(self):
        marked = face.MarkedDraft()
        marked.add("A", "Only", ("Only", []))
        marked.add("B", "Only", None)
        lines = face.read_lines(self.root, marked.save(self.root, []))
        self.assertEqual(face.as_set(lines, "unknown", "Only")["asSet"], "Only")
        self.assertEqual(face.as_set(lines, "B", "Only"), {})

    def test_omitted_duplicates_including_unreferenced_notes(self):
        for other in ("paragraph", "unreferenced"):
            with self.subTest(other=other):
                body = para(run("Only", "<w:i/>"))
                duplicate = para(run("Only literal <i>tags</i>"))
                notes = ""
                if other == "paragraph":
                    body += duplicate
                else:
                    notes = f'<w:footnote w:id="87">{duplicate}</w:footnote>'
                with zipfile.ZipFile(self.source, "w") as archive:
                    archive.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
                    archive.writestr("word/footnotes.xml", f"<w:footnotes {NS}>{notes}</w:footnotes>")
                folder = self.root / other
                self.call(CITE, "init_run.py", self.source, "--run-dir", folder)
                doc = read(folder / "extraction.json")
                self.assertEqual(doc["typeface"]["omitted"], ["¶2" if other == "paragraph" else "n.fn:87"])
                self.assertEqual((folder / face.FILENAME).read_bytes(), "[¶1] <i>Only</i>\n".encode("utf-8"))
                save_rows(folder / "typeface-findings.jsonl", [
                    dict(location="¶1", find="Only", problem="Check italics", fix="Review.")])
                row, = typeface_report.typeface_rows(folder, doc, {})
                self.assertNotIn("asSet", row)
                self.assertNotIn("asSetTagged", row)

    def test_aligned_docx(self):
        for package in (PROOF, CITE):
            with self.subTest(package=package):
                folder = self.initialize(package)
                lines = dict(renderer.fmt_lines((folder / face.FILENAME).read_text(encoding="utf-8")))
                if package == PROOF:
                    doc = read(folder / "document.json")
                    meta = doc["formatting"]["typeface"]
                    plain = {b["block_id"]: b["text"] for b in doc["blocks"] + doc["notes"]}
                    self.assertEqual(meta["omitted"], ["B000009", "B000011", "FN81"])
                    self.assertEqual(lines["B000001"], "A citation.")
                    self.assertEqual(lines["FN49"], MARKED)
                    label = lambda i: f"B{i:06d}"
                else:
                    doc = read(folder / "extraction.json")
                    meta = doc["typeface"]
                    plain = {f"¶{i}": t for i, t in enumerate(doc["paragraphs"], 1)}
                    plain.update({f"n.{n['number']}": n["text"] for n in doc["footnotes"]})
                    self.assertEqual(meta["omitted"], ["¶9"])
                    self.assertEqual(lines["¶1"], "A citation.[[FN:1]]")
                    self.assertEqual(lines["¶11"], "<i>Missing</i>")
                    self.assertEqual(lines["n.1"], MARKED)
                    self.assertEqual(lines["n.2"], "<i>One</i> Two")
                    label = lambda i: f"¶{i}"
                self.assertEqual(meta["omitted_count"], len(meta["omitted"]))
                for term in ("toggle", "document defaults"):
                    self.assertIn(term, " ".join(doc["limitations"]).lower())
                self.assertEqual(meta["block_count"], len(lines))
                self.assertEqual(set(plain) - set(lines), set(meta["omitted"]))
                for key, tagged in lines.items():
                    self.assertEqual(renderer.strip_tags(tagged), plain[key])
                self.assertEqual(lines[label(2)], "<i><caps>Styled</caps></i> plain <sc><caps>Both</caps></sc>")
                self.assertEqual(lines[label(3)], "<i>Echo</i> Echo")
                self.assertEqual(lines[label(4)], "<i>Other words</i>")
                self.assertEqual(lines[label(5)], "Other words")
                self.assertEqual(lines[label(8)], "<i>Id</i>.<i>Next</i>")

    def test_strict_location_and_escaping(self):
        lines = renderer.fmt_lines(
            "[A] <i>First</i> First\n[B] <i>Same</i> <i>Same</i>\n[C] <i>Only</i>\n"
            "[D] Broken <i>tag\n[E] ⟨x⟩ ⟦x⟧\n[F] <i> spaced </i>\n[G] <i>,</i>")
        for label, find in (("A", "First"), ("A", "Only"), ("C", "missing"), ("unknown", "Same"),
                            ("D", "Broken"), ("D", "tag"), ("E", "⟨x⟩"), ("E", "⟦x⟧")):
            self.assertEqual(face.as_set(lines, label, find), {})
        self.assertEqual(face.as_set(lines, "unknown", "Only")["asSet"], "*Only*")
        self.assertEqual(face.as_set(lines, "B", "Same")["asSet"], "*Same*")
        self.assertEqual(face.as_set(lines, "F", " spaced ")["asSet"], " *spaced* ")
        self.assertEqual(face.as_set(lines, "G", ",")["asSet"], "⟨italic: ,⟩")
        self.assertEqual(face.code_span("``inner`"), "``` ``inner` ```")
        self.assertEqual(face.code_span(" padded "), "`  padded  `")

    def test_smart_punctuation_both_copies(self):
        cases = [
            (SPECIAL, ESCAPED),
            ('say "no"', r'say \"no\"'), ("it's 'so'", r"it\'s \'so\'"),
            ("pre-trial, 1-2, Id.. at", "pre-trial, 1-2, Id.. at"),
            ("“curly” ‘s’ – — …", "“curly” ‘s’ – — …"),
            ('<i>"Smith"</i>', r'⟨italic: \"⟩*Smith*⟨italic: \"⟩'),
            ("<i>Smith--Jones's</i>", r"*Smith\-\-Jones\'s*"),
            ("<i>...</i>", r"⟨italic: \.\.\.⟩"),
            ('<sc>A--B "C" ...</sc>', r'⟨small caps: A\-\-B \"C\" \.\.\.⟩'),
            ("<caps>'x'</caps>", r"⟨all caps: \'x\'⟩"),
            ("<sc><caps>Both</caps></sc>", "⟨small caps, all caps: Both⟩"),
            ('"--x...\'', r"""\"\-\-x\.\.\.\'"""),
            ('<i>See</i> "<i>Id.</i>"--<sc>Rev.</sc>...', r'*See* \"*Id*⟨italic: .⟩\"\-\-⟨small caps: Rev.⟩\.\.\.'),
            (r'back\"slash \-\- \...', r'back\\\"slash \\-\\- \\\.\.\.'),
            ("x-<i>-y</i>", "x-⟨italic: -⟩*y*"), ("a.<sc>..</sc>.", "a.⟨small caps: ..⟩."),
            (MARKED, SHOWN),
        ]
        for char, start in (("-", 2), (".", 3)):
            for length in range(start, 6):
                cases.append(("a" + char * length + "b", "a" + ("\\" + char) * length + "b"))
        fmt = self.root / "marked.txt"
        fmt.write_bytes("".join(f"[{i}] {s}\n" for i, (s, _) in enumerate(cases)).encode("utf-8"))
        items = self.root / "items.json"
        items.write_bytes(json.dumps([dict(id=i, location=i, find=renderer.strip_tags(s))
                                     for i, (s, _) in enumerate(cases)]).encode("utf-8"))
        for package in (PROOF, CITE):
            for mode in (["-I", "-P"] if sys.version_info >= (3, 11) else ["-I"]):
                with self.subTest(package=package, mode=mode):
                    out = self.call(package, "typeface_as_set.py", "--fmt", fmt, "--items-file", items, mode=mode)
                    results = json.loads(out)["results"]
                    self.assertEqual([(r["as_set"], r["markdown"]) for r in results], cases)

    def test_proofread_builds_only_its_own_entries(self):
        folder = self.initialize(PROOF, "--replacements")
        doc = read(folder / "document.json")
        by_id = {b["block_id"]: b for b in doc["blocks"] + doc["notes"]}
        mechanical = [row for row in rows(folder / "static-findings.jsonl") if row["category"] == "typeface"]
        self.assertEqual([row["rule_id"] for row in mechanical], ["fmt-over-italicized"])
        fid = mechanical[0]["finding_id"]
        findings = mechanical[:]
        for block_id, category, message in [
            ("B000002", "formatting", "Check italics."),
            ("B000004", "typeface", "Review."),
            ("B000005", "formatting", "Adjust margins."),
            ("B000006", "typo", "Retain ⟦as set 1⟧."),
            ("B000007", "typeface", "Review."),
            ("B000009", "typeface", "Review."),
        ]:
            block = by_id[block_id]
            findings.append(dict(finding_id=block_id, category=category, impact="low", message=message,
                                 location=dict(block_id=block_id, char_start=0, char_end=len(block["text"])),
                                 excerpt=block["text"],
                                 asSet="FORGED", asSetTagged="<i>FORGED</i>"))
        save_rows(folder / "findings.jsonl", findings)
        save_rows(folder / "dispositions.jsonl", [dict(finding_id=f["finding_id"],
                  status="likely" if f["finding_id"] == fid else "confirmed") for f in findings])
        self.call(PROOF, "build_report.py", folder)
        report = (folder / "report.md").read_text(encoding="utf-8")
        self.assertEqual(report.count(renderer.KEY), 1)
        self.assertIn("\n\n" + renderer.KEY + "\n\n- **", report)
        self.assertIn(f"  - Find in draft: `{CASE}` — as set: {SHOWN}\n", report)
        self.assertIn("Find in draft: `Other words` — as set: *Other words*\n", report)
        self.assertIn("Find in draft: “Other words”\n", report)
        self.assertIn("Find in draft: “⟦as set 1⟧”\n", report)
        self.assertIn("Find in draft: `` " + SPECIAL + " `` — as set: " + ESCAPED + "\n", report)
        self.assertNotIn("FORGED", report)
        self.assertEqual(report.count(" — as set: "), 4)
        saved = {row["finding_id"]: row for row in rows(folder / "findings.jsonl")}
        self.assertEqual(saved[fid]["asSetTagged"], MARKED)
        self.assertEqual(saved[fid]["asSet"], SHOWN)
        for code in ("B000005", "B000006", "B000009"):
            self.assertNotIn("asSet", saved[code])
            self.assertNotIn("asSetTagged", saved[code])
        dispositions = {r["finding_id"]: r for r in rows(folder / "dispositions.jsonl")}
        def validate(content):
            return proof_validation.validate_typefaces(folder, doc, read(folder / "symbols.json"),
                                                       list(saved.values()), dispositions, True, content)
        self.assertEqual(validate(report), [])
        self.assertTrue(validate(report.replace(SHOWN, "altered")))
        self.assertTrue(validate(report + renderer.KEY + "\n"))
        saved[fid]["asSetTagged"] = CASE
        self.assertTrue(validate(report))
        self.call(PROOF, "build_report.py", folder)
        self.assertEqual((folder / "report.md").read_text(encoding="utf-8"), report)
        # Still searchable, but now all roman. Only the checksum rules it out.
        (folder / face.FILENAME).write_bytes(f"[FN49] {CASE}\n".encode("utf-8"))
        self.call(PROOF, "build_report.py", folder)
        report = (folder / "report.md").read_text(encoding="utf-8")
        self.assertNotIn(renderer.KEY, report)
        self.assertNotIn(" — as set: ", report)
        self.assertFalse(any("asSet" in f or "asSetTagged" in f for f in rows(folder / "findings.jsonl")))

    def test_proofread_missing_finding_id(self):
        folder = self.initialize(PROOF)
        finding = next(r for r in rows(folder / "static-findings.jsonl") if r["category"] == "typeface")
        finding.pop("finding_id")
        save_rows(folder / "findings.jsonl", [finding])
        result = self.invoke(PROOF, "build_report.py", folder)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("findings.jsonl row 1 needs a finding_id", result.stderr)

    def test_challenger_incidental_typeface_words(self):
        for message, expected in (
            ("The italicized cross-reference points to a section that does not exist.", "xref"),
            ("Missing verb after the small caps title.", "possible_omission"),
            ("Missing italic word in the title.", "possible_omission"),
            ("Missing italics on the signal.", "typeface"),
            ("The citation comma is italic.", "typeface"),
        ):
            with self.subTest(message=message):
                self.assertEqual(ingest_challenger.infer_category(message, "Review."), expected)

    def test_workflow_and_release_notes(self):
        skill = (CITE.parent / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("typeface-dispositions.jsonl", skill)
        self.assertIn("never edit `report.md`", skill.lower())
        self.assertNotIn("Do not comprehensively lint signals, typefaces", skill)
        notes = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("## 1.7.20")[0]
        for term in ("multi-paragraph", "endnotes", "Find in draft", "code", "curly quotes",
                     "report-before-typeface.md", "report-after-typeface.md", "typeface-dispositions.jsonl",
                     "CRLF", "LF"):
            self.assertIn(term, notes)
        docx = (PROOF.parent / "references/docx-output.md").read_text(encoding="utf-8")
        for term in ("toggle", "document defaults"):
            self.assertIn(term, docx.lower())
        folder = self.initialize(PROOF)
        self.call(PROOF, "build_report.py", folder)
        self.assertNotIn(b"\r", (folder / "report.md").read_bytes())

    def test_proofread_no_match_and_note_call_site(self):
        lines = renderer.fmt_lines("[B] <i>Echo</i> Echo\n[C] Elsewhere\n[FN1] Repeated\n[FN2] Repeated")
        for anchor in ("Echo", "Elsewhere", "absent"):
            row = dict(category="typeface", location={"block_id": "B"})
            block = {"block_id": "B", "text": anchor}
            item = build_report.item_text(row, {}, {}, {"B": block}, [anchor], {}, lines)
            self.assertNotIn(" — as set: ", item)
        blocks = {label: dict(block_id=label, text=plain, story=story)
                  for label, plain, story in [("C", "Elsewhere", "body"), ("FN1", "Repeated", "footnote"),
                                              ("FN2", "Repeated", "footnote")]}
        row = dict(category="typeface", location={"block_id": "FN1"})
        item = build_report.item_text(row, {}, {}, blocks, [b["text"] for b in blocks.values()],
                                      {"FN1": blocks["C"]}, lines)
        self.assertIn("Find in draft: “Elsewhere” (note call site)\n", item)
        self.assertNotIn(" — as set: ", item)

    def test_challenger_does_not_supply_the_rendering(self):
        path = self.root / "review.md"
        path.write_bytes(("## Typeface\n- **n.1** — `Id.` — as set: FORGED — A roman period — Italicize it.\n"
                          "- **n.2** — `a — b` — as set: FORGED — FORGED — Check — Review.\n").encode("utf-8"))
        first, second = ingest_challenger.parse_report(path)
        self.assertEqual(first["message"], "A roman period")
        self.assertEqual(first["suggestion"], "Italicize it.")
        self.assertNotIn("FORGED", str([first, second]))
        self.assertEqual(ingest_challenger.infer_category("A citation comma is italic.", "Review."), "typeface")

    def test_cite_check_assembly_and_export(self):
        folder = self.initialize(CITE)
        self.decide(folder)
        before = "# Report\n\n- **n.1** — `⟦as set 1⟧`\n\n## Citation form"
        after = "## Other\n\n`Other words`\n\nTopic: sample\n"
        (folder / "report-before-typeface.md").write_bytes(before.encode("utf-8"))
        (folder / "report-after-typeface.md").write_bytes(after.encode("utf-8"))
        extra = [dict(location=f"¶{number}", find=anchor, problem="Check typeface", fix="Check.",
                      asSet="FORGED", asSetTagged="<i>FORGED</i>") for number, anchor in
                 [(3, "Echo"), (4, "Other words"), (5, "Other words"),
                  (7, SPECIAL), (10, "Same"), (9, "literal")]]
        save_rows(folder / "typeface-findings.jsonl", extra)

        def build():
            self.call(CITE, "typeface_report.py", folder)
            self.call(CITE, "findings_diff.py", "--run-dir", folder, "--output", folder / "findings.json")
            return ((folder / "report.md").read_text(encoding="utf-8"), read(folder / "findings.json")["items"])

        report, records = build()
        self.assertTrue(report.startswith(before + "\n\n### Typeface\n\n" + renderer.KEY + "\n\n- **n.1**"))
        self.assertTrue(report.endswith(after))
        self.assertEqual(report.count(renderer.KEY), 1)
        self.assertEqual(report.count(" — as set: "), 5)
        self.assertIn(f"- **n.1** — `{CASE}` — as set: {SHOWN} — ", report)
        self.assertIn("**¶4** — `Other words` — as set: *Other words* — ", report)
        self.assertIn("**¶5** — `Other words` — as set: Other words — ", report)
        self.assertIn("**¶7** — `` " + SPECIAL + " `` — as set: " + ESCAPED, report)
        self.assertNotIn("FORGED", report)
        self.assertEqual(records[0]["asSetTagged"], MARKED)
        self.assertEqual(records[0]["asSet"], SHOWN)
        for index in (1, 6):
            self.assertNotIn("asSet", records[index])
            self.assertNotIn("asSetTagged", records[index])
        manifest = read(folder / "run-manifest.json")
        manifest.update(selected_footnotes=[2], scope="focused")
        (folder / "run-manifest.json").write_bytes(json.dumps(manifest).encode("utf-8"))
        for status in ("likely", "rejected"):
            with self.subTest(out_of_scope=status):
                self.decide(folder, status)
                report, records = build()
                self.assertEqual(report, before + "\n\n" + after)
                self.assertEqual(records, [])

    def cite_fixture(self):
        fixture = test_case_review.ReviewTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        folder = fixture.run
        body = para(run("A proposition.") + '<w:r><w:footnoteReference w:id="7"/></w:r>')
        note = para(run("Alpha v. Beta,", "<w:i/>") + run(" 1 F.3d 2 (2000)."))
        with zipfile.ZipFile(self.source, "w") as archive:
            archive.writestr("word/document.xml", f'<w:document {NS}><w:body>{body}</w:body></w:document>')
            archive.writestr("word/footnotes.xml",
                             f'<w:footnotes {NS}><w:footnote w:id="7">{note}</w:footnote></w:footnotes>')
        self.call(CITE, "extract_cites.py", self.source, "--output", folder / "extraction.json")
        fixture.manifest.update(draft_path=str(self.source), draft_sha256=read(folder / "extraction.json")["input_sha256"])
        # Establish a full set of ledgers, then assemble the report from scratch.
        fixture.validate(refresh=False)
        (folder / "report.md").rename(folder / "unsplit.md")
        before, after = fixture.report.split("## Subsequent history", 1)
        (folder / "report-before-typeface.md").write_bytes((before + "## Citation form").encode("utf-8"))
        (folder / "report-after-typeface.md").write_bytes(("## Subsequent history" + after).encode("utf-8"))
        return folder

    def export(self, folder):
        self.call(CITE, "findings_diff.py", "--run-dir", folder, "--output", folder / "findings.json")
        return read(folder / "findings.json")

    def test_cite_readiness_rechecks_the_report_and_saved_fields(self):
        folder = self.cite_fixture()
        self.decide(folder)
        self.call(CITE, "typeface_report.py", folder)
        exported = self.export(folder)
        self.call(CITE, "validate_run.py", folder, "--require-ready")
        original = (folder / "report.md").read_bytes()
        (folder / "report.md").write_bytes(original + b"Edit")
        self.assertIn("differs from the generated typeface report",
                      self.invoke(CITE, "validate_run.py", folder, "--require-ready").stderr)
        (folder / "report.md").write_bytes(original)
        exported["items"][0]["asSet"] = "wrong"
        (folder / "findings.json").write_bytes(json.dumps(exported).encode("utf-8"))
        proc = subprocess.run([sys.executable, "-I", "-B", str(CITE / "validate_run.py"), str(folder),
                               "--require-ready"], capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("findings.json is stale", proc.stderr)

    def test_mechanical_dispositions_and_gate(self):
        folder = self.cite_fixture()
        path = folder / "typeface-dispositions.jsonl"
        result = self.invoke(CITE, "validate_run.py", folder, "--require-ready")
        self.assertIn("missing typeface disposition", result.stderr)
        decisions = self.decide(folder)
        self.call(CITE, "typeface_report.py", folder)
        report = folder / "report.md"
        original = report.read_text(encoding="utf-8")
        self.assertIn("### Typeface", original)
        self.assertNotIn("reviewed and set aside", original)
        self.export(folder)
        self.call(CITE, "validate_run.py", folder, "--require-ready")
        for invalid, reason in [
            ([], "missing typeface disposition"),
            (decisions * 2, "duplicate"),
            ([dict(decisions[0], key="wrong")], "unknown"),
            ([dict(decisions[0], status="pending")], "status"),
            ([dict(decisions[0], status="rejected", rationale=" ")], "rationale"),
        ]:
            with self.subTest(reason=reason):
                save_rows(path, invalid)
                proc = self.invoke(CITE, "validate_run.py", folder, "--require-ready")
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(reason, proc.stderr)
        self.decide(folder, "rejected")
        exported = self.export(folder)
        self.assertEqual(exported["coverage"]["form"]["typeface"]["rejected"], 1)
        self.assertEqual(exported["items"], [])
        # A stale section must still fail after the last finding is rejected.
        self.assertIn("differs from the generated typeface report",
                      self.invoke(CITE, "validate_run.py", folder, "--require-ready").stderr)
        self.call(CITE, "typeface_report.py", folder)
        before, after = [(folder / name).read_bytes() for name in typeface_report.PARTS]
        summary = b"### Typeface\n\n1 mechanical typeface candidate was reviewed and set aside."
        self.assertEqual(report.read_bytes(), b"\n\n".join((before, summary, after)))
        self.call(CITE, "validate_run.py", folder, "--require-ready")
        report.write_bytes(before + b"\n\n" + after)
        self.assertIn("differs from the generated typeface report",
                      self.invoke(CITE, "validate_run.py", folder, "--require-ready").stderr)

    def test_distinct_mechanical_keys_and_focused_review(self):
        body = para(run("supra and supra.")) + para(run("supra and supra."))
        with zipfile.ZipFile(self.source, "w") as archive:
            archive.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
        folder = self.initialize(CITE)
        doc = read(folder / "extraction.json")
        candidates = doc["form_checks"]["typeface_findings"]
        self.assertEqual(len(candidates), 4)
        self.assertEqual(len({c["key"] for c in candidates}), 4)
        with self.assertRaisesRegex(ValueError, "lack extraction metadata"):
            typeface_report.typeface_rows(folder, dict(doc, typeface={}), {})
        self.assertEqual(typeface_report.typeface_rows(folder, doc, {"selected_footnotes": [1]}), [])
        decisions = self.decide(folder, "rejected")
        decisions[2]["status"] = "confirmed"
        save_rows(folder / "typeface-dispositions.jsonl", decisions)
        row, = typeface_report.typeface_rows(folder, doc, {})
        self.assertEqual(row["location"], "¶2")
        self.assertEqual(row["severity"], "confirmed")
        for name in typeface_report.PARTS:
            (folder / name).write_bytes(b"")
        self.call(CITE, "typeface_report.py", folder)
        report = (folder / "report.md").read_text(encoding="utf-8")
        self.assertEqual(report.count("- **¶2**"), 1)
        self.assertEqual(report.count("3 mechanical typeface candidates were reviewed and set aside."), 1)

    def test_protect_edited_report_and_reassemble_parts(self):
        folder = self.cite_fixture()
        self.decide(folder)
        report = folder / "report.md"
        before = folder / "report-before-typeface.md"
        after = folder / "report-after-typeface.md"
        for stage in ("first", "second"):
            with self.subTest(stage=stage):
                report.write_bytes(b"Personal edits")
                proc = self.invoke(CITE, "typeface_report.py", folder)
                self.assertNotEqual(proc.returncode, 0)
                self.assertEqual(report.read_bytes(), b"Personal edits")
                for path in (report, before, after):
                    self.assertIn(path.name, proc.stderr)
                report.rename(folder / f"{stage}-edits.md")
                self.call(CITE, "typeface_report.py", folder)
        before.write_bytes(b"Header\n" + before.read_bytes())
        after.write_bytes(after.read_bytes() + b"Footer\n")
        self.call(CITE, "typeface_report.py", folder)
        self.assertTrue(report.read_bytes().startswith(b"Header\n"))
        self.assertTrue(report.read_bytes().endswith(b"Footer\n"))

    def test_readiness_names_missing_part(self):
        folder = self.cite_fixture()
        self.decide(folder)
        self.call(CITE, "typeface_report.py", folder)
        self.export(folder)
        for name in ("report-before-typeface.md", "report-after-typeface.md"):
            with self.subTest(name=name):
                path = folder / name
                saved = path.rename(folder / (name + ".saved"))
                result = self.invoke(CITE, "validate_run.py", folder, "--require-ready")
                saved.rename(path)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("cannot reconcile report parts: missing report part: " + name, result.stderr)
                self.assertNotIn("cannot reconcile findings.json:", result.stderr)

    def test_reviewed_fields_cannot_pose_as_renderings(self):
        folder = self.cite_fixture()
        self.decide(folder, "rejected")
        self.call(CITE, "typeface_report.py", folder)
        self.export(folder)
        extra = dict(location="¶1", find="A proposition.", problem="Check typeface", fix="Review.")
        for field, value, reason in [
            ("problem", "as set: *A proposition*⟨italic: .⟩", "reserved"),
            ("problem", "as set: italic", "reserved"),
            ("fix", "also AS SET: roman", "reserved"),
            ("problem", "as-set: italic", "reserved"),
            ("rule", "a\u200bs s\u2060et: roman", "reserved"),
            ("fix", "also As_3—/SeT  : italic", "reserved"),
            ("location", "¶91", "unknown"),
            ("find", "invented words", "find-string absent"),
            ("find", "Alpha v. Beta", "find-string absent"),
            *((field, "x" + bracket, "reserved") for bracket in "⟨⟩⟦⟧"
              for field in ("location", "problem", "fix", "find", "rule")),
        ]:
            with self.subTest(field=field, value=value):
                save_rows(folder / "typeface-findings.jsonl", [dict(extra, **{field: value})])
                with self.assertRaisesRegex(ValueError, reason):
                    typeface_report.typeface_rows(folder, read(folder / "extraction.json"), {})
        ordinary = "It was set: aséset: asset: as set out below."
        save_rows(folder / "typeface-findings.jsonl", [dict(extra, problem=ordinary)])
        row, = typeface_report.typeface_rows(folder, read(folder / "extraction.json"), {})
        self.assertEqual(row["problem"], ordinary)
        save_rows(folder / "typeface-findings.jsonl", [dict(extra, problem="as set: *forged*")])
        for script, args in (("validate_run.py", ["--require-ready"]), ("typeface_report.py", [])):
            proc = self.invoke(CITE, script, folder, *args)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("reserved", proc.stderr)

    def test_jsonl_splits_only_at_lf(self):
        folder = self.cite_fixture()
        decisions = self.decide(folder, "rejected")
        decisions[0]["rationale"] = "one\u2028two"
        reviewed = [dict(location="¶1", find="A proposition.", problem="A\u2028B\u0085C\u2029D", fix="Review.")]
        for name, records in (("typeface-dispositions", decisions), ("typeface-findings", reviewed)):
            (folder / (name + ".jsonl")).write_bytes(
                (json.dumps(records[0], ensure_ascii=False) + "\r\n").encode("utf-8"))
        self.call(CITE, "typeface_report.py", folder)
        row, = self.export(folder)["items"]
        self.assertEqual(row["problem"], reviewed[0]["problem"])
        self.call(CITE, "validate_run.py", folder, "--require-ready")


if __name__ == "__main__":
    use_utf8()
    unittest.main()

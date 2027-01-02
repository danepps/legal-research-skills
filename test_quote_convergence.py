"""Check each independently installed Cite-check package against the same facts."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent
CLAUDE = ROOT / "claude-code/skills/cite-check/scripts"
CODEX = ROOT / "codex/cite-check/scripts"
sys.path.insert(0, str(CLAUDE))
from utf8_stdio import use_utf8


class QuoteConvergence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def command(self, script, *args, codes=(0,)):
        p = subprocess.run([sys.executable, "-I", script, *args], capture_output=True, encoding="utf-8")
        self.assertIn(p.returncode, codes, p.stdout + p.stderr)
        return p.stdout

    def drafts(self):
        paragraphs = [
            "“This is quoted[^1] and it has an ending.”[^2]",
            "“This sentence contains a ‘nested phrase’ and other words.”[^3][^4]",
            "“A marker within[^5] the quotation may belong to someone else.”",
            "“Another example must rely on a different sentence.” Later.[^6]",
        ]
        notes = {i: f"Source number {i}." for i in range(1, 7)}
        md = self.root / "draft.md"
        md.write_bytes(("\n\n".join(paragraphs) + "\n\n"
                        + "\n".join(f"[^{n}]: {s}" for n, s in notes.items())).encode("utf-8"))
        docx = self.root / "draft.docx"
        ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        # Word's internal IDs are different from the printed note numbers.
        def markers(m):
            return f'</w:t><w:footnoteReference w:id="{int(m[1]) + 10}"/><w:t>'
        body = "".join("<w:p><w:r><w:t>" + re.sub(r"\[\^(\d+)\]", markers, p)
                       + "</w:t></w:r></w:p>" for p in paragraphs)
        footnotes = "".join(f'<w:footnote w:id="{n + 10}"><w:p><w:r><w:t>{s}</w:t></w:r></w:p></w:footnote>'
                            for n, s in notes.items())
        with zipfile.ZipFile(docx, "w") as doc:
            doc.writestr("word/document.xml", f'<w:document {ns}><w:body>{body}</w:body></w:document>')
            doc.writestr("word/footnotes.xml", f'<w:footnotes {ns}>{footnotes}</w:footnotes>')
        return md, docx

    def test_marker_positions_and_attribution_survive_preparation(self):
        for draft in self.drafts():
            for package in (CLAUDE, CODEX):
                with self.subTest(package=package, draft=draft):
                    out = self.root / "extract.json"
                    args = ("--output", out) if package == CODEX else (out,)
                    self.command(package / "extract_cites.py", draft, *args)
                    extracted = json.loads(out.read_text(encoding="utf-8"))["body_quotes"]
                    prepared = self.command(package / "prepare_units.py", out)
                    units = ([json.loads(s) for s in prepared.splitlines()] if package == CODEX
                             else json.loads(prepared)["units"])
                    self.assertEqual(len(units), 4)
                    self.assertEqual(units[0]["quote"], "This is quoted and it has an ending.")
                    self.assertEqual(units[1]["quote"], "This sentence contains a ‘nested phrase’ and other words.")
                    key = "footnote_number" if package == CODEX else "footnote"
                    self.assertEqual([u[key] for u in units], [2, 3, None, 6])
                    home = "full_footnote" if package == CODEX else "home_note"
                    self.assertEqual(units[0][home], "Source number 2.")
                    self.assertEqual([u["attribution_review_required"] for u in units], [False, True, True, True])
                    self.assertEqual(units[3]["footnote_basis"], "paragraph-after")
                    marker = "11" if package == CLAUDE and draft.suffix == ".docx" else "1"
                    marked = f"“This is quoted[[FN:{marker}]] and it has an ending.”"
                    self.assertEqual(units[0]["quote_span"], [0, len(marked)])
                    self.assertEqual([(m["note"], m["position"]) for m in units[0]["footnote_markers"]],
                                     [(1, "inside"), (2, "after")])
                    self.assertEqual(units[0]["footnote_markers"][0]["start"], marked.index("[[FN:"))
                    self.assertEqual(units[0]["footnote_markers"][1]["start"], len(marked))
                    for row, unit in zip(extracted, units):
                        for field in ("quote_span", "footnote_markers", "attribution_review_required"):
                            self.assertEqual(row[field], unit[field])

    def verify(self, package, source, items, *args, artifact=False):
        raw, batch = self.root / "text.txt", self.root / "quotes.json"
        raw.write_bytes(source.encode("utf-8"))
        requests = [dict(quote=q, pincite=p, id=n, prepared_unit_id=f"P{n}", unit_id=f"U{n}", source_id="S")
                    for n, (q, p) in enumerate(items)]
        batch.write_bytes(json.dumps(requests).encode("utf-8"))
        if artifact:
            out = self.root / "quote-checks.jsonl"
            args = (*args, "--output", out)
        result = self.command(package / "verify_quotes.py", raw, "--json", batch, *args, codes=(0, 1))
        if artifact:
            return [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
        return json.loads(result)["results"]

    def test_parallel_volume_cannot_trigger_a_syllabus_hint(self):
        draft = self.root / "draft.md"
        draft.write_bytes((
            "“The first quotation needs its own supporting page.”[^1]\n\n"
            "“The second quotation refers to the first page.”[^2]\n\n"
            "[^1]: Doe v. Roe, 347 U.S. 74, 74 S. Ct. 686 (1954).\n"
            "[^2]: Doe v. Roe, 347 U.S. 74, 74, 74 S. Ct. 686 (1954).\n"
        ).encode("utf-8"))
        for package in (CLAUDE, CODEX):
            with self.subTest(package=package):
                out = self.root / "extract.json"
                args = ("--output", out) if package == CODEX else (out,)
                self.command(package / "extract_cites.py", draft, *args)
                prepared = self.command(package / "prepare_units.py", out)
                units = ([json.loads(s) for s in prepared.splitlines()] if package == CODEX
                         else json.loads(prepared)["units"])
                self.assertEqual([u["syllabus_hint"] for u in units], [False, True])

    def test_hyphens_and_mapping(self):
        source = ("<<pg. 12>> They estab-lished a rule. Both parties re-signed a contract. "
                  "Their un-\n<<pg. 13>>usual contract controls. More words here.")
        items = [("They established a rule.", "12"), ("Both parties resigned a contract.", "12"),
                 ("Their unusual contract controls.", "12-13"), ("More words here.", "13"),
                 ("signed a contract.", "12")]
        for package, artifact in ((CLAUDE, False), (CODEX, False), (CODEX, True)):
            with self.subTest(package=package, artifact=artifact):
                candidate, negative, wrapped, later, fragment = self.verify(package, source, items, artifact=artifact)
                self.assertEqual(candidate["status"], "not_found")
                self.assertTrue(candidate["requires_judgment"])
                self.assertIn("inline_hyphen_candidate", candidate["warnings"])
                self.assertEqual(candidate["pinJudgment"], "not_judged")
                self.assertIsNone(candidate["pincite_ok"])
                hint = candidate["inline_hyphen_candidate"]
                self.assertEqual(hint["excerpt"], "They estab-lished a rule.")
                self.assertEqual(source[hint["start"]:hint["end"]], hint["excerpt"])
                self.assertEqual(negative["status"], "not_found")
                self.assertNotIn("inline_hyphen_candidate", negative)
                self.assertIn({"draft": "resigned", "source": "re-signed"}, negative["word_diff"]["changed"])
                self.assertEqual(fragment["status"], "not_found")
                self.assertEqual(wrapped["status"], "normalized")
                self.assertEqual((wrapped["page"], wrapped["page_end"]), (12, 13))
                self.assertEqual(later["page"], 13)

    def test_discrete_pages_and_footnote_pins(self):
        phrase = "The court rejected the appeal."
        repeated = "The objection was timely."
        source = (f"<<pg. 2>> {phrase} <<pg. 8>> A separate holding. {repeated} "
                  f"<<pg. 9>> {repeated} <<pg. 517>> A later page. <<pg. 1160>> The last page.")
        items = [(phrase, "2, 3"), (phrase, "2 & n.4"), (phrase, "7, 9"),
                 ("A separate holding.", "7, 9"), (repeated, "7, 9"),
                 ("A later page.", "at *516–17, *520"), (phrase, "3 nn.2–4"),
                 ("The last page.", "1150, 1160"), (phrase, "2, ¶ 3"), (phrase, "2, 7–5"), (phrase, "2,")]
        for package, artifact in ((CLAUDE, False), (CODEX, False), (CODEX, True)):
            with self.subTest(package=package, artifact=artifact):
                rows = self.verify(package, source, items, artifact=artifact)
                self.assertEqual([r["pincite_ok"] for r in rows],
                                 [True, True, False, False, True, True, False, True, None, None, None])
                self.assertEqual(rows[4]["page"], 9)
                self.assertEqual(rows[4]["match_start"], source.rindex(repeated))
                self.assertIn("footnote_requires_separate_verification", rows[1]["warnings"])
                if package == CODEX:
                    self.assertEqual(rows[0]["pinJudgment"], "confirmed")
                    self.assertEqual(rows[1]["pinJudgment"], "not_judged")
                    self.assertEqual(rows[3]["pinJudgment"], "elsewhere")
                    self.assertEqual(rows[3]["pinFoundAt"], "8")

    def test_omissions_repeated_passages_and_pagination(self):
        phrase = "The judge explained the rule with care."
        source = f"[*516] {phrase} [*517] A second page. [*518] {phrase}"
        for package in (CLAUDE, CODEX):
            with self.subTest(package=package):
                repeated, marked, unmarked, non_page = self.verify(package, source, [
                    (phrase, "518"), ("The judge ... the rule with care.", "516"),
                    ("The judge the rule with care.", "516"), ("A second page.", "¶ 517")])
                self.assertEqual((repeated["occurrences"], repeated["page"]), (2, 518))
                self.assertTrue(repeated["requires_judgment"])
                self.assertEqual(repeated["match_start"], source.rindex(phrase))
                self.assertEqual(repeated["match_end"], len(source))
                many = " ".join(f"<<pg. {page}>> {phrase}" for page in range(1, 22))
                late, = self.verify(package, many, [(phrase, "21")])
                self.assertEqual(late["page"], 21)
                self.assertEqual(late["match_start"], many.rindex(phrase))
                self.assertEqual(marked["status"], "altered")
                self.assertTrue(marked["requires_judgment"])
                self.assertEqual(unmarked["status"], "not_found")
                self.assertIsNone(non_page["pincite_ok"])
                reversed_range, = self.verify(package, source, [("A second page.", "517–516")])
                self.assertIsNone(reversed_range["pincite_ok"])
                flat, = self.verify(package, phrase, [(phrase, "2")])
                self.assertIsNone(flat["pincite_ok"])
                self.assertNotIn("page", flat)
                mapped, = self.verify(package, "Cover\f" + phrase, [(phrase, "20")], "--first-page", "19")
                self.assertEqual(mapped["page"], 20)
                self.assertTrue(mapped["pincite_ok"])


if __name__ == "__main__":
    use_utf8()
    unittest.main()

#!/usr/bin/env python3
"""Offline coverage for the table-driven citation-form checks and Proofread wiring."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import bluebook_form as form
import extract_draft


HERE = Path(__file__).resolve().parent
LOC = {"where": "footnote", "note": 1}


class BluebookFormTests(unittest.TestCase):
    def test_every_rule_id(self):
        cases = {
            "cite-court-paren": "Doe v. Roe, 1 F.3d 1 (2nd Cir. 1990).",
            "cite-case-abbrev": "See Brown v. Board of Education, 347 U.S. 483 (1954).",
            "cite-case-name": "Doe et al. v. Roe, 1 F.3d 1 (2d Cir. 1990).",
            "cite-month-abbrev": "(last visited September 5, 2025).",
            "cite-statute": "42 USC § 1983.",
            "cite-constitution": "U.S. Const. amend. 14.",
            "cite-subdivision": "1 F.3d 1, 5 fn. 3 (2d Cir. 1990).",
            "cite-history": "Doe v. Roe, 1 F.3d 1 (2d Cir. 1990), affirmed, 2 U.S. 2 (1991).",
            "cite-judge": "(Justice Scalia, dissenting)",
        }
        for rule, citation in cases.items():
            with self.subTest(rule=rule):
                self.assertIn(rule, {row["rule"] for row in form.citation_form_lint(citation, LOC, True)})

    def test_model_citations_raise_no_finding(self):
        records = json.loads(next(
            p for p in (HERE.parents[2] / "claude-code" / "skills" / "legal-research" / "bluebook_model_citations.json",
                        HERE.parents[3] / "skills" / "legal-research" / "bluebook_model_citations.json")
            if p.exists()).read_text(encoding="utf-8"))["citations"]
        for key, in_footnote in (("law_review", True), ("court_document", False)):
            for index, record in enumerate(records, 1):
                plain = re.sub(r"</?(?:i|u|sc)>", "", record[key]).replace("\xa0", " ")
                self.assertEqual(form.citation_form_lint(plain, {"note": index}, in_footnote), [], plain)

    def test_rollup(self):
        notes = {n: "See Brown v. Board of Education, 347 U.S. 483 (1954)." for n in range(1, 21)}
        findings, conventions = form.citation_form_lint_doc(notes)
        self.assertEqual((len(findings), len(conventions)), (12, 1))

    def test_markdown_extractor_wiring(self):
        with tempfile.TemporaryDirectory() as directory:
            draft = Path(directory) / "draft.md"
            output = Path(directory) / "document.json"
            draft.write_text("Text.[^1]\n\n[^1]: 42 USC § 1983.\n", encoding="utf-8")
            run = subprocess.run([sys.executable, str(HERE / "extract_draft.py"), str(draft),
                                  "--output", str(output)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(run.returncode, 0, run.stderr)
            checks = json.loads(output.read_text(encoding="utf-8"))["formatting"]
        self.assertEqual(checks["citation_form"]["status"], "checked")
        self.assertIn("cite-statute", {row["rule"] for row in checks["citation_form_findings"]})

    def test_missing_table_is_a_skipped_check(self):
        old_file, old_tables = form._TABLES_FILE, form._TABLES
        old_maps = dict(form._MAPS)
        try:
            form._TABLES_FILE = str(HERE / "missing-bluebook-tables.json")
            form._TABLES = None
            form._MAPS.clear()
            note = {"block_id": "FN1", "story": "footnote", "text": "(last visited September 5, 2025)."}
            result = extract_draft.collect_bluebook_form([], [note])
            self.assertEqual(result["citation_form"]["status"], "skipped")
            self.assertIn("could not run", result["citation_form"]["limitation"])
        finally:
            form._TABLES_FILE, form._TABLES = old_file, old_tables
            form._MAPS.clear()
            form._MAPS.update(old_maps)


if __name__ == "__main__":
    unittest.main()

"""Offline regressions for cases missed, pooled or misclassified in PR 86."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import citation_ledger as ledger
import prepare_support_units

HERE = Path(__file__).resolve().parent
DRAFT = """Body v. Only, 10 Ill. 2d 400 (1959). One.[^1] Two.[^2] Three.[^3] Four.[^4] Five.[^5] Six.[^6]

[^1]: See Alpha v. Beta, 10 Ill. 2d 5 (1956).
[^2]: See Gamma v. Delta, 10 Ill. 2d 300 (1957).
[^3]: Doe v. Roe, No. 23-1, 601 U.S. ___, slip op. at 7 (2024).
[^4]: Jones v. Hill, 40 U.S. 70 (1841) (citing Kilo v. Lima, 77 Mass. 10, 15 (1858); Mike v. Nov, 13 F. App’x 345 (2d Cir. 2001); Lee v. Wu, 601 U.S. ___, No. 23-2 (2024)).
[^5]: Unknown v. Missing, 45 Odd Rep. 5 (2022) (citing Known v. Case, 123 F.3d 456 (1999)).
[^6]: Known v. Case, 123 F.3d 456 (1999) (discussing Lost v. Again, 3 Rare Rep. 9 (1900)); see infra _.
"""


class CaseCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name) / "extract.json"
        draft = cls.path.with_suffix(".md")
        draft.write_bytes(DRAFT.encode("utf-8"))
        subprocess.run([sys.executable, HERE / "extract_cites.py", draft, cls.path],
                       check=True, capture_output=True)
        cls.data = json.loads(cls.path.read_text(encoding="utf-8"))
        cls.inventory = ledger.build_ledger(cls.data)
        cls.rows = ledger.compact(cls.inventory)

    def test_inventory(self):
        self.assertEqual([r["k"] for r in self.rows], ["case"] * 7 + [
            "case-unparsed", "case", "case", "case-unparsed", "internal"])
        self.assertEqual(self.inventory["secondary_cites"], [])
        self.assertEqual([r["pin"] for r in self.rows[:4]], ["", "", "7", ""])
        self.assertNotIn("10 Ill. 2d 400", self.data["unique_case_cites"])
        self.assertNotEqual(self.rows[2]["case"], self.rows[6]["case"])
        self.assertIn("Lee v. Wu", self.rows[6]["c"])
        self.assertNotIn("Kilo", self.rows[6]["c"])
        units = prepare_support_units.build_units(self.data)
        self.assertEqual([u["note"] for u in units], [1, 2, 3, 4, 6])
        self.assertEqual([u["pincite"] for u in units[:4]], ["", "", "7", ""])

    def test_never_borrow_confirmation(self):
        inv = ledger.build_ledger(self.data)
        ledger.assign_dispositions(inv, {self.rows[i]["case"]: {"exists": True} for i in (0, 2, 3, 8)},
                                   {r["key"]: {"exists": True} for r in self.rows})
        self.assertEqual([r["disposition"] for r in inv["instances"]], [
            "existence-only", "unchecked", "existence-only", "existence-only", "unchecked",
            "unchecked", "unchecked", "unchecked", "existence-only", "existence-only",
            "unchecked", "internal-ref"])

    def test_short_form_disambiguation(self):
        text = ("Alpha v. Beta, 10 Ill. 2d 5 (1956); Gamma v. Delta, 10 Ill. 2d 300 (1957); "
                "Alpha, 10 Ill. 2d at 7; 10 Ill. 2d at 309.")
        rows = ledger.compact(ledger.build_ledger({"footnotes": {"1": {"text": text}}}))
        self.assertEqual((rows[2]["x"], rows[2]["pin"]), (0, "7"))
        self.assertEqual(rows[3]["xs"], "unresolved")

    def test_independent_parenthetical_cases(self):
        text = ("Note (discussing A v. B, 1 Odd Rep. 2 (2000); In re Jones, 77 Mass. 123 (2005)) "
                "(citing Doe v. Roe, 601 U.S. ___ (2020), and X v. Y, 601 U.S. ___ (2024)).")
        rows = ledger.compact(ledger.build_ledger({"footnotes": {"1": {"text": text}}}))
        self.assertEqual([r["k"] for r in rows], ["text", "case-unparsed", "case", "case", "case"])
        self.assertNotEqual(rows[3]["key"], rows[4]["key"])
        self.assertNotIn("Doe", rows[4]["c"])
        self.assertEqual(ledger.locate("Doe v. Roe, 601 U.S. ___ (2024) (slip op., at 7)", "case"), "7")

    def test_journal_lookup_preserved(self):
        text = "John Smith, Brown v. Board of Education, 123 Harv. L. Rev. 456 (2010)."
        inv = ledger.build_ledger({"footnotes": {"1": {"text": text}}})
        self.assertEqual([r["kind"] for r in inv["secondary_cites"]], ["article"])
        self.assertEqual([r["k"] for r in ledger.compact(inv)], ["article", "case-unparsed"])

    def test_parallel_pin_uses_its_reporter(self):
        # The paired draft in test_citation_clauses.py exercises the full locator table.
        notes = [
            "Brown v. Board, 347 U.S. 483, 74 S. Ct. 686 (1954).",
            "Brown, 347 U.S. at 495, 74 S. Ct. 686.",
            "Id., 74 S. Ct. at 692.",
            "Id.",
        ]
        data = {"footnotes": {str(i): {"text": text} for i, text in enumerate(notes, 1)}}
        rows = ledger.compact(ledger.build_ledger(data))
        self.assertEqual([r["pin"] for r in rows if r["n"] == 1], ["", ""])
        self.assertEqual([r["pinCite"] for r in rows if r["n"] == 3], ["74 S. Ct."])
        full, short, parallel, inherited = prepare_support_units.build_units(data)
        self.assertEqual((short["case_cite"], short["pincite"]), ("347 U.S. 483", "495"))
        for unit in (parallel, inherited):
            self.assertEqual((unit["pincite_citation"], unit["pincite"]), ("74 S. Ct.", "692"))
            self.assertEqual(unit["key"], full["key"])
        self.assertEqual(ledger.locate("347 U.S. 483, 74 S. Ct. 686, 98 L. Ed. 873, 877", "case"), "877")
        self.assertEqual(ledger.locate("347 U.S. 483 (1954), aff’d, 535 U.S. 123, 129 (2002)", "case"), "")
        data = {"footnotes": {"1": {"text": "Example v. Test, 123 F.3d 321, 340 (2001)."},
                              "2": {"text": "Id., aff’d, 535 U.S. 123, 129 (2002)."}}}
        original, later = prepare_support_units.build_units(data)
        self.assertEqual((later["key"], later["pincite"], later["pincite_basis"]),
                         (original["key"], "340", "inherited"))
        self.assertNotIn("pincite_citation", later)

    def workflow(self, **kwargs):
        if not shutil.which("node"):
            self.skipTest("workflow needs Node")
        args = dict(extractPath=self.path.as_posix(), footnoteCount=6, unitCount=0,
                    caseCites=self.data["unique_case_cites"], ledger=self.rows, secondaryCites=[],
                    history=True, support=False, zotero=False)
        args.update(kwargs)
        path = self.path.with_name("args.json")
        path.write_bytes(json.dumps(args).encode("utf-8"))
        result = subprocess.run(["node", HERE / "workflow_case_harness.mjs",
                                 HERE.parent / "cite-check.workflow.js", path],
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_workflow(self):
        out = self.workflow(_stub={"existence": {
            "10 Ill. 2d 300": None,
            self.rows[2]["case"]: {"clusterId": 12345, "caseName": "Doe v. Roe", "dateFiled": "2024-05-10"},
            self.rows[6]["case"]: None,
            "77 Mass. 10": {"caseName": "Different v. Caption", "dateFiled": "1858"},
        }, "history": {self.rows[2]["case"]: {
            "originClusterId": 12345, "originName": "Doe v. Roe", "originDate": "2024-05-10",
            "treatmentReadInFull": True}}})
        self.assertEqual([r["d"] for r in out["ledger"]], [
            "existence-only", "unchecked", "existence-only", "existence-only", "finding",
            "existence-only", "unchecked", "unchecked", "existence-only", "existence-only",
            "unchecked", "internal-ref"])
        self.assertEqual(out["exitState"], "complete_with_limits")
        self.assertFalse(out["findings"]["coverage"]["existence"]["all"])
        self.assertIn("Unknown v. Missing", out["reportLedger"])
        self.assertIn("Lost v. Again", out["reportLedger"])
        self.assertIn("cluster:12345", out["historyPrompt"])
        self.assertNotIn("- cite: " + self.rows[6]["case"], out["historyPrompt"])
        self.assertTrue(next(c for c in out["findings"]["history"]["cases"]
                             if c["cite"] == self.rows[2]["case"])["treatmentChecked"])
        self.assertEqual(out["counts"]["history"]["notChecked"], 2)
        for missing in ("10 Ill. 2d 300", self.rows[6]["case"]):
            self.assertIn(missing, out["reportNotChecked"])
        prompts = "\n".join(out["existencePrompts"])
        self.assertIn("Doe v. Roe, No. 23-1", prompts)
        self.assertIn("Lee v. Wu, 601 U.S. ___, No. 23-2", prompts)
        self.assertIn("find --name-file", prompts)
        for command in prompts.splitlines():
            if ".py\"" in command:
                self.assertNotIn("___", command)
                self.assertNotIn("Doe v. Roe", command)

    def test_partial_and_unconfirmed(self):
        out = self.workflow(footnotes=[3], unitIds=[], _stub={"existence": {
            self.rows[2]["case"]: {"exists": False, "basis": "unconfirmed"}}})
        self.assertEqual([r["d"] for r in out["ledger"]], ["unverifiable"])
        self.assertNotIn("Lee v. Wu", "\n".join(out["existencePrompts"]))
        self.assertEqual(out["history"][0]["status"], "not-resolved")
        limits = self.workflow(footnotes=[5, 6], unitIds=[])
        self.assertEqual(limits["exitState"], "complete_with_limits")
        self.assertNotIn("___", limits["existencePrompts"][0])
        self.assertIn("UNCHECKED", " ".join(limits["degradation"]))

    def test_history_discloses_dead_existence_and_budget_skips(self):
        for args, attempts, reason in [
                ({"_stub": {"deadExistence": True}}, 2, "no answer from the existence pass"),
                ({"costModel": {"exist": 8_000_000}}, 0, "existence pass skipped (budget)"),
                ({"costModel": {"history": 8_000_000}}, 1, "history pass skipped (budget)")]:
            with self.subTest(reason=reason):
                out = self.workflow(footnotes=[1, 2], unitIds=[], **args)
                self.assertEqual(len(out["existencePrompts"]), attempts)
                self.assertFalse(out["historyPrompt"])
                self.assertIn("PASS DID NOT RUN", out["reportHistory"])
                self.assertTrue(any("subsequent-history" in d for d in out["degradation"]))
                counts = out["counts"]["history"]
                self.assertEqual((counts["casesTargeted"], counts["casesChecked"], counts["notChecked"]), (2, 0, 2))
                self.assertCountEqual([h["cite"] for h in out["history"]], [r["case"] for r in self.rows[:2]])
                for h in out["history"]:
                    self.assertEqual(h["status"], "skipped")
                    self.assertIn(reason, h["coverage"])
                    self.assertIn(h["cite"] + " — skipped: " + reason, out["reportNotChecked"])
                for row in out["findings"]["history"]["cases"]:
                    self.assertFalse(row["historyChecked"] or row["treatmentChecked"])
                    self.assertIn(reason, " ".join(row["limitations"]))

    def test_ambiguous_and_blank_history_require_corroboration(self):
        for index, state in [(0, "ambiguous"), (2, None)]:
            cite = self.rows[index]["case"]
            name = "Alpha v. Beta" if index == 0 else "Doe v. Roe"
            date = "1956-01-03" if index == 0 else "2024-05-10"
            ex = dict(caseName=name, dateFiled=date, clusterId=11)
            if state:
                ex["lookupState"] = state
            def run(existence, history):
                return self.workflow(footnotes=[index+1], unitIds=[], _stub={
                    "existence": {cite: existence}, "history": {cite: history}})
            for absent in ("clusterId", "caseName", "dateFiled"):
                out = run({k: v for k, v in ex.items() if k != absent}, {})
                self.assertFalse(out["historyPrompt"])
                self.assertIn(cite, out["reportNotChecked"])
            receipt = dict(originClusterId=11, originName=name, originDate=date, treatmentReadInFull=True)
            out = run(ex, receipt)
            self.assertIn("cluster:11", out["historyPrompt"])
            self.assertIn("origin.case_name", out["historyPrompt"])
            self.assertTrue(out["findings"]["history"]["cases"][0]["treatmentChecked"])
            for wrong in ({"originClusterId": 99}, {"originName": "Another v. Party"}, {"originDate": "2000-01-01"}):
                out = run(ex, dict(receipt, treatmentFlag=True, treatment="Overruled by Other", **wrong))
                self.assertIn(cite, out["reportNotChecked"])
                self.assertFalse(out["findings"]["history"]["cases"][0]["treatmentChecked"])
                self.assertEqual(out["counts"]["history"]["treatmentFlags"], 0)

    def test_history_keeps_original_label_after_spacing_edits(self):
        cite = self.rows[0]["case"]
        row = dict(cite=" 10\u00a0 Ill.2d  5 ", treatmentFlag=True,
                   treatment="Overruled by Other", treatmentReadInFull=True)
        out = self.workflow(footnotes=[1, 2], unitIds=[], _stub={"history": {cite: row}})
        self.assertEqual(out["counts"]["history"]["casesChecked"], 2)
        self.assertEqual([item["cite"] for item in out["items"] if item["kind"] == "treatment"], [cite])
        self.assertIn(cite + " (n.1)", out["reportHistory"])
        self.assertTrue(all(c["historyChecked"] and c["treatmentChecked"]
                            for c in out["findings"]["history"]["cases"]))

    def test_history_rejects_ambiguous_or_wrong_echoes(self):
        cite = self.rows[0]["case"]
        row = dict(cite=cite, status="checked", historyBasis="none-found", treatmentReadInFull=True,
                   treatmentFlag=True, treatment="Overruled by Other")
        reformatted = dict(row, cite="10  Ill.2d 5")
        for requests, answers in [
                ([cite], [dict(row, cite="10 Ill. 2d 50")]),
                ([cite], [row, reformatted]),
                ([cite, "10 Ill.2d 5"], [reformatted])]:
            with self.subTest(requests=requests, answers=answers):
                out = self.workflow(caseCites=requests, _stub={"historyRows": answers})
                self.assertEqual(out["counts"]["history"]["casesChecked"], 0)
                self.assertFalse(any(c["treatmentChecked"] for c in out["findings"]["history"]["cases"]))
                self.assertEqual(out["counts"]["history"]["treatmentFlags"], 0)
                for request in requests:
                    self.assertIn(request, out["reportNotChecked"])

    def test_cluster_corroboration_allows_typography_and_full_dates_only(self):
        cite = self.rows[2]["case"]
        ex = dict(clusterId=42, caseName="O’Neil–Smith, Inc. v. U. S.", dateFiled="2024-02-29T00:00:00Z")
        receipt = dict(cite=cite.replace("U.S.", "U. S."), originClusterId=42,
                       originName=" O'NEIL-SMITH  INC v US ", originDate="2024-2-29",
                       treatmentReadInFull=True, treatmentFlag=True, treatment="Overruled by Other")

        def run(existence, history):
            return self.workflow(footnotes=[3], unitIds=[], _stub={
                "existence": {cite: existence}, "history": {cite: history}})

        out = run(ex, receipt)
        self.assertEqual(out["history"][0]["cite"], cite)
        self.assertTrue(out["findings"]["history"]["cases"][0]["treatmentChecked"])
        for wrong in ({"originName": "O'Neil-Smith Inc v UK"}, {"originName": "O'Neil-Smith II Inc v US"},
                      {"originDate": "2024-02-28"}, {"originDate": "2024-02-29 extra"},
                      {"originDate": "2024"}, {"originClusterId": 41},
                      {"cite": "601 U.S. ___"}, {"cite": cite.replace("#2", "#3")}):
            with self.subTest(wrong=wrong):
                out = run(ex, {**receipt, **wrong})
                self.assertIn(cite, out["reportNotChecked"])
                self.assertFalse(out["findings"]["history"]["cases"][0]["treatmentChecked"])
                self.assertEqual(out["counts"]["history"]["treatmentFlags"], 0)
        for date in ("2024", "2023-02-29", "02/03/2024"):
            with self.subTest(date=date):
                out = run(dict(ex, dateFiled=date), dict(receipt, originDate=date))
                self.assertFalse(out["historyPrompt"])
                self.assertIn(cite, out["reportNotChecked"])


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    unittest.main()

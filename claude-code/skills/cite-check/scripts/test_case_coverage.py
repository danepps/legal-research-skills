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

    def test_parallel_volume_is_not_a_pin(self):
        for kind, text, pin in (
                ("case", "Brown v. Board, 347 U.S. 483, 74 S. Ct. 686 (1954)", ""),
                ("case", "Brown v. Board, 347 U.S. 483, 74 S. Ct. 686, 98 L. Ed. 873 (1954)", ""),
                ("case", "Brown v. Board, 347 U.S. 483, 495, 74 S. Ct. 686, 692 (1954)", "495"),
                ("case", "Brown v. Board, 347 U.S. 483, 74 S. Ct. 686, 692 (1954)", "692"),
                ("case", "Doe v. Roe, 55 Mass. 10, 120 N.E.2d 30 (1954)", ""),
                ("case", "Doe v. Roe, 10 Ill. 2d 5, 7–8, 120 N.E.2d 30 (1954)", "7–8"),
                ("case", "Doe v. Roe, 601 U.S. 5, 144 S. Ct. ___ (2024)", ""),
                ("case", "Doe v. Roe, 347 U.S. 483, 2020 WL 1234567 (2020)", ""),
                ("case-short", "Brown, 347 U.S. at 495, 74 S. Ct. at 692", "495"),
                ("id", "Id. at 495, 74 S. Ct. at 692", "495"),
                # ordinary pincites are read as before
                ("case", "Brown v. Board, 347 U.S. 483, 495, 497–98 & n.11 (1954)", "495, 497–98 & n.11"),
                ("case", "A v. B, 4 Wheat. (17 U.S.) 316, 431 (1819)", "431")):
            with self.subTest(text=text):
                self.assertEqual(ledger.locate(text, kind), pin)
        inv = {"footnotes": {"1": {"text": "Brown v. Board, 347 U.S. 483, 74 S. Ct. 686 (1954)."}}}
        self.assertEqual([r["pin"] for r in ledger.compact(ledger.build_ledger(inv))], ["", ""])

    def workflow(self, **kwargs):
        if not shutil.which("node"):
            self.skipTest("workflow needs Node")
        args = dict(extractPath=self.path.as_posix(), footnoteCount=6, unitCount=0,
                    caseCites=self.data["unique_case_cites"], ledger=self.rows, secondaryCites=[],
                    history=True, support=False, zotero=False, **kwargs)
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
            self.rows[2]["case"]: {"clusterId": 12345},
            self.rows[6]["case"]: None,
            "77 Mass. 10": {"caseName": "Different v. Caption", "dateFiled": "1858"},
        }})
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


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    unittest.main()

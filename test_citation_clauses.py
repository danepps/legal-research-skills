"""Follow identical notes through both extractors, the support hints and Claude's workflow."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
CLAUDE = ROOT / "claude-code/skills/cite-check/scripts"
CODEX = ROOT / "codex/cite-check/scripts"
sys.path.insert(0, str(CLAUDE))
from utf8_stdio import use_utf8
import citation_ledger
import prepare_support_units

NOTES = [
    "Jane Smith, Tides, 10 Yale L.J. 26 (2004).",
    "Mara Vale, Winds, 10 Yale L.J. 30 (2004).",
    "Jane Smith, Rivers, 10 Yale L.J. 44 (2004).",
    "Smith, *supra* notes 1–3.",
    "[Smith](https://a.example/a_(b_(c))), _supra_ note 1, 123.",
    "Alpha v. Beta, 1 U.S. 2 (2000). *See* Gamma v. Delta, 2 U.S. 3 (2001).",
    "*Compare* A, 3 U.S. 4, 5 (2000) (agreeing with B), *with* B, 4 U.S. 5, 6 (2001).",
    "See Doe v. Roe, 601 U.S. ___ (2024) (citing X v. Y, 77 Mass. 10 (1858)).",
    "Smith, supra notes 3–1.",
    "See Alpha, 1 U.S. 2 (2000) (noting “x; y. See z”). See Alpha, 1 U.S. 2 (2000).",
]


def run(*args):
    return subprocess.run(args, encoding="utf-8", capture_output=True, check=True).stdout


class ClauseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        draft = Path(tmp.name) / "draft.md"
        body = " ".join(f"Text.[^{n}]" for n in range(1, len(NOTES) + 1))
        draft.write_bytes((body + "\n\n" + "\n".join(f"[^{i}]: {s}" for i, s in enumerate(NOTES, 1))).encode())
        cls.ex = draft.with_suffix(".json")
        codex_ex = draft.with_suffix(".codex.json")
        run(sys.executable, CLAUDE / "extract_cites.py", draft, cls.ex)
        run(sys.executable, CODEX / "extract_cites.py", draft, "--output", codex_ex)
        cls.claude = json.loads(cls.ex.read_text(encoding="utf-8"))
        cls.codex = json.loads(codex_ex.read_text(encoding="utf-8"))
        cls.ledger = citation_ledger.build_ledger(cls.claude)
        cls.units = prepare_support_units.build_units(cls.claude)
        cls.hints = [json.loads(s) for s in run(sys.executable, CODEX / "support_screen.py", codex_ex).splitlines()]

    def test_each_supra_target_is_checked(self):
        for data in (self.claude, self.codex):
            self.assertEqual([(r["notes"], r["status"]) for r in data["supra_refs"]],
                             [([1, 2, 3], "broken"), ([1], "right"), ([], "unread")])
            issue, = data["supra_problem_candidates"]
            self.assertEqual(issue.get("target_note", issue.get("supra_note")), 2)
            note = data["footnotes"]["4"] if data is self.claude else data["footnotes"][3]
            self.assertEqual([s["note"] for s in note["supra"]], [1, 2, 3])
        for rows in (self.hints, self.ledger["instances"]):
            self.assertEqual(rows[3]["xref_notes"], [1, 2, 3])
            self.assertEqual(rows[4]["xref_notes"], [1])
            self.assertEqual(rows[4]["rendered"], "Smith, supra note 1, 123.")
            self.assertEqual(rows[4]["pincite"], "123")
        self.assertEqual(self.ledger["instances"][3]["xref_status"], "unresolved")
        self.assertIsNone(self.ledger["instances"][3].get("xref_final"))
        self.assertFalse(any(u["note"] in {4, 9} for u in self.units))
        self.assertEqual([u["pincite"] for u in self.units if u["note"] == 5], ["123"])

    def test_two_works_in_one_note_require_disambiguation(self):
        note = NOTES[0].rstrip(".") + "; " + NOTES[2]
        data = {"footnotes": {"1": {"text": note}, "2": {"text": "Smith, supra note 1."},
                              "3": {"text": "Smith, Rivers, supra note 1."}}}
        first, second, ambiguous, specific = citation_ledger.build_ledger(data)["instances"]
        self.assertNotEqual(first["key"], second["key"])
        self.assertEqual(ambiguous["xref_status"], "unresolved")
        self.assertIsNone(ambiguous["xref_target"])
        self.assertIsNone(ambiguous.get("xref_name_final"))
        self.assertEqual(specific["xref_target"], second["i"])

    def test_verbatim_clauses_and_support(self):
        for rows in (self.hints, [x for x in self.ledger["instances"] if not x.get("nested")]):
            by_note = {}
            for row in rows:
                n = row.get("footnote_number", row.get("note"))
                raw = row.get("draft_citation_text", row.get("text"))
                self.assertEqual(NOTES[n-1][row["start"]:row["end"]], raw)
                by_note.setdefault(n, []).append(row)
            self.assertEqual([r["signal"] for r in by_note[6]], ["", "see"])
            self.assertEqual([r["signal"] for r in by_note[7]], ["compare", "compare with"])
            self.assertTrue(by_note[7][1]["rendered"].startswith("with B,"))
            self.assertIn("601 U.S. ___", by_note[8][0]["rendered"])
            self.assertEqual(len(by_note[10]), 2)
        self.assertEqual([u["case_cite"] for u in self.units if u["note"] in {6, 8}],
                         ["1 U.S. 2", "2 U.S. 3", "601 U.S. ___"])
        self.assertEqual([u["pincite"] for u in self.units if u["note"] == 7], ["5", "6"])

    @unittest.skipUnless(shutil.which("node"), "workflow needs Node")
    def test_workflow_does_not_inherit_first_target(self):
        args = dict(skillsDir=CLAUDE.parents[1].as_posix(), extractPath=self.ex.as_posix(), draftName="draft.md",
                    footnoteCount=len(NOTES), unitCount=0, unitNotes=[], caseCites=self.claude["unique_case_cites"],
                    supraProblems=self.claude["supra_problem_candidates"], supraRefs=self.claude["supra_refs"],
                    ledger=citation_ledger.compact(self.ledger), secondaryCites=self.ledger["secondary_cites"],
                    history=False, support=True, supportScope="all", zotero=False,
                    supportUnits=prepare_support_units.compact(self.units))
        path = self.ex.with_name("args.json")
        path.write_bytes(json.dumps(args).encode())
        out = json.loads(run("node", CLAUDE / "workflow_harness.mjs",
                             CLAUDE.parent / "cite-check.workflow.js", path, "baseline").splitlines()[-1])
        self.assertEqual([v for k, v in out["ledger"].items() if k.startswith("4:")], ["unresolved-xref"])
        # The harness's placeholder captions trigger separate metadata findings.
        # Check the support judgments by unit ID, independently of those findings.
        verdicts = {row["id"]: row["verdict"] for row in out["findings"]}
        self.assertEqual([verdicts[u["id"]] for u in self.units if u["note"] == 6],
                         ["supported", "supported"])


if __name__ == "__main__":
    use_utf8()
    unittest.main()

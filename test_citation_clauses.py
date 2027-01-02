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


class PairedDraft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        draft = Path(tmp.name) / "draft.md"
        body = " ".join(f"Text.[^{n}]" for n in range(1, len(cls.notes) + 1))
        draft.write_bytes((body + "\n\n" + "\n".join(f"[^{i}]: {s}" for i, s in enumerate(cls.notes, 1))).encode())
        cls.ex = draft.with_suffix(".json")
        codex_ex = draft.with_suffix(".codex.json")
        run(sys.executable, CLAUDE / "extract_cites.py", draft, cls.ex)
        run(sys.executable, CODEX / "extract_cites.py", draft, "--output", codex_ex)
        cls.claude = json.loads(cls.ex.read_text(encoding="utf-8"))
        cls.codex = json.loads(codex_ex.read_text(encoding="utf-8"))
        cls.ledger = citation_ledger.build_ledger(cls.claude)
        cls.units = prepare_support_units.build_units(cls.claude)
        cls.hints = [json.loads(s) for s in run(sys.executable, CODEX / "support_screen.py", codex_ex).splitlines()]

    def workflow(self, scope):
        args = dict(skillsDir=CLAUDE.parents[1].as_posix(), extractPath=self.ex.as_posix(), draftName="draft.md",
                    footnoteCount=len(self.notes), unitCount=0, unitNotes=[], caseCites=self.claude["unique_case_cites"],
                    supraProblems=self.claude["supra_problem_candidates"], supraRefs=self.claude["supra_refs"],
                    ledger=citation_ledger.compact(self.ledger), secondaryCites=self.ledger["secondary_cites"],
                    history=False, support=True, supportScope=scope, zotero=False,
                    supportUnits=prepare_support_units.compact(self.units))
        path = self.ex.with_name("args.json")
        path.write_bytes(json.dumps(args).encode())
        return json.loads(run("node", CLAUDE / "workflow_harness.mjs",
                              CLAUDE.parent / "cite-check.workflow.js", path, "baseline").splitlines()[-1])


class ClauseTests(PairedDraft):
    notes = NOTES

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
        out = self.workflow("all")
        self.assertEqual([v for k, v in out["ledger"].items() if k.startswith("4:")], ["unresolved-xref"])
        # The harness's placeholder captions trigger separate metadata findings.
        # Check the support judgments by unit ID, independently of those findings.
        verdicts = {row["id"]: row["verdict"] for row in out["findings"]}
        self.assertEqual([verdicts[u["id"]] for u in self.units if u["note"] == 6],
                         ["supported", "supported"])


class ParallelReporterTests(PairedDraft):
    # Both extractors read the same draft, including short forms and two controls.
    examples = [
        ("Brown v. Board, 347 U.S. 483, 74 S. Ct. 686 (1954)", ""),
        ("Brown v. Board, 347 U.S. 483, 74 S. Ct. 686, 98 L. Ed. 873 (1954)", ""),
        ("Brown v. Board, 347 U.S. 483, 495, 74 S. Ct. 686, 692 (1954)", "495"),
        ("Brown v. Board, 347 U.S. 483, 74 S. Ct. 686, 692 (1954)", "692"),
        ("Doe v. Roe, 55 Mass. 10, 120 N.E.2d 30 (1954)", ""),
        ("Doe v. Roe, 10 Ill. 2d 5, 7–8, 120 N.E.2d 30 (1954)", "7–8"),
        ("Doe v. Roe, 601 U.S. 5, 144 S. Ct. ___ (2024)", ""),
        ("Doe v. Roe, 347 U.S. 483, 2020 WL 1234567 (2020)", ""),
        ("Brown, 347 U.S. at 495, 74 S. Ct. at 692", "495"),
        ("Id. at 495, 74 S. Ct. at 692", "495"),
        ("Brown v. Board, 347 U.S. 483, 495, 497–98 & n.11 (1954)", "495, 497–98 & n.11"),
        ("A v. B, 4 Wheat. (17 U.S.) 316, 431 (1819)", "431"),
        ("347 U.S. 483, 495, 74 S. Ct. at 692", "495"),
        ("Doe v. Roe, 123 F.3d 321 (1998)", ""),  # antecedent for the following short form
        ("Doe, 123 F.3d at 334, 74 S. Ct. at 692", "334"),
        ("347 U.S. 483, 74 S.Ct.686", ""),
        ("Id., aff’d, 535 U.S. 123, 129 (2002)", ""),
        ("See id., aff’d, 535 U.S. at 129", ""),
        ("347 U.S. 483, 495, 74 S. Ct. at *692", "495"),
        ("347 U.S. 483, 74 S. Ct., at 692", "692"),
        ("347 U.S. 483, 74 S. Ct. 686 at 692", "692"),
    ]
    notes = [text + "." for text, _ in examples]

    def test_parallel_volumes_are_not_pincites(self):
        compact = citation_ledger.compact(self.ledger)
        self.assertEqual([r["footnote_number"] for r in self.hints], list(range(1, len(self.notes) + 1)))
        for n, (text, pin) in enumerate(self.examples, 1):
            with self.subTest(host="Claude", text=text):
                rows = [r for r in compact if r["n"] == n]
                self.assertEqual([r["pin"] for r in rows], [pin] + [""] * (len(rows) - 1))
            with self.subTest(host="Codex", text=text):
                self.assertEqual(self.hints[n - 1]["pincite"], pin)
        self.assertEqual([r["case"] for r in compact if r["n"] == 1], ["347 U.S. 483", "74 S. Ct. 686"])
        self.assertEqual([h["pincite_citation"] for h in self.hints[-2:]], ["74 S. Ct.", "74 S. Ct. 686"])

    def test_unpinned_parallel_skips_pincited_support(self):
        # Use the first four Brown variants as reviewed Codex units. Keep
        # the screen's actual pin, including an empty one, through preparation.
        folder = self.ex.parent
        (folder / "extraction.json").write_bytes(json.dumps(self.codex).encode())
        manifest = {"support_pass": {"enabled": True, "scope": "pincited"}}
        (folder / "run-manifest.json").write_bytes(json.dumps(manifest).encode())
        reviewed = [dict(h, unit_id=h["screen_id"], source_type="case", source_id="Brown")
                    for h in self.hints[:4]]
        (folder / "citation-units.jsonl").write_bytes("".join(json.dumps(u) + "\n" for u in reviewed).encode())
        (folder / "quote-checks.jsonl").write_bytes(b"")
        run(sys.executable, CODEX / "prepare_support_units.py", folder)
        codex = [json.loads(line) for line in (folder / "support-units.jsonl").read_text(encoding="utf-8").splitlines()]
        for units in (codex, [u for u in self.units if u["note"] <= 4]):
            self.assertEqual([(u["scope"], u["pincite"]) for u in units],
                             [("whole-work", ""), ("whole-work", ""), ("pincited", "495"), ("pincited", "692")])
            self.assertEqual(units[3]["pincite_citation"], "74 S. Ct. 686")
        self.assertEqual([u["footnote_number"] for u in codex if u.get("unread_reason") == "out_of_scope"], [1, 2])

    @unittest.skipUnless(shutil.which("node"), "workflow needs Node")
    def test_workflow_reads_only_genuine_pins(self):
        out = self.workflow("pincited")
        checked = {r["id"] for r in out["findings"]}
        self.assertCountEqual([u["note"] for u in self.units if u["id"] in checked],
                              [n for n, (_, pin) in enumerate(self.examples, 1) if pin])


class ShortTitleTests(PairedDraft):
    bill = "Akhil Reed Amar, The Bill of Rights as a Constitution, 100 Yale L.J. 1131 (1991)"
    sovereignty = "Akhil Reed Amar, Of Sovereignty and Federalism, 96 Yale L.J. 1425 (1987)"
    notes = [
        bill + ".",
        bill + " [hereinafter Amar, Bill of Rights]; " + sovereignty + " [hereinafter Amar, Sovereignty and Federalism].",
        "See supra notes 1–2 and accompanying text.",
        "Amar, Bill of Rights, supra note 2, at 1140.",
        "Amar, Sovereignty and Federalism, supra note 2, at 1430.",
        "See Amar, *Bill of Rights*, *supra* note 1, at 1139.",
        "Amar, supra note 2.",
        "Amar, supra notes 1–2.",
        "See *supra* note 1, at 1150.",
        "See *supra* text accompanying notes 1–2.",
        "Amar, Another Work, 11 Yale L.J. 1 (1901); Smith, The Bill of Rights, 10 Yale L.J. 34 (1900).",
        "Amar, Bill of Rights, supra note 11.",
        bill + "; Akhil Reed Amar, The Bill of Rights Revisited, 101 Yale L.J. 101 (1992).",
        "Amar, Bill of Rights, supra note 13.",
    ]

    def test_author_and_title_refer_to_one_work(self):
        for extraction in (self.claude, self.codex):
            refs = {r["footnote"]: r for r in extraction["supra_refs"]}
            for n, title in [(4, "Bill of Rights"), (5, "Sovereignty and Federalism"), (6, "Bill of Rights")]:
                self.assertEqual(refs[n]["name"], f"Amar, {title}")
                self.assertEqual(refs[n]["status"], "right")
            self.assertEqual(refs[12]["status"], "broken")
            for n in (7, 14):
                self.assertEqual(refs[n]["status"], "ambiguous")
            self.assertEqual(len(extraction["supra_problem_candidates"]), 1)
        units = {u["note"]: u for u in self.units}
        for n, title, start, pin in [(4, "Bill of Rights", self.bill, "1140"),
                                     (5, "Sovereignty and Federalism", self.sovereignty, "1430"),
                                     (6, "Bill of Rights", self.bill, "1139")]:
            hint = next(h for h in self.hints if h["footnote_number"] == n)
            self.assertEqual(hint["xref_name"], f"Amar, {title}")
            self.assertTrue(units[n]["source"].startswith(start))
            self.assertEqual(units[n]["pincite"], pin)
            self.assertEqual(hint["pincite"], pin)

    def test_navigation_and_ambiguous_sources_are_not_verified(self):
        citation_ledger.assign_dispositions(self.ledger)
        ledger = {x["note"]: x for x in self.ledger["instances"]}
        hints = {h["footnote_number"]: h for h in self.hints}
        for n in (3, 10):
            self.assertEqual(hints[n]["kind_hint"], "internal")
            self.assertEqual(ledger[n]["disposition"], "internal-ref")
        for n in (7, 8, 12, 14):
            self.assertEqual(hints[n]["kind_hint"], "supra")
            self.assertEqual(ledger[n]["disposition"], "unresolved-xref")
            self.assertIsNone(ledger[n]["xref_target"])
            self.assertIsNone(ledger[n].get("xref_name_final"))
        self.assertEqual(ledger[9]["xref_status"], "resolved")
        self.assertEqual(hints[9]["kind_hint"], "supra")
        self.assertFalse({3, 7, 8, 10, 12, 14}.intersection(u["note"] for u in self.units))


class SupraAuthorTests(PairedDraft):
    canons = "Cass R. Sunstein, Nondelegation Canons, 67 U. Chi. L. Rev. 315 (2000)."
    other = "Cass R. Sunstein, Testing the Delegation Canons in Context, 10 Example L.J. 10 (2001)."
    hart = "Henry M. Hart, Jr. & Albert M. Sacks, The Legal Process 100 (1994)."
    notes = [
        canons.rstrip(".") + "; " + other,
        "Sunstein, Delegation Canons, supra note 1, at 27.",
        hart,
        "Hart, Jr. & Sacks, supra note 3, at 150.",
        "Sunstein, Canons, supra note 1, at 330.",
        "Hart & Sacks, supra note 3, at 151.",
        canons,
        "Sunstein, Canons, supra note 7, at 330.",
        "Hart, Jr. & Sacks, supra note 3, at 152 (“This synthetic quotation tests retrieval of the cited source note.”).",
    ]

    def test_undeclared_title_and_author_suffix(self):
        ledger = {x["note"]: x for x in self.ledger["instances"]}
        hints = {x["footnote_number"]: x for x in self.hints}
        units = {u["note"]: u for u in self.units}
        for note, target, source, pin in [(2, 1, self.other, "27"), (4, 3, self.hart, "150"),
                                          (6, 3, self.hart, "151"), (8, 7, self.canons, "330")]:
            with self.subTest(note=note):
                for extraction in (self.claude, self.codex):
                    ref, = [r for r in extraction["supra_refs"] if r["footnote"] == note]
                    self.assertEqual((ref["notes"], ref["status"]), ([target], "right"))
                self.assertEqual(ledger[note]["xref_status"], "resolved")
                resolved = self.ledger["instances"][ledger[note]["xref_target"]]
                self.assertEqual((resolved["note"], resolved["text"]), (target, source))
                self.assertEqual((units[note]["source"], units[note]["pincite"]), (source, pin))
                self.assertEqual((hints[note]["xref_notes"], hints[note]["pincite"]), ([target], pin))

    def test_short_title_shared_by_two_works_stays_ambiguous(self):
        for extraction in (self.claude, self.codex):
            ref, = [r for r in extraction["supra_refs"] if r["footnote"] == 5]
            self.assertEqual(ref["status"], "ambiguous")
            self.assertEqual(extraction["supra_problem_candidates"], [])
        ambiguous, = [x for x in self.ledger["instances"] if x["note"] == 5]
        self.assertEqual(ambiguous["xref_status"], "unresolved")
        self.assertIsNone(ambiguous["xref_target"])
        self.assertIsNone(ambiguous.get("xref_name_final"))
        self.assertFalse(any(u["note"] == 5 for u in self.units))

    def test_quoted_supra_carries_the_distant_target(self):
        claude, = json.loads(run(sys.executable, CLAUDE / "prepare_units.py", self.ex))["units"]
        codex = json.loads(run(sys.executable, CODEX / "prepare_units.py", self.ex.with_suffix(".codex.json")))
        for unit in (claude, codex):
            self.assertEqual(unit["supra_targets"]["3"], self.hart)
        quoted, = [x for x in self.ledger["instances"] if x["note"] == 9]
        self.assertTrue(quoted["quoted"])
        self.assertEqual(quoted["xref_status"], "resolved")
        self.assertEqual(self.ledger["instances"][quoted["xref_target"]]["text"], self.hart)


class TitleBoundaryTests(PairedDraft):
    sanctions = "Jane Smith, Sanctions Under Rule 37, 55 Example L.J. 100 (2020) [hereinafter Smith, Rule 37]."
    nested = "Jane Smith, Statutory Canons, 12 Yale L.J. 10 (2025)"
    outer = "Jane Doe, An Article, 10 Yale L.J. 10 (2024)"
    notes = [
        sanctions,
        "Smith, Rule 11, supra note 1, at 134.",
        "Id. at 135.",
        "Smith, Rule 37, supra note 1, at 134.",
        outer + " (for more, see " + nested + ").",
        "Smith, Canons, supra note 5, at 34.",
        "Id. at 35.",
        outer + " (discussing a related question; see " + nested + ").",
        "Smith, Canons, supra note 8, at 36.",
        outer + " (discussing a related question. See " + nested + ").",
        "Smith, Canons, supra note 10, at 37.",
        outer + ", see also " + nested + ".",
        "Smith, Canons, supra note 12, at 38.",
        "Jane Smith, Reading Canons, 10 Yale L.J. 10 (2024), see also " + nested + ".",
        "Smith, Canons, supra note 14, at 39.",
    ]

    def test_numbers_and_nested_citations_cannot_supply_a_match(self):
        for extraction in (self.claude, self.codex):
            refs = {r["footnote"]: r["status"] for r in extraction["supra_refs"]}
            self.assertEqual(refs, {2: "title-unconfirmed", 4: "right", 6: "broken", 9: "broken",
                                    11: "broken", 13: "right", 15: "ambiguous"})
        ledger = {x["note"]: x for x in self.ledger["instances"]}
        units = {u["note"]: u for u in self.units}
        for n in (2, 3, 6, 7, 9, 11, 15):
            self.assertIsNone(ledger[n].get("xref_final"))
            self.assertIsNone(ledger[n].get("xref_name_final"))
            self.assertNotIn(n, units)
        self.assertEqual(units[4]["source"], self.sanctions)
        self.assertIn(self.nested, units[13]["source"])
        self.assertNotIn(self.outer, units[13]["source"])


class UnconfirmedTitleTests(PairedDraft):
    notes = [
        "Cass R. Sunstein, The Cost of Rights, 99 Example L.J. 12 (2002).",
        "Cass R. Sunstein, Nondelegation Canons, 67 U. Chi. L. Rev. 315 (2000) (discussing Cost of Rights).",
        "Sunstein, Cost of Rights, supra note 2, at 330.",
        "Id. at 331.",
    ]

    def test_unknown_title_never_borrows_another_note(self):
        for extraction in (self.claude, self.codex):
            ref, = extraction["supra_refs"]
            self.assertEqual(ref["status"], "title-unconfirmed")
            self.assertEqual(extraction["supra_problem_candidates"], [])
        citation_ledger.assign_dispositions(self.ledger)
        by_note = {x["note"]: x for x in self.ledger["instances"]}
        self.assertIn("short title", by_note[3]["reason"])
        self.assertNotIn("renumber", by_note[3]["reason"])
        for n in (3, 4):
            self.assertEqual(by_note[n]["disposition"], "unresolved-xref")
            self.assertIsNone(by_note[n].get("xref_name_final"))
            self.assertFalse(any(u["note"] == n for u in self.units))


if __name__ == "__main__":
    use_utf8()
    unittest.main()

"""Behavioral and paired CLI checks for record support and its limits."""

import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "codex/internal-proofread/scripts"), str(ROOT)]
import record_review as review
from test_xref_cli import COVER, FIRST, SECOND, PDF_READER, PROVIDERS, document, pdf, ref, sheet
from utf8_stdio import use_utf8


CITED = "The clerk saw the packet eighteen minutes after the server received it."
UNCITED = "The server received the packet at 4:48 p.m."
DRAFT = f"Statement of facts\n\n{CITED} JA 100–01.\n\n{UNCITED}"
RANGE = dict(first=100, last=101, pdf=2)


def proof(at, text):
    return dict(doc="D1", at=at, text=text, type="exhibit", speaker="Intake log")


class RecordReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / "review § 1"
        self.work.mkdir()
        self.draft = self.root / "Ferry’s draft.md"
        self.draft.write_bytes(DRAFT.encode("utf-8"))
        self.volume = self.root / "Joint appendix.pdf"
        self.volume.write_bytes(pdf(COVER, sheet(FIRST, "JA 100"), sheet(SECOND, "JA 101")))
        self.inputs = dict(draft=self.draft.as_posix(), D1=self.volume.as_posix())
        self.volumes = dict(D1=dict(label="JA", ranges=[RANGE]))
        self.docs = dict(draft=document("Opening", "draft", "B1", "B3"),
                         D1=document("JA", "appendix", "P1.1", "P3.2"))
        self.context = [{"from": "B1", "through": "B1", "status": "context", "reason": "Heading only."}]
        self.first = proof("P2.1", FIRST)
        self.second = dict(proof("P3.1", SECOND), speaker="Queue log")
        self.cited = dict(id="R1", assertion=ref("B2", CITED), pins=[dict(id="C1", doc="D1")],
                          status="supported", evidence=[self.first, self.second], context=[],
                          assessment="Both logged events support the interval.", action="Keep both pages.")
        self.uncited = dict(id="R2", assertion=ref("B3", UNCITED), pins=[], status="supported",
                            evidence=[self.first], context=[self.second],
                            assessment="The intake log gives this time.", action="Add a cite to JA 100.")

    def save(self, name, data):
        (self.work / name).write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8-sig"))

    def load(self, name):
        return json.loads((self.work / name).read_bytes())

    def configure(self):
        self.save("inputs.json", self.inputs)
        self.save("volumes.json", self.volumes)

    def prepare(self):
        self.configure()
        req = review.run("prepare", self.work)
        self.packet = req["packet"]
        self.assertEqual(req["candidates"], 1)

    def assessment(self, *claims, **changes):
        return dict(packet=self.packet, documents=self.docs, claims=list(claims or (self.cited, self.uncited)),
                    context=self.context, dismissed=[]) | changes

    def check(self, *claims, **changes):
        self.save("review.json", self.assessment(*claims, **changes))
        return review.run("check", self.work)

    def test_required_volumes_and_exact_roles(self):
        for invalid in ({}, {"D2": self.volumes["D1"]}, {"D1": dict(label="", ranges=[])},
                        {"D1": dict(label="JA", ranges=[dict(RANGE, pdf=False)])}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.save("inputs.json", self.inputs)
                self.save("volumes.json", invalid)
                review.run("prepare", self.work)

    def test_nonpaginated_record_cannot_disprove_the_draft(self):
        text = self.root / "Extract.txt"
        text.write_bytes(FIRST.encode("utf-8"))
        self.inputs["D1"] = text.as_posix()
        self.volumes["D1"]["ranges"] = []
        self.docs["D1"] = document("JA", "appendix", "B1", "B1")
        self.prepare()
        cited = dict(self.cited, status="unverified", evidence=[])
        uncited = dict(self.uncited, status="unverified", evidence=[], context=[])
        self.assertTrue(self.check(cited, uncited)["limited"])
        for status in ("contradicted", "unsupported", "supported", "qualified"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.check(dict(cited, status=status, evidence=[proof("B1", FIRST)]), uncited)

    @PDF_READER
    def test_approved_map_must_match_visible_unique_labels(self):
        for i, ranges in enumerate(([dict(RANGE, pdf=1)], [RANGE, RANGE], [dict(RANGE, last=102)], [RANGE])):
            self.work = self.root / f"attempt {i}"
            self.work.mkdir()
            self.volumes["D1"]["ranges"] = ranges
            if i == 3:
                self.volume.write_bytes(pdf(COVER, sheet(FIRST, "JA 100"), sheet(SECOND, "JA 100")))
            with self.subTest(i=i), self.assertRaises(ValueError):
                self.prepare()

    @PDF_READER
    def test_volume_label_and_document_identity(self):
        self.prepare()
        self.check()
        for new in (dict(label="Exhibit"), dict(role="brief")):
            with self.subTest(new=new), self.assertRaises(ValueError):
                self.check(documents=dict(self.docs, D1=self.docs["D1"] | new))
        for edit in (dict(doc="draft"), dict(doc="D2"), dict(speaker=" "), dict(type="concession"),
                     dict(at="P3.1"), dict(text="The intake server received nothing."), dict(text="receiv"),
                     dict(at="P2.2", text="JA 100")):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.check(dict(self.cited, evidence=[self.first | edit, self.second]), self.uncited)

    @PDF_READER
    def test_labels_and_repeated_pins_are_not_claims_or_proof(self):
        self.prepare()
        self.check()
        candidate = dict(id="C1", doc="D1")
        manual = dict(call=ref("B2", "JA 100–01"), doc="D1", pin="100–01")
        for changes in (dict(assertion=ref("B2", "JA 100–01")), dict(assertion=ref("B2", "100")),
                        dict(assertion=ref("B2", "JA 100")), dict(assertion=ref("B2", "JA")),
                        dict(assertion=ref("B2", "JA 100–01.")),
                        dict(evidence=[proof("P2.2", "JA"), self.second]),
                        dict(pins=[candidate, candidate]), dict(pins=[candidate, manual])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(self.cited | changes, self.uncited)

    @PDF_READER
    def test_cited_and_uncited_evidence_are_not_interchangeable(self):
        self.prepare()
        self.assertFalse(self.check()["limited"])
        for edit in (dict(evidence=[self.first]), dict(evidence=[self.first], context=[self.second]),
                     dict(evidence=[]), dict(context=[self.first]),
                     dict(assertion=ref("B2", "The clerk saw the packet immediately.")),
                     dict(assertion=ref("B2", "packe")), dict(pins=[]), dict(pins=[dict(id="C2", doc="D1")])):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.check(self.cited | edit, self.uncited)
        for edit in (dict(status="unsupported"), dict(context=[self.first]), dict(evidence=[])):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.check(self.cited, self.uncited | edit)
        for status in ("unsupported", "qualified", "contradicted"):
            self.check(dict(self.cited, status=status), self.uncited)

    @PDF_READER
    def test_unknown_volume_or_missing_endpoint_requires_unverified(self):
        self.volumes["D1"]["ranges"] = [dict(RANGE, last=100)]
        self.prepare()
        uncited = dict(self.uncited, context=[])
        for volume in ("D1", None):
            row = dict(self.cited, pins=[dict(id="C1", doc=volume)], status="unverified", evidence=[])
            self.assertTrue(self.check(row, uncited)["limited"])
            for status in ("unsupported", "contradicted", "supported"):
                with self.subTest(volume=volume, status=status), self.assertRaises(ValueError):
                    self.check(dict(row, status=status, evidence=[self.first]), uncited)
        with self.assertRaises(ValueError):
            self.check(dict(row, context=[self.second]), uncited)

    @PDF_READER
    def test_context_coverage_and_unassigned_pins(self):
        self.prepare()
        self.check()
        for changes in (dict(context=[]), dict(context=[*self.context, *self.context]),
                        dict(context=[dict(self.context[0], through="B2")]),
                        dict(context=[dict(self.context[0], reason="")]),
                        dict(dismissed=[dict(id="C1", reason="Already checked.")]),
                        dict(packet="stale")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(**changes)
        with self.assertRaises(ValueError):
            self.check(self.cited)
        with self.assertRaises(ValueError):
            self.check(self.cited, self.uncited, dict(self.uncited, id="R3"))
        self.docs["D1"]["scope"] = [{"from": "P1.1", "through": "P3.1", "status": "read"},
                                    {"from": "P3.2", "through": "P3.2", "status": "skip", "reason": "Omitted."}]
        with self.assertRaises(ValueError):
            self.check(self.cited, dict(self.uncited, context=[]))
        with self.assertRaises(ValueError):
            self.check(dict(self.cited, status="unverified", evidence=[]), self.uncited)

    @PDF_READER
    def test_manual_pin_cannot_shorten_a_range(self):
        self.draft.write_bytes(DRAFT.replace("JA 100–01", "Log 100–01").encode("utf-8"))
        self.configure()
        self.packet = review.run("prepare", self.work)["packet"]
        pin = dict(call=ref("B2", "Log 100–01"), doc="D1", pin="100–01")
        self.check(dict(self.cited, pins=[pin]), self.uncited)
        with self.assertRaises(ValueError):
            self.check(dict(self.cited, pins=[dict(pin, pin="100")], evidence=[self.first]), self.uncited)

        with self.assertRaisesRegex(ValueError, "complete page locator"):
            short = dict(pin, call=ref("B2", "Log 100"), pin="100")
            self.check(dict(self.cited, pins=[short], evidence=[self.first]), self.uncited)

    @PDF_READER
    def test_record_cannot_verify_a_single_endpoint_by_dismissing_the_candidate(self):
        dismissed = [dict(id="C1", reason="Supplying the exact locator by hand.")]
        for i, pin in enumerate(("100; 101", "100; 101 through 102", "100; 101 and 102", "100 through 101")):
            with self.subTest(pin=pin):
                self.work = self.root / f"Review {i}"
                self.work.mkdir()
                self.draft.write_bytes(DRAFT.replace("100–01", pin).encode("utf-8"))
                self.prepare()
                with self.assertRaises(ValueError):
                    self.check(dict(self.cited, evidence=[self.first]), self.uncited)
                for call, number, proof in (("JA 100", "100", self.first), ("101", "101", self.second)):
                    short = dict(call=ref("B2", call), doc="D1", pin=number)
                    with self.assertRaisesRegex(ValueError, "complete page locator"):
                        self.check(dict(self.cited, pins=[short], evidence=[proof]), self.uncited, dismissed=dismissed)
                if "102" not in pin:
                    full = dict(call=ref("B2", "JA " + pin), doc="D1", pin=pin)
                    self.check(dict(self.cited, pins=[full]), self.uncited, dismissed=dismissed)

    @PDF_READER
    def test_audit_binds_each_assertion_to_current_data(self):
        self.prepare()
        with patch.object(socket.socket, "connect", side_effect=AssertionError("Unexpected network access")):
            request = self.check()
            self.assertCountEqual(request["recheck"], ["R1", "R2"])
            audit = dict(review=request["review"], checks=[dict(id="R1", finding="The two logs show the interval.")])
            self.save("verification.json", audit)
            with self.assertRaises(ValueError):
                review.run("render", self.work)
            self.assertFalse((self.work / "review.html").exists())
            audit["checks"].append(dict(id="R2", finding="Intake appears on the first numbered page."))
            self.save("verification.json", audit)
            self.check(dict(self.cited, action="Check both log entries."), self.uncited)
            with self.assertRaises(ValueError):
                review.run("render", self.work)
            self.check()
            self.assertEqual(review.run("render", self.work), request)
            self.assertEqual(review.run("validate", self.work), request)

    @PDF_READER
    def test_paired_cli_reports_staleness_and_source_integrity(self):
        outputs = []
        for provider in PROVIDERS:
            self.work = self.root / provider.name
            self.work.mkdir()
            helper = provider / "scripts/record_review.py"

            def invoke(action, stale=False):
                proc = subprocess.run([sys.executable, "-I", "-B", str(helper), action, str(self.work)],
                                      capture_output=True, timeout=40, encoding="utf-8")
                if stale:
                    self.assertNotEqual(proc.returncode, 0)
                    self.assertNotIn("Traceback", proc.stderr)
                else:
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    return json.loads(proc.stdout)

            originals = {p: p.read_bytes() for p in (self.draft, self.volume)}
            self.configure()
            self.packet = invoke("prepare")["packet"]
            self.save("review.json", self.assessment())
            request = invoke("check")
            self.save("verification.json", dict(review=request["review"], checks=[
                dict(id="R1", finding="Both pages show the interval."),
                dict(id="R2", finding="The intake time appears on JA 100.")]))
            self.assertEqual(invoke("render"), request)
            self.assertEqual(invoke("validate"), request)
            rows = {r["id"]: r for r in self.load("result.json")["findings"]}
            self.assertEqual(rows["R1"]["call"]["text"], CITED)
            self.assertEqual([e["page"] for e in rows["R1"]["evidence"]], [100, 101])
            self.assertEqual(rows["R1"]["kind"], "cited")
            self.assertEqual(rows["R2"]["kind"], "uncited")
            self.assertEqual(rows["R2"]["correction"][0]["speaker"], "Queue log")
            outputs.append([(self.work / n).read_bytes() for n in ("result.json", "report.md", "review.html")])
            for data in outputs[-1]:
                self.assertIn(CITED.encode("utf-8"), data)
                self.assertIn(UNCITED.encode("utf-8"), data)
                self.assertNotIn(str(self.root).encode("utf-8"), data)
            for path, original in originals.items():
                self.assertEqual(path.read_bytes(), original)
            for path in (*originals, self.work / "record.json", self.work / "D1.snapshot", self.work / "report.md"):
                original = path.read_bytes()
                path.write_bytes(original + b" modified")
                invoke("validate", stale=True)
                path.write_bytes(original)
            self.save("volumes.json", dict(D1=dict(label="Renamed", ranges=[RANGE])))
            invoke("validate", stale=True)
        self.assertEqual(*outputs)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

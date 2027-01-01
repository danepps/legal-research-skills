"""End-to-end cross-reference review with printed pages offset from physical pages."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
PROVIDERS = (ROOT / "codex/internal-proofread", ROOT / "claude-code/skills/proofread")
sys.path[:0] = [str(PROVIDERS[0] / "scripts"), str(ROOT)]
from test_reply_passages import pdf
from utf8_stdio import use_utf8
from xref_review import page_labels


COVER = "The filing dispute between the ferry company and the Board of Commissioners."
QUEUE = "The clerk locked the queue after sending the panel the list of bids."
RECEIPT = "The server had received the complete bid before the filing deadline."
FIRST = "The intake server received the packet of bid files at 4:48 p.m."
SECOND = "The display showed the packet of bid files to the clerk at 5:06 p.m."
PDF_READER = unittest.skipUnless(shutil.which("pdftotext"), "Requires optional PDF reader.")


def sheet(body, footer):
    # pdf() wraps each string inside a PDF text object. Move the second line to the footer.
    return f"{body}) Tj 220 -680 Td ({footer}"


def ref(at, text):
    return dict(at=at, text=text)


def document(label, role, first, last):
    return dict(label=label, role=role, scope=[{"from": first, "through": last, "status": "read"}])


class CrossReferenceCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.current = dict(id="X1", candidate="C1", kind="brief", doc="D1", status="wrong",
                            evidence=[ref("P2.1", QUEUE)], correction=[ref("P3.1", RECEIPT)],
                            assessment="Page one addresses the queue. Page two acknowledges timely receipt.",
                            action="Cite the second printed page.")
        self.span = dict(id="X2", candidate="C2", kind="appendix", doc="D2", status="correct",
                         evidence=[ref("P2.1", FIRST), ref("P3.1", SECOND)], correction=[],
                         assessment="These two entries place eighteen minutes between receipt and display.",
                         action="Keep the printed range.")
        self.docs = dict(draft=document("Reply", "draft", "B1", "B2"),
                         D1=document("Response", "brief", "P1.1", "P3.2"),
                         D2=document("Record", "appendix", "P1.1", "P3.2"))

    def save(self, name, data):
        (self.work / name).write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8-sig"))

    def load(self, name):
        return json.loads((self.work / name).read_bytes())

    def call(self, action, *, reject=False):
        result = subprocess.run([sys.executable, "-I", "-B", str(self.helper), action, str(self.work)],
                                capture_output=True, encoding="utf-8", timeout=40)
        if reject:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def prepare(self, provider=PROVIDERS[0], *, text_only=False, labels=("1", "2"), locator="100–01"):
        self.work = self.root / ("§ " + provider.name)
        self.work.mkdir()
        self.helper = provider / "scripts/xref_review.py"
        draft = self.root / "Counsel’s $1 draft.md"
        draft.write_bytes(("The Board admits timely receipt. Resp. Br. 1.\n\n"
                           f"The two timestamps show an eighteen-minute gap. JA {locator}.").encode("utf-8"))
        answer = self.root / ("Response.txt" if text_only else "Response.pdf")
        record = self.root / ("Record.txt" if text_only else "Record.pdf")
        if text_only:
            answer.write_bytes((QUEUE + "\n\n" + RECEIPT).encode("utf-8"))
            record.write_bytes((FIRST + "\n\n" + SECOND).encode("utf-8"))
            self.docs["D1"] = document("Response", "brief", "B1", "B2")
            self.docs["D2"] = document("Record", "appendix", "B1", "B2")
        else:
            answer.write_bytes(pdf(COVER, sheet(QUEUE, labels[0]), sheet(RECEIPT, labels[1])))
            record.write_bytes(pdf(COVER, sheet(FIRST, "JA 100"), sheet(SECOND, "JA 101")))
        self.sources = {path: path.read_bytes() for path in (draft, answer, record)}
        self.save("inputs.json", dict(draft=draft.as_posix(), D1=answer.as_posix(), D2=record.as_posix()))
        request = self.call("prepare")
        scan = self.load("scan.json")
        self.assertEqual(request["packet"], scan["packet"])
        self.assertEqual([c["pages"] for c in scan["candidates"]], [[1], [] if ";" in locator else [100, 101]])
        self.packet = scan["packet"]
        return scan["printed"]

    def check(self, *, current=None, span=None, docs=None, dismissed=None, reject=False):
        self.save("review.json", dict(packet=self.packet, documents=docs or self.docs,
                  findings=[current or self.current, span or self.span], dismissed=dismissed or []))
        return self.call("check", reject=reject)

    def test_parity(self):
        for name in ("scripts/xref_scan.py", "scripts/xref_review.py", "scripts/xref_html.py"):
            self.assertEqual(*[(p / name).read_bytes() for p in PROVIDERS], name)

    def test_repeated_or_conflicting_boundary_labels(self):
        blocks = [dict(id=f"P{p}.{i}", text=s) for p, lines in enumerate(
            [(COVER,), (QUEUE, "1"), (RECEIPT, "1"), ("2", FIRST, "3"), (SECOND, "JA 104")], 1)
                  for i, s in enumerate(lines, 1)]
        self.assertEqual(page_labels(blocks), {"104": 5})

    @PDF_READER
    def test_both_providers_and_integrity(self):
        outputs = []
        for provider in PROVIDERS:
            with self.subTest(provider=provider.name):
                printed = self.prepare(provider)
                self.assertEqual(printed["D1"], {"1": 2, "2": 3})
                self.assertEqual(printed["D2"], {"100": 2, "101": 3})
                request = self.check()
                self.assertEqual(request["counts"], {"wrong": 1, "correct": 1})
                self.assertCountEqual(request["recheck"], ["X1", "X2"])
                checks = [dict(id="X1", finding="The receipt appears on the second numbered page."),
                          dict(id="X2", finding="Both timestamp entries match the range.")]
                self.save("verification.json", dict(review=request["review"], checks=checks[:1]))
                self.call("render", reject=True)
                self.assertFalse((self.work / "review.html").exists())
                self.save("verification.json", dict(review=request["review"], checks=checks))
                self.assertEqual(self.call("render"), request)
                self.assertEqual(self.call("validate"), request)
                self.call("render", reject=True)
                rows = {r["id"]: r for r in self.load("result.json")["findings"]}
                self.assertEqual(rows["X1"]["evidence"][0]["text"], QUEUE)
                self.assertEqual(rows["X1"]["correction"][0]["text"], RECEIPT)
                self.assertIn("Printed 1", rows["X1"]["evidence"][0]["location"])
                self.assertIn("Printed 2", rows["X1"]["correction"][0]["location"])
                output = [(self.work / name).read_bytes() for name in ("result.json", "report.md", "review.html")]
                outputs.append(output)
                for data in output:
                    self.assertNotIn(str(self.root).encode("utf-8"), data)
                    self.assertIn(QUEUE.encode("utf-8"), data)
                    self.assertIn(RECEIPT.encode("utf-8"), data)
                for path, original in self.sources.items():
                    self.assertEqual(path.read_bytes(), original)
                for path in [*self.sources, self.work / "D1.json", self.work / "D2.snapshot",
                             self.work / "review.html", self.work / "report.md", self.work / "result.json"]:
                    with self.subTest(file=path.name):
                        original = path.read_bytes()
                        path.write_bytes(original + b" modified")
                        self.call("validate", reject=True)
                        path.write_bytes(original)
                self.assertEqual(self.call("validate"), request)
        self.assertEqual(*outputs)

    @PDF_READER
    def test_pins_require_every_cited_page_and_separate_correction(self):
        self.prepare()
        self.check()
        for changes in (dict(pin="2"), dict(evidence=[ref("P1.1", COVER)]),
                        dict(evidence=[ref("P2.2", "1")]), dict(correction=[ref("P1.1", COVER)]),
                        dict(correction=self.current["evidence"]), dict(correction=[ref("P3.2", "2")]),
                        dict(evidence=self.current["correction"], correction=self.current["evidence"]),
                        dict(evidence=self.current["evidence"] + self.current["correction"], correction=[])):
            with self.subTest(changes=changes):
                self.check(current=self.current | changes, reject=True)
        for changes in (dict(pin="100"), dict(pin="101"), dict(evidence=self.span["evidence"][:1]),
                        dict(evidence=self.span["evidence"][1:]), dict(correction=[ref("P2.1", FIRST)])):
            with self.subTest(changes=changes):
                self.check(span=self.span | changes, reject=True)

    @PDF_READER
    def test_semicolon_list_needs_confirmation_and_both_pages(self):
        self.prepare(locator="100; 101")
        self.check(reject=True)
        first = self.span["evidence"][:1]
        self.check(span=dict(self.span, pin="100", evidence=first), reject=True)
        self.check(span=dict(self.span, pin="100; 101", evidence=first), reject=True)
        self.check(span=dict(self.span, pin="100; 101"))
        manual = dict(self.span, pin="100", evidence=first, call=ref("B2", "JA 100"))
        del manual["candidate"]
        dismissed = [dict(id="C2", reason="Supplying the printed pages manually.")]
        self.check(span=manual, dismissed=dismissed, reject=True)
        manual.update(call=ref("B2", "JA 100; 101"), pin="100; 101", evidence=self.span["evidence"])
        self.check(span=manual, dismissed=dismissed)

    @PDF_READER
    def test_duplicate_printed_label_does_not_license_a_guess(self):
        self.assertEqual(self.prepare(labels=("1", "1"))["D1"], {})
        self.check(reject=True)
        self.check(current=dict(self.current, status="unverified", evidence=[], correction=[]))

    def test_unpaginated_material_does_not_verify_or_disprove_a_pin(self):
        self.assertEqual(self.prepare(text_only=True)["D1"], {})
        unknown = dict(self.current, status="unverified", evidence=[], correction=[])
        span = dict(self.span, status="unverified", evidence=[])
        self.assertTrue(self.check(current=unknown, span=span)["limited"])
        self.check(current=dict(self.current, evidence=[ref("B1", QUEUE)], correction=[ref("B2", RECEIPT)]),
                   span=span, reject=True)
        self.check(current=unknown, span=dict(self.span, evidence=[ref("B1", FIRST), ref("B2", SECOND)]),
                   reject=True)
        self.check(current=dict(unknown, status="missing"), span=span, reject=True)

    def test_role_and_label_rejections(self):
        self.prepare(text_only=True)
        unknown = dict(self.current, status="unverified", evidence=[], correction=[])
        span = dict(self.span, status="unverified", evidence=[])
        self.check(current=unknown, span=span)
        no_role = dict(self.docs["D1"])
        del no_role["role"]
        for spec in (no_role, dict(self.docs["D1"], role="draft"),
                     dict(self.docs["D1"], label="  REcord ")):
            with self.subTest(spec=spec):
                self.check(current=unknown, span=span, docs=dict(self.docs, D1=spec), reject=True)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

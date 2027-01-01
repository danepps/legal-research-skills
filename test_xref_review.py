"""Adversarial checks of cross-reference accounting, evidence and review scope."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "codex/internal-proofread/scripts"))
import xref_review as review
from utf8_stdio import use_utf8


DRAFT = ("For proof of delivery, see infra Part II.\n\n"
         "Part II. Delivery\n\n"
         "Notice reached the clerk. The clerk logged the receipt.\n\n"
         "The answering brief acknowledges receipt.\n\n"
         "Compare the delivery discussion with the delivery discussion.\n\n"
         "For the filing deadline, see infra Part IX.")
BRIEF = "We acknowledge that the papers arrived."
APPENDIX = "The clerk signed the delivery receipt."


def cite(at, text, **extra):
    return dict(at=at, text=text, **extra)


def read(first, last):
    return {"from": first, "through": last, "status": "read"}


class CrossReferenceReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.docs = {"draft": dict(label="Reply", role="draft", scope=[read("B1", "B6")])}
        self.delivery = cite("B3", "Notice reached the clerk.")

    def save(self, name, data):
        (self.folder / name).write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def prepare(self, *, external=False, excerpted=False):
        sources = {"draft": DRAFT}
        if external:
            sources.update(D1=BRIEF, D2=APPENDIX)
            self.docs.update(D1=dict(label="Answer", role="brief", scope=[read("B1", "B1")]),
                             D2=dict(label="Record", role="appendix", scope=[read("B1", "B1")]))
        paths = {}
        for role, text in sources.items():
            path = self.folder / (role + ".txt")
            path.write_bytes(text.encode("utf-8"))
            paths[role] = path.as_posix()
        if excerpted:
            paths["excerpted"] = ["draft"]
        self.save("inputs.json", paths)
        review.run("prepare", self.folder)
        self.scan = json.loads((self.folder / "scan.json").read_bytes())
        candidates = self.scan["candidates"]
        self.call = next(c for c in candidates if c["at"] == "B1")
        self.other = next(c for c in candidates if c["at"] == "B6")
        self.dismissed = [dict(id=c["id"], reason="A heading rather than a pointer.")
                          for c in candidates if c["id"] not in (self.call["id"], self.other["id"])]
        self.ok = dict(id="X1", kind="internal", doc="draft", candidate=self.call["id"],
                       status="correct", evidence=[self.delivery], correction=[],
                       assessment="The delivery discussion supplies the cited fact.", action="Keep the reference.")
        self.missing = dict(id="X2", kind="internal", doc="draft", candidate=self.other["id"],
                            status="missing", evidence=[], correction=[],
                            assessment="There is no ninth part.", action="Locate the intended timing discussion.")
        self.absent = dict(id="X3", kind="brief", doc=None, call=cite("B4", "The answering brief"),
                           status="unverified", evidence=[], correction=[],
                           assessment="The answer is unavailable.", action="Obtain the answering brief.")

    def check(self, *rows, **changes):
        data = dict(packet=self.scan["packet"], documents=self.docs, findings=list(rows), dismissed=self.dismissed)
        self.save("review.json", data | changes)
        return review.run("check", self.folder)

    def test_candidates_accounted_for_once(self):
        self.prepare()
        request = self.check(self.ok, self.missing)
        self.assertCountEqual(request["recheck"], ["X1", "X2"])
        dismissed = self.dismissed + [dict(id=self.other["id"], reason="Excluded from this assignment.")]
        self.check(self.ok, dismissed=dismissed)
        for rows, exclusions in (((self.ok,), self.dismissed),
                                 ((self.ok, self.missing), dismissed),
                                 ((self.ok,), dismissed + [dismissed[-1]]),
                                 ((self.ok,), self.dismissed + [dict(dismissed[-1], reason=" ")]),
                                 ((self.ok, self.missing), self.dismissed + [dict(dismissed[-1], id="C999")]),
                                 ((self.ok, self.missing, dict(self.ok, id="X3")), self.dismissed),
                                 ((self.ok, dict(self.missing, candidate="C999")), self.dismissed)):
            with self.subTest(rows=rows, dismissed=exclusions), self.assertRaises(ValueError):
                self.check(*rows, dismissed=exclusions)

    def test_malformed_findings_and_stale_packet(self):
        self.prepare()
        self.check(self.ok, self.missing)
        for change in (dict(id="X2"), dict(id="C1"), dict(kind="verdict"), dict(status="confirmed"),
                       dict(assessment=" "), dict(action="\u200b"), dict(call=self.delivery)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check(self.ok | change, self.missing)
        with self.assertRaises(ValueError):
            self.check(self.ok, self.missing, packet="other")
        self.save("scan.json", dict(self.scan, candidates=self.scan["candidates"][:-1]))
        with self.assertRaises(ValueError):
            self.check(self.ok, self.missing)

    def test_manual_occurrences_identify_different_spans(self):
        self.prepare()
        ref = cite("B5", "the delivery discussion")
        first = dict(self.ok, id="X3", call=dict(ref, occurrence=1))
        del first["candidate"]
        second = dict(first, id="X4", call=dict(ref, occurrence=2))
        request = self.check(self.ok, self.missing, first, second)
        self.assertCountEqual(request["recheck"], ["X1", "X2", "X3", "X4"])
        for bad in (dict(ref, occurrence=0), dict(ref, occurrence=3), dict(ref, occurrence=1),
                    cite("B8", "disputed point"), cite("B5", "the missing discussion"),
                    cite(self.call["at"], self.call["text"])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.check(self.ok, self.missing, first, dict(second, call=bad))

    def test_verified_destination_needs_distinct_exact_evidence(self):
        self.prepare()
        self.check(self.ok, self.missing)
        self.check(dict(self.ok, status="wrong", evidence=[cite("B2", "Part II. Delivery")],
                        correction=[self.delivery]), self.missing)
        for changes in (dict(evidence=[]), dict(evidence=[], status="wrong"),
                        dict(evidence=[cite("B1", self.call["text"])]),
                        dict(evidence=[cite("B3", "clerk")]), dict(evidence=[cite("B3", "recei")]),
                        dict(evidence=[cite("B3", "The clerk denied receipt.")]),
                        dict(evidence=[self.delivery, self.delivery]), dict(correction=[self.delivery]),
                        dict(status="wrong", correction=[cite("B3", "A forged correction.")])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(self.ok | changes, self.missing)
        with self.assertRaises(ValueError):
            self.check(self.ok, dict(self.missing, evidence=[self.delivery]))

    def test_omitted_and_overlapping_scope(self):
        self.prepare()
        for scope in ([read("B1", "B5")], [read("B1", "B3"), read("B3", "B6")],
                      [read("B1", "B2"), dict(read("B3", "B6"), status="skip")]):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                self.check(self.ok, self.missing, documents={"draft": dict(self.docs["draft"], scope=scope)})

    def test_no_missing_target_from_excerpt(self):
        self.prepare(excerpted=True)
        self.check(self.ok, dict(self.missing, status="unverified"))
        with self.assertRaises(ValueError):
            self.check(self.ok, self.missing)

    def test_no_missing_target_or_evidence_from_skipped_passage(self):
        self.prepare()
        self.docs["draft"]["scope"] = [read("B1", "B2"), dict(read("B3", "B3"), status="skip",
                                       reason="Outside the assignment."), read("B4", "B6")]
        limited = dict(self.missing, status="unverified")
        heading = dict(self.ok, evidence=[cite("B2", "Part II. Delivery")])
        self.check(heading, limited)
        with self.assertRaises(ValueError):
            self.check(heading, self.missing)
        with self.assertRaises(ValueError):
            self.check(self.ok, limited)

    def test_absent_document_is_not_a_disproved_reference(self):
        self.prepare()
        self.check(self.ok, self.missing, self.absent)
        for changes in (dict(doc="D1"), dict(status="missing"), dict(status="correct"),
                        dict(status="wrong"), dict(status="uncertain"), dict(kind="internal"),
                        dict(kind="roadmap"), dict(evidence=[self.delivery]), dict(correction=[self.delivery])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(self.ok, self.missing, self.absent | changes)

    def test_roles_and_document_bound_evidence(self):
        self.prepare(external=True)
        answer = dict(self.absent, doc="D1", status="correct", evidence=[cite("B1", BRIEF)],
                      assessment="The answer acknowledges receipt.", action="Keep the attribution.")
        self.check(self.ok, self.missing, answer)
        for changes in (dict(kind="internal"), dict(kind="roadmap"), dict(kind="appendix"),
                        dict(doc="D2", evidence=[cite("B1", APPENDIX)]),
                        dict(doc="draft", evidence=[self.delivery]), dict(evidence=[cite("B1", APPENDIX)])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(self.ok, self.missing, answer | changes)
        with self.assertRaises(ValueError):
            self.check(self.ok, self.missing, answer, documents={k: self.docs[k] for k in ("draft", "D1")})

    def test_audit_tracks_material_changes(self):
        self.prepare()
        before = self.check(self.ok, self.missing)
        after = self.check(self.ok, dict(self.missing, action="Omit the pointer if no discussion exists."))
        self.assertNotEqual(before["review"], after["review"])


if __name__ == "__main__":
    use_utf8()
    unittest.main()

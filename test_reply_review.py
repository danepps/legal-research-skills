"""Adversarial checks of source, inventory, assessment and second-pass boundaries."""

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "codex/internal-proofread/scripts"))
import reply_review as review
from utf8_stdio import use_utf8

RESPONSE = ("No objection. No objection. Counsel never requested a hearing.\n\n"
            "Alternatively, any error was harmless.\n\nConclusion")
REPLY = "We requested a hearing before trial.\n\nAlternatively, we seek a remand."
OPENING = "The court should reverse the judgment."


def ref(at, text):
    return {"at": at, "text": text}


def region(start, end, status="read", **options):
    return {"from": start, "through": end, "status": status, **options}


class ReplyReview(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.paths = {}
        for role, text in (("response", RESPONSE), ("reply", REPLY), ("opening", OPENING)):
            path = self.root / (role + ".txt")
            path.write_bytes(text.encode("utf-8"))
            self.paths[role] = str(path)
        self.save("inputs.json", self.paths)
        self.first, self.docs = review.sources(self.root, preparing=True)
        self.point = dict(id="I1", kind="preservation", priority="high", point="No hearing request.",
                          response=[ref("B1", "Counsel never requested a hearing.")])
        self.other = dict(id="I2", kind="prejudice", priority="medium", point="Any error was harmless.",
                          response=[ref("B2", "any error was harmless.")])
        self.inventory = dict(packet=self.first["packet"], issues=[self.point, self.other],
                              other=[region("B3", "B3", "context", reason="Section heading.")])
        self.index = self.build()
        self.answer = dict(id="I1", status="answered", reply=[ref("B1", "We requested a hearing before trial.")],
                           assessment="The reply identifies the request.", action="Confirm the record cite.")
        self.gap = dict(id="I2", status="missing", reply=[], assessment="No answer on prejudice.",
                        action="Consider addressing the consequence of the error.")
        self.flag = dict(id="F1", concern="The requested disposition may have changed.",
                         action="Compare both requests.", opening=[ref("B1", OPENING)],
                         reply=[ref("B2", "we seek a remand.")])
        self.scope = dict(reply=[region("B1", "B2")], opening=[region("B1", "B1")])
        self.answers = dict(index=self.index["index"], scope=self.scope, answers=[self.answer, self.gap],
                            flags=[self.flag])

    def save(self, name, data):
        (self.root / name).write_bytes(review.encoded(data))

    def build(self, **changes):
        return review.build_index(self.first, self.docs, {**self.inventory, **changes})

    def assess(self, **changes):
        return review.assess(self.index, {**self.answers, **changes})

    def test_source_roles_and_inventory_boundary(self):
        self.assertEqual(self.first["passages"], self.docs["response"])
        self.assertNotIn(REPLY.splitlines()[0], str(self.first))
        self.assertNotIn(OPENING, str(self.first))
        self.assertEqual(set(self.index["passages"]), {"reply", "opening"})
        copy = self.root / "other copy.txt"
        copy.write_bytes(REPLY.replace("\n", "\r\n").encode("utf-8-sig"))
        folder = self.root / "fresh"
        folder.mkdir()
        for invalid in (dict(reply=self.paths["reply"]), dict(self.paths, unknown="other"),
                        dict(self.paths, opening=self.paths["reply"]), dict(self.paths, response=str(copy))):
            (folder / "inputs.json").write_bytes(review.encoded(invalid))
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                review.sources(folder, preparing=True)

    def test_optional_opening_cannot_be_invented(self):
        folder = self.root / "pair"
        folder.mkdir()
        paths = {k: self.paths[k] for k in ("reply", "response")}
        (folder / "inputs.json").write_bytes(review.encoded(paths))
        first, docs = review.sources(folder, preparing=True)
        self.index = review.build_index(first, docs, dict(self.inventory, packet=first["packet"]))
        self.answers.update(index=self.index["index"], scope={"reply": self.scope["reply"]})
        with self.assertRaises(ValueError):
            self.assess()  # flag cites the absent opening
        report = review.markdown(self.assess(flags=[])).decode("utf-8")
        self.assertIn("No opening brief supplied", report)

    def test_exact_proof_and_disambiguation(self):
        for text in ("No objection.", "counsel never", "ounsel never", "Counsel neve", "Counsel\nnever",
                     "We requested a hearing before trial.", "any error was harmless."):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.build(issues=[dict(self.point, response=[ref("B1", text)]), self.other])
        self.point["response"] = [ref("B1", "No objection. Counsel never requested a hearing.")]
        self.assertEqual(self.build()["issues"][0]["response"][0]["location"], "Paragraph 1")
        self.point["response"] *= 2
        with self.assertRaises(ValueError):
            self.build()

    def test_no_omission_duplicate_or_unclassified_response_passage(self):
        for changes in (dict(issues=[]), dict(issues=[self.point]), dict(other=[]), dict(packet="stale"),
                        dict(issues=[self.point, dict(self.other, id="I1")]),
                        dict(issues=[self.point, dict(self.other, point="NO   hearing request.")]),
                        dict(issues=[self.point, dict(self.other, response=[])]),
                        dict(other=[region("B2", "B3", "context", reason="Duplicate.")]),
                        dict(other=[region("B3", "B3", "context")]), dict(other=[region("B3", "B3")])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.build(**changes)

    def test_answer_status_and_evidence_roles(self):
        for status in ("partial", "unclear", "answered", "conceded"):
            self.assess(answers=[dict(self.answer, status=status), self.gap])
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.assess(answers=[dict(self.answer, status=status, reply=[], opening=self.flag["opening"]), self.gap])
        for changes in (dict(index="stale"), dict(answers=[self.gap]), dict(answers=[self.answer, self.answer]),
                        dict(answers=[dict(self.answer, id="I3"), self.gap]),
                        dict(answers=[self.answer, dict(self.gap, status="waived")]),
                        dict(answers=[dict(self.answer, status="conceded", reply=[ref("B1", ".")]), self.gap]),
                        dict(answers=[self.answer, dict(self.gap, reply=self.answer["reply"])]),
                        dict(answers=[dict(self.answer, reply=self.flag["opening"]), self.gap]),
                        dict(flags=[dict(self.flag, reply=[])]), dict(flags=[self.flag, self.flag]),
                        dict(flags=[dict(self.flag, opening=self.answer["reply"])])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.assess(**changes)
        report = review.markdown(self.assess()).decode("utf-8")
        self.assertIn("No answer located", report)
        self.assertIn("neither waiver nor agreement", report)

    def test_scope_requires_each_block_exactly_once(self):
        for scope in (dict(reply=self.scope["reply"]), dict(self.scope, unknown=[]),
                      dict(self.scope, reply=[region("B1", "B1")]),
                      dict(self.scope, reply=[region("B2", "B1")]),
                      dict(self.scope, reply=[region("B1", "B2"), region("B2", "B2")]),
                      dict(self.scope, reply=[region("B1", "B2", "skip")])):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                self.assess(scope=scope)

    def test_partial_reply_forbids_missing_and_skipped_evidence(self):
        limited = [self.answer, dict(self.gap, status="unassessed")]
        self.scope["reply"] = [region("B1", "B1"), region("B2", "B2", "skip", reason="Not read.")]
        with self.assertRaises(ValueError):
            self.assess(flags=[])
        with self.assertRaises(ValueError):
            self.assess(answers=limited)  # flag still cites skipped B2
        self.assertTrue(self.assess(answers=limited, flags=[])["limited"])
        self.scope["reply"] = [region("B1", "B2")]
        self.index["sources"]["reply"]["partial"] = True
        with self.assertRaises(ValueError):
            self.assess()
        self.assertTrue(self.assess(answers=limited)["limited"])

    def test_second_pass_covers_flags_nonanswers_and_high_priority_answers(self):
        request = review.challenge(self.assess())
        self.assertEqual(set(request["recheck"]), {"I1", "I2", "F1"})
        checks = [dict(id="I1", finding="Request timing identified."),
                  dict(id="I2", finding="No prejudice analysis located."),
                  dict(id="F1", finding="Remand differs from the opening request.")]
        audit = dict(review=request["review"], checks=checks)
        review.verify(request, audit)
        for rows in (checks[:-1], checks + [checks[0]], checks + [dict(id="I3", finding="Extra.")],
                     [*checks[:-1], dict(id="F1", finding="REQUEST  timing identified.")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                review.verify(request, dict(audit, checks=rows))
        self.answer["assessment"] = "The assessment has changed."
        with self.assertRaises(ValueError):
            review.verify(review.challenge(self.assess()), audit)

    def test_stale_snapshots_inventory_and_comparison(self):
        self.save("inventory.json", self.inventory)
        self.save("review.json", self.answers)
        review.run("index", self.root)
        review.run("check", self.root)
        for name in ("reply.snapshot", "opening.snapshot", "response.snapshot", "reply.txt", "response.txt",
                     "opening.txt"):
            path = self.root / name
            saved = path.read_bytes()
            path.write_bytes(saved + b" Additional words.")
            with self.subTest(name=name), self.assertRaises(ValueError):
                review.run("check", self.root)
            path.write_bytes(saved)
        self.save("inputs.json", dict(self.paths, excerpted=["reply"]))
        with self.assertRaisesRegex(ValueError, "Inputs changed"):
            review.run("check", self.root)
        self.save("inputs.json", self.paths)
        for name, item in (("inventory.json", self.inventory), ("comparison.json", self.index)):
            changed = deepcopy(item)
            changed["issues"][0]["point"] = "Different contention."
            self.save(name, changed)
            with self.subTest(name=name), self.assertRaises(ValueError):
                review.run("check", self.root)
            self.save(name, item)
        (self.root / "review.json").write_bytes(b'{"answers": [], "answers": []}')
        with self.assertRaises(ValueError):
            review.read(self.root, "review.json")


if __name__ == "__main__":
    use_utf8()
    unittest.main()

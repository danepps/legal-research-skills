"""Adversarial checks of the opening brief, optional order and issue map."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "codex/internal-proofread/scripts"))
import argument_review as review
from utf8_stdio import use_utf8

OPENING = ("A hearing was required. We requested a hearing.\n\n"
           "The judge also excluded the receipt.\n\nVacate and remand for a new hearing.")
ORDER = "The request was withdrawn.\n\nIndependently, the petition was filed too late."


def cite(block, text):
    return {"at": block, "text": text}


def read(start, end):
    return {"from": start, "through": end, "status": "read"}


def screen(**changes):
    notes = dict(threshold="The order accepts jurisdiction.", preservation="The draft cites the request.",
                 standard="Both parties use the same test.", record="The material dates are identified.",
                 merits="The court gives a procedural reason.", alternative="No separate ground identified.",
                 prejudice="The draft explains the receipt's significance.", remedy="The request is limited.")
    return {**notes, **changes}


class ArgumentReview(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.paths = {}
        for role, text in (("opening", OPENING), ("order", ORDER)):
            path = self.folder / (role + ".txt")
            path.write_bytes(text.encode("utf-8"))
            self.paths[role] = path.as_posix()
        self.scope = dict(opening=[read("B1", "B3")], order=[read("B1", "B2")])
        self.request = cite("B1", "We requested a hearing.")
        self.withdrawn = cite("B1", "The request was withdrawn.")
        self.deadline = cite("B2", "Independently, the petition was filed too late.")
        self.hearing = dict(id="A1", theory="The court denied a required hearing.",
                            relief="A new hearing.", opening=[self.request])
        self.evidence = dict(id="A2", theory="Excluding the receipt was error.",
                             relief="Reconsider the receipt on remand.",
                             opening=[cite("B2", "The judge also excluded the receipt.")])
        self.gap = dict(id="F1", routes=["A1"], kind="alternative", priority="high", status="gap",
                        question="Would the timeliness ruling independently sustain dismissal?",
                        assessment="The hearing argument leaves that ruling intact.",
                        action="Address timeliness before arguing the hearing point.",
                        opening=[self.request], order=[self.deadline])
        self.tension = dict(id="F2", routes=["A1"], kind="preservation", priority="medium", status="tension",
                            question="What became of the request?", assessment="The order reports withdrawal.",
                            action="Check whether the request was renewed.",
                            opening=[self.request], order=[self.withdrawn])

    def save(self, name, data):
        (self.folder / name).write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def load(self, name):
        return json.loads((self.folder / name).read_bytes())

    def prepare(self, **options):
        self.save("inputs.json", self.paths | options)
        review.run("prepare", self.folder)
        self.inventory = dict(packet=self.load("packet.json")["packet"], scope=self.scope, routes=[self.hearing])

    def index(self, **changes):
        self.save("inventory.json", self.inventory | changes)
        review.run("index", self.folder)
        self.digest = self.load("map.json")["index"]

    def check(self, findings, screens, **changes):
        self.save("review.json", dict(index=self.digest, findings=findings, screens=screens) | changes)
        return review.run("check", self.folder)

    def test_duplicate_roles_and_phantom_sources(self):
        duplicate = self.folder / "same.txt"
        duplicate.write_bytes(OPENING.replace("\n", "\r\n").encode("utf-8-sig"))
        for changes in (dict(order=self.paths["opening"]), dict(order=duplicate.as_posix()),
                        dict(reply=self.paths["opening"]), dict(excerpted=["opposition"])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.prepare(**changes)
        self.prepare()
        self.assertEqual(set(self.load("packet.json")["passages"]), {"opening", "order"})

    def test_no_order_cannot_supply_order_evidence(self):
        del self.paths["order"], self.scope["order"]
        self.prepare()
        with self.assertRaises(ValueError):
            self.index(routes=[dict(self.hearing, order=[self.withdrawn])])
        self.index()
        screens = {"A1": screen(preservation=["F2"])}
        with self.assertRaises(ValueError):
            self.check([self.tension], screens)
        finding = dict(self.tension, status="check", question="Did the request remain pending?",
                       assessment="The opening describes only the initial request.")
        del finding["order"]
        self.assertEqual(self.check([finding], screens)["recheck"], ["F2"])

    def test_complete_order_cannot_be_silently_ignored(self):
        self.prepare()
        self.index()
        screens = {"A1": screen(alternative=["F1"])}
        with self.assertRaises(ValueError):
            self.check([dict(self.gap, order=[])], screens)
        self.assertFalse(self.check([self.gap], screens)["limited"])

    def test_inventory_identity_and_coverage(self):
        self.prepare()
        for changes in (dict(packet="other"), dict(routes=[]), dict(routes=[self.hearing, self.hearing]),
                        dict(routes=[dict(self.hearing, opening=[], order=[self.withdrawn])]),
                        dict(routes=[dict(self.hearing, opening=[self.withdrawn])]),
                        dict(scope={"opening": self.scope["opening"]}),
                        dict(scope=dict(self.scope, opening=[read("B1", "B2")])),
                        dict(scope=dict(self.scope, opening=[read("B1", "B2"), read("B2", "B3")]))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.index(**changes)
        self.index()

    def test_exact_evidence_in_correct_role(self):
        self.prepare()
        self.index()
        screens = {"A1": screen(alternative=["F1"])}
        self.check([self.gap], screens)
        for changes in (dict(opening=[]), dict(opening=[self.withdrawn]), dict(order=[self.request]),
                        dict(opening=[self.request, self.request]), dict(opening=[cite("B1", "hearing")]),
                        dict(opening=[cite("B1", "request")]), dict(opening=[cite("B2", ".")]),
                        dict(opening=[cite("B1", "We never requested a hearing.")])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check([dict(self.gap, **changes)], screens)

    def test_tension_requires_two_distinct_passages(self):
        self.prepare()
        self.index(routes=[dict(self.hearing, order=[self.withdrawn])])
        screens = {"A1": screen(preservation=["F2"])}
        self.check([self.tension], screens)
        for changes in (dict(order=[]), dict(opening=[], order=[self.withdrawn, self.deadline]),
                        dict(order=[], opening=[self.request, cite("B1", "requested a hearing")]),
                        dict(order=[], opening=[self.request, self.request])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check([dict(self.tension, **changes)], screens)

    def test_gap_requires_complete_opening(self):
        self.prepare(excerpted=["opening"])
        self.index()
        screens = {"A1": screen(alternative=["F1"])}
        with self.assertRaises(ValueError):
            self.check([self.gap], screens)
        self.check([dict(self.gap, status="unassessed")], screens)

    def test_skipped_material_proves_neither_an_omission_nor_a_point(self):
        self.prepare()
        self.scope["opening"] = [read("B1", "B2"), dict(read("B3", "B3"), status="skip", reason="Excerpt ends.")]
        self.scope["order"] = [read("B1", "B1"), dict(read("B2", "B2"), status="skip", reason="Unreadable.")]
        with self.assertRaises(ValueError):
            self.index(routes=[dict(self.hearing, order=[self.deadline])])
        self.index()
        screens = {"A1": screen(alternative=["F1"])}
        self.check([dict(self.gap, status="unassessed", order=[])], screens)
        for changes in (dict(order=[]), dict(status="check"),
                        dict(status="check", opening=[cite("B3", "Vacate")], order=[])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check([dict(self.gap, **changes)], screens)

    def test_every_route_and_kind_is_accounted_for(self):
        self.prepare()
        self.index(routes=[self.hearing, self.evidence])
        shared = dict(self.gap, routes=["A1", "A2"])
        screens = {"A1": screen(alternative=["F1"], preservation=["F2"]),
                   "A2": screen(alternative=["F1"])}
        self.assertEqual(set(self.check([shared, self.tension], screens)["recheck"]), {"F1", "F2"})
        for changes in (dict(A2=screen()), dict(A2=screen(alternative=[])),
                        dict(A2=screen(alternative=["F2"])), dict(A2=screen(alternative=["F1", "F1"])),
                        dict(A2=screen(alternative=["F1"], merits=["F1"])),
                        dict(A2=screen(alternative=["F1"], remedy=" ")), dict(A2={"alternative": ["F1"]}),
                        dict(A3=screen())):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check([shared, self.tension], screens | changes)
        with self.assertRaises(ValueError):
            self.check([shared, self.tension], {"A1": screens["A1"]})
        with self.assertRaises(ValueError):
            self.check([self.gap, self.tension], dict(screens, A2=screen()))

    def test_findings_cannot_drop_or_duplicate_routes_or_invent_labels(self):
        self.prepare()
        self.index()
        screens = {"A1": screen(alternative=["F1"])}
        for changes in (dict(routes=[]), dict(routes=["A1", "A1"]), dict(routes=["A1", "A9"]),
                        dict(priority="certain"), dict(status="waived"), dict(kind="verdict"),
                        dict(question=""), dict(assessment="\u200b"), dict(action="  ")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check([dict(self.gap, **changes)], screens)
        with self.assertRaises(ValueError):
            self.check([self.gap, self.gap], screens)
        with self.assertRaises(ValueError):
            self.check([self.gap], screens, index="stale")

    def test_one_category_can_have_several_findings_but_must_list_each(self):
        self.prepare()
        self.index()
        other = dict(self.tension, kind="alternative")
        screens = {"A1": screen(alternative=["F2", "F1"])}
        request = self.check([self.gap, other], screens)
        self.assertEqual(set(request["recheck"]), {"F1", "F2"})
        with self.assertRaises(ValueError):
            self.check([self.gap, other], {"A1": screen(alternative=["F1"])})
        with self.assertRaises(ValueError):
            self.check([self.gap, dict(other, question=self.gap["question"].upper())], screens)

    def test_even_covered_low_priority_findings_require_recheck(self):
        self.prepare()
        self.index()
        screens = {"A1": screen(alternative=["F1"], preservation=["F2"])}
        covered = dict(self.tension, priority="low", status="covered", order=[],
                       question="Does the brief identify the hearing request?",
                       assessment="The request appears in the first paragraph.", action="Keep this sentence.")
        request = self.check([self.gap, covered], screens)
        self.assertEqual(set(request["recheck"]), {"F1", "F2"})
        revised = self.check([self.gap, dict(covered, action="Keep the wording.")], screens)
        self.assertNotEqual(request["review"], revised["review"])
        screens["A1"]["remedy"] = "The prayer expressly seeks a new hearing."
        self.assertNotEqual(request["review"], self.check([self.gap, covered], screens)["review"])

    def test_reject_stale_map_packet_and_inventory(self):
        self.prepare()
        self.index()
        screens = {"A1": screen(alternative=["F1"])}
        self.check([self.gap], screens)
        for name, key in (("packet.json", "packet"), ("inventory.json", "packet"), ("map.json", "index")):
            data = self.load(name)
            self.save(name, data | {key: "different"})
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.check([self.gap], screens)
            self.save(name, data)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

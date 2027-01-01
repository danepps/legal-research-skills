"""Offline tests for the two self-contained, report-only length modes."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread"
CLAUDE = ROOT / "claude-code/skills/proofread"
sys.path.insert(0, str(CODEX / "scripts"))
import edit_for_length as edit
from utf8_stdio import use_utf8

PROSE = "In order to rule, the panel made a determination that notice was late."
FIRST = dict(at="B1", before="In order to", after="To", id="C1", level="tighten",
             why="To gives the purpose.", check="Keep the introductory clause.")
SECOND = dict(FIRST, id="C2", before="made a determination that", after="found")


def review(text=PROSE, cuts=(FIRST,), goal=None, **options):
    packet = edit.packet(text.encode("utf-8"), ".txt", {} if goal is None else goal)
    scope = [{"from": "B1", "through": packet["passages"][-1]["id"], "status": "reviewed"}]
    data = dict(packet=packet["packet"], scope=scope, locks=[], cuts=list(cuts))
    return edit.evaluate(packet, {**data, **options})


class EditForLength(unittest.TestCase):
    def test_provider_parity(self):
        for name in ("references/edit-for-length.md", "references/length-review.html", "scripts/edit_for_length.py"):
            self.assertEqual((CODEX / name).read_bytes(), (CLAUDE / name).read_bytes(), name)

    def test_goals_and_remaining(self):
        self.assertIsNone(review()["recommended"]["remaining"])
        self.assertEqual(review(goal={"reduce_by": 7})["recommended"]["remaining"], 5)
        self.assertEqual(review(goal={"current": 13005, "limit": 13000})["recommended"],
                         dict(saved=2, remaining=3, selected=["C1"], projected=13003))
        for goal in ({"current": 12, "limit": 15}, {"reduce_by": 0}):
            self.assertEqual(review(goal=goal)["recommended"]["selected"], [])
        for goal in ({"current": 8}, {"limit": 6}, {"current": 7, "limit": 0},
                     {"reduce_by": -1}, {"reduce_by": True}, {"reduce_by": 1.5},
                     {"current": 8, "limit": 6, "reduce_by": 2}, []):
            with self.subTest(goal=goal), self.assertRaises(ValueError):
                edit.goal_words(goal)

    def test_rank_minimal_closer_and_reserve(self):
        result = review(cuts=[SECOND, FIRST], goal={"reduce_by": 2})
        self.assertEqual(result["available"], 5)
        self.assertEqual([(c["id"], c["saved"], c["recommended"]) for c in result["cuts"]],
                         [("C1", 2, True), ("C2", 3, False)])
        same_tier = review(cuts=[FIRST, SECOND], goal={"reduce_by": 3})
        mixed = review(cuts=[dict(SECOND, level="recast"), FIRST], goal={"reduce_by": 3})
        self.assertEqual(same_tier["recommended"]["selected"], ["C2"])
        self.assertEqual(mixed["recommended"]["selected"], ["C1", "C2"])

    def test_exact_anchor_and_positive_delta(self):
        for change in (dict(after="To rule here"), dict(after="To rule in court"), dict(after=""),
                       dict(before="In order t"), dict(before="In fact"), dict(after="to\nrule"),
                       dict(after="too\u202e"), dict(level="guess")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                review(cuts=[dict(FIRST, **change)])
        with self.assertRaises(ValueError):
            review(PROSE + " " + PROSE)
        with self.assertRaises(ValueError):
            review(cuts=[FIRST, dict(SECOND, before="order to rule,", after="rule,")])
        with self.assertRaises(ValueError):
            review(locks=[dict(at="B1", text="order")])

    def test_protections_inside_and_across_paragraphs(self):
        for text, before, after in [
            ("The panel held ‘the court’s sole reason for ruling was notice.’", "sole reason for ruling", "reason"),
            ("The panel held 'the court's sole reason for ruling was notice.'", "sole reason for ruling", "reason"),
            ("The rule says “a person\n\nwho fails to appear is liable.”", "fails to appear", "defaults"),
            ('She said "the notice was late yesterday."', "notice was late", "delay"),
            ("See JA 19 for support.", "JA 19 for support.", "the record."),
            ("Within 14 business days.", "14 business days.", "days."),
            ("The witness had almost no doubt.", "almost no doubt.", "no doubt."),
            ("The panel may well decide.", "may well decide.", "decides."),
            ("Award at least the cost of review.", "least the cost of review.", "most costs."),
            ("A trust ⟦F1⟧ was created.", "A trust ⟦F1⟧", "It"),
            ("The clerk requested more time.", "requested more time.", "asked twice.⟦x⟧"),
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                review(text, [dict(FIRST, at="B2" if "\n" in text else "B1", before=before, after=after)])
        # Avoid treating a possessive as the opening of a quotation.
        self.assertEqual(review("The court’s view. " + PROSE)["recommended"]["saved"], 2)

    def test_scope_and_surviving_proof(self):
        text = PROSE + "\n\nNotice was late."
        deletion = dict(FIRST, at="B2", before="Notice was late.", after="", level="compress",
                        keep=[dict(at="B1", text="made a determination that notice was late.")])
        self.assertEqual(review(text, [deletion])["recommended"]["saved"], 3)
        for cuts in ([deletion, SECOND], [SECOND, deletion], [dict(deletion, keep=[])],
                     [dict(deletion, keep=[dict(at="B1", text="Missing.")])]):
            with self.subTest(cuts=cuts), self.assertRaises(ValueError):
                review(text, cuts)
        skip = {"from": "B1", "through": "B1", "status": "skip", "reason": "Excluded."}
        scope = [skip, {"from": "B2", "through": "B2", "status": "reviewed"}]
        self.assertEqual(review(text, [], scope=scope)["reviewed"], 1)
        for cuts, regions in [([FIRST], scope), ([deletion], scope), ([], [skip]), ([], scope + [skip])]:
            with self.subTest(cuts=cuts, regions=regions), self.assertRaises(ValueError):
                review(text, cuts, scope=regions)

    def test_context_only_passage_cannot_supply_savings(self):
        packet = edit.packet(("> " + PROSE).encode("utf-8"), ".md", {"reduce_by": 2})
        data = dict(packet=packet["packet"], scope=[{"from": "B1", "through": "B1", "status": "reviewed"}],
                    locks=[], cuts=[])
        self.assertEqual(edit.evaluate(packet, data)["recommended"]["remaining"], 2)
        with self.assertRaises(ValueError):
            edit.evaluate(packet, dict(data, cuts=[FIRST]))

    def test_malformed_review_and_stale_packet(self):
        packet = edit.packet(PROSE.encode("utf-8"), ".txt", {})
        data = dict(packet=packet["packet"], scope=[{"from": "B1", "through": "B1", "status": "reviewed"}],
                    locks=[], cuts=[])
        for change in (dict(packet="old"), dict(cuts={}), dict(locks=""), dict(scope=[])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                edit.evaluate(packet, {**data, **change})

    def test_report_prose_is_literal(self):
        why = "Preserve ``code`` and [labels](https://example.org/)."
        report = edit.report(review(cuts=[dict(FIRST, why=why)])).decode("utf-8")
        self.assertIn("``` " + why + " ```", report)
        self.assertIn("No changes have been applied", report)

    def test_html_escapes_draft_and_review(self):
        why = "Read </p><script>bad()</script> as literal text."
        result = review(cuts=[dict(FIRST, why=why, after="<i>To</i>"), SECOND], goal={"reduce_by": 2})
        html = edit.interactive_report(result).decode("utf-8")
        self.assertIn("&lt;i&gt;To&lt;/i&gt;", html)
        self.assertIn("&lt;script&gt;bad()&lt;/script&gt;", html)
        self.assertEqual(html.count("<script>"), 1)
        self.assertEqual(html.count('type="checkbox"'), 2)
        self.assertEqual(html.count(" checked>"), 1)
        self.assertIn("Other cuts", html)
        self.assertIn("No cuts proposed.", edit.interactive_report(review(cuts=[])).decode("utf-8"))

    def test_one_check_identifies_multiple_invalid_proposals(self):
        with self.assertRaises(ValueError) as e:
            review(cuts=[dict(FIRST, before="MISSING"), dict(SECOND, after="may")])
        self.assertIn("Item 1", str(e.exception))
        self.assertIn("Item 2", str(e.exception))
        self.assertNotIn("MISSING", str(e.exception))

    def test_isolated_cli_and_reversible_selection(self):
        for provider in (CLAUDE, CODEX):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                draft = root / "Clerk’s $5 — §.txt"
                original = (PROSE + " § 2.").encode("utf-8")
                draft.write_bytes(original)
                (root / "draft-path.txt").write_bytes((str(draft) + "\r\n").encode("utf-8-sig"))
                (root / "goal.json").write_bytes(b'{"current": 1003, "limit": 1000}')

                def call(action, failure=False):
                    proc = subprocess.run(
                        [sys.executable, "-I", "-B", str(provider / "scripts/edit_for_length.py"), action, tmp],
                        cwd=root, capture_output=True, timeout=30, encoding="utf-8")
                    self.assertEqual(proc.returncode, 2 if failure else 0, proc.stderr)
                    self.assertNotIn(draft.name, proc.stdout + proc.stderr)
                    if not failure:
                        return json.loads(proc.stdout)

                packet = call("prepare")["packet"]
                data = dict(packet=packet, scope=[{"from": "B1", "through": "B1", "status": "reviewed"}],
                            locks=[], cuts=[FIRST, SECOND])
                (root / "review.json").write_bytes(edit.encode(data))
                self.assertEqual(call("check")["available"], 5)
                self.assertFalse((root / "result.json").exists())
                result = call("render")
                self.assertEqual(result["selected"], ["C2"])
                call("render", failure=True)
                for ids, saved in [(["C1"], 2), (["C1", "C2"], 5), ([], 0)]:
                    choice = dict(review_sha256=result["review_sha256"], selected=ids)
                    (root / "selection.json").write_bytes(edit.encode(choice))
                    self.assertEqual(call("select"), dict(selected=[i for i in ("C2", "C1") if i in ids],
                                     saved=saved, projected=1003 - saved, remaining=max(0, 3 - saved)))
                for invalid in (dict(choice, review_sha256="old"), dict(choice, selected=["C1", "C1"]),
                                dict(choice, selected=["C99"])):
                    (root / "selection.json").write_bytes(edit.encode(invalid))
                    call("select", failure=True)
                (root / "selection.json").write_bytes(edit.encode(choice))
                for name in ("snapshot", "report.md", "review.html", "passages.json", "goal.json", "review.json"):
                    path = root / name
                    old = path.read_bytes()
                    path.write_bytes(b'{"suffix":null}' if name == "passages.json" else b"{}")
                    call("select", failure=True)
                    path.write_bytes(old)
                self.assertEqual(draft.read_bytes(), original)
                self.assertEqual((root / "snapshot").read_bytes(), original)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

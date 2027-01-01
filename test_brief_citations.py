"""Synthetic practitioner-form tests using both providers' actual extractors."""

import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/cite-check"
CLAUDE = ROOT / "claude-code/skills/cite-check"
sys.path.insert(0, str(CODEX / "scripts"))
from utf8_stdio import use_utf8
import brief_citations as review


def dump(path, data):
    path.write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))


def example():
    cites = ["Fox v. Bell, 4 Ex. 8, 10 (2020)", "Pine v. Roe, 5 Ex. 21 (2022)", "Id. at 12"]
    blocks = {"B1": "“Actual notice” " + cites[0] + ". " + cites[1], "B2": "“Actual notice” " + cites[2]}
    packet = dict(rows={}, blocks=blocks)
    rows = []
    for n, cite in enumerate(cites, 1):
        at = "B1" if n < 3 else "B2"
        key = f"L{n}"
        source = "S2" if n == 2 else "S1"
        packet["rows"][key] = dict(at=at, source=source, hint=cite)
        row = dict(id=f"C{n}", row=key, at=at, text=cite, source=source, form="full")
        if n != 2:
            row.update(quote=dict(at=at, text="Actual notice"), pin="10" if n == 1 else "12")
        rows.append(row)
    rows[-1].update(form="id", via="C1")
    return packet, dict(packet=review.digest(review.dump(packet)), citations=rows, observations=[],
                        skips={}, excluded={}, guidance=None)


class BriefCitations(unittest.TestCase):
    def test_same_protocol(self):
        for path in ("scripts/brief_citations.py", "references/brief-citations.md"):
            self.assertEqual((CODEX/path).read_bytes(), (CLAUDE/path).read_bytes())
        for provider in (CODEX, CLAUDE):
            self.assertIn("references/brief-citations.md", (provider/"SKILL.md").read_text(encoding="utf-8"))

    def test_intervening_citation_and_same_quotation_different_pin(self):
        packet, data = example()
        data["citations"].reverse()
        entries, issues = review.assess(packet, data)
        self.assertEqual([e["id"] for e in entries], ["C1", "C2", "C3"])
        self.assertEqual([q[1] for q in issues], ["Chain", "Pin"])
        self.assertIn("C2", issues[0][2])
        data["citations"][0].update(form="short")
        del data["citations"][0]["quote"]
        self.assertFalse(review.assess(packet, data)[1])
        data["citations"][0]["via"] = None
        self.assertIn("antecedent", review.assess(packet, data)[1][0][2])

    def test_string_cite_across_paragraphs(self):
        packet, data = example()
        packet["blocks"]["B1"] = packet["blocks"]["B1"].replace(". Pine", "; Pine")
        data["citations"][-1].update(source="S2", via="C2")
        packet["rows"]["L3"]["source"] = "S2"
        data["packet"] = review.digest(review.dump(packet))
        result = review.assess(packet, data)
        self.assertIn("string of authorities", result[1][0][2])

    def test_partial_digit_is_not_a_pin(self):
        packet, data = example()
        data["citations"][-1]["pin"] = "1"
        with self.assertRaises(ValueError):
            review.assess(packet, data)

    def test_reject_unbound_or_incomplete_reviews(self):
        packet, data = example()
        for update in (dict(source="S2"), dict(text="Bogus"), dict(pin="45"), dict(row="L2"),
                       dict(at="B1"), dict(via="C3"), dict(quote=dict(at="B1", text="Notice"))):
            changed = copy.deepcopy(data)
            changed["citations"][-1].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                review.assess(packet, changed)
        for update in (dict(packet="stale"), dict(citations=data["citations"][:1]), dict(skips={"B1": "Unread."}),
                       dict(excluded={"L2": "Skipped."})):
            with self.assertRaises(ValueError):
                review.assess(packet, dict(data, **update))

    def test_court_observations_require_selected_dated_source(self):
        packet, data = example()
        issue = dict(id="C2", kind="court", reason="The source requires a year.", action="Check the edition.")
        data["observations"].append(issue)
        with self.assertRaises(ValueError):
            review.assess(packet, data)
        issue["locator"] = "§ 2"
        data["guidance"] = dict(court="Fictional court", source="Test order", date="not supplied")
        with self.assertRaises(ValueError):
            review.assess(packet, data)
        data["guidance"]["date"] = "2026-01-05"
        self.assertIn("§ 2", review.assess(packet, data)[1][-1][-1])
        issue["kind"] = "support"
        with self.assertRaises(ValueError):
            review.assess(packet, data)

    def test_real_parent_artifacts(self):
        for provider in (CODEX, CLAUDE):
            with self.subTest(provider=provider.name), tempfile.TemporaryDirectory() as tmp:
                self.exercise(provider, Path(tmp).resolve())

    def exercise(self, provider, run):
        def invoke(name, *args, ok=True):
            cmd = [sys.executable, "-I", "-B", str(provider/"scripts"/name)] + [str(a) for a in args]
            result = subprocess.run(cmd, encoding="utf-8", timeout=35, capture_output=True)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return result.stdout

        work = run/"review § 1"
        work.mkdir()
        draft = run/("source-snapshot.md" if provider == CODEX else "snapshot.md")
        text = "See Bell v. Pine, 100 U.S. 2 (2020).[^1]\n\n[^1]: Doe v. Fox, 200 U.S. 3 (2021)."
        draft.write_bytes(text.encode("utf-8"))
        note = "Doe v. Fox, 200 U.S. 3 (2021)"
        body = "Bell v. Pine, 100 U.S. 2 (2020)"
        if provider == CODEX:
            invoke("extract_cites.py", draft, "--output", run/"extraction.json")
            units = [dict(location="body", paragraph_number=1, unit_id="U1", source_id="S1", draft_citation_text=body),
                     dict(footnote_number=1, unit_id="U2", source_id="S2", draft_citation_text=note)]
            (run/"citation-units.jsonl").write_bytes(b"".join(
                json.dumps(row).encode("utf-8") + b"\n" for row in units))
        else:
            invoke("extract_cites.py", draft, run/"extract.json")
            invoke("citation_ledger.py", run/"extract.json", run/"ledger.json")
            (work/"snapshot.sha256").write_bytes(hashlib.sha256(draft.read_bytes()).hexdigest().encode("ascii"))
        def command(action, ok=True):
            return invoke("brief_citations.py", action, work, ok=ok)
        digest = json.loads(command("prepare"))["packet"]
        command("prepare", False)
        rows = [dict(id="C1", row="L1" if provider == CODEX else None, at="B1", form="full", source="S1", text=body),
                dict(id="C2", row="L2" if provider == CODEX else "L1", at="N1", form="full", source="S2", text=note)]
        issue = dict(id="C1", kind="form", reason="Check court identification.", action="Confirm the reporter.")
        dump(work/"brief-review.json", dict(packet=digest, skips={}, excluded={}, guidance=None,
                                             citations=rows, observations=[issue]))
        checked = json.loads(command("check"))
        dump(work/"brief-checks.json", dict(review=checked["review"], checks=[]))
        command("render", False)
        dump(work/"brief-checks.json", dict(review=checked["review"], checks=["Confirm against the supplied source."]))
        command("render")
        command("validate")
        command("render", False)
        output = work/"brief-citations.md"
        report = output.read_text(encoding="utf-8")
        for value in (note, body, "B1", "N1", "No court-specific guidance"):
            self.assertIn(value, report)
        self.assertNotIn(str(run), report)
        self.assertEqual(draft.read_bytes(), text.encode("utf-8"))
        output.write_bytes(b"changed")
        command("validate", False)
        draft.write_bytes(b"changed")
        command("check", False)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

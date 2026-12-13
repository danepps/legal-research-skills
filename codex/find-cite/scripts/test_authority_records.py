"""Synthetic delivery packets through the offline Find a Cite gate."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from authority_records import validate_records


GATE = Path(__file__).resolve().with_name("validate_packet.py")
QUOTE = r"The *tide* turns [here] & there_\now."
CASE = "Alder v. Quay, 411 F.3d 40 (2005)"
ARTICLE = "Mira Alder, Tides, 7 Harbor Journal of Law 8 (2020)"
TEXT = "https://court.example/opinion"
RECORD = "https://court.example/record"
SEARCH = "https://library.example/work"


def packet():
    first = {
        "id": "A", "rank": 1, "type": "case", "citation": CASE, "pinpoint": "44–49",
        "url": "https://wrong.example/text", "record_url": "https://wrong.example/record",
        "support": {"mode": "quote", "text": QUOTE}, "fit": "Direct support.", "signal": "See",
        "verification": {"opened": True, "identity_checked": True, "support_checked": True,
                         "quote_checked": True, "checked_on": "2020-01-01", "basis": "Court copy."},
        "case_context": {"opinion_part": "per-curiam", "current_validity_checked": True,
                         "validity_basis": "Checked later decisions."},
    }
    second = {
        "id": "B", "rank": 2, "type": "scholarship", "citation": ARTICLE, "pinpoint": "12",
        "url": "https://wrong.example/article", "fit": "Related example.",
        "support": {"mode": "paraphrase", "text": "Discusses the rule."},
        "verification": dict(first["verification"], quote_checked=False, basis="Journal copy."),
        "scholarship_context": {"authorship_checked": True, "bibliography_checked": True},
    }
    return {"proposition": "The tide turns.", "jurisdiction": "Example", "status": "ready",
            "authorities": [first, second]}


def evidence():
    return {
        "A": {"verified": {"kind": "case", "caseName": "Alder v. Quay", "reporterCite": "411 F.3d 40",
                           "courtYear": "2005", "textUrl": TEXT, "recordUrl": RECORD},
              "quoteReceipt": {"quote": QUOTE, "match_excerpt": QUOTE, "page": 42, "page_end": 43,
                               "status": "verbatim"}},
        "B": {"verified": {"kind": "article", "authors": "Mira Alder", "title": "Tides", "volume": "7",
                           "journal": "Harbor Journal of Law", "firstPage": "8", "year": "2020",
                           "doi": "10.1234/harbor"}},
    }


class DeliveryTests(unittest.TestCase):
    def gate(self, data, links=None, *, output=True, error=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "delivery.json"
            args = [sys.executable, str(GATE), "-"]
            if links is not None:
                source = Path(tmp) / "evidence.json"
                source.write_text(json.dumps(links))
                args.extend(["--evidence", str(source)])
            if output:
                args.extend(["--output", str(path)])
            result = subprocess.run(args, input=json.dumps(data), cwd=tmp, capture_output=True, text=True)
            if error:
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(error, result.stderr)
                self.assertFalse(path.exists())
                return
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "READY: 2 verified authorities\n")
            if not output:
                self.assertFalse(path.exists())
                return
            return json.loads(path.read_text())

    def test_evidence_addresses_pin_and_citation_parts(self):
        data = packet()
        data.update(recordsVersion=99, records={"authorities": []}, breadth="across")
        delivery = self.gate(data, evidence())
        self.assertEqual(delivery["recordsVersion"], 1)
        records = delivery["records"]
        self.assertEqual(records["breadth"], "across")
        self.assertEqual(records["gaps"], [])
        case, article = records["authorities"]
        self.assertEqual(case, {
            "rank": 1, "kind": "case",
            "citation": [{"text": "Alder v. Quay", "italic": True},
                         {"text": ", 411 F.3d 40 (2005)", "italic": False}],
            "pin": "42", "support": {"mode": "quotation", "text": QUOTE},
            "fit": "Direct support.", "treatment": "Checked later decisions.",
            "verification": {"level": "verified", "opened": True, "quotationChecked": True,
                             "basis": "Court copy."},
            "signal": "See", "opinionPart": "per curiam", "notes": [],
            "source": {"address": TEXT, "kind": "text", "opened": True, "match": "", "reason": ""},
            "record": {"address": RECORD},
        })
        self.assertEqual(article["kind"], "article")
        self.assertEqual(article["citation"][1], {"text": "Tides", "italic": True})
        self.assertEqual(article["source"]["kind"], "doi")
        self.assertEqual(article["source"]["address"], "https://doi.org/10.1234/harbor")
        self.assertNotIn("record", article)
        self.assertEqual(article["opinionPart"], "n/a")
        self.assertFalse(article["verification"]["quotationChecked"])
        for old, new in zip(delivery["authorities"], records["authorities"]):
            self.assertEqual(new["pin"], old["pinpoint"])
            self.assertEqual(new["source"]["address"], old["url"])
            self.assertEqual(new.get("record", {}).get("address", ""), old["record_url"])
            self.assertEqual("".join(p["text"] for p in new["citation"]), old["citation"].replace("*", ""))

    def test_without_evidence(self):
        data = packet()
        data["authorities"][0]["link"] = {"kind": "text", "reason": ""}
        records = self.gate(data)["records"]
        for original, item in zip(data["authorities"], records["authorities"]):
            self.assertEqual(item["source"], {"kind": "none", "address": "", "match": "",
                                              "reason": "none_returned", "opened": True})
            self.assertNotIn("record", item)
            self.assertEqual(item["pin"], original["pinpoint"])
            self.assertEqual(item["citation"], [{"text": original["citation"], "italic": False}])
        self.assertEqual(records["authorities"][1]["kind"], "other")

    def test_literal_prose_and_fallbacks(self):
        text = r'''*a* _b_ [c](https://example.test/c) <d> & \* 'e' "f" — [^1]'''
        data = packet()
        data.update(proposition=text, limitations=[text])
        case = data["authorities"][0]
        case.update(citation=text, pinpoint=text, fit=text, limitations=[text], signal="Contra")
        case["support"] = {"mode": "paraphrase", "text": text}
        case["verification"].update(basis=text, quote_checked=False)
        case["case_context"].update(opinion_part="opinion " + text, validity_basis=text)
        delivery = self.gate(data)
        records = delivery["records"]
        item = records["authorities"][0]
        self.assertEqual(records["proposition"], text)
        self.assertEqual(records["limits"], [text])
        self.assertEqual(item["citation"], [{"text": text, "italic": False}])
        for value in (item["pin"], item["fit"], item["treatment"], item["support"]["text"],
                      item["verification"]["basis"]):
            self.assertEqual(value, text)
        self.assertEqual(item["signal"], "")
        self.assertEqual(item["opinionPart"], "n/a")
        self.assertEqual(item["notes"], [text, "opinion " + text, "Contra"])
        self.assertNotIn("https://", delivery["proposition"])
        self.gate(data, output=False, error="case_context.opinion_part")
        case["limitations"] = []
        self.gate(data, error="nonmajority or uncertain")

    def test_keep_quote_and_fit_checks(self):
        data = packet()
        case = data["authorities"][0]
        case.update(fit="Other case, 501 U.S. 80. Relevant passage.", signal="none")
        case["case_context"]["opinion_part"] = "unanimous"
        item = self.gate(data)["records"]["authorities"][0]
        self.assertEqual(item["fit"], "Relevant passage.")
        self.assertEqual(item["notes"], ["unanimous", "none"])
        self.assertEqual((item["opinionPart"], item["signal"]), ("n/a", ""))
        case["support"]["text"] = "Would change <here>."
        self.gate(data, error="quotation contains link syntax")

    def test_certain_spellings_and_explicit_unknown(self):
        data = packet()
        case, article = data["authorities"]
        case["case_context"]["opinion_part"] = "other"
        case.update(signal="cf", limitations=["Uncertain attribution."])
        article["signal"] = "See, e.g."
        first, second = self.gate(data)["records"]["authorities"]
        self.assertEqual(first["notes"], ["Uncertain attribution.", "other"])
        self.assertEqual(first["opinionPart"], "n/a")
        self.assertEqual((first["signal"], second["signal"]), ("Cf.", "See, e.g.,"))

    def test_structured_note_and_literal_title(self):
        data, links = packet(), evidence()
        title = r"Tides *and* Time <3 & \*"
        work = links["B"]["verified"]
        work.update(kind="note", title=title, authors="")
        data["authorities"][1]["citation"] = f"Note, {title}, 7 Harbor Journal of Law 8 (2020)"
        item = self.gate(data, links)["records"]["authorities"][1]
        self.assertEqual(item["kind"], "note")
        self.assertEqual(item["citation"], [
            {"text": "Note, ", "italic": False}, {"text": title, "italic": True},
            {"text": ", 7 Harbor Journal of Law 8 (2020)", "italic": False},
        ])

    def test_sort_records_without_reordering_packet(self):
        data = packet()
        data["authorities"].reverse()
        delivery = self.gate(data, evidence())
        self.assertEqual([a["rank"] for a in delivery["authorities"]], [2, 1])
        self.assertEqual([(a["rank"], a["pin"]) for a in delivery["records"]["authorities"]], [(1, "42"), (2, "12")])

    def test_record_search_and_refusal(self):
        links = evidence()
        links["A"]["verified"].pop("textUrl")
        links["B"]["verified"].pop("doi")
        links["B"]["search"] = {"citation": ARTICLE, "url": SEARCH}
        case, article = self.gate(packet(), links)["records"]["authorities"]
        self.assertEqual((case["source"]["kind"], case["source"]["address"]), ("record", RECORD))
        self.assertNotIn("record", case)
        self.assertEqual((article["source"]["kind"], article["source"]["match"]), ("search", ""))
        links["B"]["search"]["citation"] = ARTICLE.replace("Journal", "J.")
        item = self.gate(packet(), links)["records"]["authorities"][1]
        self.assertEqual((item["source"]["match"], item["source"]["address"]), ("journal", SEARCH))
        data = packet()
        data["authorities"][1]["citation"] = "Mira Alder, Tides (2020)"
        links["B"]["verified"] = dict(kind="book", authors="Mira Alder", title="Tides", year="2020")
        links["B"]["search"]["citation"] = "M. Alder, Tides (2020)"
        item = self.gate(data, links)["records"]["authorities"][1]
        self.assertEqual((item["kind"], item["source"]["match"]), ("book", "book"))
        links["B"]["search"]["citation"] = "Other Work (2001)"
        source = self.gate(data, links)["records"]["authorities"][1]["source"]
        self.assertEqual((source["kind"], source["reason"], source["match"]), ("none", "other_citation", ""))

    def test_named_failures_before_file_creation(self):
        data = packet()
        data["limitations"] = ["\x00"]
        self.gate(data, output=False)
        self.gate(data, error="records.limits[0]")
        data = packet()
        data["authorities"][0]["support"]["text"] = "\x00"
        self.gate(data, error="records.authorities[0].support.text")
        links = evidence()
        links["A"]["verified"]["recordUrl"] += "/%zz"
        self.gate(packet(), links, error="records.authorities[0].record.address")
        data = packet()
        data["authorities"][1]["signal"] = True
        self.gate(data, error="records.authorities[1].signal")

    def test_existing_output_is_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "existing.json"
            path.write_text("already here")
            result = subprocess.run([sys.executable, str(GATE), "-", "--output", str(path)],
                                    input=json.dumps(packet()), cwd=tmp, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("could not create delivery packet", result.stderr)
            self.assertEqual(path.read_text(), "already here")

    def test_closed_lists_types_and_source_consistency(self):
        delivery = self.gate(packet(), evidence())
        for path, bad in (("kind", "scholarship"), ("rank", True), ("signal", "none"),
                          ("opinionPart", "other"), ("support.mode", "quote"), ("citation", []),
                          ("verification.opened", 1), ("verification.level", "ready"),
                          ("source.match", "book"), ("source.reason", "none_returned"),
                          ("source.kind", "none"), ("source.address", "")):
            with self.subTest(path=path):
                changed = deepcopy(delivery)
                obj = changed["records"]["authorities"][0]
                *parents, name = path.split(".")
                for key in parents:
                    obj = obj[key]
                obj[name] = bad
                with self.assertRaisesRegex(ValueError, r"records\.authorities\[0\]"):
                    validate_records(changed)
        delivery = self.gate(packet())
        source = delivery["records"]["authorities"][0]["source"]
        for kind, reason in (("none", ""), ("none", "unknown"), ("search", "not_web_address")):
            source.update(kind=kind, reason=reason)
            with self.assertRaisesRegex(ValueError, r"source\.(address|reason)"):
                validate_records(delivery)


if __name__ == "__main__":
    unittest.main()

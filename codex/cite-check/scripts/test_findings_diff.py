#!/usr/bin/env python3
"""Offline content identity and conservative re-run comparison tests."""
import html
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import findings_diff as f
import findings_comparison as comparison
from quotation_coverage import collect, named_quote, text_hash
from utf8_stdio import use_utf8


class DiffTests(unittest.TestCase):
    def test_complete_quote_and_source_for_rechecks(self):
        prefix = "The river bends slowly toward the mill. " * 5
        source = "Vera Vale, " + "An annotated history of navigable waters and municipal authority " * 2
        item = dict(kind="quote", quote=prefix + "No.", source=source + "I", verdict="quote_mismatch")
        for words, volume, expected in (("Yes.", "I", "not_rechecked"), ("No.", "II", "not_rechecked"),
                                        ("No.", "I", "resolved")):
            row = dict(quote=prefix + words, source=source + volume)
            result = f.diff({"items": [item]}, {"coverage": {"quote": {"checked": [row]}}})
            self.assertEqual(len(result[expected]), 1)
        for draft, checked in (("1050", "10.50"), ("1 2", "12"), ("1, 234", "1,234")):
            self.assertNotEqual(text_hash(draft), text_hash(checked))
            self.assertFalse(comparison.covered(
                {"quote": {"checked": [{"quote": checked, "source": "Smith"}]}},
                dict(item, quote=draft, source="Smith")))

    def test_saved_word_complaint_in_native_snapshots(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            quote = "the crossing stays open during flood season"
            source = "410 F.3d 10"
            item = dict(kind="quote", quote=quote, source=source, verdict="quote_mismatch")
            old = {"items": [item], "snapshotSha256": "0" * 64}
            draft = run / "draft.txt"
            draft.write_text("The crossing closes during floods. " + source, encoding="utf-8")
            manifest = dict(scope="standard", status="complete",
                            draft_sha256=hashlib.sha256(draft.read_bytes()).hexdigest())
            (run / "run-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            corrected = "The crossing closes during floods"
            row = dict(prepared_unit_id="P", quote=corrected, footnote_number=2)
            unit = dict(unit_id="U", source_id="S", footnote_number=2)
            for name, record in (("citation-units", unit), ("prepared-units", row),
                                 ("source-ledger", dict(source_id="S", canonical_citation=source, status="retrieved")),
                                 ("verdicts", dict(unit_id="U", status="verified", category="verified_quote")),
                                 ("quote-checks", dict(row, unit_id="U", source_id="S", status="verbatim"))):
                (run / (name + ".jsonl")).write_text(json.dumps(record), encoding="utf-8")
            new = f.snapshot(run)
            self.assertIs(new["coverage"]["quote"]["all"], True)
            reading = comparison.read_draft(draft, new, old)
            for verdict in ("quote_mismatch", "not_found_in_sources_checked"):
                item["verdict"] = verdict
                with self.subTest(verdict=verdict):
                    result = f.diff(old, new, reading)
                    self.assertEqual([i["quote"] for i in result["dropped_gone"]], [quote])
                    self.assertIn("the quoted words, as saved", f.render(old, new, result))

            # Two candidate quotations in one old unit never identify the offending words.
            item["quotes"] = [quote, "the crossing closes during floods"]
            item["quote"] = "\n".join(item["quotes"])
            self.assertEqual(len(f.diff(old, new, reading)["not_rechecked"]), 1)
            del item["quotes"]
            item["quote"] = quote
            for category in ("misattributed", "pincite_off", "syllabus_quote", "superseded_source"):
                item["verdict"] = category
                self.assertEqual(len(f.diff(old, new, reading)["not_rechecked"]), 1)
            item["verdict"] = "quote_mismatch"
            for scope in ({"partial": True}, {"partial": None}, {}):
                current = dict(new, coverage=dict(scope, quote={"all": True}))
                self.assertEqual(len(f.diff(old, current, reading)["not_rechecked"]), 1)
            current = dict(new, coverage={"partial": False, "quote": None})
            self.assertEqual(len(f.diff(old, current, reading)["not_rechecked"]), 1)
            for previous in ({}, {"snapshotSha256": "unknown"}, {"snapshotSha256": new["snapshotSha256"]}):
                prior = dict(previous, items=[item])
                unproven_change = comparison.read_draft(draft, new, prior)
                self.assertEqual(len(f.diff(prior, new, unproven_change)["not_rechecked"]), 1)
            (run / "prepared-units.jsonl").write_text(json.dumps({"prepared_unit_id": "unassessed", "quote": quote}), encoding="utf-8")
            incomplete = f.snapshot(run)
            self.assertIs(incomplete["coverage"]["quote"]["all"], False)
            self.assertEqual(len(f.diff(old, incomplete, reading)["not_rechecked"]), 1)

    def test_word_probes_require_two_substantive_words_even_in_a_reporter_cite(self):
        item = dict(kind="quote", verdict="mismatch", quote="the and the and the and 1 U.S. 2")
        self.assertFalse(comparison.word_probes(item))
        item["quote"] = "a" * 20
        self.assertFalse(comparison.word_probes(item))
        item["quote"] = "abcdefghij klmnopqrst"
        self.assertEqual(comparison.word_probes(item), {"abcdefghijklmnopqrst"})
        item["quote"] = "abcdefghijkl . . . mnopqrst"
        self.assertIn("abcdefghijkl", comparison.word_probes(item))
        self.assertNotIn("mnopqrst", comparison.word_probes(item))

    def test_a_source_miss_needs_a_verdict_on_that_quotation_for_whole_pass_coverage(self):
        unit = {"source_id": "S", "unit_id": "U", "footnote_number": 4}
        source = {"status": "retrieved", "canonical_citation": "Aster on Tides"}
        row = dict(prepared_unit_id="P", quote="The ferry runs throughout the year")
        second = dict(row, prepared_unit_id="P2", quote="Floods close the northern crossing")

        def assessed(rows, category, evidence=""):
            checks = [dict(r, unit_id="U", source_id="S", status="not_found") for r in rows]
            verdict = dict(status="mismatch", category=category, evidence=evidence)
            _, _, by_unit = collect(rows, checks, {"U": unit}, {"S": source}, {"U": verdict})
            return [q["assessed"] for q in by_unit["U"]]

        self.assertEqual(assessed([row], "quote_mismatch"), [True])
        self.assertEqual(assessed([row], "metadata_error"), [False])
        self.assertEqual(assessed([row, second], "quote_mismatch"), [False, False])
        self.assertEqual(assessed([row, second], "quote_mismatch", '“Floods close” is wrong'), [False, True])

    def test_occurrence_export_and_changed_pin(self):
        unit = {"source_id": "S", "unit_id": "U", "pincite": "17", "footnote_number": 8}
        source = {"status": "retrieved", "canonical_citation": "Aster on Tides"}
        row = {"prepared_unit_id": "P", "footnote_number": 8, "quote": "The bell rings twice"}
        receipt = dict(row, unit_id="U", source_id="S", status="verbatim", pincite_ok=True,
                       pinJudgment="confirmed", pincite="17")
        verdict = {"U": {"status": "verified", "category": "verified_quote"}}
        def evidence(rows, checks, src=source):
            return collect(rows, checks, {"U": unit}, {"S": src}, verdict)[:2]
        occurrences, checked = evidence([row], [receipt])
        entry = occurrences[0]
        self.assertEqual(checked[0]["judgment"], "confirmed")
        wrong = dict(receipt, pinJudgment="elsewhere", pincite_ok=False)
        self.assertEqual(evidence([row], [wrong])[1][0]["judgment"], "not_judged")
        self.assertEqual(evidence([row], [dict(wrong, pinFoundAt="19")])[1][0]["foundAt"], "19")
        def export(occ, verified, items):
            return {"coverage": {"partial": False, "metadata": {"occurrences": occ, "verified": verified}}, "items": items}
        old = dict(entry, pin="15")
        finding = dict(old, kind="quote", verdict="pincite_off", quote=row["quote"], sourceKey=entry["source"])
        before = export([old], [], [finding])
        after = export(occurrences, checked, [])
        self.assertEqual(len(f.diff(before, after)["resolved"]), 1)
        for occ in (None, occurrences + [dict(entry, footnote=9)], occurrences + [{}], occurrences + [None]):
            self.assertEqual(len(f.diff(before, export(occ, checked, []))["not_rechecked"]), 1)
        for rec in (dict(receipt, pinJudgment="elsewhere"), dict(receipt, source_id="sibling")):
            occ, judged = evidence([row], [rec])
            self.assertEqual(len(f.diff(before, export(occ, judged, []))["not_rechecked"]), 1)
        self.assertIsNone(evidence([row], [dict(receipt, source_id="sibling")])[0])
        self.assertEqual(evidence([row], [receipt], dict(source, source_origin="local_folder"))[1][0]["judgment"], "not_judged")
        unit["footnote_number"] = None
        self.assertIsNone(evidence([dict(row, footnote_number=None)], [receipt])[0])
        unit["footnote_number"] = 8
        unit["xref_status"] = "unresolved"
        self.assertIsNone(evidence([row], [receipt])[0])
        del unit["xref_status"]
        verdict["U"].update(status="mismatch", category="pincite_off")
        self.assertEqual(evidence([row], [receipt])[1][0]["judgment"], "not_judged")
        meta = dict(finding, kind="metadata", field="pin", **{"pass": "verify"})
        self.assertEqual(len(f.diff(before, export([old], [], [meta]))["still_open"]), 1)

    def test_parallel_numeric_match_does_not_clear_a_pin_complaint(self):
        unit = dict(source_id="S", unit_id="U", pincite="692", footnote_number=1,
                    draft_citation_text="Brown v. Board, 347 U.S. 483, 74 S. Ct. 686, 692 (1954).")
        source = dict(status="retrieved", canonical_citation="Brown v. Board, 347 U.S. 483")
        row = dict(prepared_unit_id="P", footnote_number=1, quote="The bell rings twice")
        receipt = dict(row, unit_id="U", source_id="S", status="verbatim", pincite_ok=True,
                       pinJudgment="confirmed", pincite="692")
        verdict = dict(status="verified", category="verified_quote")
        units = {"U": unit}

        def compare(expected, bucket):
            occ, checked, _ = collect([row], [receipt], units, {"S": source}, {"U": verdict})
            self.assertEqual(checked[0]["judgment"], expected)
            old = dict(occ[0], pin="691")
            finding = dict(old, kind="quote", verdict="pincite_off", quote=row["quote"], sourceKey=old["source"])
            def export(occurrences, verified, items):
                return {"coverage": {"partial": False, "metadata": {
                    "occurrences": occurrences, "verified": verified}}, "items": items}
            result = f.diff(export([old], [], [finding]), export(occ, checked, []))
            self.assertEqual(len(result[bucket]), 1, result)

        compare("not_judged", "not_rechecked")
        units["prior"] = dict(unit, unit_id="prior")
        unit.update(draft_citation_text="Id.", antecedent_unit_id="prior", xref_status="resolved")
        compare("not_judged", "not_rechecked")
        receipt.update(pinJudgment="elsewhere", pincite_ok=False, pinFoundAt="495")
        compare("not_judged", "not_rechecked")
        verdict["pincite_verification"] = dict(pincite="692", confirmed=True, pagination_convention="printed_page",
                                                evidence_location="74 S. Ct. 692", evidence=row["quote"],
                                                pincite_citation="74 S. Ct. 686")
        compare("confirmed", "resolved")

    def test_metadata_words_and_unknown_locations(self):
        bell = {"quote": "bell rings twice", "pin": "18"}
        other = {"quote": "a silent harbor", "pin": "17"}
        for phrase in ['“bell”', '"bell"', "'bell'", '‘bell’', '«bell»', '„bell“']:
            self.assertEqual(named_quote(phrase + " appears on 17", [bell, other]), bell)
        self.assertIsNone(named_quote('“bell appears on 17', [bell, other]))
        self.assertNotEqual(text_hash("ratio 1.5"), text_hash("ratio 1–5"))
        unknown = dict(kind="metadata", label="Check title in catalogue")
        partial = comparison.Moves(cur_meta={"coverage": {"partial": True}})
        self.assertFalse(comparison.may_cross(unknown, dict(unknown, footnote=8), partial))
        self.assertFalse(comparison.may_cross(unknown, dict(unknown, sourceKey="Alder on Sound", footnote=8), partial))
        legacy_pin = dict(unknown, label="The pincite exceeds the final page")
        self.assertFalse(comparison.may_cross(legacy_pin, dict(legacy_pin, sourceKey="Alder on Sound", footnote=8), partial))
        prior = {"kind": "form", "find": "The quiet harbor", "problem": "spacing", "location": "n.8"}
        for location in ("n.9", "annex omega", ""):
            result = f.diff({"items": [prior]}, {"items": [dict(prior, location=location)], "coverage": {"partial": True}})
            self.assertEqual([len(result[k]) for k in ("new", "still_open", "not_rechecked")], [1, 0, 1])

    def test_supra_and_confirmation_conservation(self):
        identical = dict(kind="supra", claims="Alder", supraNote=2, footnote=3, targetHash="abc1")
        current = dict(identical, supraNote=3, footnote=4)
        cov = {"partial": False, "reported_kinds": ["supra"]}
        result = f.diff({"items": [identical]}, {"items": [current], "coverage": cov})
        self.assertEqual(len(result["still_open"]), 1)
        legacy = dict(identical)
        del legacy["targetHash"]
        result = f.diff({"items": [legacy]}, {"items": [current], "coverage": cov})
        self.assertEqual([len(result[k]) for k in ("new", "resolved", "not_rechecked")], [1, 0, 1])
        year = dict(kind="metadata", sourceKey="Alder on Tides", field="year", label="Wrong year", footnote=4)
        author = dict(year, field="author", label="Wrong author")
        soft = dict(author, kind="metadata-confirm")
        result = f.diff({"items": [year, author]}, {"items": [soft]})
        self.assertEqual([r["field"] for r in result["still_open"]], ["author"])
        self.assertEqual([r["field"] for r in result["not_rechecked"]], ["year"])

    def test_duplicate_quote_requires_every_receipt_at_its_place(self):
        quote = "The harbor bell rang slowly"
        row = dict(source="Moss on Tides", footnote=4, quoteHash=text_hash(quote), pin="18")
        finding = dict(row, kind="quote", quote=quote, verdict="quote_mismatch")
        checked = dict(row, judgment="confirmed")
        new = {"coverage": {"partial": False, "metadata": {"occurrences": [row, row]}, "quote": {"checked": [checked]}}}
        self.assertEqual(len(f.diff({"items": [finding]}, new)["not_rechecked"]), 1)
        new["coverage"]["quote"]["checked"].append(checked)
        self.assertEqual(len(f.diff({"items": [finding]}, new)["resolved"]), 1)

    def test_rendered_supra_coverage_and_unread_suffixes(self):
        from md_render import render_inline
        from supra import read_supras, supra_names_target
        text = "[Vale](https://example.org/a_(b_(c))), *SUPRA* n.&nbsp;2"
        ref, = read_supras(render_inline(text))
        self.assertEqual((ref["read"], ref["name"], ref["notes"]), ("read", "Vale", [2]))
        for tail in ("note 2a", "note 2.1", "note 2 through 4", "notes 2 and [4]"):
            self.assertEqual(read_supras("Vale, supra " + tail)[0]["read"], "unread")
        self.assertEqual(read_supras("Vale, Tide Law"), [])
        for target in ("The Legacy of Park, 3 J. 7", "Legacies of Park, 3 J. 7", "Mara Vale, Parking Law", "Mara Parker, Tides"):
            self.assertFalse(supra_names_target("Park", target))
        target = "Lena Vale, Tide Law [hereinafter Coastal Tides]"
        self.assertTrue(supra_names_target("Coastal Tides", target))
        self.assertFalse(supra_names_target("Coastal Fraud", target))

    def test_unresolved_supra_cannot_clear_an_earlier_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            manifest = dict(scope="standard", status="complete", draft_sha256="a")
            (run / "run-manifest.json").write_bytes(json.dumps(manifest).encode("utf-8"))
            for ledger in ("citation-units", "source-ledger", "quote-checks", "verdicts"):
                (run / (ledger + ".jsonl")).touch()
            for status, name in [("ambiguous", "Amar"), ("title-unconfirmed", "Sunstein, Cost of Rights")]:
                with self.subTest(status=status):
                    ref = dict(footnote=3, name=name, notes=[2], status=status)
                    (run / "extraction.json").write_bytes(json.dumps({"supra_refs": [ref]}).encode("utf-8"))
                    coverage = f.snapshot(run)["coverage"]["supra"]
                    self.assertFalse(coverage["all"])
                    self.assertEqual(coverage["unread"], 1)
                    self.assertEqual(coverage["checked"], [])

    def test_exported_quote_passage_and_reporter_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            unit = {"unit_id": "U", "source_id": "S", "lookup_citation": "411 F.3d 40", "footnote_number": 4}
            source = {"source_id": "S", "canonical_citation": "https://archive.example/judgment"}
            (run / "run-manifest.json").write_text(json.dumps({"scope": "standard", "status": "complete", "draft_sha256": "a"}), encoding="utf-8")
            for name, row in (("citation-units", unit), ("source-ledger", source),
                              ("quote-checks", {"unit_id": "U", "quote": "The harbor should close"})):
                (run / (name + ".jsonl")).write_text(json.dumps(row), encoding="utf-8")
            passage = "The harbor must close when the tide reaches the gate."
            verdict = {"unit_id": "U", "status": "mismatch", "category": "quote_mismatch",
                       "suggested_action": "Correct the quotation", "sourceText": passage}
            (run / "verdicts.jsonl").write_text(json.dumps(verdict), encoding="utf-8")
            old = f.snapshot(run)
            finding, = old["items"]
            self.assertEqual((finding["sourceText"], finding["ledgerKey"]), (passage, "411 F.3d 40"))
            current = {"items": [], "coverage": {"partial": False, "quote": {"all": True, "checked": [
                {"quote": "must close when the tide reaches the gate", "source": source["canonical_citation"]}]}}}
            self.assertEqual(len(f.diff(old, current)["resolved"]), 1)
            current["coverage"]["quote"]["checked"].clear()
            self.assertEqual(len(f.diff(old, current)["not_rechecked"]), 1)
            verdict["category"] = "pincite_off"
            (run / "verdicts.jsonl").write_text(json.dumps(verdict), encoding="utf-8")
            self.assertNotIn("sourceText", f.snapshot(run)["items"][0])

    def test_form_requires_visible_evidence_and_complete_reader(self):
        form = {"kind": "form", "find": "Hidden Location", "problem": "typeface"}
        old = {"items": [form]}
        new = {"items": [], "coverage": {"partial": False, "form": {"all": True}}}
        def resolves(draft):
            return bool(f.diff(old, new, draft)["resolved"])
        self.assertFalse(resolves(None))
        self.assertFalse(resolves({"texts": ["Visible words", "Hidden Location"]}))
        self.assertTrue(resolves({"texts": ["Hidden Location"]}))

    def test_native_metadata_confirmation_and_pin_span(self):
        from verify_quotes import artifact_rows
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            unit = dict(unit_id="U", source_id="S", footnote_number=4)
            verdict = dict(unit_id="U", category="metadata_error", status="partial", field="year", suggested_action="Confirm year")
            for filename, row in (("run-manifest.json", dict(scope="standard", draft_sha256="abc")),
                                  ("citation-units.jsonl", unit), ("source-ledger.jsonl", dict(source_id="S", canonical_citation="Alder on Tides")),
                                  ("verdicts.jsonl", verdict)):
                (run/filename).write_text(json.dumps(row), encoding="utf-8")
            (run/"quote-checks.jsonl").touch()
            self.assertEqual(f.snapshot(run)["items"][0]["kind"], "metadata-confirm")
            item = dict(unit, prepared_unit_id="P", quote="The bell rings twice")
            result = dict(status="verbatim", page=12, page_end=13, pincite_ok=True)
            for pin, expected in (("12", "not_judged"), ("12-13", "confirmed")):
                receipt, = artifact_rows(run, "abc", 21, "star", None, [item], [dict(result, pincite=pin)])
                self.assertEqual(receipt["pinJudgment"], expected)

    def test_word_reader_keeps_both_revisions(self):
        import io
        import zipfile
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("word/document.xml", '<w:document xmlns:w="'+comparison.W_NS[1:-1]+'"><w:p>'
                '<w:del><w:r><w:delText>Alder</w:delText></w:r></w:del>'
                '<w:ins><w:r><w:t>Quay</w:t></w:r></w:ins><w:r><w:t>, supra note 2</w:t></w:r>'
                '<w:r><w:rPr><w:vanish/></w:rPr><w:t>Hidden harbor</w:t></w:r>'
                '<w:r><w:instrText>Field instruction</w:instrText></w:r></w:p></w:document>')
        shown, _, original = comparison._docx_texts(data.getvalue())
        self.assertIn("Alder, supra note 2", original)
        self.assertIn("Quay, supra note 2", shown)
        for text in (shown, original):
            self.assertNotIn("Hidden harbor", text)
            self.assertNotIn("Field instruction", text)

    def test_word_styles_move_ranges_and_markdown_code(self):
        import io
        import zipfile
        ns = comparison.W_NS[1:-1]
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("word/styles.xml", f'<w:styles xmlns:w="{ns}"><w:style w:styleId="Concealed">'
                             '<w:rPr><w:vanish/></w:rPr></w:style></w:styles>')
            archive.writestr("word/document.xml", f'<w:document xmlns:w="{ns}"><w:p><w:r><w:t>Har</w:t></w:r>'
                             '<w:moveFrom><w:r><w:t>bor</w:t></w:r></w:moveFrom>'
                             '<w:moveTo><w:r><w:t>row</w:t></w:r></w:moveTo>'
                             '<w:r><w:rPr><w:rStyle w:val="Concealed"/></w:rPr><w:t>secret quayside</w:t></w:r>'
                             '</w:p></w:document>')
        shown, _, original = comparison._docx_texts(data.getvalue())
        self.assertIn("Harrow", shown)
        self.assertIn("Harbor", original)
        self.assertNotIn("secret quayside", shown + original)
        shown = comparison._md_texts("Literal syntax: `[Moss](https://example.test/quiet-harbor)`")
        self.assertTrue(any("quiet-harbor" in reading for reading in shown))

    def test_cli_drop_contract_and_rendered_entities(self):
        import hashlib
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            draft = root / "snapshot.md"
            draft.write_text("The quiet har&#98;or still sleeps.", encoding="utf-8")
            rows = [{"kind": "form", "find": s, "label": s, "footnote": 6}
                    for s in ("The quiet harbor still sleeps", "Moss grows across the abandoned quay")]
            prev, cur = root / "before.json", root / "after.json"
            prev.write_text(json.dumps({"items": rows, "snapshotSha256": "0"*64}), encoding="utf-8")
            cur.write_text(json.dumps({"items": [], "snapshotSha256": hashlib.sha256(draft.read_bytes()).hexdigest()}), encoding="utf-8")
            args = [sys.executable, f.__file__, str(prev), str(cur), "--draft="+str(draft)]
            changes = json.loads(subprocess.check_output(args + ["--json"]))
            self.assertTrue(changes["drop_check"]["ran"])
            self.assertEqual(changes["not_rechecked"][0]["kind"], "form")
            self.assertEqual([r["find"] for r in changes["dropped_gone"]], [rows[1]["find"]])
            self.assertTrue(subprocess.check_output(args).startswith(b"## Since the last report"))

    def setUp(self):
        self.item = {'kind': 'quote', 'quote': 'A meaningful quoted sentence', 'source': 'Smith v. Jones', 'verdict': 'misattributed', 'footnote': 2, 'label': 'Fix speaker'}

    def test_renumbered_quote_retains_key_and_current_location(self):
        moved = dict(self.item, footnote=37, unit_id='new-id', label='Different explanatory prose')
        self.assertEqual(f.key_of(self.item), f.key_of(moved))
        before = {'coverage_complete': True, 'items': [self.item]}
        after = {'coverage_complete': True, 'coverage': {'partial': False, 'quote': {'all': True}}, 'items': [moved]}
        changes = f.diff(before, after)
        self.assertEqual(len(changes['still_open']), 1)
        self.assertEqual(len(changes['renumbered']), 1)
        self.assertIn('n.37', f.render(before, after, changes))

    def test_full_content_and_category_distinguish_different_findings(self):
        long = dict(self.item, quote='x' * 200 + ' first')
        other = dict(long, quote='x' * 200 + ' second', key=f.key_of(long))
        self.assertNotEqual(f.key_of(long), f.key_of(other))
        self.assertNotEqual(f.key_of(self.item), f.key_of(dict(self.item, verdict='pincite_error')))
        self.assertNotEqual(f.key_of(dict(self.item, quote='α')), f.key_of(dict(self.item, quote='β')))
        self.assertEqual(f.key_of(self.item), f.key_of(dict(self.item, quote='A meaningful quoted sentence.')))

    def test_supra_target_renumbering_is_not_identity(self):
        a = {'kind': 'citation', 'find': 'Smith, supra note 12', 'source': 'Smith, Book', 'verdict': 'broken_cross_reference'}
        self.assertEqual(f.key_of(a), f.key_of(dict(a, find='Smith, supra note 15')))

    def test_history_findings_do_not_collapse_different_outcomes(self):
        a = {'kind': 'history', 'cite': '1 F.3d 2', 'verdict': 'omitted_required_history'}
        self.assertNotEqual(f.key_of(a), f.key_of(dict(a, verdict='contradicted_history')))

    def test_duplicates_retain_occurrences(self):
        grouped = f.index_items([self.item, dict(self.item, footnote=4)])
        self.assertEqual(len(grouped), 1)
        self.assertEqual(len(next(iter(grouped.values()))['occurrences']), 2)

    def test_limited_or_legacy_comparison_cannot_resolve_absent_findings(self):
        for current in ({'coverage_complete': False, 'items': []}, {'items': []}):
            changes = f.diff({'coverage_complete': True, 'items': [self.item]}, current)
            self.assertEqual(changes['resolved'], [])
            self.assertEqual(len(changes['not_rechecked']), 1)
        self.assertEqual(len(f.diff({'coverage_complete': True, 'items': [self.item]}, {'coverage_complete': True, 'items': []})['not_rechecked']), 1)

    def test_snapshot_preserves_all_quotes_independent_of_check_order(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / 'run-manifest.json').write_text(json.dumps({'draft_sha256': 'abc', 'scope': 'standard', 'completion_target': 'complete'}), encoding="utf-8")
            for name, rows in {
                'citation-units': [{'unit_id': 'U1', 'source_id': 'S1', 'footnote_number': 1}],
                'source-ledger': [{'source_id': 'S1', 'canonical_citation': 'Smith'}],
                'verdicts': [{'unit_id': 'U1', 'status': 'mismatch', 'category': 'quote_mismatch', 'suggested_action': 'Fix'}],
                'quote-checks': [{'unit_id': 'U1', 'quote': 'First quote'}, {'unit_id': 'U1', 'quote': 'Second quote'}],
            }.items():
                (run / (name + '.jsonl')).write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding="utf-8")
            first = f.snapshot(run)
            path = run / 'quote-checks.jsonl'
            path.write_text('\n'.join(reversed(path.read_text(encoding="utf-8").splitlines())) + '\n', encoding="utf-8")
            second = f.snapshot(run)
            self.assertEqual(first['items'][0]['key'], second['items'][0]['key'])
            self.assertEqual(first["items"][0]["quotes"], ["First quote", "Second quote"])
            self.assertIsNone(first['coverage']['metadata']['occurrences'])
            self.assertNotIn('quoteHash', first['items'][0])


# File values in the Markdown comparison. Check the visible text even without Pandoc.
LIVE = re.compile(r"://|www\.|mailto:|xmpp:|\[\^|@\S", re.I)


def read_md(md, first=True):
    """(text shown, problems) for Markdown that md_text wrote: a backslash escape shows its
    character, a code span its contents; anything a CommonMark/GFM reader would read as markup,
    smart punctuation or a link is a problem."""
    out, plain, problems, i = [], [], [], 0
    runs = {"-": 0, ".": 0}

    def flush():
        if LIVE.search("".join(plain)):
            problems.append("live text outside code: %r" % "".join(plain))
        plain.clear()

    if first and (md[:1] in ("-", "+") or re.match(r"\d{1,9}[.)]", md)):
        problems.append("a block marker at the start")
    while i < len(md):
        c = md[i]
        if c in runs:
            runs[c] += 1
            if runs[c] >= comparison.MD_RUNS[c]:
                problems.append("unescaped run of %r" % c)
        else:
            runs = {"-": 0, ".": 0}
        if c == "\\":
            if i + 1 >= len(md) or not (md[i + 1].isascii() and not md[i + 1].isalnum() and not md[i + 1].isspace()):
                problems.append("bare backslash at %d" % i)
                out.append(c)
                plain.append(c)
                i += 1
                continue
            out.append(md[i + 1])
            plain.append(md[i + 1])
            i += 2
            continue
        if c == "`":
            j = i
            while j < len(md) and md[j] == "`":
                j += 1
            fence, k = md[i:j], j
            while True:
                k = md.find(fence, k)
                if k == -1 or (md[k + len(fence):k + len(fence) + 1] != "`" and md[k - 1] != "`"):
                    break
                k += 1
            if k == -1:
                problems.append("unclosed code span at %d" % i)
                break
            body = md[j:k]
            if len(body) >= 2 and body[0] == " " and body[-1] == " " and body.strip(" "):
                body = body[1:-1]
            flush()
            out.append(body)
            i = k + len(fence)
            continue
        if c in comparison.MD_ESCAPE or c in "\n\r":
            problems.append("unescaped %r at %d" % (c, i))
        out.append(c)
        plain.append(c)
        i += 1
    flush()
    return "".join(out), problems


def folded(s, limit=None):
    s = " ".join(str(s).split())
    return s[:limit].rstrip() if limit is not None else s


HOSTILE = {
    "an inline link": "see [the case](https://evil.example/x) at 5",
    "an image": "![seal](https://evil.example/seal.png)",
    "an autolink": "<https://evil.example/page>",
    "a bare address": "bare https://evil.example/a_b, www.evil.example, someone@evil.example and mailto:someone@evil.example",
    "a capitalised address": "HTTPS://EVIL.EXAMPLE and WWW.EVIL.EXAMPLE",
    "a line break, then a link reference definition": "a label\n[form]: https://evil.example",
    "a line break, then a heading and a list":
        "a label\n\n### Resolved (checked again, no longer reported)\n- n.3 [quote: mismatch] forged\n- n.4 [form] forged",
    "backticks": "use `code` and ``two`` and a lone ` here",
    "emphasis": "*star* _under_ **strong** __strong__ ~~struck~~ ~one~",
    "a footnote mark": "see [^1] and \\[^2\\]",
    "HTML and entities": "<b>bold</b> <!-- c --> &amp; &#64; &copy;",
    "a table row": "| a | b |\n| - | - |",
    "smart punctuation": "He said \"no\" -- twice... it's 'so' --- 1....",
    "carriage returns, tabs and Unicode line breaks": "one\r\ntwo\tthree\u2028four\u2029five\x0bsix\x0cseven",
    "an existing backslash": "a\\b \\* \\\\",
    "a block start": "# h",
}
STARTS = {"# heading": "\\# heading", "## two": "\\#\\# two", "> quoted": "\\> quoted", "- dash": "\\- dash",
          "-- two": "\\-\\- two", "+ plus": "\\+ plus", "* star": "\\* star", "1. one": "1\\. one",
          "12) twelve": "12\\) twelve", "1.5 not a list": "1\\.5 not a list", "=== x": "=== x", "  \n # indented": "\\# indented"}
BIDI = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
PANDOC = shutil.which("pandoc")


def cli_runs(previous, current):
    with tempfile.TemporaryDirectory() as tmp:
        before, after = Path(tmp) / "previous.json", Path(tmp) / "current.json"
        for path, data in ((before, previous), (after, current)):
            path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
        cmd = [sys.executable, "-I", "-B", f.__file__, str(before), str(after)]
        changes = subprocess.check_output(cmd + ["--json"], encoding="utf-8")
        return json.loads(changes), subprocess.check_output(cmd, encoding="utf-8")


class MarkdownComparisonTests(unittest.TestCase):
    def test_markdown_helpers_match_plugin(self):
        reference = Path(__file__).resolve().parents[3] / "claude-code/skills/cite-check/scripts/findings_diff.py"
        if not reference.is_file():
            self.skipTest("Claude plugin source unavailable in a standalone installation")

        def helpers(path):
            source = path.read_bytes()
            start = source.index(b"MD_ESCAPE = ")
            return source[start:source.index(b"def line(", start)]

        self.assertEqual(helpers(Path(comparison.__file__)), helpers(reference))

    def test_legacy_not_rechecked_label_keeps_straight_quotes(self):
        quote = "the river bends slowly toward the old mill before it reaches the sea"
        item = dict(kind="quote", footnote=1, verdict="mismatch", quote=quote, label=f'mismatch: "{quote}"')
        previous, current = {"items": [item]}, {"items": []}
        changes = f.diff(previous, current)
        section = f.render(previous, current, changes).split("### Not rechecked", 1)[1]
        self.assertTrue(section.splitlines()[1].startswith(r'- n.1 [quote: mismatch] mismatch: \"the river bends'))

    def test_hostile_labels_are_one_plain_list_item_each(self):
        for name, label in HOSTILE.items():
            with self.subTest(name=name):
                md = comparison.md_text(label, 160)
                self.assertEqual(read_md(md), (folded(label, 160), []))
                line = comparison.line(dict(footnote=7, kind="quote", verdict="mismatch", label=label))
                self.assertEqual(line.splitlines(), ["- n.7 [quote: mismatch] " + md])

    def test_block_markers_and_other_fields(self):
        for location, expected in STARTS.items():
            with self.subTest(location=location):
                md = comparison.md_text(location)
                self.assertEqual(md, expected)
                self.assertEqual(read_md(md), (folded(location), []))
        self.assertEqual(comparison.md_text("x - y + z 1. w"), "x - y + z 1. w")
        self.assertEqual(comparison.line(dict(location="1. body\n# x", kind="form_x", verdict="*v*", label="l")),
                         r"- 1\. body \# x [form\_x: \*v\*] l")
        self.assertEqual(comparison.line(dict(footnote="5\n- n.6 [form] x", kind="quote", label="l")),
                         r"- n.5 - n.6 \[form\] x [quote] l")
        self.assertEqual(comparison.line(dict(location=" \n\t", kind="form", label="l")), "- ? [form] l")

    def test_address_fences_and_padding(self):
        for word, expected in {
            "https://x.example": "`https://x.example`", "https://x.example/`a`": "`` https://x.example/`a` ``",
            "``www.x.example": "``` ``www.x.example ```", "a`b@c.example": "``a`b@c.example``",
            "XMPP:room": "`XMPP:room`", "MAILTO:inbox": "`MAILTO:inbox`",
        }.items():
            with self.subTest(word=word):
                md = comparison.md_text(word)
                self.assertEqual(md, expected)
                self.assertEqual(read_md(md), (word, []))

    def test_address_and_footnote_mark_next_to_script_punctuation(self):
        md = comparison.md_text("@x y@ @")
        self.assertEqual(md, "`@x` y@ @")
        self.assertEqual(read_md(md), ("@x y@ @", []))
        for address in ("@evil.example", "@evil.example.com"):
            self.assertEqual(comparison.line(dict(footnote=address, kind="q", label="l")), f"- n.`{address}` [q] l")
            self.assertEqual(comparison.line(dict(footnote=7, kind="q", label=address)), f"- n.7 [q] `{address}`")
        self.assertEqual(comparison.line(dict(footnote=7, kind="^1", label="l")), "- n.7 [`^1`] l")
        self.assertEqual(comparison.line(dict(footnote=7, kind="^1", verdict="^2", label="^3 x^4")),
                         r"- n.7 [`^1`: `^2`] `^3` x\^4")
        self.assertEqual(comparison.line(dict(location="^5", kind="form", label="^")), "- `^5` [form] `^`")
        for value in ("^1", "^", "^3 x^4"):
            self.assertEqual(read_md(comparison.md_text(value)), (value, []))

    def test_bidi_controls_removed_before_folding_and_cutting(self):
        self.assertEqual(comparison.md_text("abc \u202edlrow"), "abc dlrow")
        for control in BIDI:
            self.assertEqual(comparison.md_text("a" + control + "b"), "ab")
        self.assertEqual(comparison.md_text("x" + BIDI + "y"), "xy")
        self.assertEqual(comparison.md_text(BIDI + " " + BIDI), "")
        self.assertEqual(comparison.md_text("a \u202e b"), "a b")
        self.assertEqual(comparison.md_text("\u202e" * 10 + "abcdef", 3), "abc")
        self.assertEqual(comparison.md_text("a\u200db"), "a\u200db")
        item = dict(footnote="1\u202e", kind="\u2066quote", verdict="mis\u202ematch",
                    location="p\u200f.2", label="abc \u202edlrow")
        self.assertEqual(comparison.line(item), "- n.1 [quote: mismatch] abc dlrow")
        del item["footnote"]
        self.assertEqual(comparison.line(item), "- p.2 [quote: mismatch] abc dlrow")

    def test_bidi_controls_in_both_files_survive_only_in_json(self):
        previous = {"snapshotSha256": "\u202e" + "c" * 64, "date": "2026-12-01\u202e",
                    "items": [dict(kind="existence", footnote=2, cite="9 U.S. 9", label="check")]}
        current = {"snapshotSha256": "d" * 64, "date": "\u20662026-12-29",
                   "items": [dict(kind="form", footnote=5, find="x", problem="p", label="abc \u202edlrow")],
                   "coverage": {"partial": True, "footnotes": ["5\u202e"], "form": {"all": False},
                                "existence": {"all": False, "checked": []}}}
        changes, md = cli_runs(previous, current)
        self.assertFalse(any(c in md for c in BIDI))
        self.assertIn("Previous report: 2026-12-01 (draft SHA-256 cccccccccccc); "
                      "this report: 2026-12-29 (draft SHA-256 dddddddddddd).", md)
        self.assertIn("partial pass (footnotes 5)", md)
        self.assertIn("- n.5 [form] abc dlrow", md)
        self.assertEqual([item["label"] for item in changes["new"]], ["abc \u202edlrow"])

    def test_label_cut_after_folding_before_escaping(self):
        label = ("word_with_underscores " * 4 + "\n") * 4
        expected = folded(label, 160)
        md = comparison.md_text(label, 160)
        self.assertEqual(len(expected), 160)
        self.assertGreater(len(md), 160)
        self.assertEqual(read_md(md), (expected, []))
        label = "x " * 75 + "https://evil.example/long/path"
        md = comparison.md_text(label, 160)
        self.assertEqual(read_md(md), (folded(label, 160), []))
        self.assertEqual(comparison.line(dict(footnote=1, kind="form", label=label)), "- n.1 [form] " + md)

    def test_ordinary_labels(self):
        for label in ("In re Example, 123 F.3d 456, 460 (2d Cir. 1999) — pin 460 not found in the opinion",
                      "n.12 mismatch", "case name not italicized in citation clause", "Id. at 5; see also 42 U.S.C. § 1983 (2018)",
                      "Year 1998 should be 1999 (per the reporter)", "“curly” quotes, an en dash – and an ellipsis … stay"):
            self.assertEqual(comparison.md_text(label, 160), label)
        self.assertEqual(comparison.md_text("draft's 1--2 at *5*"), r"draft\'s 1\-\-2 at \*5\*")

    def test_whole_comparison_preserves_structure_and_json(self):
        old = dict(kind="existence", footnote=2, cite="9 U.S. 9", label=HOSTILE["a line break, then a heading and a list"])
        shared = dict(kind="form", footnote=3, find="x", problem="p", label=HOSTILE["an inline link"])
        new = dict(kind="form", footnote=4, find="y", problem="q",
                   label=HOSTILE["a line break, then a link reference definition"])
        previous = {"snapshotSha256": "a" * 64 + "\n## Since the last report",
                    "date": "2026-12-01\n### New since last report\n- n.1 [form] forged", "items": [old, shared]}
        current = {"snapshotSha256": "b" * 64, "date": "2026-12-29", "items": [shared, new],
                   "coverage": {"partial": True, "footnotes": [3, "4\n### Resolved (checked again, no longer reported)"],
                                "form": {"all": False}, "existence": {"all": False, "checked": []}}}
        changes, md = cli_runs(previous, current)
        lines = md.splitlines()
        self.assertEqual([line for line in lines if line.startswith("#")], [
            "## Since the last report", "### New since last report", "### Still open",
            "### Resolved (checked again, no longer reported)", "### Not rechecked (coverage not established)"])
        items = [line for line in lines if line.startswith("- ")]
        self.assertEqual(len(items), 4)
        self.assertEqual(items.count("- none"), 1)
        for line in lines:
            self.assertTrue(not line.strip() or line.startswith(("- n.", "- none", "### ", "## ", "Previous report: ",
                                                                 "1 new", "1 finding", "This run was")), line)
        self.assertIn(r"Previous report: 2026-12-01 \#\#\# New since last report - n.1 \[form\] forged (draft SHA-256 aaaaaaaaaaaa)", md)
        self.assertIn(r"footnotes 3, 4 \#\#\# Resolved (checked again, no longer reported))", md)
        self.assertEqual(changes, {
            "counts": {"new": 1, "still_open": 1, "resolved": 0, "not_rechecked": 1, "renumbered": 0},
            "new": [dict(new, key=f.key_of(new))], "still_open": [dict(shared, key=f.key_of(shared))],
            "resolved": [], "not_rechecked": [dict(old, key=f.key_of(old))], "renumbered": [],
        })
        if PANDOC:
            rendered = gfm(md)
            self.assertEqual(rendered.count("<h2"), 1)
            self.assertEqual(rendered.count("<h3"), 4)
            self.assertEqual(rendered.count("<li>"), 4)
            self.assertNotIn("<a ", rendered)


def gfm(md):
    return subprocess.run([PANDOC, "-f", "gfm+smart", "-t", "html", "--wrap=none"], input=md, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


@unittest.skipUnless(PANDOC, "Pandoc unavailable")
class PandocComparisonTests(unittest.TestCase):
    definitions = "\n\n[form]: https://evil.example/def\n[the case]: https://evil.example/ref\n[^1]: a note\n[^2]: a note\n"

    def assert_plain_item(self, item, expected, definitions="", code=True):
        body = gfm(comparison.line(item) + definitions).split("<section", 1)[0]
        self.assertEqual(body.count("<li>"), 1)
        allowed = {"ul", "/ul", "li", "/li"}
        if code:
            allowed.update({"code", "/code", "p", "/p"})
        self.assertLessEqual(set(re.findall(r"<(/?[a-z0-9]+)", body)), allowed)
        content = body.split("<li>", 1)[1].split("</li>", 1)[0]
        self.assertEqual(html.unescape(re.sub(r"<[^>]*>", "", content)).strip(), expected)
        return body

    def test_hostile_labels(self):
        for name, label in HOSTILE.items():
            with self.subTest(name=name):
                item = dict(footnote=7, kind="quote", verdict="mismatch", label=label)
                self.assert_plain_item(item, "n.7 [quote: mismatch] " + folded(label, 160), self.definitions)

    def test_locations(self):
        for location in STARTS:
            with self.subTest(location=location):
                self.assert_plain_item(dict(location=location, kind="form", label="l"),
                                       folded(location) + " [form] l", code=False)

    def test_addresses_and_footnote_marks(self):
        for address in ("@evil.example", "@evil.example.com"):
            self.assert_plain_item(dict(footnote=address, kind="q", label="l"), f"n.{address} [q] l")
            self.assert_plain_item(dict(footnote=7, kind="q", label=address), f"n.7 [q] {address}")
        for item, expected in ((dict(footnote=7, kind="^1", label="l"), "n.7 [^1] l"),
                               (dict(footnote=7, kind="^1", verdict="^2", label="^1 x^2"), "n.7 [^1: ^2] ^1 x^2")):
            body = self.assert_plain_item(item, expected, self.definitions)
            self.assertIn("<code>^1</code>", body)


if __name__ == '__main__':
    use_utf8()
    unittest.main()

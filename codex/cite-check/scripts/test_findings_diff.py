#!/usr/bin/env python3
"""Offline content identity and conservative re-run comparison tests."""
import json
from pathlib import Path
import tempfile
import unittest
import findings_diff as f
import findings_comparison as comparison
from quotation_coverage import collect, named_quote, text_hash


class DiffTests(unittest.TestCase):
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
        self.assertTrue(comparison.may_cross(unknown, dict(unknown, sourceKey="Alder on Sound", footnote=8), partial))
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

    def test_native_metadata_confirmation_and_pin_span(self):
        from verify_quotes import artifact_rows
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            unit = dict(unit_id="U", source_id="S", footnote_number=4)
            verdict = dict(unit_id="U", category="metadata_error", status="partial", field="year", suggested_action="Confirm year")
            for filename, row in (("run-manifest.json", dict(scope="standard", draft_sha256="abc")),
                                  ("citation-units.jsonl", unit), ("source-ledger.jsonl", dict(source_id="S", canonical_citation="Alder on Tides")),
                                  ("verdicts.jsonl", verdict)):
                (run/filename).write_text(json.dumps(row))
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
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            draft = root / "snapshot.md"
            draft.write_text("The quiet har&#98;or still sleeps.")
            rows = [{"kind": "form", "find": s, "label": s, "footnote": 6}
                    for s in ("The quiet harbor still sleeps", "Moss grows across the abandoned quay")]
            prev, cur = root / "before.json", root / "after.json"
            prev.write_text(json.dumps({"items": rows, "snapshotSha256": "0"*64}))
            cur.write_text(json.dumps({"items": [], "snapshotSha256": hashlib.sha256(draft.read_bytes()).hexdigest()}))
            args = [sys.executable, f.__file__, str(prev), str(cur), "--draft", str(draft)]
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
            (run / 'run-manifest.json').write_text(json.dumps({'draft_sha256': 'abc', 'scope': 'standard', 'completion_target': 'complete'}))
            for name, rows in {
                'citation-units': [{'unit_id': 'U1', 'source_id': 'S1', 'footnote_number': 1}],
                'source-ledger': [{'source_id': 'S1', 'canonical_citation': 'Smith'}],
                'verdicts': [{'unit_id': 'U1', 'status': 'mismatch', 'category': 'quote_mismatch', 'suggested_action': 'Fix'}],
                'quote-checks': [{'unit_id': 'U1', 'quote': 'First quote'}, {'unit_id': 'U1', 'quote': 'Second quote'}],
            }.items():
                (run / (name + '.jsonl')).write_text(''.join(json.dumps(r) + '\n' for r in rows))
            first = f.snapshot(run)
            path = run / 'quote-checks.jsonl'
            path.write_text('\n'.join(reversed(path.read_text().splitlines())) + '\n')
            second = f.snapshot(run)
            self.assertEqual(first['items'][0]['key'], second['items'][0]['key'])
            self.assertEqual(first["items"][0]["quotes"], ["First quote", "Second quote"])
            self.assertIsNone(first['coverage']['metadata']['occurrences'])
            self.assertNotIn('quoteHash', first['items'][0])


if __name__ == '__main__':
    unittest.main()

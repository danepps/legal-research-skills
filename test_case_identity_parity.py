"""Identical offline CourtListener responses through both hosts and the memo consumer."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
CLAUDE = ROOT / "claude-code/skills/cite-check"
sys.path[:0] = [str(ROOT / "codex/cite-check/scripts"), str(ROOT / "codex/legal-research-memo/scripts"),
                str(CLAUDE.parent / "legal-research")]
from utf8_stdio import use_utf8
import case_history
import check_cite
import courtlistener_treatment
import cl_case_tools


class IdentityTests(unittest.TestCase):
    def setUp(self):
        guard = patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden"))
        guard.start()
        self.addCleanup(guard.stop)

    def test_history_requires_identified_cluster(self):
        cite = "10 Ill. 2d 5"
        for text, status, ids, expected in [
                (cite, 200, [11, 12], None), (cite, 300, [11], None),
                (cite, 200, [], None), (cite, 429, [11], None), (cite, 200, [0], None),
                ("601 U.S. ___", 200, [11], None), ("144 S. Ct. —", 200, [11], None),
                (cite, 200, [11], 11), ("cluster:22", 300, [11], 22)]:
            with self.subTest(text=text, status=status, ids=ids):
                rows = [{"status": status, "clusters": [{"id": n} for n in ids]}]
                def request(url, data=None):
                    if "/citation-lookup/" in url:
                        return rows
                    self.assertIsNotNone(expected)
                    self.assertIn(f"/clusters/{expected}/", url)
                    return {"id": expected}

                with patch.object(cl_case_tools, "request", side_effect=request), \
                        patch.object(cl_case_tools, "search_by_name", return_value=("q", 0, [])), \
                        contextlib.redirect_stderr(io.StringIO()):
                    hit = cl_case_tools.resolve_cluster(text, name="Alpha v. Beta")
                    self.assertEqual(hit and hit["cluster_id"], expected)
                for module, resolve in [(case_history, case_history.resolve),
                                        (courtlistener_treatment, courtlistener_treatment.resolve_cluster)]:
                    with patch.object(module, "request_json", side_effect=request):
                        if expected:
                            self.assertEqual(resolve(text)["id"], expected)
                        else:
                            with self.assertRaises(ValueError):
                                resolve(text)

    def test_empty_clusters_do_not_confirm_identity(self):
        for clusters in ([{}], [{"case_name": "  "}], [{"id": 0}], [None], {"id": 1}):
            row = {"status": 200, "clusters": clusters}
            self.assertEqual(check_cite.lookup_state(row), "unresolved")
            with patch.object(cl_case_tools, "request", return_value=[row]):
                self.assertEqual(cl_case_tools.lookup_cite("10 Ill. 2d 5")["lookup_state"], "unresolved")

    def test_docket_twin_selection(self):
        court, core = "nysd", "23-cv-12345"
        twin = {"court_id": court, "docketNumber": core, "docket_id": 12}
        linked = dict(twin, docket_id=3)
        packet = {"results": [dict(twin, docketNumber="2:" + core)]}
        with patch.object(cl_case_tools, "search", return_value=packet):
            self.assertIsNone(cl_case_tools.find_recap_docket(court, "1:" + core, 3))
        others = [dict(twin, court_id="mad", docket_id=8), dict(twin, docketNumber="23-cv-55555", docket_id=10)]
        with patch.object(cl_case_tools, "search", return_value={"results": [linked, twin, *others]}):
            self.assertEqual(cl_case_tools.find_recap_docket(court, core, 3)["docket_id"], 12)
        for packet in ({"results": [twin, dict(twin, docket_id=14)]},
                       {"results": [twin], "next": "more"}, {"results": [twin], "count": 2}):
            with patch.object(cl_case_tools, "search", return_value=packet):
                with self.assertRaises(ValueError):
                    cl_case_tools.find_recap_docket(court, core, 3)

    def test_other_docket_types(self):
        for kind in ("mj", "po", "civ"):
            with self.subTest(kind=kind):
                core = "23-" + kind + "-0123"
                docket = "1:23" + kind.upper() + "0123-ABC"
                self.assertEqual(case_history.docket_core(docket), core)
                twin = {"court_id": "nysd", "docketNumber": core, "docket_id": 12}
                other = dict(twin, docketNumber="2:" + core, docket_id=13)
                with patch.object(cl_case_tools, "search", return_value={"results": [twin, other]}):
                    self.assertEqual(cl_case_tools.find_recap_docket("nysd", docket, 3)["docket_id"], 12)

    def test_citation_aliases(self):
        for cite, count in (("601 U.S. ___", 2), ("601 U.S. —", 2), ("601 U.S. 55", 1)):
            with self.subTest(cite=cite):
                hits = [dict(cluster_id=n, caseName=name, court_id="scotus", citation=[cite],
                             dateFiled="2024-01-03", docketNumber=f"23-{n}")
                        for n, name in [(11, "Alpha v. Beta"), (12, "Doe v. Roe")]]
                for rows, dedupe in (([cl_case_tools.row_of(r, "graph") for r in hits], cl_case_tools.dedupe_rows),
                                     ([check_cite.opinion_row(r) for r in hits], check_cite.dedupe_decisions)):
                    self.assertEqual([r["docket_number"] for r in rows], ["23-11", "23-12"])
                    self.assertEqual(len(dedupe(rows)), count)

    @unittest.skipUnless(shutil.which("node"), "Claude workflow needs Node")
    def test_one_lookup_preserves_each_comparison(self):
        cite = "10 Ill. 2d 5"
        name, date = "United States v. Sherman", "1956-01-01"
        drafts = [(name, 1956, []), (name, 1957, ["year"]),
                  ("United States v. Thomas", 1956, ["name"]),
                  ("Thomas v. Arizona", 1957, ["name", "year"]), (None, 1956, [])]
        units, ledger, expected = [], [], []
        for n, (caption, year, problems) in enumerate(drafts, 1):
            units.append(dict(unit_id=f"U{n}", source_id="S1", source_type="case", lookup_citation=cite,
                              draft_case_name=caption, draft_year=year))
            text = (f"{caption}, " if caption else "") + f"{cite} ({year})."
            ledger.append(dict(n=n, i=n-1, k="case", c=text, key="10 ill 2d 5", case=cite))
            expected.extend((n, field) for field in problems)
        response = [{"status": 200, "clusters": [{"id": 11, "case_name": name, "date_filed": date}]}]
        with patch.object(check_cite, "request_json", return_value=response) as lookup:
            checks = check_cite.screen_units(units)
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual(len(checks), len(drafts))
        self.assertCountEqual([(n, field) for n, row in enumerate(checks, 1)
                               for dim, field in (("caption", "name"), ("year", "year"))
                               if row["identity_comparison"][dim]["result"] == "mismatch"], expected)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "args.json"
            args = dict(extractPath=(path.parent / "draft.json").as_posix(), footnoteCount=len(drafts),
                        unitCount=0, caseCites=[cite], ledger=ledger, secondaryCites=[], history=True,
                        support=False, zotero=False,
                        _stub={"existence": {cite: dict(caseName=name, dateFiled=date, clusterId=11)}})
            path.write_bytes(json.dumps(args).encode("utf-8"))
            proc = subprocess.run(["node", CLAUDE / "scripts/workflow_case_harness.mjs",
                                   CLAUDE / "cite-check.workflow.js", path], capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(len(out["existencePrompts"]), 1)
        self.assertNotIn("cluster:11", out["historyPrompt"])
        self.assertIn("- cite: " + cite, out["historyPrompt"])
        self.assertEqual(out["counts"]["history"]["casesChecked"], 1)
        self.assertCountEqual([(r["footnote"], r["field"]) for r in out["items"]
                               if r["kind"] == "case-metadata"], expected)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

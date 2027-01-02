"""The ledger and workflow must group the same sources, including unfamiliar reporters."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import citation_ledger as ledger
import extract_cites
import findings_diff
from utf8_stdio import use_utf8


def examples():
    # Both compact reporter names and common spaced forms. The same long
    # prefix keeps the eight-word fallback from passing by accident.
    reporters = set(extract_cites.REPORTER_NAMES) | {
        "Ill. 2d", "Cal. App. 4th", "Ohio St. 3d", "Cal. 4th", "So. 2d",
        "L. Ed. 2d", "Cal. Rptr. 2d", "F. App’x", "Fed. App'x", "F. Supp. 3d",
        "U.S. Dist. LEXIS", "Unknown Rep. 6th",
    }
    caption = "See First National Bank of the West v. Jones"
    for reporter in sorted(reporters):
        for page in (5, 300):
            cite = f"10 {reporter} {page}"
            yield f"{caption}, {cite}, 325 (1956).", ledger.norm(cite)
    for blank in ("___", "____", "—", "–", "-"):
        for docket in ("23-11", "23-12"):
            cite = f"{caption}, 601 U.S. {blank}, No. {docket}"
            yield f"{cite}, slip op. at 5 (2024).", ledger.norm(cite)
    yield "Doe v. Roe, 601 U.S. ___ (No. 22-3)", "doe v roe 601 u s no 22 3"
    yield "Lee v. Roe, 601 U.S. ___ (No. 22-3)", "lee v roe 601 u s no 22 3"
    yield "McCulloch, 17 U.S. (4 Wheat.) 316, 431 (1819)", "17 u s 316"
    yield "Robert that 5 Harv. L. Rev. 10, 14 (1990)", "5 harv l rev 10"
    yield "Id. at 512–13", "id"


class SourceKeys(unittest.TestCase):
    def test_ledger(self):
        for cite, expected in examples():
            with self.subTest(cite=cite):
                self.assertEqual(ledger.source_key(cite), expected)

    @unittest.skipUnless(shutil.which("node"), "workflow needs Node")
    def test_workflow(self):
        # Exercise the workflow's fallback directly. A ledgerKey supplied by
        # the resolver would otherwise mask a bug in the JavaScript copy.
        path = Path(__file__).resolve().parents[1] / "cite-check.workflow.js"
        src = path.read_text(encoding="utf-8")
        norm = re.search(r"^const norm = .*", src, re.M).group()
        key = re.search(r"^function sourceKey\(.*?^}", src, re.M | re.S).group()
        js = norm + "\n" + key + """
const cites = JSON.parse(require('fs').readFileSync(0, 'utf8'))
console.log(JSON.stringify(cites.map(sourceKey)))
"""
        cites, expected = zip(*examples())
        result = subprocess.run(["node", "-e", js], input=json.dumps(cites), encoding="utf-8",
                                capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout), list(expected))

    @unittest.skipUnless(shutil.which("node"), "workflow needs Node")
    def test_quote_bundles_for_nested_cases_with_shared_caption(self):
        # The workflow's 40-character prefix occurs in every row. The outer
        # citation also contains the full text of both nested authorities.
        caption = "First National Bank of the West and its Subsidiaries v. Jones"
        sources = [f"{caption}, 10 Ill. 2d {page} (1956)" for page in (5, 300)]
        sources += [f"{caption}, 601 U.S. ___, No. 23-{n} (2024)" for n in (11, 12)]
        note = f"{sources[0]} (citing {sources[1]}); {sources[2]} (quoting {sources[3]})."
        rows = ledger.compact(ledger.build_ledger({"footnotes": {"1": {"text": note}}}))
        self.assertEqual(len({row["key"] for row in rows}), 4)
        resolutions = {i: {"footnote": 1, "source": source, "kind": "case", "quote": f"quote {i}"}
                       for i, source in enumerate(sources)}
        here = Path(__file__).resolve().parent
        args = dict(skillsDir=here.parents[1].as_posix(), extractPath=(here / "extract.json").as_posix(), draftName="d",
                    footnoteCount=1, unitCount=4, unitNotes=[[i, 1] for i in resolutions], unitIds=None,
                    ledger=rows, caseCites=[row["case"] for row in rows], secondaryCites=[],
                    supraProblems=[], formChecks={}, deep=False, history=False, support=False, zotero=False)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "args.json"
            path.write_text(json.dumps(args), encoding="utf-8")
            result = subprocess.run(["node", here / "workflow_harness.mjs",
                                     here.parent / "cite-check.workflow.js", path, "custom"],
                                    env=dict(os.environ, HARNESS_CUSTOM=json.dumps({"resolutions": resolutions})),
                                    capture_output=True, encoding="utf-8", check=True)
        self.assertCountEqual(json.loads(result.stdout)["verifyKeys"], [row["key"] for row in rows])

    def test_old_ambiguous_key_is_not_evidence_of_a_recheck(self):
        old = [{"kind": "secondary", "source": "10 ill 2"},
               {"kind": "metadata", "pass": "existence", "sourceKey": "10 ill 2"}]
        article = {"kind": "secondary", "source": "110 harv l rev 815"}
        previous = {findings_diff.key_of(i): i for i in old + [article]}
        checked = [ledger.source_key(c) for c in ("10 Ill. 2d 5", "110 Harv. L. Rev. 815")]
        coverage = {k: {"all": True, "checked": checked} for k in ("metadata", "secondary")}
        result = findings_diff.diff(previous, {}, cur_meta={"coverage": coverage},
                                    draft={"text": "Alpha v. Beta, 10 Ill. 2d 5 (1956)."})
        self.assertCountEqual(result["not_rechecked"], old)
        self.assertEqual(result["resolved"], [article])


if __name__ == "__main__":
    use_utf8()
    unittest.main()

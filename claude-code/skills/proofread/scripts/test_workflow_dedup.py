#!/usr/bin/env python3
"""Offline check of the duplicate filter in proofread.workflow.js (2026-12-05).

Two agents can raise one slip under different categories, or word the fix with no word in
common, and the category-and-fix test then keeps both: the report lists the fix twice and the
redline folds the second into the first comment ("Also at this place: ..."). With
`replacements` on, two findings in one paragraph whose find strings contain one another and
whose replacements make the same correction are one finding, whatever their categories.

Runs the workflow under stubbed agents (no model, no network) and asserts:

  * different categories, same corrected text, one find string inside the other: merged;
  * same category, fixes with no shared word, identical find strings, same corrected text:
    merged;
  * a correction that differs only in capitalization from another is NOT the same correction;
  * two different corrections inside overlapping find strings: both kept;
  * the same pair in different paragraphs: both kept;
  * with `replacements` off, the same-correction test does not run: the cross-category pair is
    kept twice.

A query and a correction on the same words (2026-12-06), with or without `replacements`:

  * an author query and a correction with the same find string are one finding, the correction,
    whichever was raised first, and its fix says a reader asked for a source check;
  * a second query on a longer find string, which matched the first query, goes with them;
  * a query whose find string only contains the correction's stays a separate finding.

A second pass after verification (2026-12-06):

  * two findings the verifier's revision turns into the same finding are merged, and the count
    is returned as `mergedAfterVerify`.
Skipped without node.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW = HERE.parent / "proofread.workflow.js"


def f(loc, find, repl, cat, fix, sev="likely"):
    return {"location": loc, "find": find, "problem": "problem: " + fix, "fix": fix,
            "severity": sev, "category": cat, "replacement": repl}


def q(loc, find, fix):
    return {"location": loc, "find": find, "problem": "query: " + fix, "fix": fix,
            "severity": "query", "category": "quote-integrity"}


def n(loc, find, cat, fix):
    return {"location": loc, "find": find, "problem": "problem: " + fix, "fix": fix,
            "severity": "likely", "category": cat}


FINDINGS = [
    # 1: the live case. Different categories, the longer find string contains the shorter.
    f("¶1", "Scope and Limits.", "Scope and limits.", "capitalization", 'Lowercase "Limits".'),
    f("¶1", "Scope and Limits. The remaining sections", "Scope and limits. The remaining sections",
      "consistency", "Scope and limits."),
    # 2: same category, identical find strings, fixes that share no word.
    f("¶2", "counts as “notice: under the rule", "counts as “notice” under the rule", "punctuation",
      "Replace the colon with a closing quotation mark.", "error"),
    f("¶2", "counts as “notice: under the rule", "counts as “notice” under the rule", "punctuation",
      "“notice” under the rule", "error"),
    # 3: same span, different corrections (one capitalizes, one does not): two findings.
    f("¶3", "one senator will write", "one Senator will write", "capitalization", "Capitalize."),
    f("¶3", "one senator will write a reply", "one senator writes a reply", "grammar", "Use the present tense."),
    # 4: overlapping find strings, different defects, different corrections: two findings.
    f("¶4", "the ledgers entries, nor the audit answer the question", "the ledgers entries, nor the audit answers the question",
      "agreement", 'Change "answer" to "answers".'),
    f("¶4", "the ledgers entries, nor the audit answer", "the ledger entries, nor the audit answer",
      "wrong-word", 'Change "ledgers" to "ledger".'),
    # 5: the pair from case 1 in two different paragraphs: two findings.
    f("¶5", "Terms and Conditions.", "Terms and conditions.", "capitalization", 'Lowercase "Conditions".'),
    f("¶6", "Terms and Conditions. Some text", "Terms and conditions. Some text", "consistency", "Terms and conditions."),
    # 7: a query, then a correction of the same words, then a second query on a longer string
    #    that matches the first query (same category, a shared word in the fix): one finding.
    q("¶7", "the stated preferences.”).", "Check the quotation against its source; the parenthesis may be residue."),
    f("¶7", "the stated preferences.”).", "the stated preferences.”", "punctuation", "Delete the stray parenthesis and period."),
    q("¶7", "that the stated preferences.”). A second model", "Check the source and delete the stray parenthesis."),
    # 8: a correction first, then the query.
    f("¶8", "an inexorible command", "an inexorable command", "typo", 'Change to "inexorable".', "error"),
    q("¶8", "an inexorible command", "Verify the spelling in the source."),
    # 9: a query on a long quotation and a correction inside it: two findings.
    q("¶9", "the court held that the the rule applied to every claim", "Verify the quotation; a word looks doubled."),
    f("¶9", "applied to every claim", "applies to every claim", "grammar", "Use the present tense."),
    # 10: different categories and differently worded fixes, no replacement: two findings before
    #     verification; the verifier re-files the second under the first one's category.
    n("¶10", "the report which was filed late", "punctuation", "Add a comma before which."),
    n("¶10", "the report which was filed late", "grammar", "Insert a comma after report."),
]
VERDICTS = {"Insert a comma after report.": {"verdict": "revised", "revised_category": "punctuation"}}

NODE_SCRIPT = r"""
const fs = require('fs');
const src = fs.readFileSync(process.env.PR_WORKFLOW, 'utf8').replace(/^export const meta/m, 'const meta');
const AF = Object.getPrototypeOf(async function () {}).constructor;
const FINDINGS = JSON.parse(process.env.PR_FINDINGS);
const VERDICTS = JSON.parse(process.env.PR_VERDICTS || '{}');
const run = new AF('args', 'budget', 'agent', 'parallel', 'phase', 'log', src);
async function agent(prompt, opts) {
  const L = opts.label || '';
  if (L.startsWith('consistency')) return { findings: [], conventions: [] };
  if (L.startsWith('proof:chunk-')) return { findings: FINDINGS };
  if (L.startsWith('verify:batch-')) {
    const start = prompt.lastIndexOf('FINDINGS (verify batch');
    const batch = JSON.parse(prompt.slice(prompt.indexOf('[', start), prompt.lastIndexOf(']') + 1));
    return { verdicts: batch.map((f) => ({ id: f.id, verdict: 'confirmed', note: 're-read', ...(VERDICTS[f.fix] || {}) })) };
  }
  if (L === 'report') return '# Proofread';
  throw new Error('unstubbed ' + L);
}
const budget = { total: null, spent: () => 0, remaining: () => Infinity };
const parallel = async (fns) => Promise.all(fns.map((f) => f().catch(() => null)));
run({ outDir: '/x', draftName: 'd', chunkFiles: ['/x/c0.json'], lintFindings: [], counts: { paragraphs: 300, footnotes: 0, words: 1000 }, headings: [],
      replacements: process.env.PR_REPLACEMENTS === '1' },
    budget, agent, parallel, () => {}, () => {}).then((out) => {
  console.log(JSON.stringify({ findings: out.findings, counts: out.counts }));
});
"""

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: proofread dedup test skipped")
    sys.exit(0)


def run(replacements):
    env = dict(os.environ, PR_WORKFLOW=str(WORKFLOW), PR_FINDINGS=json.dumps(FINDINGS), PR_VERDICTS=json.dumps(VERDICTS),
               PR_REPLACEMENTS="1" if replacements else "0")
    p = subprocess.run([node, "-e", NODE_SCRIPT], capture_output=True, text=True, encoding="utf-8", env=env)
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("node failed")
    return json.loads(p.stdout.strip().splitlines()[-1])


def at(out, loc):
    return [x for x in out["findings"] if x["location"] == loc]


on = run(True)
print("replacements on: one correction is one finding")
check(len(at(on, "¶1")) == 1, "different categories, same corrected text, contained find string: merged (%d)" % len(at(on, "¶1")))
check(at(on, "¶1")[0]["find"] == "Scope and Limits.", "the first one raised is the one kept")
check(len(at(on, "¶2")) == 1, "same category, fixes with no shared word, same corrected text: merged (%d)" % len(at(on, "¶2")))
print("replacements on: different corrections stay apart")
check(len(at(on, "¶3")) == 2, "a correction that differs from another in the same span is kept (%d)" % len(at(on, "¶3")))
check(len(at(on, "¶4")) == 2, "two defects in overlapping find strings are both kept (%d)" % len(at(on, "¶4")))
check(len(at(on, "¶5")) == 1 and len(at(on, "¶6")) == 1, "the same correction in two paragraphs is two findings")

NOTE = "Another reader raised this as a query: check the source before making the change."
print("a query and a correction on the same words are one finding")
seven = at(on, "¶7")
check(len(seven) == 1, "query, correction, second query: one finding (%d)" % len(seven))
check(seven and seven[0]["severity"] == "likely" and seven[0].get("replacement") == "the stated preferences.”",
      "the correction is the one kept, with its replacement")
check(seven and seven[0]["fix"].endswith(NOTE) and seven[0]["fix"].count(NOTE) == 1, "its fix says a reader asked for a source check, once")
eight = at(on, "¶8")
check(len(eight) == 1 and eight[0]["severity"] == "error" and eight[0]["fix"].endswith(NOTE), "correction first, then the query: the same")
check(len(at(on, "¶9")) == 2, "a query whose find string only contains the correction's is kept (%d)" % len(at(on, "¶9")))
check(not any(x["fix"].endswith(NOTE) for x in at(on, "¶9") + at(on, "¶1")), "and no other finding gets the note")

print("a second pass after verification")
ten = at(on, "¶10")
check(len(ten) == 1 and ten[0]["category"] == "punctuation", "two findings the verifier makes the same are merged (%d)" % len(ten))
check(on["counts"].get("mergedAfterVerify") == 1, "counts.mergedAfterVerify is 1 (%r)" % on["counts"].get("mergedAfterVerify"))
check(on["counts"]["candidates"] == 14, "fourteen candidates went to verification (%d)" % on["counts"]["candidates"])
check(on["counts"]["confirmed"] == 13 == len(on["findings"]), "thirteen findings confirmed (%d)" % on["counts"]["confirmed"])

off = run(False)
print("replacements off (the default): the filter is unchanged")
check(len(at(off, "¶1")) == 2, "the cross-category pair is still kept twice (%d)" % len(at(off, "¶1")))
check(all("replacement" not in x for x in off["findings"]), "and no replacement is returned")
check(len(at(off, "¶7")) == 1 and at(off, "¶7")[0]["severity"] == "likely" and len(at(off, "¶8")) == 1,
      "a query still folds into a correction of the same words")
check(len(at(off, "¶10")) == 1, "and the second pass still runs")

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

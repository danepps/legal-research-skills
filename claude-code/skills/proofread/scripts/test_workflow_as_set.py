#!/usr/bin/env python3
"""Offline check that proofread.workflow.js shows each confirmed typeface finding 'as set'
(1.6.55), with stubbed agents (no model, no network).

The stand-in for the agent that runs legal-research/typeface_as_set.py runs the real script on
an invented marked-up copy (fulltext_fmt.txt), with this Python, on the command line the workflow
wrote; the stand-in report agent writes each typeface finding as 'location — `find` — problem —
fix', and the workflow itself puts the rendering in. Asserts that:

  * a typeface finding's report line keeps its plain find string as code and gains
    ' — as set: ' with the italic words as emphasis and the italic comma labelled; the key is
    written once; the returned finding carries asSet and asSetTagged; counts.typefaceAsSet;
  * a non-typeface finding, and a typeface finding whose passage is set two ways in the draft,
    get nothing, and the report prompt carries no rendering and no mark;
  * a report that lists a find string under another finding's location gets no rendering, and
    text that looks like a mark (from the draft or the agent) survives unchanged (review
    2026-12-25);
  * a result the agent changed (a tag moved, the old checksum kept) is refused: no as-set at all;
  * when the agent fails twice, the report is the report agent's, without marks, and the run is
    not marked incomplete;
  * with no formatting layer (a Markdown draft) no such agent starts;
  * the mechanical fallback listing, written when the report agent fails, shows the as-set too;
  * the agent's prompt holds the items in hexadecimal only, never the draft's words.
Skipped without node.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW = HERE.parent / "proofread.workflow.js"
SKILLS = HERE.parent.parent

FMT = "\n\n".join([
    "[¶0] The Court in <i>Smith v. Jones</i> said so.",
    "",
    "===== FOOTNOTES =====",
    "[n.1] <i>See</i> <i>Smith v. Jones,</i> 1 U.S. 1, 5 (1800).",
    "[n.2] See Smith v. Jones (roman).",
])
FINDINGS = [
    {"location": "n.1", "find": "See Smith v. Jones, 1 U.S. 1", "problem": "the comma after the case name is italic",
     "fix": "set the comma in roman", "severity": "error", "category": "typeface"},
    {"location": "n.9", "find": "Smith v. Jones", "problem": "set two ways", "fix": "pick one",
     "severity": "error", "category": "typeface"},
    {"location": "¶0", "find": "said so", "problem": "a typo stand-in", "fix": "a fix", "severity": "error", "category": "typo"},
]

NODE_SCRIPT = r"""
const fs = require('fs');
const cp = require('child_process');
const src = fs.readFileSync(process.env.PR_WORKFLOW, 'utf8').replace(/^export const meta/m, 'const meta');
const AF = Object.getPrototypeOf(async function () {}).constructor;
const run = new AF('args', 'budget', 'agent', 'parallel', 'phase', 'log', src);
const MODE = process.env.PR_MODE;
const FINDINGS = JSON.parse(process.env.PR_FINDINGS);
const seen = { asSetPrompts: [], asSetAgents: 0, reportPrompt: '' };
async function agent(prompt, opts) {
  const L = opts.label || '';
  if (L === 'consistency:typeface') return { findings: FINDINGS.filter((f) => f.category === 'typeface') };
  if (L.startsWith('consistency')) return { findings: [], conventions: [] };
  if (L.startsWith('proof:chunk-')) return { findings: FINDINGS.filter((f) => f.category !== 'typeface') };
  if (L.startsWith('verify:batch-')) {
    const start = prompt.lastIndexOf('FINDINGS (verify batch');
    const batch = JSON.parse(prompt.slice(prompt.indexOf('[', start), prompt.lastIndexOf(']') + 1));
    seen.verified = true;
    return { verdicts: batch.map((f) => ({ id: f.id, verdict: 'confirmed', note: 'ok' })) };
  }
  if (L === 'typeface-as-set') {
    seen.asSetAgents++;
    seen.asSetPrompts.push(prompt);
    if (MODE === 'agent-fails' || MODE === 'tight-after-fail') return null;
    const results = [];
    for (const line of prompt.split('\n')) {
      const m = line.match(/^(\S+) "([^"]+)"(?: --fmt "([^"]+)")? --(?:nonce|run-tag) ([A-Za-z0-9_-]+) --items ([0-9a-f]+)$/);
      if (!m) continue;
      const payload = JSON.parse(Buffer.from(m[5], 'hex').toString('utf8'));
      seen.command = { py: m[1], script: m[2], fmt: m[3] != null ? m[3] : payload.fmt, line };
      // the real script, with this Python, on exactly the arguments the workflow wrote
      const flag = line.includes(' --run-tag ') ? '--run-tag' : '--nonce';
      const out = cp.spawnSync(process.env.PR_PYTHON, [m[2], ...(m[3] != null ? ['--fmt', m[3]] : []), flag, m[4], '--items', m[5]], { encoding: 'utf8' });
      try { results.push(...(JSON.parse(out.stdout).results || [])); } catch (e) { /* the script refused: no results */ }
    }
    if (MODE === 'tampered') for (const r of results) if (r.as_set) r.as_set = r.as_set.replace('<i>See</i> <i>Smith', '<i>See Smith</i> <i>');
    return { results };
  }
  if (L === 'report') {
    seen.reportPrompt = prompt;
    if (MODE === 'report-fails') return null;
    const start = prompt.indexOf('CONFIRMED TYPEFACE FINDINGS');
    const list = start < 0 ? [] : JSON.parse(prompt.slice(prompt.indexOf('[', start), prompt.indexOf('\n]', start) + 2));
    const locs = list.map((f) => f.location);
    const at = (k) => (MODE === 'swapped' ? locs[(k + 1) % locs.length] : locs[k]);
    return ['# Proofread', '', '## Errors (fix these)', '- **¶** — `said so` — p — f',
      ...(MODE === 'markish' ? ['- **note 1** — `see \u27e6as set 1\u27e7 here` — stray brackets — also \u27e6as set 2\u27e7'] : []), '', '## Typeface',
      ...list.map((f, k) => MODE === 'unplaced' ? `- ${f.find} (${at(k)}) — ${f.problem}`
        : MODE === 'long-delims' ? `- **${at(k)}** — \`\`\`${f.find}\`\`\` — ${f.problem} — ${f.fix}`
        : `- **${at(k)}** — \`${f.find}\` — ${f.problem} — ${f.fix}`)].join('\n');
  }
  throw new Error('unstubbed ' + L);
}
// 'tight-budget': a finite budget that, once verification is done, holds only the report's reserve
// 'tight-after-fail': room for one as-set attempt, which fails and leaves only the reserve
const budget = MODE === 'tight-budget'
  ? { total: 1000000, spent: () => 0, remaining: () => (seen.verified ? 35000 : 900000) }
  : MODE === 'tight-after-fail'
  ? { total: 1000000, spent: () => 0, remaining: () => (seen.asSetAgents ? 35000 : 900000) }
  : { total: null, spent: () => 0, remaining: () => Infinity };
const parallel = async (fns) => Promise.all(fns.map((f) => f().catch(() => null)));
const OUT = { 'unsafe-outdir': process.env.PR_OUT + '/$(touch pwned)', 'backslash-out': process.env.PR_OUT_BS }[MODE] || process.env.PR_OUT;
const SKD = { 'unsafe-skills': process.env.PR_SKILLS + '/`id`', 'curly-skills': process.env.PR_SKILLS + '/\u201cx\u201d',
  'windows-skills': 'C:\\Users\\Dan\\.claude\\skills' }[MODE] || process.env.PR_SKILLS;
run({ ...(MODE.startsWith('snap-') ? { snapshotTime: '2026-12-25T10:0' + MODE.slice(-1) } : {}), outDir: OUT, draftName: 'd', chunkFiles: ['/x/c0.json'], lintFindings: [],
      counts: { paragraphs: 3, footnotes: 2, words: 40 }, headings: [], skillsDir: SKD,
      formatting: { available: MODE !== 'no-format' } },
    budget, agent, parallel, () => {}, () => {}).then((out) => {
  console.log(JSON.stringify({ report: out.report, findings: out.findings, counts: out.counts, exitState: out.exitState,
    degradation: out.degradation, ...seen }));
});
"""

fails = 0


def check(cond, msg, detail=""):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg + ("" if cond or not detail else " -- %s" % (detail,)))
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: proofread as-set test skipped")
    sys.exit(0)

AS_SET = "*See* *Smith v. Jones*\u27e8italic: ,\u27e9 1 U.S. 1"
KEY_START = "_As set:_ beside a typeface finding's find string"

with tempfile.TemporaryDirectory() as td:
    with open(os.path.join(td, "fulltext_fmt.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(FMT)
    # an output folder written as Windows writes it, with backslashes (on Windows they separate
    # folders; elsewhere the folder's name holds them)
    bs_dir = os.path.join(td, "win\\style")
    os.makedirs(bs_dir, exist_ok=True)
    with open(os.path.join(bs_dir, "fulltext_fmt.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(FMT)

    def run(mode):
        env = dict(os.environ, PR_WORKFLOW=str(WORKFLOW), PR_FINDINGS=json.dumps(FINDINGS), PR_MODE=mode,
                   PR_OUT=Path(td).as_posix(), PR_OUT_BS=bs_dir, PR_SKILLS=SKILLS.as_posix(), PR_PYTHON=sys.executable)
        p = subprocess.run([node, "-e", NODE_SCRIPT], capture_output=True, text=True, encoding="utf-8", env=env)
        if p.returncode != 0:
            print(p.stderr[-2000:])
            raise SystemExit("node failed")
        return json.loads(p.stdout.strip().splitlines()[-1])

    print("a confirmed typeface finding is shown as set")
    r = run("normal")
    rep = r["report"]
    check("`See Smith v. Jones, 1 U.S. 1` \u2014 as set: %s \u2014 the comma after the case name is italic" % AS_SET in rep,
          "the find string stays as code, and the passage as set follows it", rep)
    check(rep.count(KEY_START) == 1 and rep.index("## Typeface") < rep.index(KEY_START) < rep.index("as set: *See*"),
          "the key is written once, under the heading, before the first rendering")
    check("\u27e6" not in rep and "\u27e6" not in r["reportPrompt"] and "asSet" not in r["reportPrompt"],
          "the report agent is given no mark and no rendering, and the report holds none")
    check("`Smith v. Jones` \u2014 set two ways" in rep, "a passage set two ways in the draft gets no rendering")
    check("`said so` \u2014 p" in rep and rep.count("as set:") == 1, "a non-typeface finding is unchanged")
    fs = {f["find"]: f for f in r["findings"]}
    check(fs["See Smith v. Jones, 1 U.S. 1"].get("asSet") == AS_SET
          and fs["See Smith v. Jones, 1 U.S. 1"].get("asSetTagged") == "<i>See</i> <i>Smith v. Jones,</i> 1 U.S. 1",
          "the returned finding carries asSet and asSetTagged")
    check("asSet" not in fs["Smith v. Jones"] and "asSet" not in fs["said so"] and all("asSetMark" not in f for f in r["findings"]),
          "the other findings carry neither, and no finding carries the internal mark")
    check(r["counts"].get("typefaceAsSet") == 1, "counts.typefaceAsSet is 1")
    check(r["asSetAgents"] == 1 and r["command"]["py"] == "python3"
          and Path(r["command"]["script"]) == SKILLS / "legal-research" / "typeface_as_set.py"
          and Path(r["command"]["fmt"]) == Path(td) / "fulltext_fmt.txt",
          "one agent runs the script from skillsDir on the extraction's marked-up copy, with python3 by default", r.get("command"))
    check(all(f["find"] not in r["asSetPrompts"][0] for f in FINDINGS[:2]), "the agent's prompt holds no words of the draft")
    check(r["exitState"] == "complete", "the run is complete")

    print("a result the agent changed is refused")
    t = run("tampered")
    check("as set:" not in t["report"] and KEY_START not in t["report"] and "\u27e6" not in t["report"],
          "a tag moved under the old checksum: no rendering, no key, no mark", t["report"])
    check(all("asSet" not in f for f in t["findings"]) and t["counts"]["typefaceAsSet"] == 0, "and nothing in the data")

    print("the agent fails")
    a = run("agent-fails")
    check(a["asSetAgents"] == 2, "it is retried once")
    check("as set:" not in a["report"] and "\u27e6" not in a["report"] and a["exitState"] == "complete" and not a["degradation"],
          "the report is the report agent's, without marks, and the run is not marked incomplete")

    print("no formatting layer")
    n = run("no-format")
    check(n["asSetAgents"] == 0 and "as set:" not in n["report"] and "CONFIRMED TYPEFACE FINDINGS" not in n["reportPrompt"],
          "no agent runs the script and nothing changes")

    print("a path that a shell would expand (review 2026-12-25)")
    for mode, what in (("unsafe-skills", "a skillsDir holding a backtick"), ("curly-skills", "a skillsDir holding curly quotation marks")):
        u = run(mode)
        check(u["asSetAgents"] == 0 and "as set:" not in u["report"] and "\u27e6" not in u["report"],
              "%s: the script is not run and nothing is rendered" % what)
    u = run("unsafe-outdir")
    check(u["asSetAgents"] == 1 and "$(" not in u["asSetPrompts"][0] and "touch" not in u["asSetPrompts"][0],
          "an outDir holding $(...) never reaches the command line: the marked-up copy's path goes in the hexadecimal (second review)",
          u["asSetPrompts"][:1])

    print("Windows paths (second review 2026-12-25)")
    w = run("windows-skills")
    check(w["asSetAgents"] == 1 and w["command"]["script"] == "C:/Users/Dan/.claude/skills/legal-research/typeface_as_set.py",
          "a skillsDir with backslashes runs, written with forward slashes inside double quotes", w.get("command"))
    b = run("backslash-out")
    check("`See Smith v. Jones, 1 U.S. 1` \u2014 as set: %s" % AS_SET in b["report"] and b["command"]["fmt"] == bs_dir + "/fulltext_fmt.txt"
          and "win\\style" not in b["command"]["line"], "an output folder with backslashes: rendered, and its path is not on the command line", b.get("command"))

    print("a finite budget with only the report's reserve left (review 2026-12-25)")
    b = run("tight-budget")
    check(b["asSetAgents"] == 0 and "as set:" not in b["report"] and b["reportPrompt"],
          "the as-set agent is not started; the report agent still runs")
    t = run("tight-after-fail")
    check(t["asSetAgents"] == 1 and "as set:" not in t["report"] and t["reportPrompt"],
          "a failed attempt that leaves only the reserve is not retried")

    print("binding: a rendering goes only beside its own finding (review 2026-12-25)")
    w = run("swapped")
    check("as set:" not in w["report"] and KEY_START not in w["report"],
          "find strings listed under each other's locations: no rendering at all", w["report"])
    m = run("markish")
    check("- **note 1** \u2014 `see \u27e6as set 1\u27e7 here` \u2014 stray brackets \u2014 also \u27e6as set 2\u27e7\n" in m["report"]
          and m["report"].count("as set:") == 1, "mark-shaped text survives unchanged; the real finding is still shown as set", m["report"])

    print("spellings and counts (second review 2026-12-25)")
    ld = run("long-delims")
    check("```See Smith v. Jones, 1 U.S. 1``` \u2014 as set: %s" % AS_SET in ld["report"], "a span with longer delimiters is used", ld["report"])
    up = run("unplaced")
    check("as set:" not in up["report"] and up["counts"].get("typefaceAsSet") == 0 and up["counts"].get("typefaceAsSetUnplaced") == 1,
          "a rendering the report has no place for: counts.typefaceAsSet is 0, typefaceAsSetUnplaced 1", up["counts"])

    print("the run tag (second review 2026-12-25)")
    tag = lambda r: r["command"]["line"].split(" --run-tag ")[1].split()[0]
    ta, tb, n2 = run("snap-1"), run("snap-2"), run("normal")
    check(tag(ta) != tag(tb), "two runs with different snapshot times get different run tags", [tag(ta), tag(tb)])
    check(tag(n2) == tag(r) and tag(ta) != tag(r),
          "KNOWN LIMIT: with no runTag and no snapshotTime the tag is the same from run to run (SKILL.md says so)")

    print("the mechanical fallback listing")
    fb = run("report-fails")
    check("`See Smith v. Jones, 1 U.S. 1` \u2014 as set: %s \u2014 " % AS_SET in fb["report"] and fb["report"].count(KEY_START) == 1
          and "\u27e6" not in fb["report"], "shows the passage as set and the key", fb["report"])

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

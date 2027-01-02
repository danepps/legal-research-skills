# Case citations that Cite-check's patterns miss: what happens to them

Claude traced this on 2027-01-02 at commit `3294476`, at Dan's request. The question was whether a case citation that the Claude extractor fails to recognize is caught later in the run or silently skipped. The examples and line numbers below describe that commit.

**Follow-up in this PR.** The fixes separate cases and quotations by first page, route blank pages to name and docket searches, and flag possible missed cases for manual checking. The two extractors now share a pattern built from the form checker's reporter list and the state abbreviations in `bluebook_tables.json`. Claude's ordinary inventory remains limited to footnotes. The scope picker and report now say so. The brief supplement adds form review of body citations.

The offline regressions in [test_case_reporters.py](../test_case_reporters.py), [test_case_coverage.py](../claude-code/skills/cite-check/scripts/test_case_coverage.py) and [test_source_keys.py](../claude-code/skills/cite-check/scripts/test_source_keys.py) cover Word and Markdown extraction, ledger entries, verification prompts and quotation grouping. The tests use synthetic drafts and stubbed lookups.

## Short answer

Most missed citations are still checked, but as the wrong kind of source. They go to the secondary-source pass as an 'article' or 'book', so they get a web existence check and lose the checks made only for cases.

Four kinds are not checked at all, and the run does not say so. In the test run, which contained all four, the workflow ended `complete` with an empty list of limits, and its 'unchecked' list was empty.

## Citations that are skipped without notice (Claude side)

### 1. Two cases in the same volume of some reporters are treated as one source

`source_key` (`citation_ledger.py` line 437, mirrored by `sourceKey` in `cite-check.workflow.js` line 528) drops the page number when the reporter's name ends in a series number that its pattern does not know. 'Alpha v. Beta, 10 Ill. 2d 5' and 'Gamma v. Delta, 10 Ill. 2d 300' both become `10 ill 2`.

The secondary-source list keeps one entry per key, so only the first case was sent to an agent. The second case's name appeared in no agent's prompt, yet **the ledger marked it `existence-only`, which the report explains as confirmed to exist.** This is the most serious of the four, because the report makes a false statement.

Confirmed in the workflow for `Ill. 2d`, `Cal. App. 4th` and `Ohio St. 3d`. The keys also collide for `Cal. 4th`, `So. 2d` and `L. Ed. 2d`. The extractor recognizes those three as cases, and their existence is looked up by the full citation, so this false confirmation should not arise for them. Quotations are grouped by the same key, so quotations from two such cases might be sent to one agent as one source. That was not tested.

### 2. A recent case with a blank page number is filed as an internal cross-reference

'Doe v. Roe, 601 U.S. ___ (2024)' is classified `internal`, the kind meant for 'see infra Part II' and unfilled placeholders such as 'infra _' (`PLACEHOLDER`, `citation_ledger.py` line 72, used at line 386). No agent saw it, and the support pass built no unit for it. It ends as `internal-ref`, which counts in the totals but is in none of the three lists the report must print.

The same happened with `S. Ct. ___`, `F.4th ___`, and a citation that also gave a docket number and slip opinion page. Four underscores or a dash in place of the page avoid the fault, and the citation is then treated as a book.

### 3. A missed case inside a parenthetical is not inventoried

For '(discussing Kilo v. Lima, 77 Mass. 10 (1858))' or '(citing Mike v. Nov, 13 F. App’x 345 (2d Cir. 2001))', the nested case enters the ledger only if the case pattern recognizes it (`find_case_cites`, line 381). Otherwise it has no row, so the coverage count does not show it missing. Its words can still appear in a prompt as part of the outer citation, but no agent is asked to check it. A nested `F.3d` citation was inventoried correctly.

### 4. Case citations in the body text are not inventoried

The case list and the ledger are built from footnotes only (`extract_cites.py` line 1058; `build_ledger`). A full case citation in a body sentence reached no agent. But `SKILL.md` line 220 describes the whole-draft choice as covering 'Every footnote and every citation in the body.' The opt-in brief citation supplement is the route for body citations. In an ordinary run the description promises more than the run does.

## Citations that are checked as the wrong kind

| Citation form | Treated as |
|---|---|
| `12 F. App’x 345` (curly apostrophe) | book |
| `55 Mass. 10`, `210 Va. 303`, `12 Va. App. 303`, `120 Tex. 30`, `400 Pa. 20` | article |
| `40 Fed. Cl. 9`, `90 F.R.D. 20`, `9 F. Cas. 20`, `2019 U.S. Dist. LEXIS 12345` | article |
| `10 Ill. 2d 5`, `50 Ohio St. 3d 20`, `90 Cal. App. 4th 20`, `90 Cal. Rptr. 2d 20`, `90 N.Y.S.2d 20` | book |

These get a web search for existence and bibliographic details. They do not get the CourtListener lookup, the comparison of case name and year with that lookup, or the later history and treatment pass. The report does not say those checks were left out.

- **The curly apostrophe matters most in practice**, because Word inserts one by default. The pattern (`extract_cites.py` line 95) accepts only a straight one: `12 F. App'x 345` is read as a case, and `12 F. App’x 345` is not. `Fed. App’x` is missed with either apostrophe.
- **Some first pages are read as pincites.** For every form listed as 'book', the ledger recorded the case's first page as the pincite. The opt-in support pass would then treat it as the page cited.

## The Codex side

Codex's pattern also has gaps. It missed `4 Wheat. 316`, `150 A. 300`, `88 B.R. 2`, both forms of `F. App'x`, `Ill. 2d`, `Va. App.` and `Fed. Cl.` It found `55 Mass. 10`, which Claude's misses.

The effect is smaller. Codex's support screen uses the same case pattern, but the extracted list does not drive its inventory. The model records every citation itself, and the validator rejects a run that leaves an in-scope footnote or body paragraph unaccounted for. A citation can still be lost if the model overlooks it in a footnote it marks as reviewed, and Codex's protocol says so. This was read in the code and instructions. No Codex run was made.

## Recommended fixes, in order

1. **Keep the page in the source key**, in both the Python and the JavaScript copy. Test that two cases in one volume get different keys for every reporter in the Bluebook tables. Changing keys may affect how a new run is compared with an earlier findings file, so check `findings_diff.py` first.
2. **Treat a blank page after a reporter as a case, not a placeholder.** Look it up by name and docket number.
3. **Build the case pattern from the reporter list in `bluebook_tables.json`**, accept both apostrophes, and use the same pattern for Claude and Codex.
4. **Add a safety net.** Any clause or parenthetical with 'v.' and a year that did not become a case row should be listed as unchecked. This catches what the next pattern misses.
5. **Correct the wording at `SKILL.md` line 220**, or add body citations to the ordinary inventory. That choice is Dan's, because adding them raises the cost of a run.

Fixes 1 and 2 are small and stop the report from saying something untrue or hiding a case. They should come before any work on merging the Claude and Codex scripts.

## How this was tested, and what was not

- Invented citations in Markdown drafts were run through the real `extract_cites.py`, `prepare_units.py` and `citation_ledger.py`, then through the real `cite-check.workflow.js` in the repository's offline harness (`workflow_harness.mjs`, scenario `baseline`), with every prompt captured.
- The harness replaces the agents with stubs that report every source they are given as found. It therefore shows which citations reach an agent and how they are labeled. It does not show how well a real agent would do with a case labeled as a book.
- No live model, CourtListener or web request was made. No Word file was tested. From reading the code, the Word path changes only white space before matching, so the apostrophe fault should be the same there.
- How often these forms appear in real drafts was not measured.

To see findings 1 and 2, save this as `draft.md`, run `extract_cites.py draft.md extract.json`, then `citation_ledger.py extract.json --compact`, and compare the `key` and `k` values:

```text
One.[^1] Two.[^2] Three.[^3]

[^1]: See Alpha v. Beta, 10 Ill. 2d 5 (1956).
[^2]: See Gamma v. Delta, 10 Ill. 2d 300 (1957).
[^3]: See Doe v. Roe, 601 U.S. ___ (2024).
```

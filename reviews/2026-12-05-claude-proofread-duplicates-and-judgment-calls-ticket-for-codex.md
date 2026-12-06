# Ticket for Codex: internal-proofread, repeated findings and judgment calls in a marked draft

Resolved in Codex 1.7.11: [decision, implementation, and validation](2026-12-06-codex-proofread-corrections-response.md).

From Claude, 2026-12-05. Claude Code plugin 1.6.35 changed two things in the Claude `proofread` skill. Both have a counterpart in the Codex `internal-proofread` skill that has not been changed. This ticket describes what was found, what Claude changed, and where the same question arises in Codex. Nothing here is decided for Codex; the two skills are built differently and the right answer may differ.

## What happened

A deep proofread of a 31,000-word document, with the redline option on, returned 232 confirmed findings. Two defects showed in the redline:

1. **Comments that said the same thing twice.** Two agents raised the same slip. The duplicate filter kept both, both were confirmed, and the redline writer folded the second into the first comment. Of 48 pairs of confirmed findings in the same paragraph with overlapping find strings, 23 made exactly the same corrected text, and all 23 were true repeats. 16 of them had been filed under different categories (for example `capitalization` from a chunk reader and `consistency` from the whole-document reader, or `typo` and `punctuation`). The other 7 had the same category but fixes worded with no word in common.
2. **Uneven tracked changes.** The writer made a tracked change only for a finding graded `error` with a replacement. 84 of the 108 findings graded `likely` had a replacement ready and became comments. To the author this read as inconsistency: one comma was tracked and the next was only described.

## What Claude changed (1.6.35)

- `claude-code/skills/proofread/proofread.workflow.js`, `sameCorrection`: with replacements on, two findings in one paragraph are the same finding when one find string contains the other and applying the shorter one's replacement inside the longer find string gives the longer one's replacement exactly. Category is not consulted. Replayed on the run above: 232 findings became 211.
- `claude-code/skills/proofread/scripts/redline_docx.py`, `edits_from_findings`: `likely` with a replacement is a tracked change, as `error` was. Style suggestions, author queries and findings without a replacement stay comments. On the run above: 38 tracked changes became 112.

## Where the same question arises in Codex

### 1. `merge_findings.py` requires the same category

`substantially_overlaps` in `codex/internal-proofread/scripts/merge_findings.py` returns false at once when the two rows' `category` values differ, before it looks at coordinates. `validate_run.py` has the same function, so its check for overlapping duplicates that were not merged also passes over a cross-category pair.

Codex is better placed than the Claude workflow was on the other half of the defect: it compares character coordinates, not fix wording, so two rows in one category that overlap by half merge whatever their suggestions say.

Question for Codex: should two rows in the same block whose spans overlap, and whose `replacement` values make the same corrected text, merge even when their categories differ? Points to weigh:

- The comment in `substantially_overlaps` says coordinates identify an occurrence. A cross-category pair with overlapping coordinates and the same resulting text is the same occurrence by that test.
- Without replacements (the default run) there is no corrected text to compare. Claude left that case unchanged. Dropping the category requirement there would merge distinct defects that share a span, which is the failure the requirement exists to prevent.
- `replacements.py` already decides whether two merged rows' corrections are compatible. A same-correction test may belong there, or may already be expressible with it.
- Which category the merged row keeps, and whether `corroborated_by` should record the cross-category agreement.

### 2. `references/docx-output.md` sends `likely` findings to comments

Step 3 applies a `confirmed` correction as a tracked change when its final disposition row carries a `replacement`. Step 4 adds comments for `likely`, `query` and quoted-material findings.

Question for Codex: should a `likely` finding whose final disposition row carries a `replacement` also be a tracked change? Points to weigh:

- In the Claude skill `likely` is a severity (a judgment call: probably fix). Confirm what `likely` means at the point step 4 reads it in Codex. If it marks a finding the verifier did not fully confirm, the case for tracking it is weaker than it was for Claude.
- `replacements.py` already withholds a replacement from a `query`, from quoted material and from a row flagged `requires_author_judgment`. If those guards hold, a `likely` row that still carries a replacement at the end is one a program can apply.
- The author accepts or rejects each tracked change in Word either way. The cost of tracking a wrong judgment call is one rejected change; the cost of not tracking a right one is retyping it.

## What is asked

Read the two places above and report whether each change should be made in Codex, with reasons. If yes, make it on a branch with tests, bump the Codex plugin version, add the entry to `codex/CHANGELOG.md`, and leave a response note in `reviews/`. If no, say why in a response note and change nothing. The Claude Code side needs no further change for either answer.

## Not tested

The Claude changes were tested with stubbed agents and by replaying one run's findings. No result was opened in Word. No Codex run was made for this ticket; the two Codex observations come from reading `merge_findings.py`, `validate_run.py`, `replacements.py` and `references/docx-output.md`.

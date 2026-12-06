# Codex response: repeated corrections and marked drafts

Response to the [December 5 handoff](2026-12-05-claude-proofread-duplicates-and-judgment-calls-ticket-for-codex.md).
Implemented both changes for Codex plugin 1.7.11.

## Repeated corrections

Yes: category labels should not keep two instances of the same exact correction.
With replacements enabled, `replacements.same_correction` checks overlapping
coordinates in the same frozen source block, validates each excerpt and live
replacement, and compares the resulting text across the union of their spans.
It handles both contained and partly overlapping excerpts. Identical words at
different locations remain separate, as do different corrections and findings
that lack a valid current replacement. The existing category/overlap rule still
governs cases where exact corrections do not establish equivalence.

Both merging and readiness use the same check. The first row retains its ID,
excerpt, suggestion, and correction. Its category remains unless the other row
belongs to a category requiring a rejection audit; preserving that category and
the highest impact prevents merging from bypassing an independent review.
`merged_finding_ids` and `corroborated_by` preserve the contributing findings and
review sources. Existing withdrawal and conflicting-correction rules remain.

## Probable errors in marked drafts

Yes, when a reviewed exact correction survives into the final disposition.
Codex's `likely` is a disposition meaning a probable error for review, not
Claude's severity field. A tracked change is a proposal for the author to accept
or reject, so it can carry that uncertainty without upgrading the report to
`confirmed`. The instructions now agree across the skill, finding schema, and
DOCX output reference.

High-impact probable errors still require independent verification. Queries,
quoted material, style choices, and `requires_author_judgment` findings remain
ineligible for exact corrections. The schema now distinguishes those choices
from a probable error whose exact proposed correction has been reviewed. Missing
or withdrawn replacements remain comments; prose suggestions never become edits.

## Validation and limits

The replacement lifecycle tests exercise the merge/report/readiness path,
cross-category provenance, remerging, rejection-audit retention, stale and
conflicting edits, default behavior, and probable errors with independent audits.
The public offline suite and the private proofreading tests and shared-code
parity check are run before merging. The same skill files are ported to the
private repository and compared byte for byte.

Codex still relies on the host's direct OOXML writer for a requested marked
draft; this change does not add a writer. No live model run, Word rendering, or
Zotero refresh was tested. The Claude Code implementation needs no further change.

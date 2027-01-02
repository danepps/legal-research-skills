# Ledger field reference

Read this when constructing or updating a run. JSONL files contain one object per
line. Field names below are literal. The initializer creates schema-v6 runs;
schema-v2/v3/v4/v5 runs remain readable with their existing coverage requirements.
Completion checks inspect declared evidence and consistency; they cannot establish
that an agent actually opened or correctly interpreted a source.

## Citation units and coverage

Every `citation-units.jsonl` row requires `unit_id`, `source_id`, `source_type`,
`draft_citation_text`, `resolved_source_label`, `draft_find_string`, and
`caption_in_draft` (`footnote`, `body`, or `none`). Preserve a cited pin in `pincite`.

- Numbered footnote: `footnote_number` is the extracted integer and
  `full_footnote` equals its entire extracted text. `location` may be `footnote`
  or omitted. Preserve `note_id` when available.
- Custom-marked footnote: `footnote_number: null`, the extracted `note_id`, and
  its complete `full_footnote`. Use extraction's `custom_mark` in the report.
  Body markers use the stable ID (for example `[[FN:fn:1]]`), not an invented
  printed number.
- Body citation: `location: body`, a one-based `paragraph_number`, and
  `body_context` equal to the complete extracted paragraph. Omit `note_id` and
  `footnote_number` or set both to null. `draft_citation_text` must occur within
  that paragraph. A quotation in the body supported by a footnote can still map
  to the footnote citation unit.

For a block quotation in paragraph 2 with its citation in paragraph 3, retain
`paragraph_number: 2` on the prepared quotation and `paragraph_number: 3` on the
body citation unit. Link them through the quote-check row's `prepared_unit_id`
and `unit_id`; do not copy the quotation into the citation paragraph's context.

Each `footnote-coverage.jsonl` row identifies its extracted `footnote_number` and,
for a custom mark, `note_id`. Each `body-coverage.jsonl` row identifies its
`paragraph_number`. Both require `unit_ids` and `status: reviewed`; use
`status: no_citations`, `unit_ids: []`, and a nonempty `reason` only after inspection.
Body unit IDs refer to `location: body` units. Footnote-backed quotations remain
in the footnote inventory. Focused numbered-note scopes omit body coverage.

For an indented paragraph listed in `extraction.block_quote_candidates`, also
record `block_quote_review: quotation` or `not_quotation` and `block_quote_reason`.
A confirmed block needs a prepared quotation with its `paragraph_number` and
`block_quote: true`. Styled DOCX quotations and Markdown `>` blocks are prepared
automatically. Add overlooked quotations manually, retaining their full text and
location; update manifest `counts.prepared_units` accordingly.

Prepared rows use `prepared_unit_id`, `location`, `quote`, `footnote_number`,
`note_id`, `paragraph_number`, `full_footnote`, and `body_context` as applicable.
Resolve source identity yourself from the complete draft. If a prepared row has
`primary_inferred_from_paragraph: true`, the final citation unit must have
`attribution_reviewed: true` before it can be verified.

## Sources and verdicts

`source-ledger.jsonl` requires `source_id`, `source_type`, `canonical_citation`,
`status`, and `verification_basis`. Source statuses are `retrieved`,
`metadata_only`, `snippet_only`, `unavailable`, or `not_applicable`.
Record actual retrieval scope. An unavailable source requires `reason` or
`retrieval_notes`, plus a concrete `unlock_path`.

Pair each `zotero_item_key` with the exact inventory ID of the library that
supplied the item. Copy that library's `id` from `library_access.libraries`
into `library_id`. For the selected library, this is `library_access.selection.id`
(`library_selection.id` in the worker packet and `source_access.library_id` in
the source plan). If the selected ID is `zotero`, keep `zotero` for its items.

Resolve `needs_choice` before initialization. Record `library_id` and
`zotero_item_key` only when `selection.status` is `selected`. If the status is
`skipped`, `none_available`, or `not_assessed`, or if you cannot establish both
identifiers, omit both fields and use neither `record_no_attachment` nor
`record_unreadable`. For a source known to be a Zotero item, note in
`retrieval_notes` that its identifiers cannot be recorded; a source with no
Zotero connection needs no note. If the manifest
lacks `library_access`, workers see `library_selection: null` and the same rule
applies as for `not_assessed` (no inventory).

Every `library_lookup.status` except `not_assessed` requires
[lookup evidence](cache-recovery.md#search-the-selected-library-accurately)
in `library_lookup.evidence` identifying the library checked, actions or search
terms, and result.

Local full text uses `source_path` and `source_sha256`. Preserve the supplied
PDF and record the cached extracted text separately with its pagination basis.

New picker previews carry a frozen `source_access` plan: resolved folder paths,
origin, library choice and whether an answered Folder choice needs `Sources`
created. Initialization copies it to the manifest and applies an accepted
`remember_sources` save offer. The validator rejects changed selections. The
lookup uses the frozen paths rather than re-reading project/default settings.

The folder helper uses `source_origin: local_folder`, `verification_basis:
local_library_full_text`, and the cached text's `source_path`/`source_sha256`.
`local_copy` retains `path`, `sha256`, `filename`, `text_pages`, first-page
`identity` evidence, and `version` (`kind`, `note`, `markers`, `journalHeadings`,
`printedPages`, `pinciteEligible`, `pinciteReason`). These are observed copy
indicia, not a quotation verdict or an automatic page mapping. Start with
`pagination_convention: unknown`; inspect and calibrate before changing it.
A Zotero skip does not skip these files. Source bundles retain `local_copy` and
`local_identity_review` (pending, confirmed or rejected, plus inspected locator
and reason; the review command also binds the copy hash). Rejected proposals
clear the active source path and fall through to selected Zotero then the web.
A verified_quote can retain verified status with a separate pincite_verification
record: status not_judged, confirmed false and a nonempty reason. Page corrections
and confirmed pins remain forbidden for an unfit copy.
The applied `local-lookup.json` hash is `local_lookup_sha256` in the manifest,
with `local_source_version: 1`. Readiness checks provenance, original/text hashes,
report disclosures and pinned-unit version limits. Preserve ambiguous candidates
and unreadable-file names in that report; the helper's exact disclosure lines
belong in the final method/limitations section.

`verdicts.jsonl` requires `verdict_id`, `unit_id`, `status`, `severity`, `category`,
`verification_basis`, `evidence`, and `suggested_action` (use `none` if appropriate).
Use the protocol's status, severity, and basis values. Positive categories are
`verified_quote`, `verified_support`, `verified_identity`, and `verified_pincite`;
legacy category labels remain readable. Identity can be verified from an adequate
metadata record. Quotations, support, and pincites require a retrieved full-text
basis in both the source and verdict rows. A snippet cannot fully verify a unit.
Secondary reproductions cannot establish a metadata correction.

Statuses `mismatch`, `partial`, and `unverified` require a verbatim
`draft_find_string` on the verdict itself. `partial` and `unverified` (except a read v7 `support_overstated` confirm item) require an
`unlock_path`. Unavailable evidence, including an unavailable assigned-source
quote check, requires `complete_with_limits`; list affected source/unit IDs and
their exact unlock paths under **Couldn't check**. An unavailable sibling-source
check does not invalidate an otherwise verified assigned-source quotation.

`not_applicable` is restricted to a standalone internal pointer such as
`See infra Part II.` It requires `unit_kind: internal_reference`, a verdict
`reason`, a source row with `status: not_applicable`, and an `internal_target`
object containing a target `paragraph_number` and its exact extracted `text`.
For a standalone note pointer such as `See supra notes 1–2 and accompanying text.`,
record the paragraph containing the first target note's marker. Every referenced
note must exist and have a body anchor. Named or pincited short forms require
source resolution. An internal pointer cannot have linked quote checks. Use `metadata_only` as the basis for this
internal structural inspection. A body pointer cannot target its own paragraph.
Supra citations to external authorities, retrieval failures, and suspected
misquotations do not qualify.

For `metadata_error` corrections, follow the protocol's `metadata_record` rules.
Supply the record's direct location, not a search-results page.

## Case identity screens

New runs set manifest `case_identity_version: 1` and require
`case-identity-checks.jsonl` at readiness, with exactly one row per external case
unit (an empty file when there are no cases). Older runs without the flag remain
readable; any screen ledger present is still checked. Do not remove a flag or
ledger to bypass a mismatch. The initializer leaves the file for the screening
helper to create; `--output` refuses an existing path.

Before screening, add these fields to each case citation unit:

```json
{"unit_id": "U1", "source_id": "S1", "source_type": "case",
 "lookup_citation": "356 U.S. 396",
 "draft_case_name": "Sherman v. United States", "draft_year": "1958"}
```

This is a synthetic input example from the handoff, not a verified source record.
Keep all ordinary unit fields too. `lookup_citation` identifies one reporter cite;
for a resolved short form it may be the antecedent's reporter citation, but the
caption/year must be what this unit's draft context actually supplies. Do not
inherit an antecedent's year as a printed year. `draft_case_name` must occur in
`full_footnote` when `caption_in_draft: footnote`, or in `body_context` and the
extraction when `body`; use null with `caption_in_draft: none`. `draft_year` is a
four-digit string/integer occurring in `draft_citation_text`, or null when absent.
The lead checks that it is the decision year, not another parenthetical's date.

Run `python3 "<skill-dir>/scripts/check_cite.py" --units-file "RUN_DIR/citation-units.jsonl" --output "RUN_DIR/case-identity-checks.jsonl"`. The helper reuses a successful lookup for an
identical reporter citation in this run. It compares each occurrence's own
caption and year and saves one row per unit. Search each blank page separately
by caption and docket. A shared blank page cannot identify a decision.
Non-case units are ignored. For an individual lookup use `--name-file` and `--year`;
plain `--input-file` text batches do not infer either field. Link individual rows
to their `unit_id`, `source_id`, and `lookup_citation` before ledger use.

Each output row retains existing lookup fields and adds `identity_comparison`:

- `caption`: `draft`, `resolved`, `result`, and `shared_words` (exact normalized
  overlap) when comparable. Nonexact agreement adds `word_agreements`, a list of
  `{draft, resolved, rule}` objects with `rule: prefix` or `one_edit`. Prefix
  agreement requires at least four letters in the shorter word; one-edit
  agreement requires both words to have at least five letters and permits one
  insertion, deletion or substitution, not transposition.
- `year`: `draft`, `resolved` (the four-digit lookup year), `date_filed`, `result`.

Results are `match`, `mismatch`, `not_supplied`, `resolved_unavailable`, or
caption-only `indeterminate`. Only an unambiguous match is compared. Caption
agreement means agreeing distinctive words, not identity proof; `shared_words`
may be empty when `word_agreements` explains a nonexact match. Sovereign names
and their Bluebook abbreviations are excluded when other distinctive words
remain in that caption; otherwise `shared_words` uses canonical whole sovereign
names (for example `new york`, never separate `new` and `york` tokens).
The gate recomputes
comparisons against the unit inputs and rejects stale/edited results. It cannot
prove that a supplied API response or declared source inspection is authentic.

Each mismatch needs a separate verdict entry in `identity_resolutions.caption`
or `.year`, using this shape (proposed field example):

```json
{"identity_resolutions": {"caption": {
  "disposition": "finding", "category": "identity_error",
  "evidence_opened": true, "evidence_location": "cached record, first page",
  "evidence": "Describe the actual inspected identity evidence.",
  "reason": "Explain the discrepancy and the action supported by that evidence."
}}}
```

Use `finding` with `identity_error` for a caption and `metadata_error` for a year;
the final verdict must be adverse (`mismatch`, `partial`, or `unverified`) in one
of those categories. Both resolutions may share one verdict, preserving both
categories in the resolution objects and findings snapshot. A caption finding
requires `identity_confirmed: false`. A year finding with status `mismatch`
requires the existing `metadata_record` even when the main category is
`identity_error`. Other evidence, draft-find, unlock-path and audit gates apply.

Alternatively use `disposition: not_error` with the same opened-evidence fields
and a specific reason; this can accompany a verified verdict. No bare waiver,
lookup hit, or inferred abbreviation explanation clears a mismatch. Keep the
screen unchanged and place the clearance and its reason in the full ledger,
outside the report's findings sections. For each mismatch include this exact
line with actual values and `finding` or `not_error`:

```text
Case identity U1 caption: draft=<printed caption>; lookup=<resolved caption>; resolution=finding. Either the name or the reporter citation may be wrong.
Case identity U1 year: draft=<printed year>; lookup=<resolved year>; resolution=finding.
```

The final caption sentence is required only for `finding`; for `not_error` omit
it and also include the resolution's exact reason. `identity_validation.disclosure`
generates these lines. Add ordinary evidence locations and corrective actions.

If screening cannot be performed (for example no token, or an unresolved short
form), record `unit_id`, `source_id`, `lookup_state: not_screened`, `reason`, and
`unlock_path`; never substitute this for an existing mismatch. Include:

```text
Case identity U1: not_screened; <reason>; <unlock_path>
```

When a screen is ambiguous, rate limited, unresolved or absent from the index,
set `identity_confirmed: true` only with independent evidence. The verdict then
needs the same record as a verified unscreened unit, `identity_evidence` with
`evidence_opened: true`, `evidence_location`, `evidence`, and `reason`, explaining
direct inspection of caption, reporter and year. Otherwise keep the verdict
partial/unverified under the ordinary limits rules. API failure does not bar
verification from an opened primary record. Preserve original screen outputs
on retries; reconcile active ledger rows by editing and resolve all prior
mismatches explicitly. Source bundles include their case screen rows.

## Quotations, pins, and audits

Generate `quote-checks.jsonl` with `verify_quotes.py`. Its required link fields
are `quote_check_id`, `prepared_unit_id`, `unit_id`, `source_id`, and the unchanged
prepared `quote`. Match statuses are `verbatim`, `normalized`, `altered`,
`not_found`, and `unavailable`. Retrieved checks retain `source_path` and
`source_sha256`. Unavailable checks instead need `reason` and `unlock_path`.
Each new receipt records pinJudgment as confirmed, elsewhere or not_judged, with pinFoundAt for elsewhere. The snapshot checks the assigned source, the copy’s pagination and the final verdict before exporting that judgment. A verifier reporting a pin in metadata records field "pin"; identify the quotation in evidence when a unit has several. A direct metadata comparison may record metadata_record.compared_fields with opened and exact_work_checked true. Every prepared quote maps to exactly one citation unit; sibling-source checks
may share that unit but do not verify its assigned source.

An `altered` match needs explicit `alteration_reviewed: true` after reviewing the
full excerpt, bracket substitutions, ellipsis gaps, and framing. No truncated
excerpt or fuzzy hint should replace the full source passage.

A verified quoted unit with a `pincite` needs a matching quote-check row with
that exact pin and `pincite_ok: true`, or a direct `pincite_verification` record on
its verdict. For a page list, the checker compares the quotation against the listed
pages and ranges individually. When a pin includes a footnote, `pincite_ok`
assesses only the page. The `footnote_requires_separate_verification` warning
requires direct inspection of the note and a `pincite_verification` record to
confirm the full pin. Verified nonquotation units with pins require that record, except v7 support
judgments, whose `support.locator_read` can disclose a nearby passage without
certifying the original pin:

```json
{
  "pincite_verification": {
    "pincite": "¶ 12",
    "confirmed": true,
    "pagination_convention": "paragraph_number",
    "evidence_location": "cached-sources/S1.txt, paragraph 12",
    "evidence": "The actual passage inspected at that locator."
  }
}
```

Use an identified convention from the protocol, excluding `unknown` and
`unpaginated`. This is a recorded direct inspection, not a workaround for an
unrecoverable pin. Keep those verdicts `partial` with an unlock path. Page
corrections still need integer `page_delta` and the prescribed audit.

In `347 U.S. 483, 74 S. Ct. 686, 692`, the page `692` belongs to
`74 S. Ct. 686`. Screening and support rows identify that reporter in
`pincite_citation`. A bare `Id.` inherits the reporter along with the page
in the support pass. Confirm the page by inspecting that reporter directly.
Include `"pincite_citation": "74 S. Ct. 686"` in the verdict’s
`pincite_verification` record, alongside the exact pin, confirmation,
page convention, evidence location and passage. Use `printed_page`,
`star_or_header_precedes` or `footer_follows` as appropriate. A numerical
comparison alone leaves the pin unjudged on recheck.

For a support unit with `pincite_citation`, check the passage using that
reporter's pagination. Record the citation in `support.pincite_citation`
alongside `locator_read`. An independent audit must also record
`pincite_citation` alongside `page_reread`. If that pagination is unavailable,
mark the check unverifiable and say which reporter is needed.

`verifier-audit.jsonl` requires `verdict_id`, `audit_status` (`confirmed`, `revised`,
or `retracted`), and `evidence`. Add auditor identity/session and notes when
available. Use `audit_status`, not `status`.

Before validation, set manifest `status: ready_for_validation`,
`completion_target: complete` or `complete_with_limits`, and counts for
`prepared_units`, `quote_checks`, `verified`, `partial`, `mismatch`, and `unverified`.
Only the validator's `--mark-complete` flag changes the final status.

## Schema-v6 case review, verification scope and findings

Each external citation verdict also requires boolean `identity_confirmed` and
`support_read`. The latter means the relevant source text was read to assess the
proposition; it does not imply the proposition passed. Metadata/snippets cannot
set it true. `verified_support` requires it true; every verified external verdict
requires confirmed identity. A `misattributed` verdict also names `actual_speaker`.

Count external citation instances (exclude internal `not_applicable` pointers),
not distinct authorities. Set manifest `counts.existence_only` to the count with
`identity_confirmed: true` and `support_read: false`. Include this exact sentence
with computed numbers in the report summary:

```text
Existence-only: X of Y citation instances were confirmed to exist but not read for proposition support.
```

`case-review.jsonl` has exactly one row per case `source_id`, with `history`,
`treatment`, and `findings` (an empty list if no advisory findings). Each check is
an object with `status: checked`, `partial`, `skipped`, `unavailable`, or
`not_applicable`. Only Supreme Court history may be not applicable, with
`court_id: scotus` and `court_identity_evidence` on the source's review row.
State-court history still needs official-record and later-opinion review; a
RECAP-only helper's not-applicable result cannot excuse the whole history pass.

A checked history check needs `routes` for `docket` and `later_opinions`; checked
treatment needs `graph` and `name`. Every checked route records `route`,
`status: checked`, `query` (or direct record action), `checked_at`, `evidence`
(locator and result) and `truncated` when applicable. The treatment route evidence
must cover both recent-citing and treatment-language searches. A failed route or
capped retrieval makes the overall check partial, with `reason` and `unlock_path`;
skipped/unavailable checks also require both. These states require
`complete_with_limits`, even if all ordinary citation verdicts are verified.

In the advisory section include the exact coverage line per case, substituting
its ID and actual statuses, plus every gap's reason and unlock path:

```text
Case review S1: history=partial; treatment=checked.
```

Each advisory finding records `unit_id`, `kind: history` or `treatment`, `verdict`
(e.g. `omitted_required_history`, `contradicted_history`, `treatment_flag`), `find`
(verbatim draft string), `label` (reader-facing action) and `evidence`. Required
history omissions also need `rule_basis` identifying the applicable Rule 10.7
requirement and exception analysis. High/critical adverse findings must also
appear in the ordinary verdict/audit ledgers. Keep treatment flags separate from
history corrections.

Generate `findings.json` using `python3 "<skill-dir>/scripts/findings_diff.py" --run-dir "RUN_DIR" --output "RUN_DIR/findings.json"` after finalizing the manifest and ledgers. The gate
reconciles it to those records. It preserves each occurrence while grouping
stable content keys for comparison. Keep previous findings in the hidden run as
`previous-findings.json`, with manifest `previous_findings_sha256`; insert the
helper's exact re-run block before **Needs your attention**. Completion with
limits or focused coverage cannot resolve an absent previous finding. Keep all
JSON artifacts hidden unless the user requests their publication.

### Comparing saved quotation words

For a `quote` finding, the wording verdicts are `quote_mismatch` and
`not_found_in_sources_checked` in Codex, and `mismatch` and `not_found_in_sources`
in a companion export. With `--draft`, these findings can enter `dropped_gone`
even while the citation remains. This requires a hash-matched draft that differs
from the previous one, contains the text reported by the current run, and a
current run with no finding of the same key. Pending deletions and the reading
before pending changes both count as present.

The saved words must identify one quotation and contain at least 20 letters
and digits and two words of substance. Compare them using the ordinary drop
check’s compaction. For an ellipsis such as “…” or “. . .”, look for each part
with at least 12 letters and digits. At least one part must qualify and every
qualifying part must be absent. A saved echo can silently change “&” to “and”,
so only a whole-draft run with `coverage.partial` false and `coverage.quote.all`
true can use this rule. That run judges the current wording and reports any
continuing complaint. A failed search in an assigned source requires a verdict
about that quotation’s words or attribution. A unit-level metadata complaint
or a verdict about another quotation in the unit leaves coverage incomplete.
Pin, attribution, syllabus and superseded-source findings
continue to use the existing locating-text check.

## Opt-in support pass (schema v7)

`python3 "<skill-dir>/scripts/init_run.py" --draft-file "<preflight-dir>/draft-path.txt" --run-dir "NEW_RUN_DIR" --support` (optionally add `--support-scope pincited` or `--support-scope all`) writes schema 7 and
`support_pass: {"enabled": true, "scope": "pincited"}` (or `all`). Without the
flag, the manifest remains schema 6 with `support_pass: {"enabled": false}`;
all old completion contracts are preserved. The extra workflow is opt-in, never
implied by `deep`.

Extraction adds an `anchor` to every footnote, including custom-marked notes:
`paragraph_number` (one-based), `sentence`, `previous`, `position`
(`sentence-end` or `mid-sentence`), `clause` (empty except mid-sentence),
`paragraph_end`, `block_quote`. Missing anchors are null with a warning. DOCX notes with no body reference are
kept separately in `extraction.unreferenced_footnotes` with `unreferenced: true`
and `anchor: null`; they do not enter numbering, citation coverage, or supra checks.
`citation-screening.jsonl` contains deterministic clause/signal/locator hints;
it is not a final segmentation ledger. Confirm `signal`, `pincite`,
`parenthetical`, and `opinion_note` as strings on every external citation unit.
Retain the exact extracted wording of parentheticals and notes. A comparison
is split into verbatim `Compare A` and `with B` clauses; the second signal is
normalized to `compare with`, without adding words to `draft_citation_text`. Split and assign
nested quoting citations separately with `nested: true`. Mark internal/prose
units with `unit_kind: internal_reference` / `prose`. For resolved Id./supra
units set `xref_status: resolved`; unresolved ones use `unresolved`. On each Id.
record the immediately preceding citation's `antecedent_unit_id`, not the final
source in a flattened chain. Preserve `prepared_unit_ids` for linked quotations
before quote checks exist; the eventual quote-check links also exclude those
units from support review. The lead confirms all short-form resolutions.

After segmentation and quote linking, run:

```bash
python3 "<skill-dir>/scripts/prepare_support_units.py" "RUN_DIR"
```

This writes one `support-units.jsonl` row per eligible unquoted external instance,
including whole works. Quoted/nested/internal/prose and unresolved cross-references
are excluded. Every row carries `support_unit_id`, `unit_id`, `source_id`,
location fields, `signal`, `draft_citation_text`, `resolved_source_label`,
`pincite`, `pincite_basis`, `parenthetical`, `opinion_note`, `scope`, `anchor`,
`full_footnote`, `note_prose` (ordered prose clauses), and `siblings`.

An own pin wins. Bare Id. inherits through its antecedent chain; bare supra and
full citations never inherit. A pin, proposition parenthetical, statute/rule citation,
or URL is `pincited`; otherwise it is `whole-work`. Default-scope whole works
remain in the ledger with `unread_reason: out_of_scope`. In-scope unread rows
must say `budget` or `agent_failure`, with `support_read: false` and no `support`
object on the verdict. They require `complete_with_limits` and report disclosure naming the exact unit
ID and its unread reason on the same line; a generic budget note is insufficient.

Read units retain one final verdict per citation unit, `support_read: true`, and
a full-text verification basis on both source and verdict. Add:

```json
{"support": {
  "verdict": "overstated", "signal": "see",
  "claim": "Courts have uniformly held that the clause reaches this far.",
  "claim_basis": "anchor.sentence",
  "locator_read": "p. 437 (cited 436)", "posture": "holding",
  "source_passage": "The rule applies on these facts.",
  "reason": "Confirm whether this fact-bound holding supports the broader claim."
}}
```

`claim_basis` is one of `anchor.sentence`, `anchor.clause`, `parenthetical`, or
`note_prose`; claim must equal the complete selected field (one complete prose
clause for `note_prose`), not an arbitrary substring. Normalize `see also generally`
to `see generally` while preserving the original citation text; its background
meaning must not become direct support.

A read verdict using a mid-sentence `anchor.clause` or `anchor.sentence` also
requires `support.claim_scope_review`, for example:

```json
{"prefix_is_proposition": false,
 "reason": "The marker follows only the statute's name; the cited section governs the entire sentence's operative claim."}
```

This review describes the prefix, not whether the source supports the claim.
Use `anchor.clause` when `prefix_is_proposition` is true; otherwise use the
complete `anchor.sentence` only after reviewing the citation's responsibility
for the whole sentence. A nonassertive prefix cannot earn support credit. If no
claim can be assigned safely, use `unverifiable`, `support_read: false`, and an
unlock path. Parenthetical/note-prose claims retain their own scope and do not
require this anchor review.

For a body citation in its own citation sentence, the support unit has
`body_citation_sentence: true`, the
anchor position is `citation-sentence`, and `anchor.previous` is also allowed.
That preceding sentence may be in the previous paragraph. Inline body citations
and footnotes cannot use this exception. Body `siblings` counts are per paragraph. The source
passage is at most 400 characters. Dispositions, adverse-search evidence and
six-class independent audit records are specified in the verification protocol.
Unverifiable attempts use `support.verdict: unverifiable`, `status: unverified`,
`support_read: false`, and `unlock_path`; passage/locator are not required because
nothing was read. Do not mark unavailable evidence as full-text reading.

After final verdicts and audits, run preparation again with `--refresh-counts`.
It preserves budget/failure decisions, rebuilds immutable context and writes
`counts.support`: `units_total`, `in_scope`, `out_of_scope`, `read`, `supported`,
`qualified`, `overstated`, `not_supported`, `contradicted`, `unverifiable`,
`unread_budget`, `unread_failure`, `audits_retracted`. It prints the exact sentence
required immediately after the existing existence-only sentence:

```text
Support pass: X of Y in-scope unquoted instances were read; A supported, B qualified, C to confirm (possible overstatement), D not supported, E contradicted, F unverifiable; G whole-work cites were not read (out of scope).
```

The gate reconstructs expected support units and reconciles counts; omitting a
unit cannot improve coverage. Existence-only retains its v6 identity-confirmed,
not-read meaning. `support_overstated` is low/partial, never a medium-or-higher
error or a Needs your attention item. Its partial status alone is not an unchecked
source. Support diff keys use category, resolved source label, claim and verdict,
never footnote numbers. Snapshots include `support_coverage` for each instance: source, signal, candidate
claims, the actual checked claim, and whether it was read. A complete rerun may
resolve an absent finding only when its source/claim was read in all matching
occurrences; unrelated whole-work exclusions do not block that. Disabled, focused
or limited reruns, missing coverage records, and unread duplicates retain absent
findings as not rechecked.

## Cached-source recovery extension

New schema-v6/v7 runs additionally set `cache_recovery_version: 1`. Their gate
requires a current `cache-recovery.json`, reviewed unresolved match candidates,
and report coverage lines. Older manifests without this field remain readable.
See [cache-recovery.md](cache-recovery.md) for `library_lookup`, `xref_status`,
`xref_recovery`, out-of-scope `resolution-context.jsonl`, the optional
`cache-recovery-reviews.jsonl`, and the exact command and dispositions. All
artifacts remain in the hidden run directory. They supplement ordinary source,
quotation, verdict and audit ledgers; they never replace their verification gates.

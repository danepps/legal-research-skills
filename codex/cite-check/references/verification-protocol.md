# Verification protocol

## Contents

1. Source hierarchy and source-specific checks
2. Draft-grounded resolution
3. Verification basis and verdict taxonomy
4. Pincite and source-version controls
5. Run artifacts
6. Report and completion rules

## 1. Source hierarchy and source-specific checks

Prefer: user-supplied local source; official or primary source; authoritative reproduction with stable pagination; repository or author copy; connected library full text; reliable metadata or snippet; disclosed secondary reproduction. Never upgrade metadata or snippets to full-text verification.

### Cases

Treat citation lookup as identity screening. Retrieve the opinion for quotations, holdings, propositions, and pincites. Check caption only against a caption actually printed in the footnote or body; nameless reporter citations can be correct. For Supreme Court cases prefer official slip opinions or bound volumes. A first-page U.S. Reports pin may point to a syllabus; distinguish syllabus from opinion language. Describe negative-treatment review as approximate, not Shepard’s or KeyCite. Run the [history and two-route treatment pass](case-review.md), including a record of each case not checked. After an identity-lookup miss, try caption and quoted citation-string searches before reporting unconfirmed; list attempted and unavailable routes.

`check_cite.py` deterministically compares the draft caption/year supplied with
each citation against the unambiguous lookup's `case_name`/`date_filed`. Supply
them explicitly from the draft through `--name-file`/`--year` for a single cite or
the per-unit JSONL mode; never infer a caption from the returned case. The script
does not parse caption boundaries or rely on API text-position fields.
See [case screen fields](ledger-fields.md#case-identity-screens) for the run ledger.

Caption screening normalizes listed Bluebook abbreviations, punctuation and case,
ignores procedural labels and generic party/organization words, and looks for
any agreeing distinctive words across the full captions. Words agree exactly,
by prefix when the shorter has at least four letters, or by one insertion,
deletion or substitution when both have at least five letters. A transposition
is two edits. This screens wrong identities, not misspelled party names.
Nonempty sets with no agreeing pair produce a mismatch.
The 50 states, District of Columbia, Puerto Rico and Guam,
including their Bluebook abbreviations, are generic when a caption has any
other distinctive word. Recognize multi-word sovereign names as whole units;
if no other distinctive words remain, compare the canonical sovereign names
instead. Thus a shared Ohio cannot clear Mapp against Terry, while a caption
consisting only of Arizona and California can still match its abbreviated form.
A side with neither distinctive words nor sovereign names is indeterminate.
Extra first names, party lists, `et al.`, and an acronym beside another matching
distinctive party word do not cause a mismatch. Agreement is a screening result, not final identity
confirmation. Years differ only when both a draft year and resolved year exist;
absent inputs, missing metadata and ambiguous lookups yield no mismatch finding.

Retain every mismatch in `case-identity-checks.jsonl`. A lookup hit cannot by
itself justify `identity_confirmed: true`. Open the underlying record and resolve
each caption/year discrepancy separately in `identity_resolutions`, as a finding
or an evidenced explanation that it is not an error. Do not replace a returned
mismatch with a skipped/unscreened record. Apply the existing metadata provenance,
severity and audit rules; unavailable stronger evidence leaves a confirm item
partial with its unlock path. A confirmed caption error cannot confirm the
draft's identity. A year-only error can retain confirmed identity while reporting
the metadata finding. Report both compared values and the disposition; for
caption findings explain that either the name or reporter citation may be wrong.

### Statutes, rules, and regulations

Use the official code, legislature, agency, rule publisher, or court. Verify section identity, version/effective date, quoted operative text, and the relevant historical version.

### Scholarship and books

Run the [local folder pass](run-picker.md#local-copies-and-the-fourth-question) first. Use matched local copies without another Zotero or web lookup. For unmatched sources, search the library selected in the run manifest before the web, including group libraries when selected. Honor an explicit decision to skip Zotero. Distinguish no connected library, access not assessed, and a configured but inaccessible library; disclose the actual state and any access remedy.

Record a Zotero item key only when `selection.status` is `selected`, and copy the exact inventory ID of the library that supplied the item into `library_id`. Use `library_access.selection.id` (the worker packet's `library_selection.id`) only for items from the selected library. Workers with only the packet's `library_selection` must [report items from other libraries to the lead](resource-controls.md#prepare-once-reuse-by-source) for ID lookup. Never guess the ID or substitute the selected ID. Verify that an attached file actually matches its metadata. Then use journal, repository, SSRN, author, institutional, publisher, Google Books, or Internet Archive copies. Compare the cited and current versions of manuscripts. Metadata-only or snippet-only access cannot verify a quotation or pincite.

Use [cache-recovery.md](cache-recovery.md) for URL-bearing manuscripts, chapter/author matching, attachment/version selection and recorded library states.

### Internet sources

Confirm the URL resolves and the page supports the proposition. Record access date. For dead or changed pages, inspect an archived copy and suggest the stable archived URL.

## 2. Draft-grounded resolution

Keep four layers distinct:

1. `draft_citation_text`: verbatim text copied from the draft;
2. `resolved_source_label`: normalized identity inferred from cross-references or retrieved metadata;
3. `source_evidence`: what the retrieved source actually says;
4. `verdict`: the comparison and recommended action.

Follow the source-grouping and stale-reference safeguards in [cache-recovery.md](cache-recovery.md); the bundle helper rejects unresolved shared identities. Walk `Id.`/`ibid.` backward through `supra` redirects until reaching a full source. For `supra note N`, inspect note N and confirm it contains the claimed source. Do not assume the nearest full citation is the antecedent. Preserve uncertainty.

Attach each quotation or proposition to the citation that the footnote's syntax and placement make responsible for it. Preserve the full body sentence, full footnote, marked quote, resolved pin, and nearby framing verb. Before concluding that a quote is absent, search every source named in the same footnote. If the quote appears in a sibling source, classify `misattributed` and recommend moving the parenthetical or citation.

Every adverse verdict must have a short verbatim `draft_find_string` that occurs in the extracted draft. A proposed finding that cannot be found in the draft is an artifact and must be retracted.

For every prepared quotation, preserve the link from `prepared_unit_id` to one citation `unit_id`. Run the deterministic quotation matcher against the retrieved source-text file and retain the source hash. The matcher establishes only whether text appears in that file. A typographically normalized match remains textually identical; a bracket/ellipsis-assisted match requires separate alteration and framing review; a miss is not proof that the draft fabricated language. Multiple source checks may attach to one prepared unit when sibling attribution or source-version drift is at issue.

## 3. Verification basis and verdict taxonomy

Use one verification basis:

- `primary_full_text`
- `authoritative_reproduction`
- `repository_full_text`
- `local_library_full_text`
- `metadata_only`
- `snippet_only`
- `secondary_reproduction`
- `unavailable`

Use one unit status: `verified`, `partial`, `mismatch`, `unverified`, or `not_applicable`. Reserve `not_applicable` for a standalone internal structural pointer with no quotation, an inspected target paragraph, and a concrete reason; it never excuses failed source retrieval. See the [ledger field reference](ledger-fields.md) for its exact fields. Verified substantive support, quotations, and pincites require retrieved full text; adequate metadata can verify identity alone.

A `metadata_error` finding that tells the author to change an author name or order, volume, first page, year, title, or edition must rest on the source's own record, actually opened during the run: the journal's article or issue page, the PDF's first page, a publisher or library catalog record, or a HeinOnline or SSRN citation page. Name that record in the finding. Search-result titles, snippets, and URL slugs do not count, and neither do casebooks, syllabi, reading lists, CVs, or other articles' footnotes, which copy each other's mistakes. If the only evidence is a snippet or a third-party listing, report the discrepancy as something to confirm, not as an error. Companion and multi-part articles routinely rotate author order and sit in different volumes, so match the exact part the draft cites before reporting an author-order or volume discrepancy; author order is never an error without the source's own title page or landing page.

For a `metadata_error` with status `mismatch`, record a `metadata_record` object with `opened: true`, `exact_work_checked: true`, a direct URL or local page locator in `location`, and a nonempty `fields` array naming what is corrected (use `author_order` for that field). Its `record_type` must be `journal_article_page`, `journal_issue_page`, `pdf_first_page`, `publisher_record`, `library_catalog_record`, `heinonline_record`, `ssrn_record`, or `official_case_record`. Author-order corrections require a title/landing-page type: `journal_article_page`, `pdf_first_page`, `publisher_record`, or `ssrn_record`. The validator checks this declared provenance; it cannot substitute for opening and reading the record. A weaker metadata discrepancy remains `partial` with an unlock path and a request to confirm.

Use specific categories, including:

- `verified_quote`
- `verified_support`
- `verified_identity`
- `verified_pincite`
- `identity_error`
- `metadata_error`
- `quote_mismatch`
- `fragment_framing_review`
- `support_mismatch`
- `misattributed`
- `pincite_error`
- `pincite_unverifiable`
- `broken_cross_reference`
- `syllabus_quote`
- `superseded_source`
- `dead_url`
- `content_drift`
- `too_recent_for_free_index`
- `not_found_in_sources_checked`

`misattributed` also covers text present in the assigned source but spoken by a party, dissent, lower court, or another quoted case when the draft attributes it to the deciding court. Default this speaker-attribution error to medium severity; name the actual speaker in `actual_speaker`, quote the surrounding attribution and give its locator. Escalate only for material loss of central support, with the required independent audit. A deterministic text match does not clear speaker attribution.

Do not use `fabricated`. Severity is `critical`, `high`, `medium`, `low`, or `info`. Reserve critical/high for meaning changes, wrong-source attribution, nonexistent authority after adequate searching, or loss of central support.

## 4. Pincite and source-version controls

Record `pagination_convention` as one of `printed_page`, `star_or_header_precedes`, `footer_follows`, `paragraph_number`, `section_number`, `unpaginated`, or `unknown`.

The matcher reads `<<pg. N>>` as a marker before its page; use `--marker-follows` for numbered footer markers and calibrate one page against authoritative pagination. Form-feed `--first-page` applies to the first physical text segment, including covers. Paragraph and section locators require direct `pincite_verification`, not page-number matching. For extracted PDF text, a header/star marker normally governs text after it; a footer number governs text above it. Do not infer a hard correction until the convention is identified. Any exact-one-page correction requires visual or otherwise authoritative confirmation plus an independent audit. If that cannot be obtained, use `pincite_unverifiable` or explicitly request manual confirmation.

For local copies, record the filename and first-page version evidence. Confirm quotations only in that named copy; describe it as the published source only when publication evidence establishes that version. A copy without cited-version printed pagination cannot settle a pin: report the quotation result separately and explain the limit. `verified_quote` may have status `verified` with explicit `pincite_verification` status `not_judged`, confirmed `false` and a reason; this does not verify the pin. Otherwise keep the pinned unit partial. First-page identity confirmation must be recorded before relying on a proposed local copy.

For working papers, forthcoming articles, slip opinions, and other mutable sources, record cited-copy and current-version dates. If language exists only in the cited copy, classify `superseded_source`; it is not a misquote. If a slip opinion has official pagination, recommend conversion.

## 5. Run artifacts

Read the [ledger field reference](ledger-fields.md) before writing rows; it lists exact required keys, source statuses, body/custom-note identities, positive categories, and pin/audit records.

- `run-manifest.json`: schema, draft path/hash, scope, timing, status, counts, and publication policy.
- `extraction.json`: paragraphs, footnotes, quotes, contexts, candidate cross-references, and tracked-change inventory.
- `prepared-units.jsonl`: deterministic quote/context packets with antecedent and `supra` targets.
- `footnote-coverage.jsonl` (schema v4/v5): one row per in-scope extracted footnote, with `footnote_number`, `status`, and `unit_ids`. Replace the initial `pending` status with `reviewed` and every citation unit ID for that note, or with `no_citations`, an empty list, and a concrete `reason`. The lead must inspect each footnote; reconciliation prevents silent omission of whole notes but does not prove that every citation within a note was segmented.
- `body-coverage.jsonl` (schema v5): one inspected paragraph per row outside focused numbered-footnote scopes, with `paragraph_number`, `status`, `unit_ids`, and a reason for `no_citations`; review indented block candidates explicitly.
- `citation-units.jsonl`: one citation instance per row with stable source/unit IDs and verbatim draft text. Use numbered/custom-footnote or body-paragraph location fields as specified in the ledger reference.
- `source-ledger.jsonl`: one source per row with canonical citation, type, identifiers, status, verification basis, versions, and retrieval notes.
- `quote-checks.jsonl`: one or more deterministic source-file checks per prepared quotation, linked to its citation unit and source, with source path/hash, match status, page basis, and review flags.
- `verdicts.jsonl`: one row per unit with status, severity, category, basis, evidence, suggested action, and adverse-finding draft string.
- `case-identity-checks.jsonl`: per-case-unit deterministic lookup comparisons or explicit unscreened access records. New runs set `case_identity_version: 1`; the gate reconciles all case units and every mismatch resolution and report disclosure. Present ledgers are also checked in older runs.
- `verifier-audit.jsonl`: independent audit rows with `verdict_id`, `audit_status`, evidence, notes, and auditor identity/session when available.

For quotation and other non-support audits, update the single final verdict in
place. `retracted` clears the finding: the final status must be `verified` or
`not_applicable`, never a live adverse finding. Use `revised` when a real problem
remains under a corrected diagnosis (for example, a quotation mismatch becomes
a pincite error). Record `initial_verdict` and `final_verdict` objects containing
`status`, `category`, `severity`, and `suggested_action`; the latter must exactly
match the final ledger row, at least one field must change, and both statuses
must be adverse (`mismatch`, `partial`, or `unverified`). Keep the corrected item
in the report under its final category. A bare `revised` flag is insufficient.
Existing `confirmed` audits remain valid. Proposition-support audits use their
separate transition rules below.
- `case-review.jsonl` (schema v6): one history/treatment coverage row per case source, including skipped checks and advisory findings.
- `findings.json` (schema v6): content-keyed findings generated from final ledgers; prior findings and diff stay in the hidden run.
- `report.md`: canonical report; `report.docx` is an optional synchronized derivative.
- `docx-verification.json`: for a requested DOCX, Markdown and DOCX hashes, OOXML-part and XML-parse results, extracted-text counts, explicit no-office-app status, and the visual-layout limitation.

Use stable IDs and exactly one final verdict per citation unit. Keep evidence structured as strings or arrays. Never omit evidence from an adverse verdict. `partial` and `unverified` verdicts (except a read v7 `support_overstated` confirm item) require `unlock_path`; unavailable source rows require `reason` or `retrieval_notes` plus `unlock_path`. List their unit/source IDs and exact unlock paths in the report's **Couldn't check** section. These items require `complete_with_limits`. Record page-correction `page_delta` as an integer (numeric strings are accepted for compatibility); an exact-one-page delta or an unspecified page delta requires an audit.

## 6. Report and completion rules

Order the report: title and provenance; **Since the last report** on re-runs; scope/method; counts including the existence-only sentence; **Needs your attention**; other confirmed corrections; **Subsequent history & treatment** advisory; full footnote ledger; **Couldn’t check**; method limits.

“Needs your attention” contains findings only. Do not include checked-and-cleared issues, plausible alternatives reasoned away, or requests to add a case name when it already appears in the body.

A ready schema-v3/v4/v5/v6 run requires every prepared quotation to have a linked quote-check record; every verified quotation to have a deterministic `verbatim`, `normalized`, or reviewed `altered` match in the unit's assigned source; every unit to have exactly one verdict with a valid status and severity; every source to disclose basis; every source/unit reference to resolve; every adverse draft find string to occur in the extraction; every critical/high adverse verdict, `not_found_in_sources_checked`, and exact-one-page or unspecified-page-delta correction to have an audit; no stale draft or cached-source hash; and complete provenance. Schemas v4/v5 also require footnote coverage reconciliation and verbatim full-footnote linkage to extraction. A requested DOCX needs a synchronized, passed structural `docx-verification.json` record that states visual layout was not rendered and no office application was launched; check that derivative separately with `--require-ready --require-docx` after the Markdown gate. Missing or failed DOCX output never blocks audited Markdown, including for legacy `matched_pair` or `docx_only` manifests. Keep status `ready_for_validation` until the validator atomically marks it complete. `complete_with_limits` is required when any items are partially checked or unavailable, and their IDs and unlock paths must be listed. Schema v5 additionally requires body coverage and review of indented block candidates; custom marks retain stable note IDs, and extraction blockers prevent publication. Schema-v2/v3 runs remain readable without the footnote coverage file; they receive the stricter verdict, audit, and limitation checks but cannot claim schema-v4 coverage. Schema-v4 runs remain readable without body coverage. To obtain current coverage, initialize a schema-v6 run from the draft and review both coverage ledgers against its frozen extraction.

Schema v6 adds reconciled case-review coverage, per-instance `identity_confirmed` and `support_read`, the accurate existence-only sentence, actual-speaker fields for misattribution, and a findings snapshot matching the final ledgers. Schemas v2–v5 retain their existing gates; they cannot claim v6 coverage. Initialize v6 for the new checks.


## Proposition support (opt-in)

This dedicated pass is off by default, including in `deep` runs. Enable it only
when the user asks whether sources support what they are cited for, asks to
“check proposition support,” or asks “do the signal cites hold up.” On a long
draft, explain that reading every pincited unquoted cite adds source work and
estimate it from unique uncached sources. Follow [resource controls](resource-controls.md)
for fresh-context packets, shared retrieval and correctly scoped usage. Initialize with `--support`; whole-work reading also
requires `--support-scope all`. Quotation matching and its alteration/framing
review remain unchanged.

### What the draft claims

Use the complete `anchor.sentence`, or complete `anchor.clause` for a mid-sentence
marker when that prefix expresses a proposition. A marker immediately after an
authority's name may leave only a title in `anchor.clause`. Do not count confirming
that name as proposition support. For a mid-sentence anchor claim, record
`support.claim_scope_review` with boolean `prefix_is_proposition` and a `reason`
explaining the citation's scope. If true, use `anchor.clause`. If false, use the
complete `anchor.sentence` only after confirming the citation is responsible for
that whole claim; the reason must explain that choice. If the sentence joins
claims assigned to different sources or the citation's responsibility remains
unclear, use an applicable parenthetical/note proposition or leave support
unverifiable with an unlock path. Do not invent a shorter claim or strengthen the
draft's wording.

For a standalone body citation sentence, `body_citation_sentence: true`
permits `anchor.previous` as the claim basis. This does not permit a footnote or
inline cite to substitute an unrelated preceding sentence. Read the
preceding sentence and the full footnote. Footnote prose that states the
proposition (“For the contrary view, see ...”) governs. A proposition
parenthetical states precisely what that source is cited for: check it. An
`opinion_note` supplied by the draft is its disclosed posture, not a defect.
Use the draft's verbatim words and hedges (“arguably”, “has suggested”); never
substitute a stronger paraphrase and find that unsupported. A missing anchor is
a disclosed limit; use a real parenthetical or note proposition, or leave the
unit unverifiable with a concrete unlock path.

### Read the claim through the signal (Bluebook R. 1.2)

- No signal, `see`, `see, e.g.`, `accord`, `e.g.`: directly states or clearly
  implies the proposition. `e.g.` suggests others do too; check only this source.
- `see also`: additional support, with the same test.
- `cf.`: a different, analogous proposition; judge whether the analogy is fair,
  never whether the page literally states the draft's sentence.
- `compare ... with` (including normalized `compare with` on the second unit): judge each side against what the comparison implies about it.
- `see generally` (including `see also generally`, normalized to `see generally`):
  background; topic coverage at the level claimed suffices.
  Never reject merely because the page does not state the sentence.
- `but see`, `but cf.`, `contra`: contrary authority (by analogy for `cf.`).
  A `but see` source that does not contradict the proposition is `not_supported`
  because the citation fails its job, never `contradicted`.

### Verdicts and reading discipline

| Support verdict | Status / category / severity | Report placement |
|---|---|---|
| supported | verified / verified_support / info | Counts only |
| supported_qualified | verified / support_qualified / info | Qualified support (posture), advisory |
| overstated | partial / support_overstated / low | Confirm: possible overstatement |
| not_supported | mismatch / support_mismatch / medium | Not supported (fix or re-cite) |
| contradicted | mismatch / support_contradicted / high | Needs your attention |
| unverifiable | unverified / source_unavailable / info | Couldn't check, with unlock_path |

`overstated` is a confirm item, never an error, never medium or higher, and never
in **Needs your attention**. Give the actual narrower scope and passage: one court
for “courts uniformly hold”, “may” for “must”, or a fact-bound holding for a general
rule. The partial status here describes a judgment of scope, not an unread source;
it does not by itself require `complete_with_limits` or an unlock path.

`supported_qualified` covers undisclosed dicta, concurrence/dissent, plurality,
arguendo assumptions, syllabus, a party's argument recited by the court, or an
author reporting another's view. Name the posture. Honor any disclosed
`opinion_note`; do not call it undisclosed. Scholarship cited for “scholars argue
X” can be supported by reporting X; cited for X itself, a merely reported view is
qualified support.

Read the cited page with `python3 "<skill-dir>/scripts/verify_quotes.py" "SOURCE.txt" --page 431-32`, adding
`--first-page` for form feeds or `--marker-follows` for footers as appropriate.
Do not infer page placement by eyeballing stars or footers. If no boundaries
exist, search the text and state that limitation in `locator_read`. For sections,
paragraphs and URLs, open the exact locator directly. A passage a page or two off
the pin is `supported` with a locator note, not `not_supported`. This support
judgment does not certify the original pin: the v7 support object records the
locator actually read and its difference from the cited pin. The separate
`pincite_verification` gate remains unchanged for quotations and v6 runs.

`not_supported` requires the pincited page read and a search for the proposition's
key terms; record `support.source_search: {"terms": [...], "result": "..."}`.
Say what the page does discuss. `contradicted` requires those same steps, the full
footnote in view, and the opposite passage verbatim, judged through the signal.
Every read result records a verbatim source passage of at most 400 characters,
locator, posture and reason. Never judge from memory. Post-training sources are
real; paywalls and bot walls yield `unverifiable`, not guesses. Unverifiable
attempts have `support_read: false` and an unlock path, so they do not inflate the
read count or bypass the existing full-text gate.

### Source bundles, cost and independent review

After quotation/source bundling and before auditing, prepare support units.
Reuse the same cached source text; retrieve each new source only once. Keep the
three-mirror and two-bot-wall limits. Under budget pressure, drop whole-work units
first (scope `all`), then secondary sources while keeping cases, then the dedicated
retrieval pass. Still judge units in already-retrieved sources. Record every
skipped unit with `unread_reason: budget` and disclose each degradation; use
`agent_failure` for failed workers. Never sacrifice audits to expand coverage.

Every `not_supported` and `contradicted` finding requires an independent second
derivation from the entire unit and re-read page. Record reviewer identity,
`independent_rederivation: true`, `page_reread`, and an evidence object explaining
each of these six artifact classes by its exact key:

- `paraphrased claim`: did the first checker strengthen the draft's hedges/framing?
- `signal misread`: was analogy, background, contrary authority or comparison
  incorrectly treated as direct support?
- `clause vs sentence`: did a mid-sentence marker or the footnote's prose narrow
  the proposition?
- `wrong antecedent / wrong page`: correct Id. source and pagination convention?
- `nearby passage`: is support a page or two away, requiring only a locator note?
- `posture`: does a different posture mean qualified support, or a narrower
  holding mean overstatement, rather than contradiction?

Record `initial_support_verdict` in the audit. A `confirmed` audit must match
the final support verdict exactly. `confirmed` retains the adverse
verdict; `retracted` replaces it with supported; `revised` downgrades it to
`overstated` or `supported_qualified`. Update the single final verdict in place.
A retraction is counted but not presented as a live finding.

### Report

Order: title/provenance; Since the last report; scope/method; counts; Needs your
attention; other confirmed corrections; Subsequent history & treatment;
**Proposition support**; full footnote ledger; Couldn't check; method limits.
Put the exact support sentence immediately after the unchanged existence-only
sentence. When disabled, say “The proposition-support pass did not run because
it is opt-in.” Existing v6 reports retain their validation contract.

Within Proposition support use **Not supported (fix or re-cite)**, **Confirm:
possible overstatement**, **Qualified support (posture)**, and not-read/unverifiable
subsections. Give one concise line per item with claim and source passage side by
side, signal, locator read and posture; phrase overstatement as a question to
confirm, never an error. Supported items appear only in counts. Contradictions
appear in Needs your attention. Disclose unread IDs and reasons and unavailable
unlock paths. State that support verdicts are judgments, that the pass read
pincited citations (whole works only on scope `all`), and that adverse support
verdicts were independently re-derived.

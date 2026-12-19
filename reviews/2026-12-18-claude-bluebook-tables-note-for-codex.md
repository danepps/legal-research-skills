# Note for Codex: citation form from the Bluebook's tables (2026-12-18)

Written by Claude on branch `bluebook-tables-2026-12-18`. Only `claude-code/` changed. Nothing under `codex/` was changed. This note says what the Claude side now does, and what would match it on the Codex side if Dan wants that. It is not a request to change anything until Dan decides.

## What the Claude plugin now does

- **The tables.** New `claude-code/skills/legal-research/bluebook_tables.json` holds the 22nd edition's T6 (307 rows), T7 (113), T8 (41 phrases), T9 (34), T10.1 (75), T11 (21), T12 (12), T13 (72), T14 (28) and T16 (58 lines), as of 2026-12-18; each table was checked against the source by SHA-256 of its rows. Dan decided that the abbreviation tables go into the public repo in full. Nothing else taken directly from the Bluebook is in this repo: rule text is stated in our own words, and the tests use citations we wrote.
- **T1's code forms.** New `bluebook_t1_codes.json` holds, for each T1 jurisdiction (T1.1, T1.2, T1.5, 51 T1.3 and 6 T1.4), its statutory-compilation forms, the code names and publishers they take, and the subject abbreviations that fill a `<Subject>` slot. `citeform.build_t1_codes()` builds it from the T1 pages, which are kept only in Dan's private repository. `python3 citeform.py t1 "<state>" statutes` prints a jurisdiction's forms. The research memo's citation block (`legal-research.workflow.js`, `BLUEBOOK`) now tells the writer to take a state code's form from it instead of from memory.
- **The rules, restated.** `bluebook_rules.json` restates every rule (R. 1 to R. 23) and every Bluepages rule in our own words, 1,156 records, each saying what a check would need (`pattern`, `pattern+tables`, `judgment`, `source-needed`, `not-a-check`) and which existing check covers it. Model agents wrote it from the rules; a script confirmed no statement repeats 8 consecutive words of the rule text (16 exceptions are prescribed forms or lists of rule numbers) and that every page is covered. It is for choosing checks to build; `reviews/2026-12-18-bluebook-rules-database.md` lists the 343 mandatory or preferred pattern-decidable rules no check covers yet.
- **A regression set.** `bluebook_model_citations.json` holds 29 model citations we wrote, each in law-review and court-document form with italics and small caps tagged; every case was checked with CourtListener's citation lookup and every other source against how courts cite it. `test_citeform_bluebook_tables.py` runs every citation-form and typeface check over them and expects no finding. In the private repository the same test also runs over the Bluebook's own example citations and Quick Style Guide (about 1,470 citations). Its first run there found 14 false positives in the new checks, all fixed: state codes cited with a note or an appendix, session laws, city codes, cites inside 'to be codified at', database currency parentheticals, two adjacent agency initialisms, 'et seq.' inside an article title, T10.1 cities in case names (the rules' own examples spell them out), and restatement titles in court documents (the Bluepages spell them out; the T6 abbreviation now applies in footnotes only).
- **Only scripts read them.** `citeform.py` loads the file once and expands the bracket forms (`Administrat[or, rix]` / `Adm’[r, x]`). No agent prompt carries a table.
- **Checks**, all decidable from the draft and all plain text, so they run on .docx, .md and .txt:
  - `cite-court-paren` (R. 10.4, R. 6.1(a), R. 6.2(b), T7, T10). It flags:
    - a court of appeals or district cite with only a year;
    - a U.S. / S. Ct. / L. Ed. cite that names a court;
    - a regional reporter with no state;
    - `(Mich. Sup. Ct. …)` for a highest court (New York excepted);
    - a state's official reporter repeated in the parenthetical (`99 Mass. 376 (Mass. 1868)`);
    - `2nd` / `3rd`, `C.A.9`, `Calif.` / `Penn.` / `W.Va.`, spelled-out court and state names;
    - spacing, as in `S.D. N.Y.` and `D.Mass.`.

    A parallel cite is skipped.
  - `cite-case-abbrev` (R. 10.2.2, T6, T10). It looks at a case name that opens a citation clause, and only when its citation ends the clause. Silent cases:
    - a party that is a place in its entirety;
    - a one-word party, which is nearly always a surname;
    - a textual sentence.

    Plurals add an "s".
  - `cite-case-name` (R. 10.2.1(a), (f)): `et al.`, `State of` / `Commonwealth of` / `People of`, and `United States of America`.
  - `cite-month-abbrev` (T12): a month written out, or written `Sept.`, in a citation date.
  - `cite-statute` (R. 12, T1). Federal slips: `42 USC`, a missing `§`, `U.S.C.A.` without West, a publisher after `U.S.C.`, `Pub. L.` without `No.`, `IRC`, `FRCP`, `Fed. R. Evidence`. Restatements and model codes: `Restatement Second`, a missing `(A.L.I.`, `(Am. L. Inst.` (the 22nd edition writes `A.L.I.`), T6 words left in full in the title, `U.S.S.G.`. State codes: the name must be one T1.3 gives that state, with its subject list expanded (California, Texas, New York, Maryland). The year parenthetical must name a publisher when every form of that code does, and none when no form does. A missing year is reported. Variant state abbreviations (`Calif.`, `Ky`) are corrected. R. 12.1's own `Pa. Stat. Ann.` is accepted.
  - `cite-constitution` (R. 11, T16): `Art.`/`Amend.`/`Cl.`, Arabic numerals for federal articles and amendments, `sec.`, a comma after `Const.`, a missing comma before `§`.
  - `cite-subdivision` (R. 3.2, R. 3.3, T16): `n. 80`, `fn. 3`, `at p.`, `at §`, `et seq.`, and `§` vs `§§`.
  - `cite-history` (R. 10.7, T8): spelled-out phrases (`affirmed`, `certiorari denied`), and commas missing after phrases that take one or added after ones that take a direct object (`rev’g,`).
  - `cite-judge` (R. 9, T11): `(Justice Scalia, dissenting)`, `(Breyer, J. dissenting)`, `(Roberts, CJ, …)`, `and` for `&` with `JJ.`.
  - Past eight findings of one kind, the first twelve stay findings and the rest become one conventions row (`citation_form_rollup`).
- **Wiring.**
  - `/cite-check`: `extract_cites.py` `form_layer` adds the findings. The workflow reports them as kind `citation` in the Citation form section, which is never "Needs your attention".
  - `/proofread`: `extract_proof.py` adds them to the lint pool. They go through the verify pass, whose prompt now says how to judge them, and are reported under Citation mechanics.
  - Journal titles: `python3 citeform.py journal-abbr "<title>"` prints a journal abbreviation (T13, then T10 and T6; R. 6.1(a) spacing, with `University` set off as part of an institution's name). `/build-library` step 7 now starts from it.
- **Tests.** `test_citeform_bluebook_tables.py` covers every check and table, with our own citations: real authorities where the case matters, placeholder parties where only the form does.
- **Live check.** Run on three of Dan's article drafts (306, 335 and 293 notes), the first four checks gave 6 findings in all, every one correct, and no false positives. The five added later gave 19 more, also all correct. Among them were `Ark. Code` and `Va. Code` (T1.3: `Ann.`), `Ky Rev. Stat.`, `U.S. Const. Amend. I`, `18 USC`, `6 U.S.C. 111(b)` without `§`, `n. 205`, `cert denied`, and `et seq.`

## What the Codex skills have today

`codex/cite-check` and `codex/internal-proofread` carry `symbol_spacing.py` and no short-form or typeface layer, so there is no shared citation-form module to extend.

## What would match the Claude side, if Dan wants it

- `bluebook_tables.json` and `bluebook_t1_codes.json`, plus the table section of `citeform.py` from `bluebook_tables()` to the end, as a stand-alone module in each Codex skill that reads citations, with `test_citeform_bluebook_tables.py`. The module needs only `json`, `os` and `re`; `case_name_abbrev_lint` also uses `CASE_NAME_FMT` and `classify_case_name` (with their helper patterns) from `citeform.py`.
- `extract_cites.py` and the internal-proofread extractor call `citation_form_lint` per footnote and `citation_form_rollup` once, and their reports list the four rule ids as citation form.

## Done in Codex 1.7.17

- Added identical standalone citation-form modules and table data beside Cite Check and Internal Proofread.
- Wired body and note checks into both extractors, with one draft-wide roll-up and a disclosed skip when table data cannot be read.
- Added Citation form reporting, skill guidance, parity enforcement, and offline coverage for every rule id, the model-citation regression set, extractor wiring, and missing-data handling.

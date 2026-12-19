# Bluebook rules database (22nd ed.): what is recorded and what could be checked

Built 2026-12-18. The database is `claude-code/skills/legal-research/bluebook_rules.json`: 1156 records, one per requirement, 990 from the rules (Whitepages) and 166 from the Bluepages. Each record restates the rule in our own words and says what a check would need.

Model agents wrote the records from the full rule text; a script then confirmed that no statement repeats 8 or more consecutive words of the source (apart from 16 that list prescribed abbreviations, forms or rule numbers) and that every page of the rules is covered. The records have not been reviewed one by one: check a record against the rule before building a check on it.

## Counts

| What a check would need | Records |
|---|---|
| pattern | 417 |
| pattern+tables | 85 |
| judgment | 417 |
| source-needed | 106 |
| not-a-check | 131 |

Already covered by an existing check: 193 records (fmt-typeface 31, cite-statute 28, cite-history 20, cite-short-form 16, cite-id 15, cite-supra-target 13, cite-court-paren 13, cite-subdivision 10, journal-abbr 8, cite-case-abbrev 6, cite-judge 5, cite-signal-comma 4, cite-pincite 4, cite-case-name 4, cite-section-spacing 3, cross-reference 3, cite-constitution 3, cite-month-abbrev 3, cite-range-dash 2, cite-terminal-punct 1, cite-case-consistency 1).

## Candidates for new checks

Mandatory or preferred rules that a pattern (with or without a table) could decide and that no check covers yet: 343 records, grouped by rule.

### R. 1 (18)

- **R. 1.1(a)#3** A footnote call number follows any comma, semicolon or period, but goes before a dash or colon. Check: Regex on the draft body: footnote reference placed after an em dash or colon rather than before it.
- **R. 1.2(a)#6** See also: adds further supporting material after stronger authorities have already been cited or discussed. A parenthetical explaining relevance is required after a see also citation. Check: Regex: 'See also' citation lacking a trailing explanatory parenthetical.
- **R. 1.2(a)#7** Cf.: introduces authority backing a different but sufficiently analogous proposition (literally, compare). Because relevance is rarely obvious, even a brief explanatory parenthetical is required. Check: Regex: 'Cf.' citation lacking a trailing explanatory parenthetical.
- **R. 1.2(b)** Compare ... with ...: use the pair when setting authorities side by side supports or illustrates the point. A comma goes before with, and before and. Each authority needs an explanatory parenthetical, and compare never appears without its with. Check: Regex: 'Compare' without matching ', with'; each authority lacking a parenthetical.
- **R. 1.2(b)#2** Contrast ... with ...: same structure for a contrast; with is comma-preceded and an explanatory parenthetical follows every authority. Check: Regex: 'Contrast' without ', with'; each authority lacking a parenthetical.
- **R. 1.2(c)#3** But cf.: the authority backs a proposition analogous to the opposite of the main one. A relevance parenthetical is required. Check: Regex: 'But cf.' citation lacking trailing explanatory parenthetical.
- **R. 1.2(c)#4** Drop the word but from but see and but cf. when the signal follows another negative signal. Check: Regex: 'Contra ...; but see' or '; but cf.' following a negative signal in one string.
- **R. 1.3** When a string uses several signals, arrange the signals and their authorities in the order listed in rule 1.2; e.g. takes the position of the signal it is attached to. Check: Regex on signal sequence within a citation sentence versus the rule 1.2 order.
- **R. 1.3#2** In a citation sentence, signals of the same family (support, comparison, contradiction, background) are joined by semicolons within one sentence; signals of different families go in separate citation sentences. Check: Regex: a signal of a different family after a semicolon instead of a period.
- **R. 1.4** Authorities under one signal are separated by semicolons. Check: Regex: authorities in a string separated by something other than semicolons.
- **R. 1.5(a)(i)** A parenthetical that does not quote the authority usually opens with a present participle and never with a capital letter. Check: Regex: non-quotation parenthetical after a citation beginning with a capital letter.
- **R. 1.5(a)(ii)** A parenthetical that quotes a complete sentence, or text reading as one, opens with a capital and carries closing punctuation; show omissions as rule 5.3(b) directs. Check: Regex: quotation parenthetical containing a full sentence lacking initial capital or terminal period.
- **R. 1.5(a)(ii)#2** Do not preface a full-sentence quotation with an explanatory verb such as explaining that; give the quotation alone in the parenthetical. Check: Regex: '(explaining that “' or similar verb followed by a quoted full sentence.
- **R. 1.5(b)** Several parentheticals on one citation follow a fixed order: the date, any hereinafter name, en banc, the opinion of an individual judge, the plurality and per curiam labels, then the notes about changes to a quotation (an alteration that was already in the original, added emphasis, an omitted footnote or citation), then quoting or citing, the URL, the last-visited date, an explanatory parenthetical, and finally prior or subsequent history. Check: Parse the run of parentheticals and compare with the sequence.
- **R. 1.5(b)#3** For an online source that works like a print source (citable under rule 18.2.1(b)(ii)), the URL goes just ahead of the explanatory parenthetical; an archival link follows the URL (rule 18.2.1(d)). Check: Regex: URL appearing after an explanatory parenthetical.
- **R. 1.5(b)#5** If the cited material itself quotes or cites several sources, list all of them in one parenthetical in citation order, using 'first ...; and then ...' for two and 'first ...; then ...; and then ...' for three or more. Check: Regex: separate '(quoting ...) (quoting ...)' parentheticals back to back.
- **R. 1.6(a)(i)** Use in to name the collection when citing a short work published in a volume of such works. Check: Regex: article or essay citation with editor parenthetical lacking 'in'.
- **R. 1.6(a)(ii)#2** For an excerpt or partial reprint, add as before reprinted in. Check: Regex: legislative-report cites using 'reprinted in' where only an excerpt is reprinted, lacking 'as'.

### R. 2 (1)

- **R. 2.3** Leave one space after punctuation in proportional fonts; two only in monospaced fonts like Courier. Check: Regex: two consecutive spaces after a period in a proportional-font draft.

### R. 3 (15)

- **R. 3** Subdivision words in citations (columns, sections and the like) are generally shortened; the list of shortenings is in a table. The page otherwise only lists rules 3.1 to 3.5. Check: Flag spelled-out subdivision words (section, paragraph, volume, column, etc.) in citation clauses and compare against T16.
- **R. 3.1(a)** Give a numbered volume in Arabic numerals. If the citation names the author of the whole multivolume work, the volume number goes before the author's name; otherwise it goes before the title of that volume. Check: Flag Roman-numeral volume numbers in book cites.
- **R. 3.1(a)#2** Where a periodical or annual has no volume number but the year identifies the volume, use the year in the volume position and leave out the year after the pincite. Check: Detect a year-as-volume journal cite that also carries a trailing year parenthetical.
- **R. 3.1(a)#3** When a volume designation contains words, or when volumes restart each year, put the year or wording in square brackets before the volume to prevent confusion. Check: Look for a bracketed year or binder designation preceding the volume of services and English reports.
- **R. 3.1(c)** A separately paginated supplement is identified, with its date, in a closing parenthetical. To cite the main volume and the supplement together, join them with an ampersand. Check: Check the `Supp.` form and the ` & Supp.` joiner in the date parenthetical.
- **R. 3.2(a)#7** List nonconsecutive pages individually, separated by commas. In a source with star paging, drop the star on the second number of a range but keep it on every separate page. Check: Check star retention on single pages and its absence on the end of a range.
- **R. 3.2(b)#3** To cite a page range plus a single footnote within that range, give the range, a comma, then the footnote cite in its usual form. Check: Pattern for `range, page n.N`.
- **R. 3.2(b)#4** Several notes take 'nn.' with a range. Notes that are not consecutive are written like nonconsecutive pages, except that '&' joins two notes on one page, and replaces the last comma when three or more notes share a page (not in internal cross-references). Check: Check `nn.` for plural notes and the `&` joiner for same-page notes.
- **R. 3.2(b)#5** To point to both a page's text and a footnote beginning on that page, join the page number and note with an ampersand. Check: Pattern `page & n.N`.
- **R. 3.2(c)#2** To cite text and an endnote called out from it, join the text page and the endnote's page with an ampersand. Other endnote cites follow the footnote rules. Check: Pattern `N & M n.K`.
- **R. 3.2(d)** Tables, figures, charts and graphs are cited by page plus the source's own designation, using the T16 abbreviations. Photographs and art objects are handled by rule 18.9. Check: Flag `Table`, `Figure`, `Chart` spelled out in a citation instead of tbl., fig., etc.
- **R. 3.2(d)#2** Several graphics on one page take the plural abbreviation, separated by commas and ampersands rather than en dashes. Check: Flag `figs.`/`tbls.` followed by a dash range.
- **R. 3.4** An appendix, or an appended note or comment, is indicated with its T16 abbreviation placed after the largest full subdivision to which it is attached (page, section, chapter, title or volume). Check: Flag spelled-out `appendix`/`comment` where `app.`/`cmt.` is required.
- **R. 3.4#2** To cite a particular page or section inside an appendix, place the page or section after the appendix designation. Check: Pattern `app. (§|at)`.
- **R. 3.4#3** Other appended material that comments on or elaborates the text it follows is cited as a note or an appendix to that text, including advisory committee notes and illustrations to Restatement comments. Check: Check `advisory committee's note` and `illus.` forms.

### R. 4 (1)

- **R. 4.2(b)#2** Later cites use the bracketed short name, a comma, and the usual supra cross-reference. Check: For each `[hereinafter X]`, later cites of the source should use X.

### R. 5 (11)

- **R. 5.1(a)(i)** A quotation of fifty words or more is set as a block: indented both sides, single-spaced, justified, and with no surrounding quotation marks. Quotation marks inside the block stay as in the original. Check: In a .docx, find quoted passages of 50+ words enclosed in quotation marks inline, and block quotes under 50 words.
- **R. 5.1(b)(i)** A short quotation (under fifty words) stays in the running text inside quotation marks. A quotation within it is shown with single marks. Check: Flag a block-indented passage under 50 words, and double marks nested inside double marks.
- **R. 5.1(b)(ii)** The footnote number or citation goes right after the closing quotation mark, unless placing it a little earlier or later is more accurate. Check: Check that a footnote call follows the closing quote mark.
- **R. 5.1(b)(iv)** Commas and periods go inside the closing quotation mark. Other punctuation goes inside only when it was part of the original. Check: Flag `”,` and `”.` reversed as `,”`/`.”` violations: a comma or period placed after the closing mark, and `;”` or `:”` pairs for judgment.
- **R. 5.2(d)(iii)** Do not state that emphasis in the quoted text appeared in the original. Check: Flag `(emphasis in original)`.
- **R. 5.2(f)(i)** When an in-line quotation begins and ends at exactly the points where the source's inner quotation marks begin and end, drop those inner marks. Check: Flag `“‘ ... ’”` wrapping an entire quotation.
- **R. 5.3** Omitted words are marked with an ellipsis of three spaced periods, with spaces around the group. An ellipsis never opens a quotation and is not used merely because words were altered. Check: Flag `...` without spaces, four-dot ellipses mid-sentence misuse, and an ellipsis immediately after an opening quotation mark.
- **R. 5.3(a)** When a quotation is used as a phrase or clause, do not show omissions before or after it. Omissions in the middle of the phrase are shown with an ellipsis. Check: Flag a leading or trailing ellipsis in a quotation used as a phrase.
- **R. 5.3(b)(iii)** If the end of a quoted sentence is dropped, place the ellipsis between the last quoted word and the sentence's closing punctuation. Check: Check ellipsis then terminal period (four marks) at the end of a quoted full sentence.
- **R. 5.3(b)(iv)** Do not mark deleted material that comes after the period or other final punctuation ending the last quoted sentence. Check: Flag an ellipsis following a sentence-final period at the end of a quotation.
- **R. 5.3(b)(v)** When material after a quoted sentence's end is deleted and more quotation follows, keep the sentence's final punctuation and add an ellipsis before the resumed quotation. Check: Check for period followed by ellipsis between quoted sentences.

### R. 6 (18)

- **R. 6.1(a)** Close up adjacent single capital letters with no space between them. Check: Regex for a single capital plus period followed by a space and another single capital plus period.
- **R. 6.1(a)#2** Do not close up a single capital with a longer abbreviation; leave a space. Check: Regex for a single capital+period glued to a multi-letter abbreviation.
- **R. 6.1(a)#4** Numerals and ordinals count as single capitals for spacing, so they close up with adjacent single capitals. Check: Regex for reporter series like F. 3d written with a space.
- **R. 6.1(a)#5** Put a space next to any abbreviation of two or more letters, including before a series number. Check: Regex for multi-letter reporter abbreviations closed up with the series number.
- **R. 6.1(a)#6** Initials in a person's name are closed up. Check: Regex for author initials separated by a space.
- **R. 6.1(b)** End each abbreviation with a period, unless the abbreviation's last letter is the original word's final letter set off by an apostrophe, in which case no period follows. Check: Flag table abbreviations missing the period, or apostrophe forms with one.
- **R. 6.1(b)#4** Abbreviations that are not commonly spoken as initials, such as state and district abbreviations, always keep their periods. Check: Flag NY, SD, etc. written without periods in citations.
- **R. 6.2(a)** In text and footnotes, spell out zero through ninety-nine and use numerals for larger numbers, subject to the exceptions listed in (i)–(vii). Check: Regex for bare numerals under 100 in prose, excluding citation material and the exception categories.
- **R. 6.2(a)(i)** A number that opens a sentence is written out in words. Check: Regex for a sentence starting with a digit.
- **R. 6.2(a)(iv)** Use numerals for any number containing a decimal point. Check: Regex for decimals spelled out in words.
- **R. 6.2(a)(vi)** Section and other subdivision numbers are written as numerals. Check: Regex for 'section' followed by a spelled-out number.
- **R. 6.2(a)(vii)** Numbers of four or more digits in text and citations take commas between groups of three digits. Check: Regex for 4+ digit numbers in prose lacking commas.
- **R. 6.2(a)(vii)#2** Do not insert commas in page numbers, statute numbers, volume numbers, database locators, docket numbers, U.S. Code cites, or other sources whose own numbering has no commas. Check: Regex for a comma inside a WL/LEXIS number, volume, or page.
- **R. 6.2(b)(i)** Outside citations, ordinals follow the numeral rule in 6.2(a); inside citations, ordinals are always numerals, and superscripts are not used. Check: Regex for superscript ordinals or spelled-out ordinals in citations.
- **R. 6.2(b)(ii)** Where a numeral is called for in text, ordinals ending in 2 or 3 are written 2nd and 3rd; in citations they are written 2d and 3d. No superscripts either way. Check: Regex for 2nd/3rd inside a citation and 2d/3d in textual sentences.
- **R. 6.2(c)** Never begin a sentence with the § or ¶ symbol; spell the word out. Check: Regex for a sentence starting with § or ¶.
- **R. 6.2(d)** Use $ and % wherever the number is a numeral and spell out 'dollars' and 'percent' where the number is in words. Check: Regex for numeral plus the word 'percent' or 'dollars', and spelled number plus symbol.
- **R. 6.2(d)#2** Never start a sentence with the $ or % symbol, and leave no space between the symbol and its numeral. Check: Regex for sentence-initial symbol and for '$ 5' or '5 %'.

### R. 7 (2)

- **R. 7(b)#2** Latin terms commonly used in legal writing count as common English and stay in roman; very long, obsolete, or uncommon Latin phrases are italicized. Check: Compare against a list of common Latin terms (e.g., e.g., i.e., prima facie, en banc, habeas corpus) that should be roman.
- **R. 7(d)** Italicize a lowercase 'l' used as a subdivision label, to distinguish it from the numeral 1. Check: Regex for subdivision (l) or 'cmt. l' with the letter in roman.

### R. 8 (2)

- **R. 8(a)** Capitalize every word of a heading or title, including the first word and the word after a colon, except articles, conjunctions, and prepositions of four or fewer letters that do not start the title or follow a colon. Check: Title-case check of headings and cited titles with the four-letter exception.
- **R. 8(d)(ii)#2** 'Circuit' takes a capital when it accompanies a particular circuit's name or number. Check: Regex for 'Fifth circuit' style lowercase after a circuit name.

### R. 10 (27)

- **R. 10.1#2** An undecided case shows the docket number and a 'filed' date; an unpublished decision shows docket number, slip opinion pinpoint if any, and the full decision date. Check: Regex for 'No. ...' docket cites lacking a reporter and a full date.
- **R. 10.1#3** A decision available only on a database is cited with docket number, database identifier, star-page pinpoints, and a court-and-full-date parenthetical; a revised version adds the revision date. Check: Regex for WL/LEXIS cites: docket number first, 'at *' pinpoint, full date.
- **R. 10.2.1(a)** For consolidated actions, cite only the first-listed case. Early cases that used a turned comma in a name (M‘Culloch) keep it rather than an ordinary apostrophe. Check: Flag a case name with a second 'v.' joined by a comma; flag M’Culloch with straight/curly apostrophe.
- **R. 10.2.1(b)** Shorten expressions like 'on the relation of' to 'ex rel.' and 'in the matter of' to 'In re'. Keep only the first procedural phrase; when adversary parties are named, keep only 'ex rel.'. Check: Regex for 'In re X v. Y'; for unabbreviated 'on the relation of', 'in the matter of'.
- **R. 10.2.1(d)** Drop an initial 'The' from a party's name, unless it opens the name of the res in an in rem case or belongs to 'The King'/'The Queen'. Check: Regex for 'v. The ' or '^The ... v.' in case names.
- **R. 10.2.1(e)** Omit descriptive words such as administrator, executor, or trustee that merely describe a party already named; keep them when part of the party's actual name. Check: Regex for a trailing ', Administrator|Executor|Trustee' after a party name.
- **R. 10.2.1(f)#2** Drop 'City of', 'County of', 'Village of', 'Township of' unless the expression opens a party's name. Check: Regex for 'City of' etc. not at the start of a party name.
- **R. 10.2.1(h)** Drop 'Inc.', 'Ltd.', 'L.L.C.', 'N.A.', 'F.S.B.' and the like when another word in the name (for example Ass’n, Bros., Co., Corp., Ins., R.R.) already shows the party is a business. Apply narrowly: drop it only when the name could not be read as a person's. Check: Regex for 'Co., Inc.' / 'Corp., Inc.' style doubled designators in one party name.
- **R. 10.2.1(j)** Cite the Commissioner of Internal Revenue simply as 'Commissioner' in text, or 'Comm’r' in citations. Check: Regex for 'Commissioner of Internal Revenue' in a case name.
- **R. 10.3.1(b)#2** If a decision has an official public-domain (medium-neutral) citation, give it, together with the regional reporter parallel where one exists. Check: Detect states with public-domain formats where the cite omits the neutral cite.
- **R. 10.3.2** A reporter citation is volume, abbreviated reporter name (T1), and first page, set in roman; spacing in reporter abbreviations follows rule 6.1(a). Check: Regex volume-reporter-page with reporter in T1 list.
- **R. 10.3.2#2** Where editor-named reporters were folded into numbered jurisdiction-named series, cite the series name and number without the editor's name. Check: Flag early editor-named series (Vroom, etc.) where a continuous series exists.
- **R. 10.3.2#3** The earliest U.S. Reports volumes (through 90 U.S., the last Wallace volume) and some early state reporters (T1.3) are cited with the reporter-editor's name and volume as well; use that form when the pagination matches, and give both cites when it does not. Check: Regex: U.S. volume ≤ 90 lacking '(n Wall.)' style editor parenthetical.
- **R. 10.3.3** For a decision with a public-domain cite: case name, year, state postal code, T7 court abbreviation (omitted for the highest court), sequence number, a 'U' for unpublished ones, paragraph pinpoints, and a parallel regional cite when available. Check: Regex: year, two-letter state, sequence number, then ¶ pinpoint and parallel cite.
- **R. 10.5(b)** Cases that are unreported, or cited to a loose-leaf service, slip opinion, database, or newspaper, show the exact date. 'Unpublished' decisions that are nonetheless reported (for example in the Federal Appendix) need only the year. Check: Regex: WL/LEXIS/slip cites must have month-day-year; F. App’x need only year.
- **R. 10.5(c)** Use the date of the most recent major disposition (filing, argument, or dismissal), and explain the date's significance in the parenthetical unless explained elsewhere in the cite. Check: Docket-only cites should contain filed/argued/dismissed in the parenthetical.
- **R. 10.6.1(a)** Weight-of-authority information (en banc, per curiam, 2-1 decision, mem., a named Justice, unpublished table decision) goes in its own parenthetical after the date parenthetical. Check: Detect weight words inside the court/date parenthetical.
- **R. 10.6.2(b)** Since 1969 in-chambers opinions are in U.S. Reports and are cited there. Check: Same parenthetical regex as R. 10.6.2.
- **R. 10.6.4** Parentheticals run in this order: weight of authority, then quoting/citing, then explanatory; history follows. A quoting or citing parenthetical needed by text inside an explanatory parenthetical is nested within it. Check: Detect a '(quoting|citing' parenthetical placed before a weight-of-authority one.
- **R. 10.8.1(b)** A slip-opinion case gives docket number, court, and full date of the latest major disposition. Always give the full docket number, and note any renumbering. Check: Docket pattern 'No. NN-NNN' must have both parts.
- **R. 10.8.1(b)#2** If the date is not the decision date, say what it is inside the parenthetical. A pinpoint to a separately paginated slip opinion uses 'slip op. at'; with continuous pagination give both the starting page and the pinpoint page. Check: Regex for 'slip op. at N' vs 'slip op. N, N'.
- **R. 10.8.3** A filing is cited by the document's name as it appears on it (abbreviated per rule 10.2.1(c)), then any pinpoint, then the case citation and docket number. If no decision exists, the date is the filing date; if one exists, cite it normally. Check: Regex: document title, 'at N,' then case name; docket number present.
- **R. 10.8.3#2** Always include the docket number (in parentheses after a reported cite, or as the citation when unreported). A court-assigned document number (e.g., PACER) may be added but is needed only if essential for finding the document. Check: Flag a filing cite with no 'No.' docket number.
- **R. 10.8.3#3** Oral argument transcripts and transcripts of record follow the same pattern as other filings.
- **R. 10.8.3#5** Audio of oral arguments or oral dissents follows the filing form but may use a descriptive title and time-marker pinpoints; if online, add a URL per rule 18.8. Check: Time-marker pinpoints (mm:ss) after 'at'.
- **R. 10.9(a)(ii)** Short forms for database cases use the unique database identifier; where none exists, 'at *pin' plus the database parenthetical. Check: Regex: 'Name, YYYY WL NNN, at *N'.
- **R. 10.9(a)(iii)** Slip-opinion short forms use the name and 'slip op. at'; if several slip opinions of one case are cited, give each a unique identifier or add a court or date parenthetical to each short form. Check: Regex for ', slip op. at N'.

### R. 12 (26)

- **R. 12.2.1(c)** Cite a private law to the session laws if it is printed there; if not, to a secondary source. Check: Match 'Priv. L. No.' followed by Stat. volume/page.
- **R. 12.2.2(a)#3** If the current text is divided between a code's main volume and its supplement, cite both according to R. 3.1(c). Check: Regex for '(YYYY & Supp. ... YYYY)' on a code cite.
- **R. 12.3.1(a)** Give the act's name and its original section number only when the statute is customarily cited that way or it would help identification. Drop a leading 'The'; include the year when it is part of the official title; an official name, popular name, or both is acceptable. Check: Flag statute names beginning with 'The '.
- **R. 12.3.1(e)** Material found only in a supplement or pocket part is cited under R. 3.1(c) with a 'Supp.' date form. Check: Regex for 'Supp.' inside the year parenthetical.
- **R. 12.3.1(f)** Uncodified laws printed in a separate compilation attached to a code are cited with that compilation's name as part of the code reference. Check: Recognize 'Unconsol.' forms; otherwise judgment.
- **R. 12.3.1(g)** A statute printed in a code appendix as if it were part of the code is cited under R. 3.4 with 'app.'. Check: Regex for 'U.S.C. app. §'.
- **R. 12.3.1(h)** A statute that appears in the notes to a U.S. Code section is cited under R. 3.4, with a descriptive parenthetical when needed to identify the note. Check: Regex for '§ NNN note'.
- **R. 12.3.2#3** When a provision is printed in the main volume and also in a supplement or pocket part, include both years in the manner of R. 3.1(c). Check: Regex for '(YYYY & Supp. YYYY)'.
- **R. 12.4(a)#2** An act with no official or popular name is identified as 'Act of [enactment date]' (or 'Act effective [date]' if the enactment date is unknown); other identifiers may go in a parenthetical. Do not use the bill's long descriptive title. Check: Regex for '^Act of <Mon.> D, YYYY'; flag session-law cites beginning 'An Act'.
- **R. 12.4(b)** Give the volume (or the year, if unnumbered) then the session-law abbreviation in roman type. Federal is 'Stat.'; state abbreviations are in T1.3 and T1.4. A state session-law name begins with the T10 state abbreviation even if the official title lacks the state, and unnecessary words are dropped. Check: Regex for 'Laws of <State>' and check abbreviation against T1.3/T1.4/T10.
- **R. 12.4(d)** When a session law has its own sections that in turn contain sections of the act it amends, write the bill's sections as 'sec.' and the amended act's sections with '§'. Check: Regex for 'sec. N, § M'.
- **R. 12.4(e)#2** Omit the year of passage when the act's name, or the session-law title, already contains that year. Check: If the name contains a year (e.g., 'of 1933') and the same year appears in the parenthetical, flag as redundant.
- **R. 12.6** For a statute cited to something other than a code, session laws or database, give the act's name and public law or chapter number in session-law style, then the section if only part is cited. Check: Regex for 'Pub. L. No. N-N' followed by a service or secondary source.
- **R. 12.6#2** Where possible, cite federal statutes (especially post-1974) to U.S.C.C.A.N., stating the Statutes at Large volume (and page if known) in a parenthetical-style bracket. The U.S.C.C.A.N. and Stat. page numbers often differ. Check: Regex for 'U.S.C.C.A.N. (NN Stat.)'.
- **R. 12.6#3** Whole act: give the beginning page. Part of an act: give the beginning page and the pages of the cited portion. Add codification information in a parenthetical if known. Check: Section cite to U.S.C.C.A.N. should have two page numbers.
- **R. 12.9.2** Cite ordinances like statutes, always opening with the political subdivision and the abbreviated state. Abbreviate the subdivision's name only if T10 does. Codified ordinances give the code name (T1), section or subdivision, and code year per R. 12.3.2; subdivision, state and code names go in small capitals. Check: Regex for '<City>, <State>, Code § n (year)'; verify abbreviations against T10.
- **R. 12.9.2#2** An uncodified ordinance is cited by its number (or its name if unnumbered) with the exact adoption date in a parenthetical. Subdivision, state and ordinance name stay in ordinary roman type. Check: Regex for 'Ordinance <n> (Mon. D, YYYY)'.
- **R. 12.9.4#11** A withdrawn or amended version of a code, restatement or standard is noted per R. 12.7.2 or 12.7.3. Check: Regex for '(<author>, amended YYYY)'.
- **R. 12.9.4#4** A uniform act cited to the Uniform Laws Annotated gives its title abbreviated by T6, the section, any year it was amended or repealed, the U.L.A. volume and the page where the section appears, and the year of that volume. Use the act's latest amendment year even when the cited section was not changed, and note withdrawal, supersession or amendment in a parenthetical (R. 12.7). Check: Regex for 'U.L.A.' preceded by volume and followed by page and year.
- **R. 12.9.4#7** A draft uniform act is cited with the drafting body and the date of the draft in a parenthetical. Check: Regex for '(Unif. L. Comm'n, Draft <date>)'.
- **R. 12.9.4#9** Comments, notes and other addenda to these materials are cited under R. 3.4 (e.g., 'cmt.', 'illus.', 'intro. note', 'note on status of section'). Check: Regex for 'cmt.' after section; check 'cmt. b' form.
- **R. 12.9.5** The old Model Code and the newer Model Rules of Professional Conduct are cited following R. 12.9.4, including the ethical-consideration and disciplinary-rule forms. Check: Regex for 'Model Code of Pro. Resp. (Canon|EC|DR)'.
- **R. 12.9.5#2** Model Rules cites use a lowercase 'r.' for the rule; a discussion draft is identified in the parenthetical; commentary follows R. 3.4. Check: Regex for 'Model Rules of Pro. Conduct r. N'.
- **R. 12.9.5#3** Cite ABA formal and informal ethics opinions by issuing committee (abbreviated per T6), opinion type and number, and year; the subject may be added in a parenthetical. Check: Regex for 'A.B.A. Comm. on ... (Formal|Informal) Op. N (YYYY)'.
- **R. 12.10(c)** Outside the U.S. Code, spell out 'section' in law-review text and footnote text; the § symbol is reserved for citations. For U.S. Code provisions the symbol may appear in text. Check: Regex for '§' in running footnote or body text (not inside a citation clause), excluding U.S.C. provisions.
- **R. 12.10(d)** For a code read in a database, build the short form around the database name; for a purely online source, use the ordinary short form, and do not repeat the URL. Check: Regex for '§ n (Westlaw)' / '(LEXIS)' as a short form after a database cite.

### R. 13 (15)

- **R. 13.2(a)** Cite a federal bill with its name (if relevant), chamber abbreviation, bill number, Congress number, section (if any), and publication year. Check: Regex: (H.R.|S.) N, Nth Cong. (YYYY).
- **R. 13.2(a)#3** Resolutions are cited the same way with these abbreviations: H.R. Res., S. Res., H.R. Con. Res., S. Con. Res., H.R.J. Res., S.J. Res., S. Exec. Res. Check: Compare the resolution prefix to the seven allowed abbreviations.
- **R. 13.2(b)#2** Enacted simple and concurrent resolutions are cited like unenacted bills; note enactment in a parenthetical unless context makes it obvious. Check: Regex for '(enacted)' after resolution cites.
- **R. 13.2(c)** State bills and resolutions give the legislative body (abbreviated per T6, T9, T10), the number, the body's number or year, and the session designation; the parenthetical gives the T10 state abbreviation and enactment year (or publication year if unenacted). Check: Regex for state bill form; state abbreviation lookup in T10.
- **R. 13.3(a)** Cite a federal hearing with the full cover title, bill number (if any), subcommittee (if any), committee, Congress, page cited, and year. Committee names may be abbreviated per T6, T9, T10. Check: Regex for 'Hearing(s) (on ...)? Before the ...'.
- **R. 13.4(a)** A numbered federal report gives the house, then Congress number hyphenated to report number, part and/or page, and year. House, report abbreviation and 'No.' are in small capitals. Check: Regex: (H.R.|S.) Rep. No. NN-NNN.
- **R. 13.4(a)#3** Numbered documents use H.R. Doc. No., S. Doc. No., or H.R. Misc. Doc. No.; Senate executive and treaty documents use S. Exec. Doc. No. and S. Treaty Doc. No. (often for international agreements; see R. 21.4.5(a)). Check: Compare prefix to the five abbreviations.
- **R. 13.4(c)** Cite unnumbered documents and committee prints as institutional-author works; the Congress number is part of the author name. Persons mainly responsible may be noted in a parenthetical. Check: Regex for '(Comm. Print YYYY)'.
- **R. 13.4(d)** Reports from CRS, GAO and similar bodies are cited as institutional-author works with the agency's report number included in the title. Check: Regex for 'GAO-NN-NNN' and 'RLnnnnn' report numbers.
- **R. 13.4(e)** Congressional journals follow the model shown: chamber journal, Congress, session, page, year. Check: Regex for '(S.|H.R.) Journal, Nth Cong., Nth Sess.'.
- **R. 13.5** Cite post-1873 debates to the Congressional Record, resorting to the daily edition solely for items the permanent edition lacks. The permanent edition differs by continuous pagination, revised text, and no H/S/E page prefix. Check: Regex for 'Cong. Rec. [HSE]N' without '(daily ed.' flags prefix use in the permanent edition.
- **R. 13.5#2** Debates through 1873 use period-specific models: Cong. Globe (1837–1873), Reg. Deb. (1824–1837), Annals of Cong. (1789–1824). Check: Match the source name against the debate year.
- **R. 13.5#4** For volume one of the Annals, add the editors and year of publication in a parenthetical. Check: Regex for '1 Annals of Cong.' lacking an editor parenthetical.
- **R. 13.7(a)** For material in a commercial database, give the database name and its unique identifying code or number; add the database name in a closing parenthetical if the identifier does not make it plain. Check: Regex for 'WL \d+' or '(Westlaw)' / '(LEXIS)' on a legislative cite.
- **R. 13.8(d)** For database material, build the short form from the database's unique identifier if one exists. For online-only material use the ordinary short form and omit the URL after the full cite. Check: Short form retains database identifier.

### R. 14 (12)

- **R. 14.2(a)#5** Rules published in the Federal Register before codification are cited with the common name, the volume and starting page, and the date. Check: Regex for 'N Fed. Reg. N (Date)'.
- **R. 14.2(a)#6** A pincite into a Federal Register rule gives both the page where the rule (or its preamble) begins and the page(s) of the cited material. Check: Fed. Reg. cite with a single page and no start page flagged for review.
- **R. 14.2(a)#7** Where the Federal Register states where the rule will be codified, add that location in a trailing 'to be codified at' parenthetical. Check: Fed. Reg. cite lacking '(to be codified at' flagged for source check.
- **R. 14.2(b)** Notices of proposed rules follow the final-rule form but put the status ('proposed') in front of the date in the parenthetical. Check: NPRM cites should contain '(proposed ' before the date.
- **R. 14.2(b)#2** Administrative notices not moved into the C.F.R. are cited to the Federal Register by volume, page, and date, optionally opening with a description or common name. Notices about adjudications follow rule 14.3. Check: Regex for Fed. Reg. volume/page/date.
- **R. 14.2(c)** Regular agency reports are cited like periodicals (rule 16), with the abbreviated agency name first and periodical abbreviations from T6 and T13. Check: Match 'N Agency Ann. Rep. N (Year)'; check abbreviations in T6/T13.
- **R. 14.3.1(a)** Name an administrative adjudication after the first private party as reported (abbreviated under rule 10.2) or by its official subject-matter title, and drop procedural phrases such as 'In re' and 'In the Matter of'. Check: Flag 'In re' / 'In the Matter of' at the start of an agency-reporter cite.
- **R. 14.3.1(b)** Cite an arbitration like a court case when adversary parties are named, and like an administrative adjudication when they are not; give the arbitrator's name in a parenthetical. Check: Arbitration reporter cites (Lab. Arb. Rep., Indus. Arb.) should end with '(Name, Arb.)'.
- **R. 14.3.2(a)** Cite the agency's official reporter when the decision appears there; T1.2 lists many of them. Check: Check reporter abbreviation against T1.2.
- **R. 14.4(c)#2** Most state adjudications are unreported. Cite the name (rule 14.3.1), case number, an electronic-database cite, and a parenthetical with state (T10), agency (T6), and year. Check: Regex for 'No. N, YYYY WL N (State Agency YYYY)'.
- **R. 14.4(c)#4** Pincites to an unreported state adjudication add 'at' and the page after the database cite, or after the case number if there is no database cite. Check: Regex ', at N (' after case number/WL cite.
- **R. 14.5** For an administrative source taken from a commercial database, give the database name and any unique identifier; add the database name in a closing parenthetical if the identifier does not make it clear. Check: Regex for trailing WL/LEXIS identifiers.

### R. 15 (28)

- **R. 15.1** On first citation give the author's full name as printed, keeping designations like 'Jr.' or 'III' (comma only if the author uses one). Omit titles such as Dr., Prof., Judge, or Justice. Check: Flag 'Prof.', 'Dr.', 'Judge', 'Justice' before an author name in a book cite.
- **R. 15.1#3** When citing one volume of a multivolume work, name only the author of that volume and put the volume number first. Check: Leading volume number then author.
- **R. 15.1(a)** List two or three authors in title-page order; join two with an ampersand, and for three use commas with an ampersand before the last (no comma before it). Check: Flag 'and' between authors; flag comma before '&' with three authors.
- **R. 15.1(b)** For more than three authors, use the first author plus 'et al.' to save space and in short forms; list all authors when particularly relevant, with commas and a final ampersand. Check: Flag four or more listed authors; check 'et al.' not italicized.
- **R. 15.1(c)** A work by an institutional author starts with the institution's complete name, abbreviated under rule 15.1(e). Check: Check institutional names against T6/T10.
- **R. 15.1(e)** Abbreviate an institutional author's name only when the result is unambiguous, using T6 and T10. Drop 'Inc.', 'Ltd.' and the like when the name has a word such as 'Co.' or 'Corp.' that already shows it is a business. Check: Check against T6/T10.
- **R. 15.2(a)** Give an editor's or translator's full name followed by 'ed.' or 'trans.' (in that order if both) inside the edition/publisher/date parenthetical, separated from the rest by a comma. Check: Regex for '(Name ed.,' or 'trans.,' in book parentheticals.
- **R. 15.3#2** For one volume of a multivolume work give that volume's main title. If the title ends in a numeral (or title and page could be confused), set the page off with a comma and 'at'. Check: Title ending in digit followed directly by page number: flag.
- **R. 15.4(a)(i)** A work with only one edition is dated by year of publication; use the edition's date, not a particular printing's. Check: Book cite should end in '(Year)'.
- **R. 15.4(a)(i)#3** Keep the date in the parenthetical even when the title already contains the same year. Check: Title containing a year while date parenthetical is missing.
- **R. 15.4(a)(ii)** If a publisher issued several editions, give the edition and its year, using the publisher's own edition terminology (T14 for publisher abbreviations). Check: Regex for '(Nth ed. Year)'.
- **R. 15.4(a)(iii)** For an edition from someone other than the original publisher, give in order: editor/translator, publisher (abbreviated per 15.1(e)), edition if not first, and date. Add a second parenthetical with the original date unless the work is regularly updated. Check: Publisher in parenthetical implies a second '(Year)' parenthetical.
- **R. 15.4(d)#2** Absent a modern edition, cite the first edition where possible. For a pre-1900 edition give place of publication (states and countries abbreviated per T10) and the publisher, separated by a comma. Check: Regex for '(Place, Publisher Year)'.
- **R. 15.4(d)#3** Use 'n.p.' when the place of publication is unavailable and 'n.d.' when the date is. Check: Detect 'n.p.' / 'n.d.' forms.
- **R. 15.4(e)** Pocket parts and bound supplements are cited following rule 3.1(c). Check: Regex for 'Supp.' in date parenthetical.
- **R. 15.5.1(a)** For a piece in a volume of works by various authors, give the author's full name, the piece's title in italics, 'in', the volume number (if any), and the collection's title; note the starting page and any pinpoint. Editors, edition, publisher, and date go in a parenthetical. Check: Regex for ', in ' followed by collection and page.
- **R. 15.5.2(a)** A previously published document in a collection is cited by giving the original in full, then 'reprinted in' and the collection cite (rule 1.6(a)(ii)). Check: Detect 'reprinted in'.
- **R. 15.6** A preface, foreword, introduction, or epilogue written by a person other than the author is cited with the contributor's name, the designation, and the host work's full citation. Check: Detect 'Introduction to', 'Preface to', etc.
- **R. 15.7(a)** For a series issued by the author, include the serial number in the title; the indicator may be abbreviated per T16 (U.N. documents excepted, rule 21.7). Check: Check serial indicators against T16.
- **R. 15.8(a)** A few frequently cited works (legal dictionaries, C.J.S., Am. Jur. 2d) have special forms that omit author and publisher. Check: Regex for 'C.J.S.' / 'Am. Jur. 2d' / dictionary forms.
- **R. 15.8(c)(i)** An entire Federalist paper is cited with the author in parentheses and no edition; papers by the same author are grouped. Check: Regex for 'The Federalist No.'
- **R. 15.8(c)(i)#2** When citing material inside a Federalist paper, add the usual publication details of the edition used. Check: Federalist cite with 'at' pincite must include an editor parenthetical.
- **R. 15.8(c)(iii)** Wright & Miller is cited with volume number, the name in the prescribed form, edition, and date. Check: Regex for the Wright & Miller form.
- **R. 15.8(c)(iv)** Moore's Federal Practice is cited with volume number, the name in the prescribed form, edition, and date. Check: Regex for the Moore's form.
- **R. 15.8(c)(vi)** The Bluebook itself is cited with its own title, a rule or table pinpoint, the editor parenthetical, and edition and year (22d ed. 2025 for this edition). Check: Regex for 'The Bluebook:' form.
- **R. 15.9(a)** A secondary source from a commercial database gets a full rule 15 cite plus the database cite and any unique identifier. A database cite may be supplied when the source also exists in print. Check: Detect 'Westlaw' / 'Lexis' trailing a book cite.
- **R. 15.9(c)** Cite an ebook only when it is the sole form of the book; add an '(ebook)' parenthetical after the date. Check: Detect '(ebook)' parenthetical presence where URL to ebook store.
- **R. 15.9(c)#2** For an ebook with location numbers instead of pages, use 'loc.' for the pinpoint. Check: Regex ' loc. N '.

### R. 16 (12)

- **R. 16.2#2** Multiple authors are punctuated as under rule 15.1: ampersand for two, commas then ampersand for three, and 'et al.' option beyond. Check: Same as R. 15.1(a).
- **R. 16.4#3** A special annual issue outside the regular pagination is cited in the same way with a parenthetical naming the special issue and using its own numbering. Check: Detect '(Special Issue)' / '(Papers & Proc.)'.
- **R. 16.4#4** If a periodical lacks volume numbers but is consecutively paginated within each year, use the year as the volume and omit the closing year parenthetical. Check: Year-as-volume cites must not have a trailing (Year).
- **R. 16.6(a)** Newspaper articles are cited like nonconsecutive periodicals (16.5) with three differences: label opinion pieces ('Editorial', 'Opinion', 'Letter to the Editor') in roman after the author; add a section parenthetical after the date only if needed; give only the first page, never a pinpoint. Check: Newspaper cite with two page numbers after 'at' flagged.
- **R. 16.7.1(a)** Signed student notes, comments, and projects are cited like other signed articles but with a designation ('Note', 'Comment') before the title, author in roman. A student piece is 'signed' if a student is credited anywhere in the issue; initials alone count as unsigned. Check: Detect 'Note,' 'Comment,' designation after author.
- **R. 16.7.1(b)** Unsigned student pieces start with the periodical's designation (Note, Comment, Case Comment, Project, Recent Case) in roman, then the title (if any) in italics. Check: Cite starting with designation word.
- **R. 16.7.1(c)** A signed student book review uses the designation 'Book Note' whatever the journal calls it, then the title if any; a parenthetical identifies the book reviewed if relevant. Unsigned student reviews follow the unsigned-student form. Check: 'Book Note' and '(reviewing' parenthetical.
- **R. 16.7.2** Non-student book reviews give the reviewer's full name and an italic title; a second parenthetical after the date names the reviewed book when relevant, or says 'book review' if the book need not be identified. An untitled review is cited as 'Book Review'. Check: Detect '(reviewing' or '(book review)'.
- **R. 16.7.5** To cite a multipart article whole, put the part numbers in parentheses after the main title and give volume, first page, and year for each part. If all parts share a volume, use the compressed form. Check: Detect '(pts. N' in title parenthetical.
- **R. 16.7.6** An annotation from a selective case reporter such as A.L.R. is cited by author, the designation 'Annotation' in roman, and the title in italics. Check: Detect 'Annotation,' and A.L.R.
- **R. 16.7.7#2** If volumes are unnumbered, use the institute number or the year as the volume; if the year is used, omit the closing year parenthetical. Check: Year-as-volume cites lack trailing year.
- **R. 16.8(a)** A periodical cited through a database needs the complete rule 16 cite plus the database cite and any unique identifier. A database cite is optional where print also exists. Check: Detect WL/LEXIS identifier after periodical cite.

### R. 17 (13)

- **R. 17.2.1#2** Do not abbreviate title words or drop initial articles in a manuscript title. Put the full date in parentheses right after the title (or after the pincite). Check: Manuscript cite should contain a parenthetical with a full date (month day, year) after title/pincite.
- **R. 17.2.1#3** End the citation with a parenthetical saying the work is unpublished and another saying where it can be found. Check: Regex for "(unpublished manuscript)" followed by "(on file with ...)".
- **R. 17.2.1#4** Student comments or notes written for a journal under faculty supervision but never published take the same format; the first parenthetical names the type of work (for example, unpublished comment). Check: "(unpublished comment)" or "(unpublished note)" followed by location parenthetical.
- **R. 17.2.2** Cite unpublished dissertations and theses like other unpublished manuscripts, but add a parenthetical after the date giving the type of work and the degree-granting institution. Check: Regex for a parenthetical "(Ph.D. dissertation, X)" / "(B.A. thesis, X)" after the date.
- **R. 17.2.3** For an unpublished letter, memo, or press release, name the type of document, then writer and addressee (if any), with title and institutional affiliation when relevant. Abbreviate titles and institutions under T6, T10, T11, and T13. Check: Match "Letter from X to Y (date)", "Memorandum from", "Press Release,"; check abbreviations against T6/T10/T11/T13.
- **R. 17.2.4** Cite personal e-mail by analogy to an unpublished letter. Include the date, and a timestamp if needed to identify the message. An archival note is recommended; e-mail addresses are optional. Check: Match "E-mail from ... to ... (date) (on file with ...)".
- **R. 17.2.4#2** A listserv posting follows the same pattern as e-mail but also gives the poster’s e-mail address and the listserv address. Check: Match "Posting of ... , addr, to addr (date)".
- **R. 17.2.5** Cite an interview with the interviewee’s name, title, and affiliation and the interview date. For an in-person interview give the place before the date. Abbreviate per T6, T10, T11, T13. Check: Match "Interview with" / "Telephone Interview with"; in-person ones need ", in <place>" before date.
- **R. 17.2.6** Cite a speech (including panels and conference talks) by speaker name, plus title and affiliation if in the source or helpful. Then the speech title, pincite if any, and date. Abbreviate title and affiliation per T6 and T10. Check: Match "Address", "Remarks", "Keynote Address" before a date parenthetical; abbreviations via T6/T10.
- **R. 17.2.6#3** For a transcribed but unpublished speech, add a second parenthetical stating where the transcript is held. Check: "(transcript available ...)" after date parenthetical.
- **R. 17.3** Cite a forthcoming work as if already published, with the same typefaces, with three changes: no pincite after the journal or book title; "forthcoming" in the date parenthetical; and the month of publication (if known) plus year there. Leave out the volume number if not yet assigned. Check: Regex "\(forthcoming (Month )?YYYY\)" with no page number between journal abbreviation and the parenthetical.
- **R. 17.3#2** To point to a page of a forthcoming work, attach a second parenthetical giving the manuscript page ("manuscript at N") and a third saying where the document is held. Check: "(forthcoming ...) (manuscript at N)" then "(on file with ...)".
- **R. 17.4** Cite a numbered working paper with a parenthetical giving the sponsoring organization, the designation and number, and the year. Abbreviate the sponsor under R. 15.1(e). Check: Match "(Org., Working Paper No. N, YYYY)"; org abbreviation per T6/T10.

### R. 18 (36)

- **R. 18.2.1(c)** Order multiple parentheticals as in R. 1.5(b): the URL follows format-related parentheticals (such as emphasis added) and related-authority ones (citing, quoting) but comes before explanatory parentheticals. Check: Detect an explanatory parenthetical placed before the URL (e.g. "(noting ...) , https://").
- **R. 18.2.1(d)#2** When an archive tool is used, add the archive URL in square brackets after the full citation. When a saved copy is held instead, add a parenthetical after the URL saying where it is on file. Check: URL followed by " [https://perma.cc/...]" or "(on file with ...)".
- **R. 18.2.2** A web source not citable under another rule is cited as if to its print original or under this rule. Choose the most stable location, give title, pagination, and date as shown on the page, and append the URL after a comma, with archival preservation per R. 18.2.1(d). Check: URL preceded by comma; archive bracket or on-file parenthetical present.
- **R. 18.2.2(a)#3** Cite a website comment by starting with "Comment", then the commenter’s name or handle, a parenthetical with date and time if possible, then italic "on" and a citation to the page being commented on. Check: Match leading "Comment," ... ") on ".
- **R. 18.2.2(b)(i)** Always include the site or domain name (the main page title), in small capitals, capitalized as it appears on the site. Abbreviate per T6, T10, and T13. Check: Main-page title words checked against T6/T10/T13; small caps.
- **R. 18.2.2(c)#3** For undated pages, put a "last visited" date in a parenthetical after the URL. If an archive tool records an archival date, that is the date to use in the "last visited" parenthetical. Check: URL with no date before it should be followed by "(last visited Month D, YYYY)".
- **R. 18.2.2(c)#4** Timestamps are recommended where possible: 24-hour clock followed by a time-zone label. Use the zone shown by the source, else the accessing device’s; if the zone is a daylight-saving subdivision, use the broader label (ET, not EDT). Especially encouraged for comments and posts identifiable by time. Check: Regex ", at HH:MM (ET|CT|MT|PT|UTC...)"; flag EDT/EST/PDT forms and 12-hour am/pm times.
- **R. 18.2.2(d)** The URL should lead straight to the cited source, not to an intermediate page of links. Use a clear shortlink if one exists (wapo.st, imdb.to, but not bit.ly); otherwise the full URL as in the address bar. Check: Flag bit.ly and other opaque shorteners.
- **R. 18.2.2(e)** If a site is reachable through several URLs, cite the primary one, not an alternate-server address. Check: Flag hosts like www1., www2. as likely alternate servers.
- **R. 18.3(a)#2** Cite a prompted LLM response by the prompt author, the model name (with version if versioned), the exact prompt text in quotation marks, the date submitted, and an on-file parenthetical for the PDF. Do not use a share-link URL in place of the on-file note. Check: Flag chatbot cites that end in a share URL rather than "(on file with ...)".
- **R. 18.3(b)** Cite a search-engine query result by engine name in small caps, the exact query in quotation marks (including operators), the result count if known, the search date, and an on-file parenthetical. Check: Match "<Engine>, “query”, N results (date) (on file with ...)".
- **R. 18.3(c)** Content created by AI is cited under the rule for its kind of source, with an added parenthetical naming the AI model that generated it. In place of an author, use whoever submitted the prompt, or omit the author if unknown. Check: Look for "(generated by X)" on AI-image cites.
- **R. 18.5(a)** When relevant, cite the physical device (drive, USB stick, CD-ROM, tape, disc, card). Give the media title with the file name in brackets, file owner, ID number if any, a parenthetical with device type and last-modified date, and an on-file parenthetical for the device’s location. Check: Match "[filename.ext]" followed by "(Device, last modified date)" and on-file parenthetical.
- **R. 18.5(b)** For cloud-stored files, give the file’s author, title, and associated URL. A parenthetical names the folder owner, folder, and service (abbreviate an institutional owner per T6, T10, T13). Add a last-modified parenthetical and an on-file parenthetical in case the cloud copy is unavailable. Check: Match "(last modified date)" and on-file parenthetical on cloud links.
- **R. 18.6(a)** Microform need usually not be noted unless the source would be hard to find otherwise. When noting it, give a full citation to the original, then "microformed on" and the microform citation as related authority (R. 1.6), plus any identifier and the publisher abbreviated per R. 15.1(e) in parentheses. Check: Match ", microformed on " followed by identifier and (Publisher).
- **R. 18.7.1#2** To cite a particular moment or scene, put a timestamp right after the title, in the form ', at XX:XX', or ', at XX:XX–XX:XX' for a span. Check: Regex ", at \d+:\d\d(–\d+:\d\d)?" right after title.
- **R. 18.7.4#2** Pinpoint a moment with ", at XX:XX" or a range directly after the video title. Check: Regex for ", at \d+:\d\d" after title.
- **R. 18.8.1(a)#2** For a self-released recording, write "independently recorded" where the recording company would go. Check: "independently recorded" in medium parenthetical.
- **R. 18.8.1(a)#4** If the song was released as a standalone single, cite it like a segment of a larger work but add the bracketed word [Single] after the collection title. Check: Look for "[Single]" after "on <Title>".
- **R. 18.8.3** For an unpublished audio recording (including recorded calls), identify the type of recording and, when possible, the recorder or producer by name, title, or affiliation, abbreviated per T6 and T13. A time marker is optional. Check: Match "(recorded date, at HH:MM ET) (on file with ...)".
- **R. 18.9#4** For an image on an unnumbered page, omit a pincite and add "following p. N" with the number of the page just before it. Check: Regex ", following p\. \d+".
- **R. 18.10.1(a)** Cite visual or audio posts by content type, poster name with handle in parentheses, platform (and subdivision), title or caption if relevant, date and time as precisely as possible, URL, and a permanent location (archive or on-file note). Check: Match "(Image|Video|Audio) posted by NAME (@handle), Platform, ... (date), URL".
- **R. 18.10.1(b)** Cite text posts like visual or audio ones but omit the content-type label at the start. Check: Match "Name (@handle), Platform (date, at HH:MM ET), URL".
- **R. 18.10.1(c)** Cite an entire profile like a text post but drop the post title and the date parenthetical. Check: Profile cite has no date parenthetical.
- **R. 18.10.1(d)** For a repost, add after the URL a parenthetical "reposted from" naming the original poster and handle. Check: "(reposted from Name, @handle)" after URL.
- **R. 18.10.2(b)** Cite a one-to-one text message by author, recipient, service, a parenthetical with date and time sent, and an on-file parenthetical. Check: Match "Message from X to Y, Service (date, at HH:MM ET) (on file with ...)".
- **R. 18.11.2(a)** Cite software by developer in small caps (abbreviated per T6 and T10), the official software name in italics, and release, version, or patch number (note which it is where possible), with any related name or number in parentheses. End with a parenthetical date of that release. Check: Match "Ver./Rel./Update N (date)" at the end; developer per T6/T10.
- **R. 18.11.2(a)#3** When the developer’s name equals the software’s name (ignoring corporate suffixes), drop the developer name. Check: Flag "X, Inc., X, Ver." repetition.
- **R. 18.11.2(a)#4** For software running under an emulator, cite the original and add "emulated on" the platform using the emulator’s citation. Always state the emulation platform. Check: Match ", emulated on <OS> using ".
- **R. 18.11.2(b)** Prefer the official public repository for open-source software, though specific historical or public-facing versions may use the standard software format. Cite a repository by owner in small caps, software name in italics, repository name if different, the URL, and last-accessed date; no archival parenthetical or permalink is required. Check: Repository cites end with "(last accessed date)"; note this differs from "last visited" used for webpages.
- **R. 18.11.2(b)#2** Pinpoint code by giving the file name with extension and line numbers before the URL, with the URL pointing at that file. Replace the accessed date with a last-updated date based on the latest commit or deployment. Check: Regex "\bll?\.\d" line pincite and "(last updated ...)".
- **R. 18.11.2(c)** Cite a payment-app transaction by amount, sender, recipient, a parenthetical with the payment note and date, then a full citation to the app. Software version may be left out when not readily known. Check: Match "$N from X to Y (note, date), App".
- **R. 18.11.3(a)** Cite a transaction by amount, official token abbreviation, network, sender ID, receiver ID, transaction hash, and a parenthetical with date and time. Check: Amount + token symbol, network, "X to Y", hex hash, date parenthetical.
- **R. 18.11.3(b)** Cite a smart contract with a label for the transaction type, the parties if known, the contract address, and a parenthetical for network and creation date and time. Check: "Smart Contract, 0x...(Network, date, at HH:MM TZ)".
- **R. 18.11.3(c)** Cite an NFT by transaction type, token ID, collection or token name, creator if known, the token contract address, and a parenthetical with mint date and time. Check: "NFT, ID, Name, ..., 0x... (date)".
- **R. 18.12(b)** For database-hosted material, build the short form around the database’s unique identifier if one has been assigned. Check: Short form "Name, YYYY WL NNN, at *N".

### R. 19 (3)

- **R. 19.1** Cite a service by volume, abbreviated title in roman, publisher, subdivision, and date. For a case, put the court abbreviation in the date parenthetical as under R. 10.4. Use T15 for service and publisher abbreviations, otherwise abbreviate title words per T6. Check: Service title and publisher abbreviation checked against T15/T6; court in the date parenthetical.
- **R. 19.1(a)** A service’s volume designation can be a number, year, spine subtitle, or combination. If it includes words or a year, enclose it in brackets. A transfer binder designation states the years it covers. Check: Bracketed volume with years or words; transfer binder range uses en dash.
- **R. 19.1(b)** Every service citation, looseleaf or bound, must give the publisher’s abbreviation in parentheses after the service title. Use T15, otherwise abbreviate under R. 15.1(e). Check: Service title must be followed by (Publisher); lookup in T15.

### R. 20 (4)

- **R. 20.1** Every non-U.S. source, whether English or not, needs a parenthetical naming the issuing jurisdiction, abbreviated per T10. Check: Flag a foreign reporter/code citation lacking a final (Country) parenthetical drawn from T10.
- **R. 20.2.4(a)** Give author, title and publication name in the original script, each immediately followed by a bracketed English translation (taken from the source if it supplies one, otherwise from a fluent speaker). Capitalize the bracketed translation per Rule 8. Check: Detect runs of CJK/Cyrillic/Devanagari/etc. characters not followed by a bracket.
- **R. 20.3.2(c)** Always end the citation with a T10-abbreviated jurisdiction parenthetical, as Rule 20.1 requires. Check: Same check as R. 20.1: country parenthetical present and in T10.
- **R. 20.7(b)** A foreign constitution has no short form except 'id.'. Check: Flag a supra or abbreviated short form for a foreign constitution (only Id. permitted).

### R. 21 (50)

- **R. 21.3** For a non-U.S. source, add a jurisdiction parenthetical (abbreviated per T3 and T10) unless context or another element of the citation already shows the jurisdiction. Check: Same lookup as R. 20.1, with the exception when the cite itself reveals the jurisdiction (e.g., O.J., U.N. Doc.).
- **R. 21.4#2** Gives sample forms for a convention issued by an international organization and for founding documents; the Charter and Covenant cites omit date and source. Check: Match 'U.N. Charter art.' and 'League of Nations Covenant art.' and confirm no date or source follows.
- **R. 21.4.2** In a two-party agreement, name both parties, abbreviated per T10 and joined by a hyphen, in alphabetical order. A Tribal Nation party's name stays in full. Check: Match Country-Country pairs; check abbreviations in T10 and alphabetical order.
- **R. 21.4.4** Give the exact signing date. Check: Match a full Month D, YYYY date before the source.
- **R. 21.5#3** For decisions available only online, point to the court's or tribunal's website, ideally the specific page or PDF. Check: Check for a URL when no reporter is given.
- **R. 21.5.1(a)** Use the name on the report's first page, dropping the word 'Case' and leading articles. Do not abbreviate country names that are part of the case name. Check: Flag 'Case Concerning', 'Case Concerning the', or leading 'The' in I.C.J. case names.
- **R. 21.5.1(b)** Put the parties in a parenthetical right after the case name, with country names abbreviated per T10. Use 'v.' for a unilateral application and a slash for a special agreement. Advisory opinions list no parties. Check: Check parenthetical country abbreviations against T10.
- **R. 21.5.1(c)** Identify the volume by year (Rule 3.1(a)); I.C.J. decisions appear in the Court's official reports (I.C.J.). P.C.I.J. documents must state the series letter (A to F, including A/B). Check: Regex: P.C.I.J. must be followed by '(ser. X)'.
- **R. 21.5.1(d)** Cite I.C.J. cases by first page and P.C.I.J. cases by number. Pincites use paragraphs if available, otherwise pages (Rule 3.3). Check: Check I.C.J. cite has a page; P.C.I.J. has 'No.'.
- **R. 21.5.1(e)** Give month and day in the date parenthetical. Check: Require (Month D) after I.C.J./P.C.I.J. cites; month per T12.
- **R. 21.5.2** Cite Court of Justice, General Court and related cases by case number, party names (abbreviated per Rule 10.2 and T6) and the official report with year. Court of Justice cases since 1989 carry prefix C, General Court cases T, Civil Service Tribunal cases F; older cases have none. Name EU institution parties 'Commission', 'Council' or 'Parliament'. Check: Regex for 'Case [CTF]?-?N/YY,' and E.C.R. year-before-reporter.
- **R. 21.5.2(a)** Through 2011, cite E.C.R. (placing the year before the reporter); from 1990 the page number carries a Roman-numeral prefix I, II or III. The E.C.R. ended after 2011. Check: Post-1989 E.C.R. cites need I-/II-/III- page prefix; E.C.R. year after 2011 is suspect.
- **R. 21.5.2(a)#2** From 2012, cite EU court cases using the European Case-Law Identifier. An ECLI has the prefix, 'EU', a court code (C, T or F), the decision year, and a running number. Post-2011 citations list case number, parties, ECLI if available, pincite (paragraphs preferred), and date. Check: Match ECLI:EU:[CTF]:YYYY:N.
- **R. 21.5.3** European Court of Human Rights cases are cited to its official reports series (Eur. Ct. H.R.), which stopped after 2015. Later cases, and earlier ones not in that series, are cited to HUDOC with the parties (R. 10.2), application number, pincite (preferably a paragraph), date and URL. Check: Check for 'App. No.' and URL on HUDOC cites.
- **R. 21.5.3#2** Recent volumes are numbered by publication year, so no separate year is needed. Older decisions may use the Publications of the Court (Eur. Ct. H.R. (ser. X)) or Y.B. Eur. Conv. on H.R. For 1999-2015 cases give name, volume, reporter, page and year. Check: Regex for the Eur. Ct. H.R. reporter form.
- **R. 21.5.5(a)** Cite an advisory opinion by its name, 'Advisory Opinion' plus its code, report and volume, pincite and date, to Series A. Check: Match 'Advisory Opinion OC-' and '(ser. A)'.
- **R. 21.5.5(b)** Cite contentious cases by case name, matter decided, type of opinion, report and volume, pincite and date, to Series C. Check: Match '(ser. C)'.
- **R. 21.5.5(c)** Cite provisional measures by case or matter name, 'Provisional Measures', and type of order. Print form: Series E volume and first page, quoted section name, pincite, date. Online form: quoted section name, pincite, court and date in parentheses, and URL. Check: Match 'Provisional Measures' and '(ser. E)' or URL.
- **R. 21.5.5(d)** Cite compliance orders by case name, 'Monitoring Compliance with Judgment' and type of order. Print: volume, report name, first page, quoted section name, pincite, date. Online: section name in quotes, pincite, court and date, URL. Check: Match 'Monitoring Compliance with Judgment'.
- **R. 21.5.6** Cite ITLOS cases to ITLOS Rep.: case name with parties in a T10-abbreviated parenthetical, case number, type of ruling and date, volume, publication and page, and pincite (paragraphs preferred). When print reports are not available, cite the Tribunal's website. Check: Match 'ITLOS Rep.' with Case No.
- **R. 21.5.8#2** If official reports lack the case, cite I.L.R. (1950 on) or Ann. Dig. (covering 1919-49), by volume number rather than year, with the court and decision year in a closing parenthetical. Early Annual Digest volumes are renumbered per tables in later volumes. Check: Match I.L.R. / Ann. Dig. and check volume is a number, with court-and-year parenthetical.
- **R. 21.6#2** Cite awards to the official source if possible, except where that source is a pamphlet containing a single judgment. T5 lists common arbitral reporters and claims commissions. Name the tribunal unless the reporter title already does. Check: Reporter lookup against T5.
- **R. 21.6#3** For ICSID awards, use the full diplomatic names of countries involved, and after the case number add the kind of decision where relevant. Check: Match 'ICSID Case No.'
- **R. 21.7.1** Cite General Assembly, Security Council and ECOSOC verbatim and summary records to the Official Records where possible, giving the title, organ subdivision if needed, session and meeting number, pincite, document symbol and date. Check: Match U.N. GAOR/SCOR/ESCOR form with U.N. Doc. and date.
- **R. 21.7.2(a)** After 1976, G.A. resolution symbols are session/resolution number (e.g., the first of the 47th session is 47/1). Before 1976, numbering ran continuously across years, with the session in Roman numerals in parentheses after the number. Check: Post-1976 G.A. Res. should be N/N; pre-1976 should be N (ROMAN).
- **R. 21.7.2(a)(i)** Cite a G.A. resolution by resolution number and date. Check: Match 'G.A. Res.' followed by symbol and (Month D, YYYY).
- **R. 21.7.2(a)(ii)** Cite a G.A. decision by its number, with the U.N. document symbol and date. Check: Match 'G.A. Dec.'
- **R. 21.7.2(b)** Cite Security Council resolutions and Presidential statements by number and date. Check: Match 'S.C. Res.' with number and date.
- **R. 21.7.4** Cite most U.N. documents (masthead form) by institutional author if any, title, pincite, document symbol and publication date. If the document later appears in the Official Records, cite that instead. Check: Match U.N. Doc. symbol and date.
- **R. 21.7.4(b)** Capitalize the title under Rule 8. Check: Title-case check as for R. 8.
- **R. 21.7.4(c)** Include the U.N. document symbol if one exists. Check: Flag U.N. documents lacking 'U.N. Doc.'.
- **R. 21.7.5** Cite them per Rule 17.2.3 and add the U.N. press release symbol. Check: Match 'Press Release' with 'U.N. Press Release'.
- **R. 21.7.6** ICTY, ICTR, SCSL and other ad hoc and regional tribunals follow 21.5.7. The U.N. Administrative Tribunal is cited to Judgments U.N. Admin. Trib. by judgment number. Check: Match 'Judgments U.N. Admin. Trib.' with 'No.'
- **R. 21.7.7** A U.N. sales publication cite has author and title, pages or paragraphs, U.N. document symbol if available, sales number, and year of publication. Check: Match 'U.N. Sales No.' and year.
- **R. 21.7.7(b)** Follow volume and subdivision with the page(s) or paragraph(s) cited, introducing page numbers with 'at'. Check: Page pincite should be preceded by 'at'.
- **R. 21.7.7(d)** Include the U.N. sales number. Check: Match 'U.N. Sales No.'
- **R. 21.7.7(e)** Give the year of publication. Check: Year after sales number.
- **R. 21.7.10** Cite the Charter per Rule 21.4 (article and paragraph, no date or source). Check: Match 'U.N. Charter art. N' and no date or treaty source after.
- **R. 21.8** The League of Nations Covenant is cited by article only. Check: Match 'League of Nations Covenant art.'
- **R. 21.9(a)(i)#3** Volumes of O.J. and J.O. are identified by year. Legislation is in the L series and other documents in the C series. Pre-1968 J.O. cites need the issue number; O.J. and J.O. cites from 1968 on need both series and issue. Check: Regex: YYYY O.J. (L|C NNN) page; pre-1968 J.O. needs issue only.
- **R. 21.9(a)(i)#4** Citations to O.J. Spec. Ed. state the period covered by the issue. Check: O.J. Spec. Ed. must be preceded by a YYYY–YYYY span.
- **R. 21.9(a)(ii)** Cite Regulations, Directives and Decisions by institution, act type, number and subdivision. If unclear that it is an EU or EC act, add a parenthetical (Rule 20.1); if it was not issued under the TFEU, indicate its authority. Check: Match 'Council|Commission (Directive|Regulation|Decision) N/N'.
- **R. 21.9(a)(iv)** Cite COM and SEC documents by issuing body (if not evident from the title), title, pincite, the COM or SEC number with year in parentheses and running number, the word 'final' unless a non-final version is cited, and date. Check: Match 'COM (YYYY) N final'.
- **R. 21.9(b)(i)** Cite debates to European Parliamentary Debates (Eur. Parl. Deb.), or before binding to the Official Journal annex. Give document number, full date, and parentheticals, including the speaker's name. Check: Match 'Eur. Parl. Deb.' with '(remarks of').
- **R. 21.9(c)#2** Since Lisbon renamed the EC Treaty the TFEU and renumbered it, cite current provisions to the TFEU. For earlier versions, give the treaty name, article, date in parentheses and, if still in force, the current TFEU article in parentheses. Check: Match 'EC Treaty art.|EEC Treaty art.' and require '(as in effect YYYY)'.
- **R. 21.10** Cite Parliamentary Assembly (formerly Consultative Assembly) debates to the official reports. Check: Match 'Eur. (Consult|Parl.) Ass. Deb.'
- **R. 21.11(a)** Cite panel and Appellate Body reports by official document symbol, with a bracketed hereinafter short form if wanted. Communications of panels, the Appellate Body and members to them use the same format. Check: Match 'WTO Doc. WT/DS'.
- **R. 21.11(a)#2** A member's written submissions and oral statements are public only at the member's discretion and are not usually available, so the cite must say precisely where to find them. Check: Require URL or location note on member submissions.
- **R. 21.11(b)** GATT decisions printed in the B.I.S.D. series are cited there, with title, any case number, the document's date, the supplement number, the page and the year it was published. Check: Match 'GATT B.I.S.D. (Nth Supp.)'.
- **R. 21.13** Cite other IGO documents like U.N. documents (21.7) or 21.8-21.12. Elements: full author name with T3 abbreviation in brackets, title, pincite, document number, full date in parentheses, and web link or other locating information. Check: Bracketed T3 abbreviation after organization name.

### R. 22 (4)

- **R. 22.2.1(a)** Cite a tribal constitution with 'Const.' abbreviated, abbreviate article and clause subdivisions per T16, and leave the nation's name unabbreviated. A URL is optional. Check: Flag 'Constitution' spelled out before a tribal name and subdivisions not in T16 form.
- **R. 22.2.1(b)** When the cited section was later amended, say so with a parenthetical giving the year of amendment, or else cite the amending provision in full. Check: Look for a tribal constitution cite with no '(amended YYYY)' where amendment is known; needs source.
- **R. 22.2.4(b)** Include the URL or database identifier when the case is available online. Check: Tribal case cite with a docket number but no URL.
- **R. 22.2.4(c)** If the case appears in a reporter, give the reporter cite ahead of the online source and drop the docket number. Check: Tribal case with both a reporter cite and a docket number.

### R. 23 (6)

- **R. 23#2** A document held by an organized, official archive is cited under rule 23, not rule 17, and the phrase 'on file with author' is not used for it. Check: Flag '(on file with author)' on a document that is in an official archive; needs source.
- **R. 23.4** If a document was prepared for an institution but is archived elsewhere, add that institution to the cite, abbreviated under T6, T7, T10, and T13, but keep 'in' and 'of'. Check: Check abbreviations against tables.
- **R. 23.5** Date the item as shown on the document itself, whether printed or signed; if it bears no date or the date cannot be read, put 'n.d.' in the parenthetical. Check: Archival cite missing a date or 'n.d.'.
- **R. 23.6** The 'on file with' parenthetical has three components, owner, collection, and location, meant to let a reader find the item again. Check: Archival cite lacking '(on file with ...)'.
- **R. 23.6(a)** The owner is the main overseeing institution; for a university archive, name the university, not its library, unless they share a name. Abbreviate under T6, T7, T10, and T13, but keep 'in' and 'of'.
- **R. 23.10(c)** Take care with illegible text; in a quotation replace it with ellipses per rule 5.3 and add '(unintelligible text omitted)' to the citation. Check: Look for '(unintelligible text omitted)'.

### B1 (8)

- **B1.1#3** Citation sentences start with a capital, end with a period, may hold several semicolon-separated cites, and support the whole preceding sentence. Check: Regex for capital start and period end.
- **B1.1#4** Citation clauses are set off by commas right after the supported part of the sentence, are not capitalized unless the source name needs a capital, and end with a period only if last in the sentence. Check: Regex: capital letter or period mid-sentence inside a clause.
- **B1.2#2** Capitalize a signal opening a citation sentence; lowercase it when it opens a clause. Check: Regex: signal case versus sentence position.
- **B1.2#5** Different signal types in one sentence follow the table order (rule 1.3). Check: See R. 1.3.
- **B1.2#6** Separate authorities under one signal with semicolons; the more helpful authorities may come first (rule 1.4). Check: See R. 1.4.
- **B1.3** An explanatory parenthetical goes at the end of the citation but before subsequent history. Check: Regex: history phrase before explanatory parenthetical.
- **B1.3#2** Explanatory parentheticals begin with a present participle unless they hold a quoted sentence or a short statement; extraneous words may be omitted. Check: Regex: first word of parenthetical ends in -ing, or is a quote or short phrase.
- **B1.3#3** No initial capital or closing period in the parenthetical unless it consists of a quotation reading as a full sentence. Check: Regex: capitalized or period-ended non-quotation parentheticals.

### B3 (1)

- **B3#3** Numbered volumes use Arabic numerals; if the whole work's author is cited, the volume number goes in front of the author. Check: Flag Roman numeral volume numbers.

### B5 (3)

- **B5.1** Put quotation marks around every quotation except blocks. Commas and periods sit inside the closing marks; other punctuation goes outside unless it is part of the quoted text. Check: Flag a comma or period outside the closing quotation mark.
- **B5.2** A quotation of fifty or more words is a block: single-spaced, indented both sides, justified, no quotation marks, internal marks as in the original. The citation after it starts at the left margin on the next line, not indented. Check: Count words in the quotation to test the 50-word threshold; check formatting.
- **B5.3#2** Using the modification parenthetical is a representation that the changes were made only for readability and that the quotation is otherwise faithful. It replaces looser parentheticals like '(cleaned up)', which lack a settled meaning. Check: Flag `(cleaned up)` and suggest `(citation modified)`.

### B6 (2)

- **B6#2** Close up adjacent single capitals but not a single capital with a longer abbreviation; end each abbreviation with a period unless an apostrophe sets off the last letter. Check: Same regexes as R. 6.1(a) and (b).
- **B6#4** Spell out numbers zero to ninety-nine and use numerals for larger ones, unless the number begins a sentence. Check: Same as R. 6.2(a).

### B8 (1)

- **B8#2** Court-document titles may be abbreviated in citations (per B17.1.1 and BT1) but not in textual sentences. Check: Regex for BT1 abbreviations of document titles inside textual sentences.

### B10 (4)

- **B10.1.1(iv)** Shorten 'in the matter of', 'petition of' to 'In re', and 'on the relation of', 'on behalf of' to 'ex rel.'; when adversaries are named, keep only 'ex rel.'. Check: Regex for 'In the Matter of', 'on the relation of'.
- **B10.1.2** Cite a reporter by volume, T1 abbreviation, and first page. B6 optionally lets reporter abbreviations be closed up where word limits matter.
- **B10.1.4(i)** Cite the Lexis or Westlaw report when one exists, in the order: name, docket number, database identifier and number, star page, court and full date. Check: Regex for docket-identifier-star page-court/date sequence.
- **B10.1.4(ii)** A slip-opinion-only case gives docket number, court, and full latest-disposition date.

### B12 (1)

- **B12.1.4#3** Treasury regulations are cited 'Treas. Reg. §' with the section, optional Q&A designation, and the year. Check: Regex for 'Treas. Reg. §'.

### B13 (3)

- **B13** A full legislative cite has the material's title, abbreviated legislative body, assigned number, Congress and/or session, and publication year, not necessarily in that order. Check: Regex for report/bill structure.
- **B13#2** Federal bills (enacted or not) are cited with name if relevant, chamber, bill number, Congress, section if any, and year. Check: Regex for bill form.
- **B13#4** State bills and resolutions give the body's name, item number, body number, and session number, with the state and enactment or publication year in a parenthetical. Check: Regex for state bill form.

### B14 (3)

- **B14#3** Federal Register rule cites give the usual common name, volume and starting page, and date, plus a 'to be codified' parenthetical when known. Check: Regex for Fed. Reg.
- **B14#4** Agency adjudications are named by the first private party as reported, or else by the official title describing the subject. Check: Flag 'In re' at start.
- **B14#5** Arbitration awards are cited like court cases when adversaries are named and like adjudications when not, with the arbitrator's name in a parenthetical. Check: Arbitration reporter cites end '(Name, Arb.)'.

### B15 (3)

- **B15.1** A full book cite lists: volume (if multivolume), the authors' full names as printed, the underscored or italicized title, a pincite, and a parenthetical with the year, any editor, and edition if not the first. Check: Regex for '(Year)' ending book cite.
- **B15.1#2** Order authors as on the title page. Two authors are joined with an ampersand. Three use commas and a final ampersand without a comma before it. With more than three, list all or use the first plus 'et al.'. Check: Same as R. 15.1(a)-(b).
- **B15.1#3** A few frequently cited works have special forms (legal dictionaries, Am. Jur. 2d, C.J.S., Wright & Miller, Moore's). Check: Regex for those forms.

### B16 (2)

- **B16.1.2** Magazines and nonconsecutively paginated journals include the issue date and 'at' before the page. Check: Regex for ', Month Year, at N'.
- **B16.1.3** Student-written work carries a designation such as 'Comment' before the title; see rule 16.7.1. Check: Detect designation after author.

### B17 (3)

- **B17.1.1** Abbreviate document names using Bluepages table BT1. Always abbreviate the official record (such as the appellate record on appeal) to "R."; do not abbreviate when that would confuse the reader. Check: Document names compared to BT1 abbreviations; "Record" should be "R.".
- **B17.1.2** Pinpoint precisely, such as page and line of a transcript or deposition. Separate page and line with a colon, use commas only to avoid confusion, and omit "p." before page numbers while labeling other subdivisions. "At" is not required but is customary for some sources such as the appellate record (R. at 5). Check: Page:line with colon; no "p." before page numbers; "R. at N".
- **B17.1.4** Electronically filed documents (PACER or state equivalents) have document numbers; add the docket number to the citation as "Dkt. No." after the pincite. Check: Match ", Dkt. No. \d+" after document cite.

### B18 (2)

- **B18.1** A full direct citation includes author (if any), title of the specific page in italics or underline (if any), abbreviated main-site title (T6, T10), date and time if applicable, and URL. See R. 18.2 for fuller guidance. Check: Check site-name abbreviation via T6/T10; date, time, URL present.
- **B18.1.1#2** If the page has no date, use a "last visited" date. Check: URL without date should end with "(last visited ...)".

### B19 (1)

- **B19** A service cite lists volume, shortened title, publisher, subdivision, and date, with the court abbreviation in the date parenthetical for a case. Check: Same as R. 19.1; T15 lookup.

### B20 (1)

- **B20** For any source from outside the U.S., in any language, end the citation with a parenthetical naming the jurisdiction. Check: Foreign-source cite lacking a trailing jurisdiction parenthetical.

### B22 (1)

- **B22.2** Cite a tribal constitution by its name, the subdivision, and a parenthetical naming the nation if the constitution's name does not show it. Abbreviate 'Const.' and subdivisions per T16, but not the nation's name.


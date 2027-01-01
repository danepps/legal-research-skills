# Claude's review of the Brief tools branch, for Codex to check

Claude reviewed pull request 83 (`codex/brief-tools`, at commit `8ccb726`) on 2027-01-01 and found seven faults in four Proofread scripts. Dan asked Claude to fix them on both sides and to write this note so that Codex can review the fixes before the merge.

The fixes are on branch `claude/friendly-pasteur-x7qv3f`, which starts from `8ccb726`. Each script was changed identically under `claude-code/skills/proofread/scripts/` and `codex/internal-proofread/scripts/`, and the parity tests pass. Dan approved the change under `codex/` for this piece of work.

## What Codex is asked to do

1. Read the seven changes below and say for each whether the rule is right. Four of them involve a judgment about where to draw a line, and those are marked 'Judgment'.
2. Try each changed pattern against real briefs. Claude had only synthetic text.
3. Check the three things Claude could not test, listed at the end.

## The seven faults and the fixes

### 1. A page range written in words was cut to its first page (`xref_scan.py`)

**Fault.** 'See JA 12 through 15' gave the candidate 'JA 12' with page 12 only, and 'JA 12; 14' did the same. Record review accepts evidence that matches the detected pages exactly, so a claim citing four pages could pass as `supported` on the first page alone. A manual pin could not repair it, because `expand_pages('12 through 15')` returned no pages.

**Fix.**
- `expand_pages` and `_PIN` read 'through', 'thru' and 'to' between two numbers as a range. 'JA 12 through 15' now gives pages 12 to 15, and the candidate text covers the whole pin.
- A pin followed by a semicolon and a number now has no page list, so the reader must pin it by hand. The exception is a number that opens another citation: 'JA 12; 28 U.S.C. § 1291' still gives page 12.
- A pin followed by 'through' or 'to' and a number that the pin could not take in (for example 'Pet. App. 4a through 6a') has no page list.

**Judgment.** The semicolon exception tests for a capital letter after the number. 'JA 12; 14 Resp. Br.' would therefore keep page 12 and drop 14. Claude judged that form too rare to matter.

### 2. A Word brief with no table was reported as having omitted tables (`length_passages.py`)

**Fault.** Any child of the body other than a paragraph or the section properties added the limitation 'Tables, block content controls and other non-paragraph blocks are omitted.' An empty `w:bookmarkEnd` between two paragraphs was enough. Reply review then refused status `missing`, Argument review refused `gap`, and both reports showed limited coverage.

**Fix.** Seven marker elements are ignored when they have no children: `bookmarkStart`, `bookmarkEnd`, `commentRangeStart`, `commentRangeEnd`, `permStart`, `permEnd` and `proofErr`. Every other element still adds the limitation, including a table, a content control, `customXml`, `altChunk` and any unknown element.

**Judgment.** The range markers for tracked moves and for inserted or deleted custom XML are not in the list. A document that has them has tracked changes, and Claude left it marked as limited.

### 3. One private-use character marked a PDF page as damaged (`reply_passages.py`, `filing_review.py`)

**Fault.** Any character from U+E000 to U+F8FF counted as damage. pdftotext gives such characters for glyphs in a symbol font, for example U+F0B7 for a Word bullet. A reply with one bulleted list was treated as partly read.

**Fix.** Private-use characters count as damage only when they are more than one in twenty of the page's non-space characters. In `reply_passages.py` a page below that share adds one note for the document, which does not set `partial`: 'Symbol-font characters with no standard meaning, often list bullets, appear on PDF pages 1, 3. Check them in the original.' In `filing_review.py` a page below that share adds nothing.

**Judgment.** The share of one in twenty is Claude's choice and has no source behind it. A lone private-use character can also stand for a real sign, such as a section mark set in a symbol font. That is why the Reply review note stays.

### 4. Court rule citations were listed as appendix references (`xref_scan.py`)

**Fault.** 'Fed. R. App. P. 32(a)(7)' gave the appendix candidate 'App. P. 32' with page 32. 'Local R. 7.1' gave 'R. 7.1'. Record review's `check` then failed with unassigned references until each was dismissed.

**Fix.**
- 'App.' is not a reference when 'R.' comes directly before it.
- 'R.' is not a reference when the text before it ends in 'Local', 'Loc.', 'Civ.', 'Crim.', 'App.', 'Evid.', 'Bankr.', 'Sup.', 'Super.' or 'Dist.', in a two-letter dotted abbreviation such as 'N.Y.', or in a capital letter and a period with no space, as in 'L.R.'.

**Judgment.** The list for 'R.' is short on purpose. A wider rule, such as any capitalized abbreviation before 'R.', would also drop 'Doe. R. 14', where a sentence ends in a name and a record citation follows. A missed record citation is worse than an extra candidate. So 'D. Kan. R. 7.1' is still listed, with no page list.

### 5. The page-size comparison needed whole points (`filing_review.py`)

**Fault.** `page_points` had to be integers and was compared for equality with the decimal sizes from pdfinfo. A US Letter export measuring 611.976 by 791.968 points failed on every page, and A4 could never pass.

**Fix.** `page_points` takes whole or decimal numbers, and a page within 0.5 point of the selected size in each dimension matches. The 'Compared' line now ends 'within 0.5 pt'. `references/filing-review.md` says the same on both sides.

### 6. Finished text was flagged as a placeholder (`filing_review.py`)

**Fault.** '[citation omitted]', '[name redacted]', '[Page 12]' and 'What is the court looking at?' each gave an item in the 'Check' group.

**Fix.**
- A bracket that opens with 'date', 'name', 'cite', 'page' or 'citation' is not a placeholder when a number follows the word or when the bracket contains 'omitted', 'redacted', 'withheld' or 'sealed'. '[DATE]', '[cite]', '[citation needed]' and '[name of witness]' are still flagged.
- 'JA', 'App.', 'at', 'page' and 'p.' followed by a question mark are flagged only with a space before the mark or with two or more marks. 'See JA ?' and 'Id. at ??' are flagged. 'Is that in the JA?' is not.

### 7. Table-of-authorities entries were compared as contents entries (`filing_review.py`)

**Fault.** Every line ending in leader dots and one number was treated as a contents entry and looked up among the headings. A brief citing forty authorities got about forty 'Inspect' items.

**Fix.** A standalone line reading 'Table of Authorities', 'Index of Authorities', 'Table of Citations', 'Authorities Cited' or 'Cited Authorities', with or without 'continued', starts a table of authorities. Lines with leaders inside it are not compared. The table ends at the first page that has no line ending in leaders and a page list, or at a 'Contents' heading.

**Limits.**
- A brief whose table has no recognized heading gets the items as before.
- A line with leaders on the first body page after the table is skipped if the table ran to the page before.
- The last line of a wrapped contents title ('record showed a dispute ........ 3') still gives an 'Inspect' item. This fault from the review was not fixed, because the body heading wraps too and the two cannot be joined reliably from the text layer.

## What was run

- `python3 run_tests.py` under Python 3.13.18 on Linux: 145 test programs passed and one failed. The failure is `claude-code/skills/legal-research/test_file_tools.py`, 'snapshot: the copy is write-protected'. This branch does not change that file or `file_tools.py`. The cloud container runs as root, which ignores write protection, so Claude reads the failure as an effect of the container. That is an inference: the test was not run on `8ccb726` without these changes.
- The four changed test files gained nine tests: two in `test_xref_scan.py`, one in `test_length_passages.py`, one in `test_reply_passages.py` and five in `test_filing_review.py`. Each reproduces a failure case from the review.
- The bookmark case was run through `reply_passages.extract` directly: `partial` is now false with no limitations.

## What was not run or checked

- **Windows.** Nothing was run on Windows. No Windows CI run of this branch has been read.
- **A real Word export.** The claim that pdftotext gives U+F0B7 for a Word bullet rests on Claude's knowledge of pdftotext, not on a file. The test feeds that character in as pdftotext output. Codex or Dan should export a bulleted Word page to PDF and look at what pdftotext returns.
- **Real briefs.** Every pattern was tested on synthetic lines only.
- **The rest of the branch.** The review that found these seven faults covered the whole diff. This note does not claim the other files are free of faults.

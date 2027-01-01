# Claude's review of the Format brief branch, for Codex to implement

Claude reviewed pull request 84 (`codex/format-brief`, at commit `ed27e9e`) on 2027-01-01 and found six faults in the brief-formatting and page-check scripts. Dan asked for this note so that Codex can make the fixes. Claude changed no code on this branch.

Each fault makes the tool refuse or fail on a valid brief. None gives a wrong result without saying so.

The three scripts named below are identical under `claude-code/skills/proofread/scripts/` and `codex/internal-proofread/scripts/` at `ed27e9e`, so each fix goes in both copies. Line numbers are for that commit.

## What Codex is asked to do

1. Reproduce each fault from its case below before changing anything. Claude's review ran faults 1, 2 and 5 from start to finish with LibreOffice. It did not say how it ran faults 3, 4 and 6, and Claude did not run any of the six a second time.
2. Fix each fault in both copies and add a test that fails on `ed27e9e`.
3. Say where a suggested fix is wrong or too wide. The fixes below are suggestions, and fault 4 in particular asks for a design choice.

## Faults in the page check (`brief_pages.py`)

### 1. A table of authorities with dot leaders always fails `verify-pages` (line 36)

**Fault.** `_scan` counts, in `leaders`, every line in the whole PDF that ends in a leader and a number. Line 59 then requires that count to equal the number of contents rows. Every row of a table of authorities is counted, and so is a wrapped body line that ends in an ellipsis and a short word or number ('. . . did', '. . . I', '. . . 706').

**Case.** A DOCX with a TOA field ('Roe v. Doe, 2 U.S. 2 (1901).....2') and `toc_before` set to the 'Table of Authorities' paragraph, which the guide supports. `paginate` succeeds. `verify-pages` then exits 2 with 'Contents rows do not match the headings and printed labels in order.' A body line 'the statute says Congress . . . did' gives the same error.

**Suggested fix.** Count leader lines only on the contents pages, from the 'Table of Contents' title to the last matched row, and stop at an authorities heading.

### 2. A heading style that prints in capitals can never pass (line 43)

**Fault.** `_scan` compares the stored paragraph text with the PDF line exactly. A style with `w:caps` or `w:smallCaps`, which is common for top-level brief headings, exports 'Argument' as 'ARGUMENT'.

**Case.** A DOCX whose Heading 1 style has `<w:caps/>`, with headings 'Argument' and 'Conclusion' and `toc_before` 'P1'. The export prints 'ARGUMENT' and 'CONCLUSION'. `paginate` exits 2 with 'Missing, repeated, overlapping or out-of-order headings. Check the export manually.'

**Suggested fix.** When the heading's run or style has caps or small caps, compare that heading without regard to case, or against the title in capitals.

## Faults in the new table of contents (`format_brief.py`)

### 3. No dot leaders or page column when the file already has a TOC style (line 378)

**Fault.** `contents()` relies on the 'toc 1' to 'toc 3' style for the right tab stop. `ensure_styles` reuses an existing TOC style as it is (`_FIXED` in `brief_styles.py`, line 55). Word's own TOC styles carry no tab stop, because Word puts the tab on each row.

**Case.** A DOCX whose styles part has `<w:style w:styleId="TOC1"><w:name w:val="toc 1"/>` with no tabs, as a deleted Word TOC leaves behind, and `toc_before` 'P1'. `formatted.docx` exports with rows 'Argument' and 'Conclusion' and nothing after them. `paginate` then exits 2 with 'Missing, repeated, overlapping or out-of-order headings', because a row now reads the same as its heading.

**Suggested fix.** Write the right dot-leader tab in each inserted row's `pPr`, at `text_width`, as Word does.

### 4. One blank paragraph in a heading style blocks the table (line 477)

**Fault.** In `apply`, every paragraph at outline level 1 to 3 must be unprotected, and 'empty' is a protection reason. `select` (line 422) also refuses to restyle a protected paragraph. The user has no way past it except to edit the original.

**Case.** A DOCX with Heading 1 'Argument', body text, an empty Heading 1 paragraph, and Heading 1 'Conclusion'. `{"changes":{},"toc_before":"P1"}` gives 'P3 needs manual review before a new TOC.' Adding `"P3":"body"` gives 'P3 is protected. Keep it as supplied.'

**Suggested fix, a choice of two.** Skip a heading-level paragraph whose only protection reason is 'empty' when collecting entries, as Word leaves empty headings out of a TOC. Or allow an empty paragraph to be restyled. Claude prefers the first, because it needs nothing from the user.

### 5. An ordinary line is taken for an existing table of contents (line 219)

**Fault.** `possible_contents` (defined at line 208) matches any paragraph that ends in a tab or three dots followed by digits or by letters from `ivxlcdm`. 'Case No.<tab>12345' and 'Jane Roe<tab>DC' match, and so does every row of a typed table of authorities. Only TOA fields and the 'table of authorities' style are excluded. A match blocks a new table with no override. In a DOCX it also sets `preserve_by_default`, which turns every suggestion to 'keep'.

**Case.** `c.txt` holds 'Case No.\t12345', 'Argument', 'Text.', 'Conclusion', 'Reverse.'. `prepare` reports toc 'possible existing contents'. `format` with `toc_before` 'P2' exits 2 with 'Possible existing contents. Do not insert a second table.' A DOCX with a typed authorities row 'Quay v. Harbor, 1 U.S. 1<tab>7' does the same.

**Suggested fix.** Require several such rows together or a contents title. Accept only a valid Roman numeral. Skip rows under an authorities heading. Let `decisions.json` acknowledge a false match.

### 6. Headings with no stated outline level give no entries (line 475)

**Fault.** `apply`, and `inventory` at line 236, take the level only from an explicit `w:outlineLvl` on the paragraph or its style chain. Word's `TOC \o "1-3"` field collects 'heading 1' to 'heading 3' paragraphs by their built-in style, whether or not the style states a level.

**Case.** A DOCX whose styles part has `<w:style w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>` with no `outlineLvl`, and two Heading1 paragraphs. `{"changes":{},"toc_before":"P1"}` exits 2 with 'Insert contents before the first top-level heading or a preceding authorities title.' Setting `"P1":"h1"` changes nothing, because the paragraph already has that style.

**Suggested fix.** When no level is stated, treat a paragraph style named 'heading 1' to 'heading 3' as outline level 0 to 2.

**Unverified.** The review believed a Google Docs export writes its heading styles this way. Nobody has checked a real export. Codex should look at one.

## What Claude checked and did not check

- Claude confirmed that the cited lines exist at `ed27e9e` and that `brief_pages.py`, `format_brief.py` and `brief_styles.py` are identical on the two sides.
- The failure cases come from the review run. Claude did not run them again, and ran no tests on this branch.
- Nothing was run on Windows or in Microsoft Word.
- The review covered the whole diff of pull request 84. This note does not claim the other files are free of faults.
- Pull request 85, which fixed the Brief tools scripts, merged into `codex/brief-tools` after this branch was cut. This branch does not have those fixes until it takes in its base.

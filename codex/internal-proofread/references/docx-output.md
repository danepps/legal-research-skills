# DOCX Handling and Output

The extractor reads visible inserted text and excludes deleted text. Disclose that tracked-change view at the start of every DOCX run. Do not accept or reject existing changes in the source draft.

The deterministic extractor reads body paragraphs, tables, referenced headers and footers, footnotes and referenced endnotes directly from OOXML. It also indexes bookmarks and field instructions in body and endnote material, with footnote metadata retained on each note; instructions are metadata, never proofreading prose. Header/footer page, page-reference, page-count, section, running-title and date/time field results are excluded; other field results retain the normal text view. Identical header/footer prose is deduplicated with every section/type/part/paragraph occurrence retained. It cannot establish final pagination, read image-only text, or fully reproduce Microsoft Word's field updating and numbering behavior.

`fulltext_fmt.txt` uses block IDs and preserves the letters as typed. Its
`<i>`, `<sc>` and `<caps>` tags approximate italics, small caps and All caps
using direct settings and the nearest explicit settings in named character and
paragraph styles and their bases. The extractor ignores document defaults and
Word's toggle rules between style levels. Check in Word if either could change
the result. Consult
`document.json` → `formatting.typeface.omitted` for blocks that could not be
represented faithfully on one line, including multi-paragraph notes and
repeated header or footer text with conflicting formatting. Do not infer
displayed capitalization or typeface from plain extracted text.

Endnote numbering reads document and section properties. It supports decimal,
lower/upper Roman and lower/upper letter formats, starts, continuous/section restart,
and text custom marks in the reference run. An absent format means lower Roman;
unsupported formats use that default with a limitation. Page-based restarts fall back
to continuous numbering with a limitation, since pagination is unavailable. Duplicate
labels remain separate notes; their `@N` location suffix is reference order, never a
rendered number. Unrepresentable custom marks receive a disclosed placeholder.
Cross-reference checks accept decimal aliases and Roman labels, suppress ambiguous
targets, and compare only within one note series. Separators and unreferenced endnotes
are excluded. Comment-body prose, equation/embedded-object contents and imported
`altChunk` content have no dedicated reader; text-box coverage is not guaranteed.

Treat `PAGEREF` fields and prose page-number references as unresolved until the user opens the document in Microsoft Word and updates the fields. Never launch an office application to update them automatically. Treat text boxes, equations, embedded objects, pagination, and visual layout as limitations if extraction counts cannot be reconciled.

Default to report-only output. When the user requests a marked draft:

1. Preserve the original file.
2. Use a direct OOXML writer that does not launch an office application to create a new `.docx`; if none is available, stop after the report.
3. Apply a `confirmed` or `likely` correction as a tracked change only when its final row in `dispositions.jsonl` carries a `replacement` and the readiness validator has passed. Join that row to `findings.jsonl` by `finding_id`, using explicit disposition fields when present. Replace its exact excerpt at the recorded location with that string. A `likely` finding remains a probable error in the report; the author reviews the proposed change in Word. Never accept tracked changes automatically or turn prose from `suggestion` into an edit.
4. Add comments for findings without a final replacement, author queries, quoted material, style suggestions, and choices flagged `requires_author_judgment`. These exclusions also apply to `likely` findings; a probable error with a reviewed exact correction is different from a choice that only the author can settle.
   For a header/footer finding, use a body-start comment beginning with its complete
   location and exact affected words unless Microsoft documentation establishes support
   for anchors in that story. Do not infer Word compatibility from the XML schema.
5. Do not apply `rejected` or `waived` candidates.
6. Re-extract the marked copy, rerun deterministic linting, and confirm that every intended change appears and no unrelated text changed.
7. Confirm that the marked copy is a valid ZIP/OOXML package, parse every XML part, re-extract its text, and disclose that pagination and visual layout were not rendered.

Never invoke `soffice`, `libreoffice`, `render_docx.py`, the documents skill, or any helper/runtime that launches LibreOffice, whether inside or outside the sandbox.

Full quotation fidelity, source support, pincites, and Bluebook form are outside this skill. Use cite-check when those tasks are requested.

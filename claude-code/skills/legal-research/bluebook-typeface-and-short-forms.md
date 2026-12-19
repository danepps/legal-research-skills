# Bluebook typeface & short forms — the rules this skill applies

Written down 2026-08-10 because these are the two conventions nobody remembers, and
because a checker that flags them should show its work. Everything here is decidable
from the draft alone — no external source needed — which is why it lives in `/proofread`
and not in `/cite-check`.

Edition: the **22nd edition** (pinned 2026-12-18). Rule and table numbers below are the
22nd edition's; the scripts apply its tables, which are in `bluebook_tables.json`.

Scope note: this is the **law review footnote** convention (Bluebook Rule 2.1(a), Rule
4.2, Rule 10.9), not the Bluepages/practitioner convention (B2, B10.2), which italicizes
case names everywhere. Journals impose their own house style at the editing stage; these
checks describe deviations, they do not settle them.

---

## 1. Typeface — what is italic in a footnote

**Italic:**

| Thing | Examples |
|---|---|
| Introductory signals | *See*, *See also*, *See generally*, *Cf.*, *Compare* … *with* …, *But see*, *But cf.*, *Accord*, *Contra*, *E.g.* |
| Short-form and cross-reference words | *Id.*, *supra*, *infra* — but NOT "hereinafter", see below |
| Subsequent history | *aff'd*, *rev'd*, *cert. denied*, *overruled by*, *abrogated by* |
| Case names in **textual sentences** | "in the early case *Hylton v. United States*, the Justices …" — including textual sentences that sit inside a footnote |
| Case names in **short forms** | *Hylton*, 3 U.S. at 174 |
| Article titles | Erwin Chemerinsky, *In Defense of Judicial Supremacy*, 58 Wm. & Mary L. Rev. 1459 (2017) |
| Procedural phrases in a case name | *In re* Smith, *Doe* ex rel. *Roe* |

**Roman — the ones people get backwards:**

| Thing | Examples |
|---|---|
| Case names in a **full citation standing in a citation clause or sentence** | See Knowlton v. Moore, 178 U.S. 41, 106 (1900). |
| The note reference after an italicized *supra*/*infra* | *supra* note 3 — not *supra note 3* |
| The "at" of a short form | *Hylton*, 3 U.S. at 174 |
| Punctuation separating a name or title from its citation | *Hylton*, 3 U.S. … — the comma is roman |
| The word "hereinafter" | [hereinafter *Hearings*] — only the short title takes the typeface of the full cite (italic article title, small-caps book); "hereinafter" itself is roman. Verified 2026-10-07 against Georgetown Writing Center, *Differences in Citation in Scholarly and Practitioner Legal Writing* (2026) § III.A, which also writes "*Supra* and hereinafter" with only *supra* italic. |
| "quoting" / "citing" in an explanatory parenthetical | (quoting Marbury v. Madison, 5 U.S. (1 Cranch) 137 (1803)) — roman in law review footnotes (Bluebook R. 1.5(b), 10.6.3 examples). Italicizing them is the Bluepages/practitioner convention ("explanatory phrases introducing … related authority," B2), which is where the earlier version of this table got it from. |

**Large and small caps:** book authors and titles, institutional authors, and periodical
names (Harv. L. Rev.). Checked here for *consistency* across the draft rather than against
the rule in the abstract, since drafts legitimately differ on how much of a source gets
small caps.

### The distinction that does the work

The same case name is roman or italic depending on **where it sits**, not on what it is:

> See Knowlton v. Moore, 178 U.S. 41 (1900).   ← citation clause → **roman**
> Flint relied on *Veazie Bank v. Fenno*, 75 U.S. 533 (1869). ← textual sentence → **italic**

A name opens a citation clause when it follows a signal ("See, e.g.,", or a lowercase
", see" inside a sentence), an explanatory phrase ("(quoting", "(discussing"), a semicolon
or comma stringing cites together ("); and", "), with"), subsequent history ("aff'd,"),
the close of a quotation the cite supports (“… destroy.” McCulloch v. Maryland, …), or the
start of the footnote. It is textual when ordinary prose runs into it ("relied on", "in
the case of", or a sentence that opens "In Knowlton v. Moore, …, the Court …"). The
comma-signal, "with", parenthetical-verb, subsequent-history, quotation and "In …" cases
were added 2026-12-02, after a report told an author to italicize full cites the script
had filed as textual sentences.
A deterministic pattern gets this wrong often enough that the script only *nominates*
case names; a model agent reads the sentence and decides.

---

## 2. Short forms

### Cases — Rule 10.9

A short form is permitted when the case was cited in full **in the same footnote or in one
of the preceding five footnotes**. That single window cuts both ways:

- **Inside the window**, a repeated *full* citation is the error — use `Hylton, 3 U.S. at
  174`.
- **Outside the window**, repeating the full citation is *correct*, so a repeat five-plus
  notes later is not flagged. What *is* flagged is a bare short form stranded out there:
  the reader has nothing nearby to resolve it against.
- A short form appearing **before** the case is ever cited in full is almost always
  renumbering residue from a moved footnote.

Cases and statutes do **not** take `supra`.

### Secondary sources — Rule 4.2

After one full citation, every later reference is `Author, supra note N, at X`. There is
**no distance window** — a second full citation of the same article or book is flagged
wherever it appears.

### What the checker does not decide

Whether the short form should be the case name, a party name, or a draft-defined
shorthand ("*Pollock II*") is the authors' call. Short-form resolution here is deliberately
loose — it matches on the first party's leading word — so a draft's own naming convention
resolves rather than generating noise. It errs toward silence.

---

## 3. All caps is not capitalization

Word applies ALL CAPS to Part headers through the paragraph **style** (`<w:caps/>` on
`Heading1`), not by storing capital letters. A header stored as `understanding
temporalism` and one stored as `OPTIMIZING temporalism` print identically. Nothing
downstream may draw a capitalization finding from a paragraph flagged `display: ALL CAPS`
— the reader never sees the stored casing. Their wording and spelling are still checked.

---

## 4. Rules the abbreviation tables decide (added 2026-12-18)

The tables themselves (T6 words, T7 courts, T8 history phrases, T9 legislative words, T10.1
places, T11 judges' titles, T12 months, T13 institutions in journal titles, T14 publishing
terms, T16 subdivisions) are in `bluebook_tables.json`. T1's code forms (each jurisdiction's
statutory compilations, the code names and publishers they take, and the subject
abbreviations) are in `bluebook_t1_codes.json`. Only the scripts read them.
`python3 citeform.py t1 "<state>" statutes` prints a jurisdiction's code forms, for anyone
writing a citation. Every rule and Bluepages rule is restated in our own words, one record
per requirement, in `bluebook_rules.json` (1,156 records), with what a check would need and
which existing check covers it; it is a planning database, not read by any check, and its
records have not been reviewed one by one. `bluebook_model_citations.json` holds model
citations we wrote, in law-review and court-document form with their typeface marked; the
tests run every check over them and expect no finding. What the checks do with the tables,
stated in our own words:

### Court-and-date parenthetical (R. 10.4)

- A Supreme Court case cited to U.S., S. Ct. or L. Ed. gets the year alone, no court.
- A court of appeals case needs its circuit (`2d Cir.`, `D.C. Cir.`, `Fed. Cir.`), and a
  district or bankruptcy case its district (`S.D.N.Y.`, `Bankr. D. Del.`). A parenthetical with
  only a year after F.3d or F. Supp. 3d is flagged.
- A state case gives the state and the court, but leaves the court out when it is the
  state's highest (`(Mich. 1999)`, not `(Mich. Sup. Ct. 1999)`). New York is the exception the
  check knows about: its Supreme Court is a trial court.
- Anything the reporter already says is left out: `99 Mass. 376 (1868)`, `80 Conn. App. 410
  (2003)`. A regional reporter (N.W.2d, P.3d, So. 3d …) says neither state nor court, so a
  year alone after one is flagged.
- Ordinals are `2d` and `3d` (R. 6.2(b)); `C.A.9` and `CA9` become `9th Cir.`.
- State names follow T10 (`Cal.`, not `Calif.`; `Pa.`, not `Penn.`), and court words follow T7.
- Spacing follows R. 6.1(a): single capitals close up (`S.D.N.Y.`, `D.D.C.`) and are set off
  from longer abbreviations (`D. Mass.`, `N.D. W. Va.`).
- A parallel cite is left alone: the first reporter in the string carries the parenthetical.

### Case names (R. 10.2)

- **In a citation clause** every word T6 lists is abbreviated, and so is every T10 place,
  even as the first word of a party (`S. Consol. R.R.`), with two exceptions the check
  respects: a party that is a place in its entirety (`South Dakota v. Dole`, `Staub v.
  District of Columbia`, `Fritz v. County of Los Angeles`, `United States`), and, as a
  safeguard, a party of one word, which is nearly always a surname (`West v. Atkins`). T6
  plurals add an "s" (`Trs.`, `Emps.`, `Ass’ns`).
- **In a textual sentence** the words stay in full, apart from widely known acronyms and the
  eight words of R. 10.2.1(c). So the check only looks at a name that opens a citation clause
  and whose citation ends that clause (a period, a semicolon, subsequent history, a
  parenthetical). `Brown v. Board of Education, 347 U.S. 483 (1954), held …` is a textual
  sentence and is never flagged.
- In text and citations alike: no `et al.` (R. 10.2.1(a)); `State of`, `Commonwealth of` and
  `People of` are dropped, keeping only `State`/`Commonwealth`/`People` when the case comes from
  that state's own courts (R. 10.2.1(f)); and `United States of America` is `United States`.

### Months (T12)

In a citation date, inside a parenthetical (a court-and-date parenthetical, `last visited`) or
before `, at <page>` in a periodical cite, months take the T12 form. The 22nd edition's T12
gives `Sep.` for September. Dates in prose are left alone.

### Journal titles (R. 16, R. 6.1(a), T6, T10, T13)

`python3 citeform.py journal-abbr --title-file "<file holding the title>"` (the title written to
the file with the Write tool, one per line, never put on the command line; WIN9) prints the
abbreviation: T13 institutions first,
then T10 places and T6 words; `a`, `at`, `in`, `of` and `the` dropped (`on` kept); a title
left with one word stays in full; `University` is `U.` and, as part of an institution's name,
is set off by a space (`Nw. U. L. Rev.`, `S. Ill. U. L.J.`), while other single capitals close
up (`Yale L.J.`, `J.L. & Econ.`). A journal's own preferred abbreviation can differ (T13 says
so), and `California Law Review` is `Calif. L. Rev.` by T13's own entry.

### Statutes, rules and restatements (R. 12, T1)

- **Federal.** `42 U.S.C. § 1983`, with no year needed. U.S.C.A. names West and U.S.C.S. names
  LexisNexis in the parenthetical, and U.S.C. names no publisher. A public law is `Pub. L. No.
  91-190`. The Internal Revenue Code may be `I.R.C. § 61`.
- **States.** Each state's code takes the name T1.3 gives it, and the check compares the
  draft's name with that list. The usual slips are a subject spelled or abbreviated wrongly
  (`Cal. Pen. Code` for `Cal. Penal Code`), the wrong noun (`N.Y. Penal Code` for `N.Y. Penal
  Law`), and a missing or extra `Ann.` (`Tex. Penal Code Ann.`). A state's citation gives the
  code's year (R. 12.3.2). It names the publisher when T1.3's form does (R. 12.3.1(d)): every
  California form names West or Deering, every New York form names McKinney, Consol. or
  LexisNexis. It names none for an official code such as `Fla. Stat.` A state written with a
  variant abbreviation (`Calif.`, `Ky` without its period) is corrected to T10's.
- **Exception.** R. 12.1's own example writes `53 Pa. Stat. Ann.`, where T1.3 now gives `Pa.
  Stat. and Cons. Stat. Ann.`, so both are accepted.
- **Rules of procedure and evidence** are `Fed. R. Civ. P.`, `Fed. R. Crim. P.`, `Fed. R. App.
  P.` and `Fed. R. Evid.` (R. 12.9.3).
- **Restatements and model codes** take the series in parentheses (`Restatement (Second) of`),
  abbreviate their title's words by T6 (`Conts.`, `Prop.`, `Conflict of L.`), and name the
  author in the year parenthetical. The 22nd edition writes `(A.L.I. 1981)`, not `(Am. L. Inst.
  1981)`, and `(A.B.A. 1983)` for the Model Rules of Professional Conduct. The Sentencing
  Guidelines are `U.S. Sent’g Guidelines Manual`, not `U.S.S.G.` (R. 12.9.4).

### Constitutions (R. 11, T16)

`U.S. Const. art. I, § 8, cl. 3` and `U.S. Const. amend. XIV, § 1`. These take lower-case `art.`,
`amend.` and `cl.`, the section symbol, no comma after `Const.`, and Roman numerals for the
federal articles and amendments. A state constitution keeps its own numbering.

### Pages, footnotes and sections (R. 3.2, R. 3.3, T16)

- A footnote is `n.80`, with no space (`nn.` for several).
- No `p.` or `pp.` follows `at`.
- No `at` comes before `§` or `¶` (`Id. § 7`).
- Several sections take `§§`, and one section takes one `§`.
- The 22nd edition asks for inclusive sections instead of `et seq.`

### History phrases (R. 10.7, T8)

- Prior and subsequent history uses T8's abbreviated phrases (`aff’d,`, `cert. denied,`,
  `reh’g denied,`), not `affirmed` or `certiorari denied`.
- A phrase that takes a direct object (`aff’g`, `rev’g`, `overruled by`, `vacating as moot`) is
  followed by no comma; every other phrase is followed by one.

### Judges in parentheticals (R. 9, T11)

`(Scalia, J., dissenting)`, `(Roberts, C.J., concurring)`, `(Breyer & Kagan, JJ., dissenting)`.
Never `(Justice Scalia, dissenting)`.

### Not covered

Not checked:
- signal order (R. 1.3), order of authorities (R. 1.4) and parenthetical order (R. 1.5(b));
- reporter choice and parallel citations (R. 10.3), and span form (R. 3.2(a));
- the `Id.` rules (R. 4.1);
- session-law details (R. 12.4) beyond `Pub. L. No.`;
- regulations (R. 14) and legislative materials (R. 13).


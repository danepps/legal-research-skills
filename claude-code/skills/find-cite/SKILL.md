---
name: find-cite
description: Quick, verified citation-finding for a specific proposition — a footnote-filler, not a research memo. Returns a few Supreme Court cites and/or a few scholarly cites (top scholars in flagship journals preferred; student notes only as a last resort), each verified with a pincite and a parenthetical or quote. Trigger when the user asks "find me a cite for X", "what should I cite for this footnote", "I need authority for the proposition that…", or pastes a sentence with an empty footnote.
---

# Find Cite

A lightweight sibling of `legal-research` for filling out a footnote. The deliverable is a
short, ranked list of **2–4 verified authorities** for one proposition, not a memo. If the
request turns out to need real synthesis across many authorities or an answer to an open
question, say so and offer the full `legal-research` skill instead.

**Python command.** The commands below start with `python3`. Where `python3` does not start
Python (usual on Windows, where it is often only a shortcut to the Microsoft Store), use the
command `/legal-research:setup` reports as `python_command` (`python` or `py -3`) in its place,
in every command. If that report is not at hand, try `python3`, then `python`, then `py -3`,
and keep the first that starts. Pass the same command to the workflow as `pythonCommand`
(see step 3); its agents then use it too. Each command is one line that runs unchanged in
Bash, zsh and PowerShell (Claude's shell on Windows): run it as written, on one line.

## Why this runs as a workflow

Until 1.6.11 this skill ran inline and told the session to fetch pages itself. In current
Claude Code the main session is not offered `WebFetch` (checked headless on 2026-11-23, with and
without `--restricted`), so the old flow lost its best sources: CourtListener and Justia did not
load, and the one cite it found came back without a confirmed pincite. Workflow agents can call
`WebSearch` and `WebFetch` directly. A workflow also returns **fields** (`cites`, `gaps`,
`counts`, `exitState`) in a file the runtime writes unchanged, so a host program can add each
result to a running citation document without parsing prose. The footnote-ready text (`entry`)
is rendered by the script from the verified fields; no model writes it.

## 1. Parse the request
- **proposition**: the exact sentence or claim needing support (required). If the user pasted
  draft text with a footnote call, the proposition is the sentence the footnote hangs on, not
  the whole paragraph.
- **authorityType**: `cases`, `scholarship` or `both` if the user says which they want (that
  controls); otherwise `auto`. With `auto` the workflow reads the type off the *kind of
  proposition*: pure doctrine ("the Court has held…", black-letter statements, vote lineups) →
  cases; claims about the literature, theory or empirics ("scholars have argued…", "the
  conventional account is…") → scholarship; characterizations of doctrine or the Court ("the
  Court has grown skeptical of…", "this doctrine is famously incoherent") and framing or
  background claims → both. Clear cases are settled by a rule in the script, the rest by one
  small classifier agent, and the result says which and why.
- **breadth** (cases only): `leading` (the default) or `across`. `leading` returns the canonical
  cite and then cases that reinforce it. Pass `across` when the user asks for authority from more
  than one line of cases, a more varied set, or the same rule in other settings: the workflow then
  prefers cases that reach the proposition by a different route (another statute, another area of
  law, another court's own line) over cases that only follow the canonical one, and the entry says so.
- **constraints**: era, "the canonical cite", "something recent", a particular justice or
  scholar. Pass them as one plain sentence.
- **jurisdiction**: only when it is not the Supreme Court or federal constitutional law (a
  state-law or circuit-specific proposition gets its own controlling authority first).
- **asOfDate**: today's date (YYYY-MM-DD).

Don't ask clarifying questions unless the proposition itself is ambiguous in a way that
changes what would be searched for. Sensible defaults beat a round-trip.

## 2. Zotero (scholarship only, no question asked)
Pass `zoteroServer` only when one library is clearly the right one: the project folder's
`CLAUDE.md` (or `AGENTS.md`) has a `Zotero library:` line naming a server, or
`python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/zotero_servers.py" --text --project "<project folder>"`
lists exactly one usable server. Otherwise leave it out: the agents are then told not to touch
Zotero, and you say in the delivery that the library was not searched.

## 3. Launch the workflow
```
Workflow({
  scriptPath: "${CLAUDE_PLUGIN_ROOT}/skills/find-cite/find-cite.workflow.js",
  args: {
    skillsDir: "${CLAUDE_PLUGIN_ROOT}/skills",   // where the shared helper scripts live
    scratchDir: "<a folder that exists: see below>",
    proposition: "<the sentence>",
    authorityType: "auto",                      // or cases | scholarship | both
    constraints: "<optional>",
    jurisdiction: "<optional>",
    asOfDate: "<YYYY-MM-DD>",
    zoteroServer: "<optional MCP server name>"
  }
})
```
`scratchDir` is the folder where the workflow's agents keep their temporary files. Always pass
one that exists: the folder the program that launched this session gives you, if it gives one (as
one that confines a run to its own folder does); otherwise a new folder made by
`python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" scratch`, which prints
`{"scratch": "<path>"}`: pass that path, unchanged. Left out, the workflow uses `/tmp`, which on
Windows is `C:\tmp` and usually does not exist. On Windows, write it with forward slashes
(`C:/Users/me/scratch`): a backslash is refused.

`pythonCommand` (optional, not shown above) is the command the workflow's agents start the
bundled scripts with; left out, it is `python3`. Pass it only when `python3` does not start
Python here and another command does (see 'Python command' at the top): exactly `python` or
`py -3`, the value setup reports as `python_command`. Anything else is refused before any agent
starts.

Pass `args` as a JSON object, never as a JSON-encoded string, and leave out any optional field
you have no value for. The workflow checks its arguments before any agent starts: a missing
`skillsDir` or `proposition`, an unknown `authorityType`, a misspelled argument name, or a
string that does not parse stops it at once with an error that begins `find-cite workflow:` and
names every problem; nothing has been spent. Fix the call and launch once more. Do not fall back
to searching or fetching yourself.

`projectMemory` (optional) is the path of a read-only copy of the user's own project notes,
passed only by a host application. Pass it through unchanged when the host's instructions give
it, and do not read it yourself. Unlike the other arguments, if the workflow refuses it, do not
fix the call and launch again, with it or without it: stop and tell the user. In an ordinary
session leave it out: do not look for a memory.md, and do not build one from the conversation.

**What it does** (minutes, not tens of minutes):
1. **Scope**: resolve `auto` (rule, else one Haiku classifier with no tools).
2. **Search**: one search-only sweep per lane (Haiku for cases, Sonnet for scholarship), returning
   ranked candidates with URLs and the snippet language that suggests support. A lane whose sweep
   finds fewer than two usable candidates gets one wider second sweep (new search angles,
   neighbouring fields, the first sweep's finds excluded) before anything is verified. Cases: the controlling authority for the
   jurisdiction, the *canonical* cite first, then one or two reinforcing or recent ones. Scholarship:
   the Zotero library first when named, then the open web, ranked (1) recognized scholars in
   flagship general law reviews and top peer-edited journals, (2) well-cited work in strong
   secondary or specialty journals, (3) **student notes as a last resort only**. Fit comes first: a
   piece squarely on the proposition outranks a famous adjacent one.
3. **Verify** (the heart of it; Sonnet, one agent per candidate: the best 4 for a single lane, or 3 cases and 2 scholarly pieces for
   both, plus
   one top-up round of up to 2 if drops leave fewer than 2):
   - *Cases*: the deterministic lookup (`check_cite.py`); the name search
     (`cl_case_tools.py find`) before anything is called unconfirmed; the opinion opened and the
     passage confirmed to support the proposition, at the pincite, in the majority (a separate
     opinion is labelled); official U.S. Reports pagination where available (Caselaw Access
     Project, CourtListener, LOC scans); treatment glanced at with `cl_case_tools.py citing`, and
     subsequent history for a lower-court case.
   - *Scholarship*: existence and real bibliographic data from the source itself (Zotero record,
     journal page, SSRN, repository, HeinOnline citation page); a pincite or quotation only if
     the text was opened.
   - *Quotations*: an agent may propose one, but the script ships it only on a receipt from
     `scripts/quote_receipt.py`, which runs the cite-check skill's deterministic verifier
     (`verify_quotes.py`) over the fetched text. A quotation without a matching receipt is
     delivered as a paraphrase in the parenthetical, and the entry says so.
   - A pincite ships only if it was seen in the opened source. A source that could not be
     opened is **partially verified** and carries no pincite.
   - *Addresses*: the checking agent reports apart the address of the text it read (`textUrl`),
     the record page that confirmed the citation (`recordUrl`, for a case the address the lookup
     script printed) and, for scholarship, the DOI as the record prints it. Each is copied from a
     tool's output, never written from memory.
   - A lane delivers its own kind of authority: a request for cases delivers cases only, and
     a source of some other kind that could not be opened is dropped, not listed as partly verified.
   - Anything that fails verification is **dropped and counted**, never smoothed over.
4. **Assemble** in code: rank (verified in full before partial, square support before partial,
   student notes last), render Bluebook citations from the verified fields, choose and check each
   cite's link, state the gaps, and build `entry`.

**Caps.** At most **12 agent starts per run**, retries included (a normal run uses at most 10).
A dead agent is retried once; a second death, or anything the cap or the token budget cut, is
recorded in `degradation` and makes the run `complete_with_limits`.

## 4. Deliver
The workflow returns `{ proposition, authorityType, authorityTypeBasis, exitState, degradation,
entry, gaps, counts, cites, dropped }`. `entry` is the whole footnote-ready answer: the ranked
cites (each with its Source line, fit, verification level and basis, treatment, tentative
signal, and a student-note flag), the gaps, any limits of the run, how the authority type was
chosen, and the counts. It comes early in the result, so the completion notice carries it whole.

**Links.** Every cite has a `Source:` line under its citation; the citation line itself carries
no link, so it pastes cleanly into a draft. Code, not a model, picks the link: the address of the
text the run read, else the record page that confirmed the citation, else the one address the
checking agent wrote in the citation itself (two different ones there give none), else
`https://doi.org/` and the DOI from the record, else the address the search returned. For a case
or an 'other' source, the address in the citation counts only from the source's own part, which
is found by where it ends, not by a list of what may follow it. A `(quoting ...)` or `(citing
...)` parenthetical is taken out first, with everything in it. Then the part runs to the source's
date parenthetical (the first parenthetical holding only a date, before any semicolon, signal,
history word such as `aff'd` anywhere in a part, or parenthetical holding an address or another
citation), and after it (or, with no date parenthetical, after the citation's first part) only
through a pin, a parallel citation without its own date, the source's own address and the
source's own closing parentheticals (`(plurality opinion)`, `(Vale, J., dissenting)`,
`(unpublished)`, `(available at ...)`, `(last visited ...)` and the like). The source's own
address may be bare, in angle brackets (`<https://...>`), after 'available at', 'retrieved from'
or 'at', and followed by punctuation that ends the citation or a sentence (a period, comma,
semicolon, colon or a closing parenthesis it did not open); a sentence after it ends the
source's part there. It ends where anything else begins: `judgment aff'd`, `(see ...)`, `and`, a
second citation with its own date, a phrase never seen before. An address after that point is not
used (`other_authority`). A Markdown link in the citation counts as the source's address only when
its words are the address itself, generic words ('here', 'link', 'available here'), or the
source's own title: a case's name or one of its own reporter cites, an article's or book's title,
and for an 'other' source a link that begins the citation or is a whole part of it whose words
the searched citation holds (so `Harbor Commission, Mooring Guidance (2021)` with a link on
'Mooring Guidance', searched as `Harbor Commission, Mooring Guidance (2021)`, links). A link on a
reporter citation in an 'other' source counts only before its date parenthetical. Any other link
(`Harbor Guidance, implementing Mooring Act` with a link on 'Mooring Act') is another authority's:
its address is never used, it counts as a sign of a
second authority, and when it is the citation's only address the reason is `other_authority`.
In a citation with no date parenthetical whose one address lies past its first part, the address
is used only when it is bare or a link of the kinds above and the citation shows no sign of a
second authority (no semicolon, signal, history word, link on other words, parenthetical holding
an address or citation, or second reporter citation); otherwise none is used
(`source_part_unclear`). An address in the source's part that ends at a double hyphen
followed only by letters (an apostrophe between letters included, as in `don't`), or by nothing
(`/draft--final`, `/a--`), is never linked, since where it ends is not certain
(`address_end_unclear`). The search
address is used only when the citation verified and the citation searched are the same string after
trivial normalising (letter case, white space, Markdown emphasis marks, typographic quotation
marks and dashes, one final period); an `*` or `_` inside a word, as in `AB_12`, is a literal
character, not emphasis, and letter case counts in every subsection identifier after a section or
rule number (a parenthesised run with no space in it), however the identifiers are joined: `§ 4(A)`
is not `§ 4(a)`, `(I)` is not `(i)`, `§ 4(A) through (D)` is not `§ 4(A) through (d)`, nor `(A),
(B)` `(A), (b)` (the code's name, a reporter abbreviation, the section number itself, the joining
words and a parenthetical with a space in it, such as `(West 2020)`, still fold). The citation verified is compared as the checking agent wrote it: if
cleaning took anything out of it (an address, a tag, link syntax, an escape), only that same
string, as written, matches. Nothing is dropped, so another parenthetical, date, subsection,
volume, edition or author gives no link (`other_citation`), even when it is the same work written
another way. An article or note may differ in one way only: the journal's name spelled out on one
side and abbreviated on the other, with authors, title, volume, first page and year the same
string, and the names agreeing word for word (each the same, or one a standard abbreviation of
the other from a fixed table: `L.` Law, `Rev.` Review, `J.` Journal, `U.`/`Univ.` University,
`St.` State or Saint, `Int'l`, `Const.`, `Crim.`, `Pol'y`, `Admin.`, `Hum.`, `Rts.`, `Q.` and the
like). The small words between them ('of', 'the', 'and' or '&', 'on', 'for', 'in', 'at') must agree
too, so 'Journal of Law in Society' is not 'Journal of Law and Society'; only when one name is
an abbreviation (a word with a period, or a word from the table with or without its period, as
in 'J Legal Stud') may 'of', 'the', 'in' and 'at' be left out on one side, as abbreviations drop
them ('J. Legal Stud.'); a small word both sides state must be the same ('Harbor J. of Law' is not
'Harbor Journal in Law'), and '&', 'on' and 'for' must still be there ('Harv. J. on Legis.'). The
Source line then says the match was 'with the journal name abbreviated on one side'. A book is the
other exception: when the strings differ, the address is still used if the searched citation reads
as authors, then the verified title whole (subtitle included; punctuation, accents and `&` for
'and' ignored), then one closing parenthetical holding exactly one year, the verified one. The
rest of that parenthetical (publisher, editors, translators) is not compared, nor an edition
stated on one side only; but when both sides state an edition they must state the same one
(`2nd ed.` and `Second Edition` agree, `1st ed.` and `2d ed.` do not, nor `rev. ed.` and `2d
ed.`, nor `2020 ed.` and `2d ed.`). Any `ed.`, `eds.`, `edn.` or `edition` in a segment of
that parenthetical (segments are split at commas) is read whole: the qualifiers from the
segment's start (ordinals, a year, 'rev.', 'abridged' and the like), then the noun, then at most
the year. A segment with any other word (`Anniversary ed.`, `Anniversary 2d ed.`, `First American
ed.`, `2d ed. reprint`) is still an edition stated, and matches only the same words on the other
side (each ordinal read as its number, so `Anniversary 2d ed.` and `Anniversary Second Edition`
agree, but `Anniversary 2d ed.` and `2d ed.` do not). Only the editor's form is an editor:
`ed.,` or `eds.,` after two or more capitalised name words (`Mira Reed ed., 2020`, `J. R. Reed
ed.,`, `Mira van der Reed ed.,`, `Mira Reed & Lena Arbor eds.,`), none of them a number, an
ordinal, an edition word or a descriptor such as `American`, `Student` or `Anniversary`; when it
is not certain, it is an edition stated. The
authors must be the verified ones, as many and in the same order, each with the same surname and
given names that agree (the same, or one an initial of the other); a role such as `ed.` and a
suffix such as `Jr.` are set aside, and `et al.` must be on both or neither. A volume searched must
be the verified volume. Anything else refuses: another or a second year, no year, a pincite or
section, an extra or missing author, a chapter `in` the book, a review of it, a parenthetical
after the date. The Source line then says the address was 'matched by authors, title and year'.
Every other kind keeps the exact rule. The address
is checked as a browser would resolve it: HTML character references (`&amp;`) are decoded once,
the platform's URL parser removes dot segments (`/x/../api` is `/api`), and that normalised
address is the one checked and printed; the API and search-page checks read its path with
percent-escapes of letters, digits and `-._~` decoded and its query keys decoded (`/%61pi`,
`&%71=`). A DOI with a dot segment, an encoded one included, or whose resolved address no longer
begins with its prefix, is refused. It is a link only if it is an http
or https address whose host name is plain ASCII, with no user name, password, white space or
control character, a port (if any) from 1 to 65535, and is not a local file, CourtListener's API or a page of search results;
other characters outside ASCII are percent-encoded, as the app does for a ChatGPT packet, and `&`
is written `\&` so a Markdown reader takes the destination as exactly that address. The link's
text is the host, and the words after it say which of the four it is and whether the run opened
the text. A cite with no usable address says `no link.` and why. When the link is the text read
and a different record page is also held, a `Record:` line follows. Everything an agent wrote
that the entry prints (citation fields, parenthetical, fit, basis, treatment, gap, the
classifier's reason) is put on one line, and what a Markdown reader would make a link is dealt
with until none is left: an address with a scheme, a `www.` address or an email address is
replaced by `(address removed)` (in a citation field it goes without one), and only the address
goes: it ends at white space or at a character no address holds, such as a dash, and before a
Markdown footnote marker (`https://agency.example/rule[^1]` is the address `.../rule` and the
marker). An ASCII double hyphen followed only by letters (an apostrophe between letters
included), or by nothing, before the address ends (`https://court.example--only the dissent`,
`/tide--don't rely on it`, `/a-- the dissent`) is prose, and the address ends before it, so the
words after it stay; one followed by anything else (`/bulletins/2020--17`, `xn--`) is part of the
address. A real HTML tag (a known element name,
attributes with values, a closing `>`) is taken out; any other `<` or `>`, as in 'x<y/2 and
z>10', is escaped and kept. A Markdown link to an address keeps its words; a destination is one
run of characters, so a parenthesis holding words and spaces is not one, and only the address
in it goes. Other link syntax is made inert with one space. Nothing else is
deleted: a bare host name such as `archive.example/folio` is left as text, since neither
GitHub-style readers nor the app link it, and legal text like 'N.D.Cal/D.Mass' is kept. Each
pattern reads a bounded distance (an address 2,048 characters after its scheme and `://`, its
`//`, `www.`, a named scheme's `:` or an email's `@`, whose domain is also at most 32 labels; an
attribute value 2,048 characters, a tag 32 attributes), so the work is linear in the text's
length. In the parenthetical, fit, basis, treatment and shortfall, a sentence citing another
authority by reporter citation is dropped, since only verified citations reach the entry; a
sentence giving the source's own citation is kept unless it is that citation and nothing more.
A citation in the source's subsequent history field, in a quoting or citing parenthetical, or past
the end of the source's own part (as found for links above) is not its own, so a sentence about
the affirming decision goes.
A pincite is printed only if it is a page reference; a pincite read from a quotation
receipt is a single page, since the run holds no last page for the work. So the only links in
`entry` are on the Source and Record lines. The `Checked:` line
says how many cites carry a link, and `counts` has `linked` and `unlinked`.

- **Print `entry` exactly as returned**, as ordinary Markdown in your reply (not in a code
  block). Do not add, remove or reword authorities, quotations, pincites or parentheticals, and
  do not add authorities of your own from memory. `gaps` is already inside `entry`.
- After it, at most two sentences of your own: that the Zotero library was not searched (when
  no `zoteroServer` was passed), and, when `exitState` is `complete_with_limits`, a pointer to
  the entry's 'Limits of this run' paragraph. If the request looked like it needs a memo, offer
  `legal-research`.
- **Take `entry` from the completion notice, not from the output file.** The plugin's
  quotation check (a Stop hook) does not count a workflow's returned result as a source; it
  finds each quotation in the source passage that `quote_receipt.py` printed inside the
  verifying agent's run. Reading the output file into the conversation would let the result
  vouch for its own quotations, so don't. If the notice somehow cuts `entry` off, say so and
  give the user the output file's path (the result's `entry` field) instead of reading it.
- **If the quotation check blocks your reply** over a quotation from the entry, do not hunt for
  the text yourself: replace that cite's quoted parenthetical with its `paraphrase` from `cites`
  (no quotation marks), and add one sentence saying the quotation was withheld because the
  check could not match it.
- The cites are paste-ready text. Never edit the user's draft unless they explicitly ask you
  to insert them.

A host program reads the same result from the workflow's output file: `entry` to append under
its own heading, and `cites` (ordered best first; each with `kind`, `citation`, `pincite`,
`url` (the chosen link's address, or empty), `link` {`kind`: text | record | doi | search | none,
`url`, `host`, `recordUrl`, `recordHost`, `reason` (why there is no link: none_returned,
not_web_address, search_page, unopened_text, other_citation, two_addresses, address_end_unclear, other_authority or source_part_unclear; empty when there is a link), `refused` (each address field that failed the check and why, without the address)},
`support` {`type`: quotation | paraphrase, `text`}, `paraphrase`, `quotationCheck`, `fit`,
`supports`, `verification` {`level`: verified | partial, `basis`}, `treatment`, `studentNote`,
`signal`, `opinionPart`) to show as a list.

## Guardrails
- All global authority rules apply: never invent a case, cite, quote, holding, or
  authorship; quotes are verbatim or marked as paraphrase; uncertainty is flagged plainly.
- Open-web coverage only (no Westlaw/Lexis); no authoritative KeyCite/Shepard's. Treatment is
  a glance at CourtListener's citing opinions, and the entry says when it was not checked.
- Opinions and articles that postdate the model's training data are real; verify them like
  any other, never discount them for being unfamiliar.
- Signals (*see*, *see, e.g.*, *cf.*) are suggested only tentatively; signal choice is the
  user's call.
- Be honest about gaps: if no case squarely supports the proposition, the entry says what the
  closest authority is and how it falls short. A candid 'the strong version of this claim
  isn't citable' is a useful answer.

# Parallel reporters and pincites

PR #88 proposed a fix for Claude Code. PR #87 incorporates that work into both packages for Claude Code 1.6.66 and Codex 1.7.32.

## The fault

Both versions of `locate()` could read the number after a citation's first page as its pincite, even when that number opened a parallel citation. These examples reproduce the fault in Codex 1.7.31.

| Citation | Before | After |
|---|---|---|
| `347 U.S. 483, 74 S. Ct. 686 (1954)` | `74` | none |
| `347 U.S. 483, 495, 74 S. Ct. 686, 692 (1954)` | `495, 74` | `495` |
| `347 U.S. 483, 74 S. Ct. 686, 692 (1954)` | `74` | `692` |
| `55 Mass. 10, 120 N.E.2d 30 (1954)` | `120` | none |
| `347 U.S. 483, 2020 WL 1234567 (2020)` | `2020` | none |
| `Brown, 347 U.S. at 495, 74 S. Ct. at 692` | `495, 74` | `495` |
| `Id. at 495, 74 S. Ct. at 692` | `495, 74` | `495` |

## Shared fix

`PageLocators` in the shared `case_reporters.py` checks each number in a page list against the reporter vocabulary and prevents a partial match on the first digit of a volume. Claude's `citation_ledger.py` and Codex's `support_screen.py` both use it. The paired tests in `test_citation_clauses.py` exercise both packages.

The support check uses the first printed pinpoint. In the third row, `pincite_citation` records `74 S. Ct. 686` so the reader can check page 692 in the correct reporter. A bare `Id.` inherits that reporter with the page. The case keeps one source identity.

## Limits

- A parallel reporter that the shared list does not know can still be read as a pincite.

# Handoff for Codex: a parallel reporter's volume is read as a pincite

Claude fixed this on the Claude side on 2027-01-02 (plugin 1.6.66). Codex Cite-check has the same fault at 1.7.31. Nothing under `codex/` was changed, because changes there are Codex's.

## The fault

`locate()` in `codex/cite-check/scripts/support_screen.py` reads the number after a citation's first page as its pincite, even when that number opens a parallel citation. Run on the current Codex script:

| Citation | Pincite now | Should be |
|---|---|---|
| `347 U.S. 483, 74 S. Ct. 686 (1954)` | `74` | none |
| `347 U.S. 483, 495, 74 S. Ct. 686, 692 (1954)` | `495, 74` | `495` |
| `347 U.S. 483, 74 S. Ct. 686, 692 (1954)` | `74` | `692` |
| `55 Mass. 10, 120 N.E.2d 30 (1954)` | `120` | none |
| `347 U.S. 483, 2020 WL 1234567 (2020)` | `2020` | none |
| `Brown, 347 U.S. at 495, 74 S. Ct. at 692` | `495, 74` | `495` |
| `Id. at 495, 74 S. Ct. at 692` | `495, 74` | `495` |

## The Claude fix

In `claude-code/skills/cite-check/scripts/citation_ledger.py`, each number in `_PIN_TAIL` is now `_PIN_NUM`. It refuses a number followed by a known reporter and then a page, 'at', a parenthesis or a blank page. It also refuses to match part of a longer number, so the pattern cannot fall back from '74' to '7'.

Codex's `_PIN_TAIL` (line 130) has the same shape and already has `REPORTER_ANY`, so the same change should fit. That was not tried.

## What to do

1. Make the change in `support_screen.py`.
2. Add the cases in `test_parallel_volume_is_not_a_pin` (`claude-code/skills/cite-check/scripts/test_case_coverage.py`) to the Codex tests.
3. Raise the Codex version and note the change in `codex/CHANGELOG.md`.

## Limits

- When only the second reporter has a pincite (the third row), the recorded page belongs to that reporter. The ledger does not say which reporter a page belongs to. The full citation travels with it.
- A parallel reporter that the shared list does not know can still be read as a pincite.

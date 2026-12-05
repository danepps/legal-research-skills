# Codex find-cite breadth handoff

Codex plugin 1.7.10 is ready for review on `codex-find-cite-breadth` at `036731e`. The changes are uncommitted. The companion Claude Code release is 1.6.34.

## Host input and skill wording

The host adds the exact phrase `breadth across` to its existing `Settled choices` sentence. Omitting the phrase selects `leading`.

The additions under **Set the target** are verbatim.

```markdown
- `breadth` for cases, either `leading` (default) or `across`. Use `across` when the user asks for the same rule in other settings or for more than one line of cases.

A host may include `breadth across` or `breadth leading` alongside the other inputs in its `Settled choices` sentence.
```

The addition under **Search in source order** is verbatim.

```markdown
With `across`, start with the canonical or controlling case for the jurisdiction. Within the usual search limits, look for cases that reach the same proposition under another statute, in another area of law, or through another court's own line of authority. Among cases of comparable fit, prefer one of those cases over one that merely follows the canonical case. Include at most one such follower in the answer.
```

The addition under **Deliver footnote-ready results** is verbatim.

```markdown
When you searched cases with `across`, add one short line naming `across` and saying that the search preferred cases from more than one line of authority.
```

## Packet decision and host compatibility

Breadth belongs to the search as a whole. The optional top-level `breadth` records `across` when used and defaults to `leading` when absent. The validator also accepts explicit `leading` and reports a field error for any other value. The legacy example still validates as written. The host can continue to assemble citations from the same ranked authority records and verification fields. Assessing whether two cases reach the proposition independently stays with the source reader.

The least certain point is how Dubitante will display the preference line when it assembles an entry itself. Its renderer is outside this worktree. The app ticket can use the top-level choice to render the line when the search included cases.

For the release, Claude should add a line to the root `CHANGELOG.md` recording companion Codex version 1.7.10. The 1.6.34 entry currently describes the port as pending.

## Tests and commands

- `python3 codex/find-cite/scripts/test_validate_packet.py` failed on the new unknown-value assertion before the validator change and passed afterward (exit 0). This was the only existing test edited. An explicit omission assertion protects the legacy fixture, two allowed values exercise the ready path, and `wide`, JSON `null`, and an empty array exercise rejection even without `--require-ready`. The array checks that malformed JSON field types produce a validation error without a Python exception.
- `python3 run_tests.py` from the worktree root passed all 87 test programs, including `test_codex_plugin.py`. All 181 Python files parsed, both parity checks passed, all 67 relative Markdown links resolved, all 14 skill frontmatters and seven Codex UI metadata files passed, and the plugin manifest checks passed. The offline runs used Python 3.15.2 with bytecode writes disabled. The suite used `.codex-probe/` for its temporary directory and home.
- `python3 codex/find-cite/scripts/validate_packet.py - --require-ready` read the reference document's example JSON from standard input. Omitted, `leading`, and `across` each returned `READY: 2 verified authorities` (exit 0). The same packet with `wide` returned `INVALID` with a `breadth` error (exit 1).
- `git --no-optional-locks diff --check` passed. Branch, diff, and status inspections were read-only. The requested write probe succeeded and the test fixture cleanup left only the probe in the scratch folder.

Testing was offline. A live skill search, a Dubitante run, a real installation, and the Claude and Codex CLIs were outside this run. The repository suite exercised its installer tests with temporary stand-ins.

## Files changed or created

- `codex/find-cite/SKILL.md` adds the input, host phrase, case ranking, follower cap, and delivery line.
- `codex/find-cite/references/evidence-packet.md` documents the optional field and its default.
- `codex/find-cite/scripts/validate_packet.py` validates the two allowed values and accepts omission.
- `codex/find-cite/scripts/test_validate_packet.py` covers omission, both allowed values, and invalid values.
- `codex/.codex-plugin/plugin.json` sets the Codex plugin version to 1.7.10.
- `codex/CHANGELOG.md` records the option and companion Claude Code version 1.6.34.
- `reviews/2026-12-04 Codex find-cite breadth handoff.md` records the wording, decisions, checks, and release follow-up.
- `.codex-probe/codex-write-probe.txt` contains the required one-line probe. Exclude it from the commit.

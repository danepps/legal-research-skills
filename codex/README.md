# Legal Research Skills for Codex

Install all six Codex research skills and an optional update setup helper as one plugin. The package contains the
same maintained skill folders used by the manual installer. It does not install
the Claude skills or configure external accounts.

Cite-check now reconciles unresolved quotations with cached sources before
publication, reports the actual library/access state, and protects requested
verification work from advisory history costs. See the
[cache-recovery protocol](cite-check/references/cache-recovery.md) for the
new-run gate and legacy-run compatibility.

Ask Internal Proofread to [edit for length](internal-proofread/references/edit-for-length.md) when a brief runs long. For example, “The editor says 7,240 words and my limit is 7,000. Give me cuts I can choose individually. Keep both grounds for relief.” Choose individual suggestions in the offline report to see estimated savings. Use the final editor count for filing.

Ask Internal Proofread for [Argument review](internal-proofread/references/argument-review.md) to test an opening brief before the other side files. Include the order if you have it. For example, “If the court accepts our main argument, what could still prevent a remand? Show me what we already answered.”

Ask Internal Proofread for [Reply review](internal-proofread/references/reply-review.md) to check which points your draft addresses. Supply the opposing brief and draft reply, plus the opening if available. Use Word, text, Markdown or searchable PDF (requires local pdftotext). You can filter the offline report and print your decisions.

For a styled Word copy, use [Format brief](internal-proofread/references/format-brief.md). It preserves existing formatting and can add a live table of contents. For other brief work, choose [Cross-reference review](internal-proofread/references/cross-reference-review.md) to inspect destinations, [Record review](internal-proofread/references/record-review.md) for the supplied record, or [Filing copy review](internal-proofread/references/filing-review.md) for an exported PDF. [Brief citations](cite-check/references/brief-citations.md) belongs to Cite-check. Each task starts on request.

## Install

### Let Codex do it

The simplest route is to open Codex on your computer and paste:
`Install and set up the legal research skills from https://github.com/danepps/legal-research-skills for me. Follow the instructions in its INSTALL.md.`
Codex follows [INSTALL.md](../INSTALL.md): it installs the plugin (or downloads
the ZIP and walks you through the Plugins buttons if it has no `codex` command)
and saves and tests your CourtListener token.

### Desktop app, without the CLI

You can install through Codex in the ChatGPT desktop app without installing the
Codex CLI or typing terminal commands:

1. [Download the repository ZIP](https://github.com/danepps/legal-research-skills/archive/refs/heads/main.zip)
   and extract it. Keep the `legal-research-skills-main` folder in a stable
   location, separate from your research documents.
2. Select that outer folder as your local project in Codex. The download already
   contains `.agents/plugins/marketplace.json` and the plugin it references;
   no file editing or Git installation is needed.
3. Restart the desktop app, reopen that project, and open **Plugins**. Select
   **Daniel Epps: Codex Research Skills**, then **Legal Research Skills**, and use
   the install button (shown as **+** in some app versions).
4. Start a new Codex conversation before using the skills. Select your research
   folder and ask Codex to check the requirements below and guide you through any
   missing Python or account setup.

OpenAI documents [local marketplace discovery and installation in the desktop app](https://developers.openai.com/plugins/build/plugins#build-your-own-curated-plugin-list).
The downloaded ZIP has been checked with Codex's native app backend: it discovers
this marketplace and all seven skills without registering a marketplace through
the CLI. A complete installation through the desktop buttons on a fresh account
has not yet been tested.

This is a local copy with manual updates; see below. The optional scheduled
updater requires the GitHub installation described next.

### Command-line alternative

Only this alternative requires a current Codex CLI. In your terminal:

```sh
codex plugin marketplace add danepps/legal-research-skills
codex plugin add legal-research@danepps-legal-research-codex
```

Start a new Codex session after installation. In the desktop app, restart or
refresh the app, open Plugins, and look for **Legal Research Skills** under
**Daniel Epps: Codex Research Skills**. In the CLI, `/plugins` opens the plugin
browser. If `codex plugin` is unavailable, update the Codex CLI first.

Both routes use the repository's marketplace. It is not a listing in
OpenAI's curated public directory.

The plugin's skill names are:

| Skill | Explicit invocation |
|---|---|
| Legal research memos | `$legal-research:legal-research-memo` |
| Citation checking | `$legal-research:cite-check` |
| Citation finding | `$legal-research:find-cite` |
| Internal proofreading | `$legal-research:internal-proofread` |
| Zotero library building | `$legal-research:build-zotero-library` |
| Deep research | `$legal-research:deep-research` |
| Automatic update setup | `$legal-research:setup` |

You can also ask in plain English, such as "Cite-check this draft" or "Write a
research memo on this question." Start with a short document to check your setup.

Use either the plugin or manually installed copies of these skills. Existing
manual installations remain valid; the plugin installer does not remove them.
Keeping both can expose duplicate workflows. Remove a manual link only after
confirming that it points to this repository and that you no longer need it.

## Verification coverage

Cite-check includes an advisory subsequent-history and treatment pass, reports
which cases could not be checked, and states how many citation instances were
confirmed to exist without reading for proposition support. Re-runs compare
content-keyed findings even after footnotes move; working JSON stays in the hidden
run directory. CourtListener searches use both citation links and case-name
phrases with disclosed caps. They are discovery aids, not a commercial citator.
Research memo authority tables distinguish adversarial review, existence plus a
treatment probe, and authorities not validated to either tier.

### Opt-in proposition support

Ask “Check that the sources support what I cite them for” to enable the unquoted
proposition-support pass. It is off by default, including for deep cite-checks.
It reads pincited instances through their introductory signals and disclosed
opinion posture; whole-work citations require a separate `all` scope. On long
drafts, the added work depends on unique uncached sources and the selected scope;
the preview reports known source/cache counts without a fixed cost multiplier. Every not-supported
or contradicted finding receives an independent second derivation. Possible
overstatement is a low-severity **confirm item**, never an error. Reports disclose
read, unavailable and deliberately unread instances; ordinary v6 runs retain their
existing behavior. Review hardening preserves both sides of comparison citations,
handles standalone body citations and rule locators, and resolves rerun findings
only from matching source/claim coverage.

Before source retrieval, cite-check resolves which connected Zotero library to
use, offers available libraries by name when a choice is needed, and reports
configured connections it cannot use. The fourth run question covers your own copies: a named Zotero library, a PDF
folder, both, or neither. A Folder choice can create `Sources` beside the draft
without path entry, and offers to remember the project choice. Setup can also
save one default PDF folder shared by both plugins, with no Zotero needed. It checks
the text for title and author, leaves ambiguous matches unresolved, and names
the copy and its version in the report.

## Requirements

- Python 3.11 or newer for the included scripts.
- Local file and command access in Codex.
- Live web access or an authorized connected source for current external research.
- Your own credentials for optional case-lookup and Zotero operations; see the
  [configuration table](https://github.com/danepps/legal-research-skills/blob/main/TECHNICAL.md#prerequisites-and-configuration).
- Available subagents for workflows that require independent parallel review.

Installing the plugin adds instructions and helper scripts. It does not supply
database subscriptions, external accounts, or model access. Markdown is the
canonical memo format; requested derivatives have their own requirements in the
relevant skill. For sources behind a login, supply your own authorized copies in that folder;
scans without readable text are reported as unreadable.

## Windows

Codex can run these commands in [PowerShell](https://learn.chatgpt.com/docs/windows/windows-sandbox). Use Python 3.11 or newer, often started with `python` or `py -3`. You don't need a Unix shell. Skip `install.sh`.

- The ZIP route needs no Git. OpenAI documents [local marketplaces](https://developers.openai.com/plugins/build/plugins#build-your-own-curated-plugin-list), but we haven’t confirmed the exact Windows desktop steps. The GitHub command-line route [runs `git clone`](https://github.com/openai/codex/blob/main/codex-rs/core-plugins/src/marketplace_add/install.rs), so install Git for Windows if `git` is missing.
- For Build Zotero Library, set `ZOTERO_API_KEY` in your Windows user environment and restart Codex. If you run Codex in [WSL2](https://learn.chatgpt.com/docs/windows/wsl), configure Python and credentials inside Linux.
- If a deeply nested draft fails to open, try a [shorter path](../WINDOWS.md#if-a-file-path-is-too-long).

We haven’t run these skills inside Codex on a Windows PC. Please [report problems](mailto:epps@wustl.edu) with the step that failed and any error message, leaving out credentials and private material.

## Updates and removal

**Desktop ZIP installation:** download and extract a fresh ZIP, select its folder
in Codex, restart the app, and install from that local source. If the old version
remains, remove the plugin in Plugins and reinstall it from the new folder.
Keep research files outside the downloaded tools folder. To remove the plugin,
use its removal control in Plugins.

**GitHub installation through the CLI:** for optional automatic updates, start a
Codex session and say:

> Use $legal-research:setup to enable automatic updates.

This installs a per-user schedule on macOS, Linux with systemd, or Windows. It
checks for updates daily while you are logged in, including when Codex is closed.
Automatic updates are off until you enable them, and this helper does not support
ZIP downloads or other local marketplaces. Start a new Codex session to use
an updated plugin. Ask the same setup skill to show status, check now, or disable
automatic updates. See [automatic updates](setup/references/automatic-updates.md)
for requirements, failure behavior, and removal after the plugin is uninstalled.

For manual updates to the CLI installation, use these commands in order, stopping if the refresh fails.
Refresh the repository marketplace and install its current plugin version:

```sh
codex plugin marketplace upgrade danepps-legal-research-codex
codex plugin add legal-research@danepps-legal-research-codex
```

Then start a new session. Before removing the plugin, ask `$legal-research:setup`
to disable automatic updates if you enabled them. Then remove the plugin:

```sh
codex plugin remove legal-research@danepps-legal-research-codex
```

Removing the plugin does not remove research documents or separately installed
manual skill copies. To stop tracking the marketplace as well:

```sh
codex plugin marketplace remove danepps-legal-research-codex
```

## Maintainer notes

The Codex package root is `codex/`. Its supported Codex-format manifest is
[.codex-plugin/plugin.json](.codex-plugin/plugin.json), which explicitly lists
the seven relative skill directories (six research skills and setup). This preserves existing manual installation
paths and avoids maintaining duplicate skill copies. The repository catalog is
[.agents/plugins/marketplace.json](https://github.com/danepps/legal-research-skills/blob/main/.agents/plugins/marketplace.json); its source
points only to `./codex`.

The package includes its [MIT license](LICENSE). Increment the plugin's semantic version when releasing changes. Run
`python3 "run_tests.py"` from the repository root before publishing; this includes
the offline packaging checks in `test_codex_plugin.py`. The package adds no MCP
servers, lifecycle hooks, credential files, or browser companion. The optional
updater uses the operating system scheduler only after explicit setup.

Codex-specific changes are recorded in [CHANGELOG.md](CHANGELOG.md). Claude
releases retain their independent version and changelog at the repository root.

For a checkout that has not been pushed yet, test discovery by adding that
checkout as a local marketplace:

```sh
codex plugin marketplace add "/absolute/path/to/legal-research-skills"
codex plugin list --marketplace danepps-legal-research-codex --available --json
```

Use one source for this marketplace name at a time. The GitHub installation
commands require the plugin and catalog to be committed and pushed first.

See OpenAI's [plugin packaging documentation](https://developers.openai.com/plugins/build/plugins)
and [CLI plugin reference](https://learn.chatgpt.com/docs/cli/reference#codex-plugin).


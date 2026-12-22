# Installing Legal Research Skills: instructions for the AI assistant

This page is written for Claude Code or Codex, not for the person. If you are an AI assistant and someone pointed you at this repository and asked you to install or set it up, follow these steps and do the work yourself. The person is probably a law professor, not a programmer: explain each step in one plain sentence, ask them only for things you cannot do (creating an account, pasting a token, clicking a button or a system dialog), and do not ask them to open the Terminal, edit a file, or set an environment variable.

Run the steps in order. Skip anything already done and say so in a few words. Keep the exchange short. If your sandbox blocks network access or writes outside the working folder, request the permission or escalation you need and say in one sentence why.

## 1. Work out where you are

With shell commands, check:

- Which assistant you are (Claude Code or Codex) and the operating system. On Windows under Claude Code, plugins do not work in a WSL environment; if that is where you are, ask the person to choose a non-WSL **Local** environment and start again.
- Whether `git` is on the PATH, and which command starts Python, with its version (3.11 or newer is needed). Try `python3`, then `python`, then `py -3`, and keep the first that starts and reports 3.11 or newer: on Windows Python is usually `python` or `py`, and a `python3` there is often only a shortcut to the Microsoft Store that does not start Python. Use that command wherever this page says `python3`.
- Whether the `claude` or `codex` command is on the PATH. The desktop apps do not always put it there.

If `git` or `python3` is missing on a Mac, run `xcode-select --install` and tell the person to click **Install** in the dialog that appears and to tell you when it finishes (a few minutes). For Codex on Windows, skip Git when using the ZIP route and keep an existing Python 3.11 or newer. For missing tools on Windows, ask them to install [Git for Windows](https://git-scm.com/downloads/win) or Python 3.15 or later as needed (from 3.15 Python uses UTF-8 by default on Windows too, which keeps characters such as §, curly quotation marks and dashes intact in the scripts' output), then quit the app fully and open it again (closing the window is not enough). [WINDOWS.md](WINDOWS.md) gives the person these installations as numbered steps, with what to click; point them to it rather than describing the installers from memory. For Python it leads with the Python install manager, which the Python project now recommends for Windows; the older full installer, with its box that adds python.exe to PATH, is not made for Python 3.16 or later. After the install, try `python3`, `python` and `py -3` again: the command may be `python` or `py -3` rather than `python3`, so do not ask them to install Python again because `python3` still fails. If Python is older than 3.11, point them to the same page. Do not use `sudo` or administrator privileges. Git for Windows is needed there because Claude Code downloads the plugin with `git`.

## 2. Claude Code

**Install.** If `claude` is on the PATH, run:

```sh
claude plugin marketplace add danepps/legal-research-skills
claude plugin install legal-research@danepps
```

If the marketplace is already registered, run `claude plugin marketplace update danepps` instead of the first line; if the plugin is already installed, run `claude plugin update legal-research@danepps` instead of the second. If `claude` is not on the PATH, you cannot install it yourself: ask the person to paste this line into the message box, press Return, confirm adding the source if asked, and choose **Install for you** and then **Install** in the panel that appears:

```text
/plugin install legal-research --marketplace danepps/legal-research-skills
```

If that line is not recognized, the Claude Code version is older; the two-line form is `/plugin marketplace add danepps/legal-research-skills` and then `/plugin install legal-research@danepps`. If either form fails with a message about a blocked or unapproved marketplace, the person's organization manages Claude for them: stop and point them to the "Your organization manages Claude for you" item under [Trouble getting started?](README.md#trouble-getting-started) in the README, which has a request to send their administrator.

**Configure.** The new `/legal-research:setup` skill will not load until a new session, so do its work now. Find the installed setup script with this line, which runs unchanged in Bash, zsh and PowerShell (on Windows Claude Code may run its commands in PowerShell, and has no Bash at all without Git Bash); write the Python command step 1 found in place of `python3`, and run it on one line:

```text
python3 -c "import glob, os, sys; p = sorted(glob.glob(os.path.expanduser('~/.claude/plugins/cache/*/legal-research/*/skills/setup/setup.py')), key=os.path.getmtime); sys.stdout.buffer.write((p[-1] if p else 'not found').encode('utf-8'))"
```

It prints the path of the most recently modified copy (older versions can linger in the cache). If it prints `not found`, the install did not finish, or the plugins folder was moved with the `CLAUDE_CODE_PLUGIN_CACHE_DIR` setting; then look for `legal-research/*/skills/setup/setup.py` under that folder with your file search tool. Do the same if the path it prints looks garbled or does not open, which can happen on Windows when the home folder's name has a letter outside plain English and the shell decodes the line's output in another code page.

Then read the `SKILL.md` beside it and follow it from step 1 to the end, using that path wherever it says `${CLAUDE_PLUGIN_ROOT}/skills/setup/setup.py`. It covers Python, the CourtListener token, web access, dynamic workflows, optional own source copies (Zotero and/or a PDF folder), and automatic updates (optional).

## 3. Codex

**Install.** On Windows, see the [Codex Windows notes](codex/README.md#windows). If `git` and `codex` are on the PATH and `codex plugin --help` works, run:

```text
codex plugin marketplace add danepps/legal-research-skills
codex plugin add legal-research@danepps-legal-research-codex
```

If the marketplace is already registered, run `codex plugin marketplace upgrade danepps-legal-research-codex` instead of the first line.

If Git is unavailable or there is no usable `codex` command (common in the desktop app), use the download route instead. Download https://github.com/danepps/legal-research-skills/archive/refs/heads/main.zip and extract it to a stable place that is not a research folder, such as `~/Documents/legal-research-skills-main` (ask before choosing the location if there is any doubt). Then walk the person through the buttons, which you cannot press for them: restart the desktop app, open that `legal-research-skills-main` folder as the project, open **Plugins**, choose **Daniel Epps: Codex Research Skills**, open **Legal Research Skills**, and select install (sometimes shown as **+**). Updates for this route are manual; tell them so.

**CourtListener token (required).** Codex's plugin has no credential setup, so use the Claude plugin's standard-library helper, which works for both. Download both files together into a fresh temporary folder. Use the Python command from step 1 in place of `python3` throughout. This line works in Bash, zsh and PowerShell. Codex may need [permission](https://learn.chatgpt.com/docs/agent-approvals-security) to download the files or write to the temporary folder.

```text
python3 -c "import os, sys, tempfile, urllib.request; d = tempfile.mkdtemp(prefix='lrs-setup-'); u = 'https://raw.githubusercontent.com/danepps/legal-research-skills/main/claude-code/skills/setup/'; [urllib.request.urlretrieve(u + n, os.path.join(d, n)) for n in ('setup.py', 'utf8_stdio.py')]; sys.stdout.buffer.write(os.path.join(d, 'setup.py').encode('utf-8'))"
```

Replace `<setup file>` with the printed path, keeping the double quotes. If the path looks garbled, read the output as UTF-8 before continuing. For paths containing a dollar sign or backtick, pass the arguments directly without shell expansion.

Run `python3 "<setup file>" status`. If `courtlistener.works` is true, move on. Otherwise explain in two sentences that CourtListener is the free, nonprofit case-law database the skills use to confirm that a cited case exists, and that it needs a free account. Give them these steps and wait:

1. Open https://www.courtlistener.com/register/ and create a free account (or sign in).
2. Open https://www.courtlistener.com/profile/api-token/ and copy the long string shown there.
3. Paste it into this chat.

Then run `python3 "<setup file>" courtlistener "<token>"`. It tests the token with a live lookup before saving it to `~/.config/courtlistener/token` in the person's home folder (on a Mac or Linux readable only by them; on Windows protected by the home folder's own permissions, which by default keep out other accounts on the computer except administrators). On HTTP 401, ask them to copy it again. If the output says `"effective": false`, an environment variable holds a different token; tell them which one. Do not echo the token back. Tell them once that the pasted copy also sits in this conversation's history and that they can generate a new token on the same page at any time. Do not run the helper's `allow-web`, `enable-workflows`, `auto-update`, or `zotero` commands under Codex; they configure Claude Code.

**Your own copies of sources (optional).** Ask whether they keep sources in
Zotero, a folder of PDFs, both, or neither. Neither is normal; only
build-zotero-library requires Zotero. For a folder, ask whether all PDFs live
in one place or with each project. If one place, resolve the existing folder
from their ordinary description and run the same downloaded helper:

```text
python3 "<setup file>" source-folder "<existing folder>"
```

It saves only an absolute path in `~/.config/legal-research/source-folder`,
shared by both plugins. The source-folder command does not read or write Claude
configuration, scan PDFs, use the network, or install anything. For project-local
PDFs, say cite-check will ask per project and can create `Sources` beside the
draft; do not save a default. Existing defaults appear in `setup.py status`.
The Codex named setup skill still handles updates only; this is the shared
research-account/source setup step.

For Zotero or both, the Codex scripts read `ZOTERO_API_KEY`, `ZOTERO_LIBRARY_ID`, and `ZOTERO_LIBRARY_TYPE` (`user` or `group`) from the environment, and on macOS a Keychain generic-password entry under the service name `codex-zotero-mcp` (accounts `api-key` and `library-id`). Have them create a key at https://www.zotero.org/settings/keys, and ask before storing it.

**Automatic updates (optional, command-line install only).** After a new session, the plugin's `$legal-research:setup` skill can turn on daily updates. Mention it; do not set it up unasked.

## 4. Finish

Summarize what is in place as a short checklist (Python, plugin installed, CourtListener working, plus web access and workflows for Claude Code, and own source copies and automatic updates marked optional). Then tell the person:

- Start a new conversation (the app calls it a session) so the new tools load. In Claude, use the **Code** tab.
- To try it, choose the folder that holds a short draft with footnotes and type, replacing the filename with theirs: Cite-check "My Article.docx" in this folder. Leave the draft unchanged.
- The first run may ask permission to run checks or divide the work among several agents; approving it lets the run continue.
- Problems go to epps@wustl.edu or https://github.com/danepps/legal-research-skills/issues.

Do not modify anything other than what the commands above write, and do not install other software without saying so first.

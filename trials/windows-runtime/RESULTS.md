# The programs a Windows app would carry: results of the trial (ticket C23)

A trial, not to be merged. Everything below comes from four runs of `.github/workflows/windows-runtime-trial.yml` on GitHub's `windows-latest` (Windows Server 2025), read through the job logs; the run numbers are in the ledger at the end. 'Verified' means a run or a command shows it; 'inferred' means it does not.

## For Dan: the first screenful

**Carry python-build-standalone, the same Python the Mac carries.** Its Windows build of 3.12.16, laid out in a folder with no installer, nothing on `PATH` but that folder and nothing in the registry, passes the skills' whole suite: 113 of 113 test programs, run once with the folder writable and once sealed read-only (verified, runs 3 and 4). The hook tests pass under PowerShell 7.6 and Windows PowerShell 5.1 with no `sh` on `PATH` (44 checks pass; the 2 skipped are skipped by the test's own design), and the 156 checks of the skills' command lines pass in both shells. Nothing was written inside the sealed folder.

**Do not carry python.org's embeddable package.** As shipped, it passes 37 of 113. Its `python312._pth` file puts Python in isolated mode, which leaves a script's own folder off the import path, and 74 of the 130 non-test scripts in the skills import a module that sits beside them without adding their folder themselves (counted by a script that reads each file). With the `._pth` file removed it passes 113 of 113, but then it reads the registry: on the runner it took the runner's own 3.12 standard library from there. Beyond that, 3.12.10 is the last 3.12 release python.org built for Windows (3.12.11 to 3.12.16 have no embeddable package: HTTP 404), so it would be four security releases behind the Mac; and `uv` cannot make an environment from it once the folder is sealed.

**The PDF tools and `uv` work from the folder.** `pdftotext` and `pdfinfo` 26.09.0 (conda-forge's build, as repackaged by `oschwartz10612/poppler-windows`) give the same text as Linux's 26.01.0 on all 30 runs over the tests' sample PDFs, once Windows' CRLF line ends are set aside. The carried `uv` runs case-prep's `crop_pdf.py` (it installs PyMuPDF into its own cache and crops the PDF) and starts the Zotero server through `uvx zotero-mcp`, which answers an MCP `initialize` request.

**What the installer must get right.**
- **Install to a short path.** With Windows' long-path setting off (its default), a base path of 201 characters leaves 31 of 113 passing and at 218 Python cannot import its own standard library. With the setting on, 201 characters still costs 7 test programs, and at 218 `run_tests.py` cannot start a program whose working folder is over about 258 characters. A non-ASCII path with spaces (`Program Files Ünïcødé 名前\App Ω`) is fine: 111 of 113, and the two failures are in the tests' own path substitution, not in the runtime (inferred; see below).
- **Rebuild Python's bytecode before sealing.** Every one of the 603 `.pyc` files python-build-standalone ships is stale (each records the build time, the archive sets every source to 2024-01-01), so a writable Python rewrites them and a sealed one recompiles them in memory at each start. Rebuilt with `compileall --invalidation-mode unchecked-hash`, nothing is written in any phase and the suite still passes 113 of 113; it adds 429 files and 6.4 MB.
- **Put `python3.exe` in the folder.** Neither Python form has one, and the skills call `python3`. Here a copy of `python.exe` stood in for the app's own launcher.

**Size of the carried set** (python-build-standalone form, trimmed as the Mac trims): 127.3 MB unpacked in 838 files, 48.8 MB zipped; with rebuilt bytecode 133.8 MB in 1,267 files. Python is 36.8 MB of it, the PDF tools and their DLLs 56.8 MB (ICU's data file alone is most of that), `uv` 33.7 MB.

**What it means for the plan.** The Windows runtime preparation ticket (WR1 in ticket C8's note) can be written from this trial: the pins, the trim, the layout and the checks are here and work. Two things remain open: poppler from a source the project builds itself (C8's recommendation; this trial used a ready-made build to test the tools), and signing, since 61 of the 70 program files in the folder carry no signature.

---

## The pinned set

All four are in `pins.json`, each with its download address, SHA-256 and where the SHA-256 came from. The workflow checks every download against its pin on every run; all four matched in runs 2, 3 and 4.

| Program | Version and file | SHA-256 | Where the checksum comes from | Who builds it | Licence |
|---|---|---|---|---|---|
| Python, carried form | python-build-standalone release 20261201, `cpython-3.12.16+20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz`, 22,379,892 bytes | `952f83b16f7e8023bac5e1c48dba9e4c1b9a14d63341eb5433c05869093acb97` | The release's own `SHA256SUMS` (read by this session and again by the runner); GitHub's recorded asset digest is the same | Astral, on GitHub Actions with Microsoft's compiler | PSF licence with its paragraph on Microsoft Distributable Code; MPL-2.0 for the build scripts; the bundled libraries' own (ticket C16 lists them) |
| Python, form tested and not recommended | python.org embeddable package 3.12.10, `python-3.12.10-embed-amd64.zip`, 11,133,606 bytes | `4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3` | python.org publishes no SHA-256 for it. Computed by run 1 on a copy that python.org's Sigstore bundle verified (`sigstore verify identity`, identity `thomas@python.org`, issuer `https://accounts.google.com`: "OK") and whose MD5 is the one on the release page (`fe8ef205f2e9c3ba44d0cf9954e1abd3`). The Sigstore identity is the 3.12 release manager's, from memory; the verification is what confirms it | The Python Software Foundation | PSF licence, the same Windows paragraph |
| PDF tools | poppler 26.09.0, `oschwartz10612/poppler-windows` release v26.09.0-0, `Release-26.09.0-0.zip`, 43,709,956 bytes | `7a6f256a0ddf7536182246a5733331bf4677cbcc34f4663774947ad34556c8d0` | Computed on a copy downloaded on 2026-12-19; GitHub's recorded asset digest is the same. The project publishes no checksum file | conda-forge (the poppler feedstock, Microsoft's compiler); the repository only repackages it, under MIT for its own scripts | poppler: GPL-2.0-or-later as conda-forge declares it (ticket C16). The zip carries no licence text for poppler or its libraries; its only licence files are poppler-data's |
| `uv` | 0.13.13, `uv-x86_64-pc-windows-msvc.zip`, 15,732,878 bytes | `b656d0fee47bfac6d2656743c74131b248aaadcfa7359fa0b0c05b07d8ed576a` | The release's own `.sha256` file; GitHub's recorded asset digest is the same | Astral, on GitHub Actions | MIT or Apache-2.0, plus the crates compiled in (C16 counted 421 for this target) |

The versions match the Mac's pins for Python (3.12.16, release 20261201) and `uv` (0.13.13). poppler does not: the Mac builds 26.11.0 from source, and this ready-made build is 26.09.0.

The poppler set carried is `pdftotext.exe`, `pdfinfo.exe` and the 21 DLLs they load, found by reading each program's import table (`tools/pedeps.py`), out of the zip's 561 files: `deflate`, `freetype`, `icudt78`, `icuuc78`, `jpeg8`, `lcms2`, `lerc`, `libcrypto-3-x64`, `libcurl`, `liblzma`, `libpng16`, `libssh2`, `msvcp140`, `openjp2`, `poppler`, `psl-5`, `tiff`, `vcruntime140`, `vcruntime140_1`, `zlib`, `zstd`. The zip's own `api-ms-win-*` forwarders are left out, since Windows 10 and later resolve those names itself; the tools ran without them. Each of these libraries has its own licence, which would have to ship with it (their licences are not listed here: I did not read them). Building poppler with everything off but FreeType, as the Mac does, would remove all but FreeType and the C++ runtime; that build was not tried.

## Which Python form, and why

| | python-build-standalone 3.12.16 | python.org embeddable 3.12.10 |
|---|---|---|
| Suite, plain path, writable / sealed | 113 / 113 of 113 | 37 / 37 of 113 |
| Same as the Mac | Yes, same build and release | No: a different builder and an older 3.12 |
| Security fixes | 3.12.16 | 3.12.10 is the last with Windows binaries; 3.12.11 to 3.12.16 return 404 |
| Script's folder on the import path | Yes | No: `._pth` sets isolated mode and `safe_path` (both shown as 1 by the run) |
| `site`, `venv` | present | absent (`site` not imported, `venv` not in the zip) |
| Without `._pth` | | 113 of 113, but reads the registry: with the runner's Pythons registered it put `C:\hostedtoolcache\windows\Python\3.12.10\x64\Lib` on its path; with them hidden it used its own zip |
| `uv run` and `uvx` from a sealed folder | work | fail: "failed to copy file from ...\python\libcrypto-3.dll to ...\uv-cache\environments-v2\...\Scripts\libcrypto-3.dll: Access is denied. (os error 5)". Unsealed, both work (run 4) |
| Microsoft's C runtime | `vcruntime140.dll` and `vcruntime140_1.dll` included | also included (C8 quoted python.org's documentation saying it is not; for 3.12.10 it is) |
| Authenticode | 9 of 70 program files signed (the C runtime, `zlib1.dll`, `uv`'s three); `python.exe`, `python312.dll` and every `.pyd` unsigned | 38 of 58 signed: every Python file the zip carries is signed by the Python Software Foundation |
| Size, Python alone | 36.8 MB in 812 files after the trim, 12.4 MB zipped | 22.6 MB in 36 files, 11.2 MB zipped |

The embeddable package's one clear advantage is its signatures. It does not outweigh a second, older Python and a suite that fails.

## Every test that failed against a carried Python, and why

- **python-build-standalone, plain path:** none, in runs 3 and 4, writable and sealed.
- **python-build-standalone, rebuilt bytecode:** none (run 4).
- **python-build-standalone, path with spaces and non-ASCII characters** (`D:\a\_temp\Program Files Ünïcødé 名前\App Ω`, runs 2, 3 and 4): `test_proofread_endnotes.py` and `test_proofread_headers_footers.py`, in the tests that compare output with a golden copy. The output still holds the run's path where the golden has `<SOURCE>`. The tests replace the path in two forms (`golden_subs`: the plain path, and the path as `json.dumps` writes it, which escapes non-ASCII characters); on Windows the output holds a third form, backslashes doubled but non-ASCII characters left as they are. This is inferred from reading `golden_subs` and the assertion text; the same two test programs pass from a non-ASCII path on Linux, where paths have no backslashes. It is a fault in the tests, and any Python would meet it at such a path on Windows.
- **python-build-standalone, 201 characters, long paths on** (run 4): 7 test programs, each where a child process could not import a module beside its script (`ModuleNotFoundError` for `utf8_stdio`, `common`, `zotero_lookup`), and one `test_local_lookup.py` assertion. The same tests pass from a short path, so the length is the cause; why a 201-character base breaks those imports was not established.
- **python-build-standalone, 201 characters, long paths off:** 82 test programs fail (31 pass). Python itself starts, since its own files stay under 260 characters; the tests' files and temporary folders do not.
- **python-build-standalone, 218 characters** (run 3): long paths off, Python cannot import its standard library ("ImportError: cannot import name 'namedtuple' from 'collections' (unknown location)"); long paths on, `run_tests.py` stops at its third test program, `claude-code\skills\cite-check\scripts`, with "NotADirectoryError: [WinError 267] The directory name is invalid" from `CreateProcess`: that working folder is 263 characters long, and the previous one, 258 characters, worked. That a working folder must stay under the old 260-character limit even with long paths on is my understanding of Windows, consistent with this run, not read in Microsoft's documentation.
- **Embeddable, as shipped** (runs 2 to 4, plain and odd paths): 76 test programs. At least 50 stop at `ModuleNotFoundError` for a module beside the script (`extract_cites` 8, `utf8_stdio` 6, `local_sources` 5, `common` 4 and others); most of the rest fail in a child process (`CalledProcessError`) or on missing output, the same cause one level down (inferred). In the PowerShell command-line checks 8 of 156 fail, all `save_memo.py`, `md2docx.py` and `citeform.py` runs, for the same reason.
- **Embeddable without `._pth`:** none, with or without the registry entries.

## What the skills use `uv` for, and what happened

- case-prep's `SKILL.md` runs `uv run "${CLAUDE_PLUGIN_ROOT}/skills/case-prep/crop_pdf.py" "<file.pdf>"`; the script declares `pymupdf>=1.24` in its inline metadata. Run with `UV_PYTHON_DOWNLOADS=never` and the cache outside the folder: with the interpreter found by `uv` and with `--python` naming the carried one, it cropped the sample PDF ("page 1 view 612x792 -> 384x448 pts") on every python-build-standalone job, sealed or not.
- setup's `setup.py zotero` registers an MCP server with `"command": "uvx", "args": ["zotero-mcp"]`. `uvx zotero-mcp` fetched and started the server, which answered `initialize` with `serverInfo` `{'name': 'Zotero', 'version': ''}` in about 13 seconds on a fresh cache.
- setup's `SKILL.md` installs `uv` from astral.sh when it is missing; with the carried `uv` on `PATH`, `setup.py status` reports it present and that step would not arise (inferred from `on_path("uvx")` in `setup.py`; `setup.py` was not run).
- `uv python find` chose the carried Python, the first on `PATH`. But `uv python list --only-installed` also found the runner's registered 3.11.9: `uv` reads the registry. The app should set `UV_PYTHON` to the carried interpreter, so that a user's own Python is never chosen.

## The PDF tools, Windows against Linux

`tools/samples.py` makes the five PDFs from the tests' own generators (`build_pdf` in `test_fetch_page.py`, `synthetic_pdf` in `test_local_lookup.py`, read from the test files, plus one two-line PDF for the crop step), then runs the six argument lists the skills use (`fetch_page.py`, `zotero_lookup.py`, `check_memo_quotes.py`, `fetch_source.py`): 30 runs. The sample PDFs were byte-identical on both systems. Ubuntu's `pdftotext version 26.01.0` and the carried `pdftotext version 26.09.0` gave the same text and exit status on all 30 (runs 2, 3 and 4), including the section sign and curly quotation marks and the out-of-range page request (exit 99 on both). The Windows output used CRLF line ends in 21 of the 30; the skills read it as text, so this matters only to anything that hashes the raw output.

`C:\Program Files\Git\ucrt64\bin\pdftotext.exe` is also on the runner's `PATH`: Git for Windows carries its own. Which one a skill finds depends on `PATH` order, so the carried folder must come first.

## Sealed, and what was written where

The seal: the read-only attribute on every file, and an access rule denying everyone writing, adding and deleting, applied to the whole folder (`icacls ... /deny *S-1-1-0:(OI)(CI)(WD,AD,WEA,WA,DE,DC)`). A test write into the folder was refused each time ("Access to the path ... is denied").

| Phase | python-build-standalone as shipped | with rebuilt bytecode | embeddable |
|---|---|---|---|
| Three short Python commands, folder writable | 13 `.pyc` added, 50 rewritten | nothing | nothing |
| Whole suite, writable | 62 added, 112 rewritten | nothing | nothing |
| `uv` checks, writable | 11 added, 32 rewritten | nothing | nothing |
| Whole suite and `uv`, sealed | nothing | nothing | nothing |

The skills folder is another matter: the suite added 113 or 114 `__pycache__` files beside the skills' scripts (Python run without `-B`), and the tests themselves add hundreds of scratch files under `.codex-memo/`. The hooks already run with `-B`. If the app seals the skills as well, as the Mac seals its bundle, every interpreter it starts needs `-B` (or `PYTHONDONTWRITEBYTECODE`), which is what the Mac's launcher adds.

## What an installer must and must not do with this folder

Must:
- check every download's SHA-256 against its pin, as `tools/fetch.py` does;
- install to a short path, and test the path it is given: this trial suggests well under 200 characters;
- carry `python3.exe` and `python.exe` (the Windows counterpart of the Mac's launcher, which also adds `-B`);
- rebuild the standard library's bytecode with `--invalidation-mode unchecked-hash` (or remove the shipped bytecode) before sealing the folder;
- seal the folder: read-only, with no write access for the user;
- put the folder's `python`, `poppler\bin` and `uv` first on the `PATH` of the Claude Code and Codex processes it starts, and set `UV_PYTHON` to the carried interpreter and `UV_PYTHON_DOWNLOADS=never` (the last is my suggestion; the trial set it, and did not test without it);
- keep `uv`'s cache and tools folders outside the install folder (the trial used a working folder; on a PC that would be the user's local application data);
- ship the licence texts of everything in the folder, including each poppler DLL's.

Must not:
- add anything to the system `PATH` or the registry: the carried Python needs neither, and a `._pth`-less Python would read the registry;
- run an installer for Python, or `ensurepip`, or anything that writes into the folder after it is sealed;
- remove the C runtime DLLs (`vcruntime140*.dll`, `msvcp140.dll`) from either folder: Windows does not provide them; the runner happens to have them installed, which is why the trial could not show their absence;
- rely on long paths being on.

## Anything in the skills that assumed a system Python

- The command `python3`: the skills, `setup.py` (`PYTHON_COMMANDS = ("python3", "python", "py -3")`) and the hook launcher all look for a Python by name on `PATH`. The carried folder satisfies them only if it is on `PATH` ahead of everything else and has a `python3.exe`.
- 74 of the 130 non-test scripts import a module beside them and rely on Python putting the script's folder on the import path. That holds for every normal Python, so it is not a fault; it is what rules out the embeddable package.
- `codex/setup/scripts/auto_update.py` records `sys.executable` as an absolute path in its settings (line 314). If the app's install folder moves, for instance on an update to a new versioned folder, that record goes stale (inferred from the code; not run).
- `pdftotext` and `pdfinfo` are found with `shutil.which`, so `PATH` order decides between the carried tools and any others (Git's, above).

## For builders: how the trial works

- `pins.json`: the four downloads.
- `tools/fetch.py`: downloads into a cache, checks SHA-256, unpacks, trims python-build-standalone as the Mac does (headers, import libraries, Tcl/Tk and `tkinter`, IDLE, `turtle`, `ensurepip`, pip), copies the poppler programs and the DLLs they load, adds `python3.exe`, and measures each form unpacked and zipped. `fetch.py python-org-row` reads the embeddable package's row from python.org's release page.
- `tools/pedeps.py`: reads PE import tables; `closure` for the poppler set, `check` for 'every DLL is in the folder or part of Windows' (0 problems for both forms: 70 and 58 program files, all x64).
- `run-suite.ps1`: one job's work. Copies the carried folder and the skills to the place under test; takes off `PATH` every folder holding `python*.exe`, `py.exe` or `pyw.exe` (and sets aside `C:\Windows\py.exe` and `pyw.exe`); runs `run_tests.py` with the carried Python (writable, then sealed); runs the two PowerShell test programs with no `sh` on `PATH` and `HOOK_TEST_REQUIRE`/`SHELL_TEST_REQUIRE` set to `pwsh,powershell`, as `tests.yml` does; runs the PDF and `uv` checks; snapshots the folder before and after each phase (`tools/manifest.py`). The long-path jobs set `LongPathsEnabled` for the job and restore it.
- `tools/samples.py`, `tools/uvcheck.py`: the PDF and `uv` checks. `tools/report.py`: gathers every job's results; the `report` job prints it to its log, which is where the figures in this file were read.
- Matrix of run 4: python-build-standalone at the plain, odd (spaces and non-ASCII) and 201-character paths, the last with long paths off and on; the same with rebuilt bytecode at the plain path; the embeddable package at the plain and odd paths; the embeddable without `._pth`, with and without the registry's Python entries.

## Run ledger

GitHub Actions minutes are not billed for this public repository; the figures are job durations, each rounded up to a whole minute and summed.

| Run | Commit | Conclusion | Windows job-minutes | Linux job-minutes | What it showed |
|---|---|---|---|---|---|
| 50448191063 | 278ba9d | failure | 9 | 2 | Downloads, checks and layout worked; the embeddable package's checksum, Sigstore and MD5; the copy of the skills failed (a literal "." in an extended-length path) |
| 50448741437 | 6020898 | failure | 109 | 2 | First full results; python-build-standalone 113 of 113, writable and sealed |
| 50452433762 | a647cc2 | failure | 142 | 2 | The reasons for each failure, the 218-character paths, the registry effect |
| 50456188678 | 9404a24 | failure | 210 | 2 | Rebuilt bytecode, `uv` before and after sealing, 201-character paths |
| **Total, 4 runs** | | | **470** | **8** | |

A run's conclusion is 'failure' whenever any job has a failing step, and the embeddable and long-path jobs fail by design; the python-build-standalone jobs at the plain path succeeded in runs 2, 3 and 4.

## What was verified, and what was not

Verified by the runs: everything in the tables above, unless marked as inferred. Verified in this session (Linux): the python-build-standalone and `uv` checksums against their publishers' files; that python-build-standalone's 603 shipped `.pyc` files record a different time from their sources in the archive (read from each file's header); the closure of the poppler DLLs; the scripts in `tools/` on Linux with Linux's own `pdftotext` and `uv`; that `run_tests.py` passes on Linux with Python 3.13.18 apart from `test_file_tools.py`, which fails one check because this session runs as root, before and after this change (no file it tests was changed).

Not verified:
- anything on a real PC: an interactive user, Smart App Control, antivirus, OneDrive-redirected folders, an account without administrator rights, a machine without the Visual C++ runtime installed;
- the licences of the 21 poppler DLLs (not read);
- python.org's own SHA-256 for the embeddable package (it publishes none that this trial could find; the Sigstore check stands in for it);
- why `uv` cannot copy the embeddable package's DLLs out of a sealed folder (inferred: it copies them with their attributes or access rules; not established);
- why a 201-character base path breaks some child processes' imports with long paths on;
- poppler 26.11.0 built from source for Windows (not tried);
- the Codex packages' own use of the carried set beyond what the suite runs.


# Using Legal Research Skills on Windows

This page is for anyone setting up the research tools for Claude on a Windows PC. It covers what to install first and how to check that everything works. You type nothing into a terminal except one line that installs Python (step 2) and one in an optional step, and both give the exact line to paste.

The main guide is the [README](README.md). This page adds what is different on Windows; for the rest, follow the README.

## Read this first: Windows support is new

- **What has been checked:** the plugin's scripts and its automatic checks run on Windows in automated tests. Those tests run on GitHub's computers with Python 3.11, 3.13 and 3.15, both in PowerShell 7 and in the older Windows PowerShell 5.1.
- **What has not:** nobody has yet run the plugin inside Claude on a Windows PC. **None of the steps on this page has been tried on a Windows PC yet.** Each step follows the instructions Anthropic, the Python project and the Git project publish for their own software.

If a step does not match what you see, please [report it](#if-something-goes-wrong). A confusing instruction counts as a bug.

## What you need

1. **The Claude desktop app**, with a Claude plan that includes Claude Code (such as Pro or Max). The app includes Claude Code, so you do not install Claude Code separately.
2. **Git for Windows.** Claude uses it to download plugins. Without it, the installation in step 5 fails. Claude itself runs without Git, but the plugin cannot be installed without it.
3. **Python, version 3.11 or later.** The research tools' helper programs are written in Python. Choose 3.15 if you can: from 3.15, Python keeps characters such as §, curly quotation marks and dashes intact on Windows without any setting.

You need nothing else. During setup Claude may offer two optional extras: a program that reads the text of PDF files, and a connection to Zotero. You can say no to both.

## Step 1. Install Git for Windows

1. Open [git-scm.com/downloads/win](https://git-scm.com/downloads/win) and download the installer for your computer. Most PCs need the 64-bit (x64) version.
2. Open the downloaded file. If Windows asks whether to let it make changes, click **Yes**.
3. Click **Next** on each screen without changing anything, then **Install**, then **Finish**. The standard choices are the right ones. If a screen asks about your PATH, keep the recommended choice: Claude finds Git through the PATH, a list of places where Windows looks for programs.

## Step 2. Install Python

The Python project now recommends its **Python install manager** for Windows: a small program that installs Python and keeps it up to date. Install the manager first, then Python itself.

1. Install the Python install manager in one of these two ways:
   - from the Microsoft Store: open [its page in the Store](https://apps.microsoft.com/detail/9NQ7512CXL7T) and click **Install**; or
   - from python.org: open [python.org/downloads](https://www.python.org/downloads/), download the Python install manager, open the downloaded file and click **Install**.
2. Click **Start**, type `PowerShell`, and open **Windows PowerShell**.
3. Paste this line and press **Enter**:

   ```text
   py install 3.15
   ```

4. If it asks whether to add a folder to your PATH, you may say no: Claude starts Python with the `python` and `py` commands, which the manager provides without that folder. Answer any other question with the suggested choice. Close the window when it finishes.

**If you would rather use the older installer:** python.org also offers the full Python installer for Python 3.15. It is the last version for which that installer is made: the Python project will not produce it for Python 3.16 or later.

1. Open [python.org/downloads/windows](https://www.python.org/downloads/windows/).
2. Under the newest Python 3.15 release, download the Windows installer. Most PCs need the 64-bit version.
3. Open the downloaded file. **On the first screen, tick the box that adds python.exe to PATH.** This tick lets Claude find Python. Then click **Install Now**.
4. If the last screen offers to disable the path length limit, you may click it (Windows asks for permission). It is the same setting as [the long-path setting](#if-a-file-path-is-too-long) below.
5. Click **Close**.

## Step 3. Quit Claude completely and open it again

A program that was already running does not see programs installed after it started. Closing Claude's window is not enough.

1. Look for Claude's icon in the notification area, by the clock in the bottom-right corner (click the small **^** arrow if the icon is hidden). Right-click it and choose **Quit**.
2. If you cannot find the icon, restart the computer.
3. Open Claude again from the **Start** menu.

## Step 4. Open the Code tab and choose your folder

Follow steps 2 and 3 of the [Claude desktop guide](README.md#set-up-with-claude-desktop) in the README. When you choose where Claude works, choose the entry under **Local**, not a WSL entry: plugins do not work in WSL sessions.

## Step 5. Install the plugin

Copy the line below, paste it into Claude's message box in the **Code** tab, and press **Enter**:

```text
/plugin install legal-research --marketplace danepps/legal-research-skills
```

If Claude asks you to confirm the source or shows the plugin's details, confirm and choose **Install for you**, then **Install**. In newer versions of Claude it installs at once without asking.

**If you see a message saying the command 'git' was not found:** Git for Windows is missing, or Claude was not restarted after you installed it. Repeat step 1 if needed, then step 3, then this step.

For other errors, see [Trouble getting started?](README.md#trouble-getting-started) in the README.

## Step 6. Check that it works

1. Start a new conversation in the **Code** tab, with the same folder.
2. Paste this and press **Enter**:

   ```text
   /legal-research:setup
   ```

3. Claude checks your computer and shows a short checklist. Follow its prompts, as described in step 5 of the [Claude desktop guide](README.md#5-let-claude-finish-setup). On Windows, look for these lines:
   - **Python** should have a tick. It may say Python runs as `python` or `py -3` rather than `python3`. That is normal on Windows.
   - **Git** should have a tick.
   - **PDF text (pdftotext)** is optional. Leave it unticked unless you want Claude to read PDF sources.
4. If the **Python** line has a cross, repeat steps 2 and 3, then run setup again. If it still has a cross, [report it](#if-something-goes-wrong).
5. When setup says it is finished, start a new conversation and try a short cite-check, as in [step 6 of the README](README.md#6-try-your-first-task).

## If a file path is too long

Windows normally refuses file paths longer than 260 characters. A draft saved deep inside OneDrive or a shared drive can come close to that. Signs of the problem include an error that mentions a path that is too long, and an error saying a file is not found when you can see it in File Explorer.

**The simple fix:** move the draft to a folder with a short path, such as a `Drafts` folder inside **Documents**, and choose that folder in Claude.

**The lasting fix:** turn on Windows' long-path setting. This needs administrator rights. On a university or work computer, ask your IT help desk to turn on the "Enable Win32 long paths" setting for you. On your own computer:

1. Click **Start** and type `PowerShell`. Right-click **Windows PowerShell** and choose **Run as administrator**. Click **Yes** when Windows asks.
2. Paste this line and press **Enter**:

   ```text
   New-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem" -Name "LongPathsEnabled" -Value 1 -PropertyType DWORD -Force
   ```

3. Close the window and restart the computer.

This line sets the Windows setting that the [Python documentation](https://docs.python.org/3/using/windows.html#removing-the-max-path-limitation) describes. It changes only that setting.

## Known limits on Windows

- **Quotations that contain quotation marks, before version 1.6.51.** In version 1.6.50, on a PC with only the older Windows PowerShell 5.1, a quotation that itself contained straight double quotation marks (`"`) could reach the quotation checker altered and be reported as not found. Version 1.6.51 removed this limit. If you installed earlier, update the plugin.
- **WSL.** Plugins do not work in a WSL session. Use a **Local** session.
- **Optional extras.** The Windows install routes for the optional PDF text reader and the Zotero helper have not been tried with this plugin.

## If something goes wrong

Tell Claude what you see, in your own words. It can often work around a problem.

If it cannot, [report the problem on GitHub](https://github.com/danepps/legal-research-skills/issues), or use the email link in the [README](README.md). Please include:

- your Windows version (Windows 10 or 11);
- the step on this page you reached;
- the exact error message, or a screenshot;
- the checklist that `/legal-research:setup` showed.

Never include your CourtListener token or a Zotero key in a report.

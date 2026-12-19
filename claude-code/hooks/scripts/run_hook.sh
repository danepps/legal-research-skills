#!/bin/sh
# Runs one of this plugin's hook scripts with a Python that works (WIN3, 2026-12-18).
#
#   sh run_hook.sh <hook script.py>
#
# hooks.json runs this through the hook shell, which is `sh -c` on macOS and Linux and Git Bash
# on Windows (Claude Code hooks reference, 'Exec form and shell form'). Whatever runs, it runs with
# -I -B -X utf8, and it replaces this shell (exec): the hook's standard input, standard output and
# exit status are the script's own, and exit 2 (block) never leads to a second try.
#
# On Windows without Git Bash the hook shell is PowerShell, which has no sh (WIN7, 2026-12-18).
# Each hooks.json command is therefore one line that both shells read, each its own way:
#   set hook "\" <#"; exec sh ".../run_hook.sh" ".../<script>.py" #>; <PowerShell>
# sh: `set` only sets $1 (the backslash escapes the quote, so <# is inside the string), `exec sh`
#   runs this file and never returns, and everything after ` #>` is a comment.
# PowerShell: `set` only sets the variable $hook to a backslash (a backslash escapes nothing
#   there), `<#` opens a block comment that hides the sh part up to `#>`, and the PowerShell part
#   then does what this file does on Windows: the same probe order and rules, then the script with
#   -I -B -X utf8, standard input and output untouched, and its exit status (exit $LASTEXITCODE).
# Keep the two parts in step; tests/test_hook_launcher.py runs the real commands in both shells.
#
# macOS and Linux: python3, exactly as hooks.json ran it before this launcher, with no probe.
#
# Windows (the OS variable Windows sets for every process is Windows_NT): the interpreter is not
# always called python3. A python.org install gives `python` and `py`, and the `python3` found
# there is usually the Microsoft Store alias, a file that exists but does not start Python. So
# each name is tried by starting it and asking for its version, not by looking for the file:
#   python3, then python, then py -3; the first that reports Python 3.11 or later is used;
#   if none does, the first that reports any Python 3 is used;
#   if none starts, the hook is skipped: exit 0, one line on stderr.
# The probes read nothing from standard input.

script=$1
if [ "${OS:-}" != Windows_NT ]; then
  exec python3 -I -B -X utf8 "$script"
fi
first=
for py in python3 python 'py -3'; do
  # $py is unquoted on purpose: 'py -3' must become two words. The version is written with no
  # newline, because Python on Windows ends a printed line with \r\n.
  v=$($py -I -S -c 'import sys; sys.stdout.write(str(sys.version_info[0] * 100 + sys.version_info[1]))' </dev/null 2>/dev/null) || continue
  case $v in
    3[0-9][0-9]|3[0-9][0-9][0-9]) ;;
    *) continue ;;
  esac
  if [ "$v" -ge 311 ]; then
    exec $py -I -B -X utf8 "$script"
  fi
  [ -n "$first" ] || first=$py
done
if [ -n "$first" ]; then
  exec $first -I -B -X utf8 "$script"
fi
echo "legal-research hook: no working Python 3 found (tried python3, python, py -3); ${script##*/} skipped" >&2
exit 0

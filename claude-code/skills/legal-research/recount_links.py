#!/usr/bin/env python3
"""Start recount_links.mjs with Node.js, or say plainly that the recount was skipped (C5).

    python3 recount_links.py <workflow output file> <saved memo.md> [--edited]

The legal-research skill recounts a memo's links after a hand edit with recount_links.mjs, which
needs Node.js. Claude Code does not need a `node` on PATH (its native installer brings its own
runtime), so a machine can have none. Run as `node recount_links.mjs ...`, the step then stopped
with the shell's own error ("node: command not found" in bash, exit status 127; "The term 'node'
is not recognized ..." in PowerShell), which says neither what was skipped nor what to do.

With node found, this runs `node recount_links.mjs <arguments>` and passes on its output and its
exit status unchanged (0, 1, 2 or 3; see recount_links.mjs). With no node, it runs nothing, prints
one JSON line, {"skipped": "recount", "reason": ..., "install": ...}, says the same on standard
error, and exits with status 4. The memo is then delivered as for exit status 2: with a line under
the block saying its counts predate the hand edit. Nothing else in the run depends on it.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "recount_links.mjs")
NO_NODE = 4
REASON = "Node.js (the node command) was not found on this machine, so the link recount did not run"
INSTALL = "install Node.js from https://nodejs.org (any current LTS version) to have the links recounted"


def main(argv, which=shutil.which, script=SCRIPT):
    """which finds the node command (None when there is none); script is what node runs. Both
    are parameters so a test can stand in for a machine with node and one without."""
    node = which("node")
    if node is None:
        print(json.dumps({"skipped": "recount", "reason": REASON, "install": INSTALL}))
        print("recount_links.py: %s; %s." % (REASON, INSTALL), file=sys.stderr)
        return NO_NODE
    sys.stdout.flush()
    return subprocess.run([node, script, *argv]).returncode


if __name__ == "__main__":
    # python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
    import os
    import sys
    _here = os.path.dirname(os.path.realpath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main(sys.argv[1:]))

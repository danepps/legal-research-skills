"""Standard streams in UTF-8, whatever the console code page.

On Windows, Python 3.11 to 3.14 reads and writes pipes in the ANSI code page (cp1252
on a US machine), and Claude Code runs every command with pipes: a "§" or a curly
quotation mark then reaches the reader as bytes that are not UTF-8, and a character
outside the code page ("ﬁ", "≥") stops the script with UnicodeEncodeError. Each entry
script in this folder calls use_utf8() first thing under `if __name__ == "__main__":`.

A stream that is already UTF-8 is left exactly as it is, so on macOS and Linux, and
under Python 3.15's UTF-8 mode, nothing changes. A copy of this file sits in each
skill folder that has entry scripts, because each folder runs on its own.
"""
import sys


def use_utf8():
    for stream, errors in ((sys.stdin, "strict"), (sys.stdout, "strict"), (sys.stderr, "backslashreplace")):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors=errors)

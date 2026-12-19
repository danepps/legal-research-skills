"""Standard streams in UTF-8, whatever the console code page; and words passed in a file.

On Windows, Python 3.11 to 3.14 reads and writes pipes in the ANSI code page (cp1252
on a US machine), and Claude Code runs every command with pipes: a "§" or a curly
quotation mark then reaches the reader as bytes that are not UTF-8, and a character
outside the code page ("ﬁ", "≥") stops the script with UnicodeEncodeError. Each entry
script in this folder calls use_utf8() first thing under `if __name__ == "__main__":`.

A stream that is already UTF-8 is left exactly as it is, so on macOS and Linux, and
under Python 3.15's UTF-8 mode, nothing changes. A copy of this file sits in each
skill folder that has entry scripts, because each folder runs on its own; the copies
are identical (test_text_file_options.py checks it).

Words from a draft, a source or the user (a title, a case name, search terms, a header
block) are not put on a command line: they are written to a file with Claude's Write tool
and the file is named with the script's `--<option>-file` option (WIN9). On a command line a
shell changes them: PowerShell expands `$` and the backtick inside double quotes and ends an
argument at a curly double quotation mark, and Windows PowerShell 5.1 drops the straight
double quotation marks inside an argument. read_text_file and read_text_lines read such a
file; text_argument picks between the command-line form and the file form.
"""
import sys


def use_utf8():
    for stream, errors in ((sys.stdin, "strict"), (sys.stdout, "strict"), (sys.stderr, "backslashreplace")):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors=errors)


def read_text_file(path):
    """The words in a file written for one argument, read as UTF-8.

    Two things are dropped and nothing else: a byte-order mark at the start (U+FEFF, which some
    Windows editors write), and one line break at the very end ("\\n" or "\\r\\n"), which the
    Write tool or an editor may add after the last line. Spaces and tabs at either end, line
    breaks inside the text, a second final line break, and every quotation mark stay as written;
    nothing is normalized. Raises OSError when the file cannot be read and ValueError, with a
    plain message, when it is not UTF-8."""
    with open(path, "rb") as fh:
        data = fh.read()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError("%s is not UTF-8 text (byte %d cannot be read); save it as UTF-8" % (path, e.start)) from None
    if text.startswith("\ufeff"):
        text = text[1:]
    if text.endswith("\r\n"):
        text = text[:-2]
    elif text.endswith("\n"):
        text = text[:-1]
    return text


def read_text_lines(path):
    """The values in a file written for an argument that takes several (search terms, titles):
    one per line. The file is read as read_text_file reads it, then split at each line break
    ("\\n" or "\\r\\n"); an empty line is skipped. Nothing else in a line is changed."""
    lines = read_text_file(path).split("\n")
    lines = [line[:-1] if line.endswith("\r") else line for line in lines]
    return [line for line in lines if line != ""]


def text_argument(value, path, given_as, file_option, lines=False):
    """One free-text argument, from the command line (value) or from the file its file option
    names (path); None when neither is given. Both given is an error: ValueError with a plain
    message naming the two forms. given_as names the command-line form ("--header", "the third
    argument"), file_option the file form ("--header-file"). With lines=True the file holds one
    value per line and a list is returned (value is then a list too)."""
    if value is not None and path is not None:
        raise ValueError("%s and %s were both given: give the text one way only, preferably in "
                         "the file" % (given_as, file_option))
    if path is None:
        return value
    return read_text_lines(path) if lines else read_text_file(path)

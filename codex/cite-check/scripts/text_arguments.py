"""Plain-text arguments for standalone skill commands."""

import argparse
from pathlib import Path


def read_text_argument(filename):
    """Remove one UTF-8 BOM and one final CRLF, LF or CR. Preserve interior bytes."""
    try:
        text = Path(filename).read_bytes().decode("utf-8-sig")
    except (OSError, ValueError) as exc:
        raise argparse.ArgumentTypeError(f"cannot read UTF-8 file {filename}: {exc}") from exc
    if text.endswith("\r\n"):
        return text[:-2]
    return text[:-1] if text.endswith(("\r", "\n")) else text


def draft_argument(parser):
    """Keep the original positional path for callers that pass argv directly."""
    def read_path(filename):
        value = read_text_argument(filename)
        if not value.strip() or "\n" in value or "\r" in value or "\x00" in value:
            raise argparse.ArgumentTypeError(f"{filename} must hold one path, on one line")
        return Path(value)

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("draft", nargs="?", type=Path)
    group.add_argument("--draft-file", type=read_path, metavar="FILE",
                       help="read the draft path from a one-line UTF-8 file")


def text_option(parser, flag, *, required=False, **kwargs):
    """Route either spelling to the same destination, including repeated options."""
    group = parser.add_mutually_exclusive_group(required=required)
    action = group.add_argument(flag, **kwargs)
    group.add_argument(flag + "-file", dest=action.dest, type=read_text_argument,
                       action=kwargs.get("action", "store"), metavar="FILE",
                       help=f"read {flag} from a UTF-8 text file")

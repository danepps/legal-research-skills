#!/usr/bin/env python3
"""Write finished Markdown to stdout only after its receipt has been published."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

from memo_authorities import Authorities
from memo_link_check import HEADER, MARKER, check_memo, validate_rows
from memo_markdown import check_excluded_addresses, excluded_address, preserve_links
from memo_receipt import block_span, compact_json, digest, issued_block, ledger_identity, verify_hash
from run_settings import validated_settings, with_settings_line


def publish(run, ref, receipt, draft_block):
    directory = run / "link-checks"
    directory.mkdir(exist_ok=True)
    target = directory / (ref + ".json")
    data = compact_json(receipt).encode("utf-8")
    # A retry or another finisher sees either the complete receipt or no receipt at all.
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.close()
            try:
                os.link(temporary, target)
            except FileExistsError:
                existing = target.read_bytes()
                if existing == data:
                    return
                # Older writers sometimes saved the block before escaping literal addresses.
                # Upgrade only the exact legacy receipt for these inputs and this output hash.
                legacy = dict(receipt, block=draft_block)
                if draft_block == receipt["block"] or existing != compact_json(legacy).encode("utf-8"):
                    raise ValueError("a different receipt already exists for this link check")
                os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)


def run_command(args):
    run = args.run
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    if not manifest.get("run_id"):
        raise ValueError("missing run identity")
    excluded = validated_settings(manifest).get("excludedSources", [])
    settings_line = manifest.get("settings_line")
    ledger_text, key = ledger_identity(run, manifest)
    sources = [json.loads(line) for line in ledger_text.split("\n") if line.strip()]
    ledger = Authorities(sources, excluded)
    saved = args.input.read_text(encoding="utf-8")
    if args.action == "finish":
        candidate = args.candidate.read_text(encoding="utf-8")
        if MARKER in candidate or HEADER in candidate:
            raise ValueError("candidate already contains a link check or its reserved marker")
        original = digest(candidate)
        candidate = with_settings_line(candidate, settings_line)
        check_excluded_addresses(candidate, excluded)
        preserve_links(saved, candidate, excluded)
        result = check_memo(candidate, ledger, key+original, add_links=True)
        memo = result["memo"]
        if settings_line:
            # Keep the production block last. Recount already preserves text
            # following the issued block.
            authored = memo[:memo.rfind("\n"+HEADER)].rstrip("\n")
            footer = re.search(r"^Topic: .+\nDate: .+\nBy: .+\nProduction details: .*\n[^\n]+\Z", authored, re.M)
            if footer:
                body = authored[:footer.start()].rstrip("\n")
                memo = "\n\n".join(filter(None, (body, result["block"], footer[0]))) + "\n"
        removals = len(result["removed"])
    else:
        check_excluded_addresses(saved, excluded)
        receipt, start, end = issued_block(run, key, saved)
        if args.action == "recount":
            validate_rows(saved[start:end], ledger)
        if not args.edited:
            verify_hash(receipt, saved)
            return saved if args.action == "recount" else ""
        if MARKER in saved:
            raise ValueError("memo contains the reserved recount marker")
        before = saved[:start].rstrip("\n")
        tail = re.sub(r"^(?:[ \t]*\n)+", "", saved[end:]).rstrip("\n")
        original = receipt.get("original")
        removals = receipt.get("originalRemovals")
        if not isinstance(original, str) or not re.fullmatch(r"[0-9a-f]{64}", original) or type(removals) is not int or removals < 0:
            raise ValueError("invalid original link-check receipt")
        note = "These counts were made again after the memo was edited."
        if removals:
            note += f" The initial link check removed {removals} address(es)."
        text = before+("\n\n"+MARKER+"\n\n"+tail if tail else "")
        result = check_memo(with_settings_line(text, settings_line), ledger, key+original, note)
        memo = result["memo"]
        if tail:
            at, stop = memo.find(MARKER), memo.rfind("\n"+HEADER)
            if at < 0 or stop < at:
                raise ValueError("could not locate the recounted sections")
            after = re.sub(r"^(?:[ \t]*\n)+", "", memo[at+len(MARKER):stop]).rstrip("\n")
            memo = "\n\n".join(filter(None, (memo[:at].rstrip("\n"), result["block"], after)))+"\n"
    # A rewrite can uncover a shorter address (e.g. before a prose dash).
    # Never publish it in a removal row or in the receipt.
    if any(excluded_address(r["url"], excluded) for r in result["removed"]):
        raise ValueError("settings.excludedSources: remove the excluded address from the draft and keep the citation.")
    check_excluded_addresses(memo, excluded)
    start, end, ref = block_span(memo)
    if ref != result["ref"] or memo[start:end] != result["block"]:
        raise ValueError("the rendered link-check block differs from the issued block")
    receipt = dict(runKey=key, original=original, originalRemovals=removals, memoHash=digest(memo),
                   block=result["block"], counts=result["counts"], unlinked=result["unlinked"], removed=result["removed"])
    publish(run, result["ref"], receipt, result["draft_block"])
    return memo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("finish", "recount", "check"):
        command = commands.add_parser(name)
        command.add_argument("run", type=Path)
        command.add_argument("input", type=Path, metavar="BEFORE" if name == "finish" else "MEMO")
        if name == "finish":
            command.add_argument("candidate", type=Path)
        elif name == "recount":
            command.add_argument("--edited", action="store_true")
        else:
            command.set_defaults(edited=False)
    try:
        sys.stdout.buffer.write(run_command(parser.parse_args()).encode("utf-8"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    main()

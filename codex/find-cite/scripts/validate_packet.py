#!/usr/bin/env python3
"""Validate a find-cite evidence packet using only the Python standard library."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

from build_packet import build_packet
from citation_identity import citation_key
from citation_vocab import REPORTER


AUTHORITY_TYPES = {
    "case",
    "statute",
    "regulation",
    "scholarship",
    "report",
    "dataset",
    "archive",
    "other",
}
OPINION_PARTS = {
    "majority",
    "unanimous",
    "per-curiam",
    "plurality",
    "concurrence",
    "dissent",
    "other",
}
NONMAJORITY_PARTS = {"plurality", "concurrence", "dissent", "other"}


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def true(value: Any) -> bool:
    return value is True


def string_list(value: Any) -> bool:
    return isinstance(value, list) and all(nonempty_string(item) for item in value)


def valid_url(value: Any) -> bool:
    if not nonempty_string(value):
        return False
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def valid_date(value: Any) -> bool:
    if not nonempty_string(value) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        return date.fromisoformat(value) <= date.today()
    except ValueError:
        return False


def load_packet(path: str) -> dict[str, Any]:
    try:
        if path == "-":
            data = json.load(sys.stdin)
        else:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("packet root must be a JSON object")
    return data


def authority_key(citation: str, kind: Any) -> tuple[str, ...]:
    """Count a reported decision once, regardless of caption, opinion or pin."""
    if kind == "case":
        # Use only the lead decision. A nested quotation or later history can
        # name a reported case even when the decision itself is unreported.
        lead = re.split(r"\(|;|,\s*[*_]?(?:aff['’]d|rev['’]d|vacated|cert\.|reversing|affirming)\b",
                        citation, maxsplit=1, flags=re.I)[0]
        match = REPORTER.search(lead)
        if match:
            volume, reporter, page = match.groups()
            return ("case", volume, re.sub(r"[^a-z0-9]", "", reporter.casefold()), page)
    return ("text", citation_key(citation))


def validate(packet: dict[str, Any], require_ready: bool) -> list[str]:
    errors: list[str] = []

    for field in ("proposition", "jurisdiction"):
        if not nonempty_string(packet.get(field)):
            errors.append(f"{field}: must be a non-empty string")

    requested_count = packet.get("requested_count", 2)
    if not isinstance(requested_count, int) or isinstance(requested_count, bool) or not 1 <= requested_count <= 4:
        errors.append("requested_count: must be an integer from 1 through 4")
        requested_count = 2

    if packet.get("breadth", "leading") not in ("leading", "across"):
        errors.append("breadth: must be 'leading' or 'across'")

    status = packet.get("status")
    if status not in ("ready", "limited"):
        errors.append("status: must be 'ready' or 'limited'")
    if require_ready and status != "ready":
        errors.append("status: --require-ready requires 'ready'")

    limitations = packet.get("limitations", [])
    if not string_list(limitations):
        errors.append("limitations: must be a list of non-empty strings")
        limitations = []
    if status == "limited" and not limitations:
        errors.append("limitations: a limited packet must explain its limitation")

    authorities = packet.get("authorities")
    if not isinstance(authorities, list):
        errors.append("authorities: must be a list")
        return errors
    if not 1 <= len(authorities) <= 4:
        errors.append("authorities: must contain between 1 and 4 entries")
    if status == "ready" and len(authorities) < requested_count:
        errors.append(
            f"authorities: ready packet needs requested_count={requested_count}, found {len(authorities)}"
        )

    seen_ids: set[str] = set()
    seen_citations: set[tuple[str, ...]] = set()
    ranks: list[int] = []

    for index, authority in enumerate(authorities, start=1):
        prefix = f"authorities[{index - 1}]"
        if not isinstance(authority, dict):
            errors.append(f"{prefix}: must be an object")
            continue

        authority_id = authority.get("id")
        if not nonempty_string(authority_id):
            errors.append(f"{prefix}.id: must be a non-empty string")
        elif authority_id in seen_ids:
            errors.append(f"{prefix}.id: duplicate {authority_id!r}")
        else:
            seen_ids.add(authority_id)

        rank = authority.get("rank")
        if not isinstance(rank, int) or isinstance(rank, bool) or rank < 1:
            errors.append(f"{prefix}.rank: must be a positive integer")
        else:
            ranks.append(rank)

        authority_type = authority.get("type")
        if not isinstance(authority_type, str) or authority_type not in AUTHORITY_TYPES:
            errors.append(f"{prefix}.type: unsupported authority type {authority_type!r}")

        for field in ("citation", "pinpoint", "fit"):
            if not nonempty_string(authority.get(field)):
                errors.append(f"{prefix}.{field}: must be a non-empty string")

        citation = authority.get("citation")
        if nonempty_string(citation):
            key = authority_key(citation, authority_type)
            if key in seen_citations:
                errors.append(f"{prefix}.citation: duplicate citation")
            seen_citations.add(key)

        record_url = authority.get("record_url")
        if record_url and not valid_url(record_url):
            errors.append(f"{prefix}.record_url: must be an http(s) record URL")
        link = authority.get("link")
        declined = isinstance(link, dict) and link.get("kind") == "none" and nonempty_string(link.get("reason"))
        if not valid_url(authority.get("url")) and not (authority.get("url") == "" and declined):
            errors.append(f"{prefix}.url: must be an http(s) source URL")

        authority_limitations = authority.get("limitations", [])
        if not string_list(authority_limitations):
            errors.append(f"{prefix}.limitations: must be a list of non-empty strings")
            authority_limitations = []

        support = authority.get("support")
        if not isinstance(support, dict):
            errors.append(f"{prefix}.support: must be an object")
            support = {}
        mode = support.get("mode")
        if mode not in ("quote", "paraphrase"):
            errors.append(f"{prefix}.support.mode: must be 'quote' or 'paraphrase'")
        if not nonempty_string(support.get("text")):
            errors.append(f"{prefix}.support.text: must be a non-empty string")

        verification = authority.get("verification")
        if not isinstance(verification, dict):
            errors.append(f"{prefix}.verification: must be an object")
            verification = {}
        for field in ("opened", "identity_checked", "support_checked"):
            if not true(verification.get(field)):
                errors.append(f"{prefix}.verification.{field}: must be true")
        if mode == "quote" and not true(verification.get("quote_checked")):
            errors.append(f"{prefix}.verification.quote_checked: must be true for a quote")
        if not valid_date(verification.get("checked_on")):
            errors.append(f"{prefix}.verification.checked_on: must be a valid, non-future ISO date")
        if not nonempty_string(verification.get("basis")):
            errors.append(f"{prefix}.verification.basis: must identify the opened source")

        if authority_type == "case":
            context = authority.get("case_context")
            if not isinstance(context, dict):
                errors.append(f"{prefix}.case_context: required for case authority")
                context = {}
            opinion_part = context.get("opinion_part")
            if not isinstance(opinion_part, str) or opinion_part not in OPINION_PARTS:
                errors.append(f"{prefix}.case_context.opinion_part: invalid value {opinion_part!r}")
            elif opinion_part in NONMAJORITY_PARTS and not authority_limitations:
                errors.append(
                    f"{prefix}.limitations: explain reliance on a nonmajority or uncertain opinion part"
                )
            validity_checked = context.get("current_validity_checked")
            validity_required = context.get("current_validity_required", True)
            if not isinstance(validity_required, bool):
                errors.append(f"{prefix}.case_context.current_validity_required: must be a boolean")
            if not isinstance(validity_checked, bool):
                errors.append(f"{prefix}.case_context.current_validity_checked: must be a boolean")
            elif not validity_checked:
                if not authority_limitations:
                    errors.append(f"{prefix}.limitations: disclose the omitted current-validity check")
                if status == "ready" and validity_required is not False:
                    errors.append(
                        f"{prefix}.case_context.current_validity_checked: must be true for a ready current-law authority"
                    )
            if not nonempty_string(context.get("validity_basis")):
                errors.append(f"{prefix}.case_context.validity_basis: must describe the check")

        if authority_type == "scholarship":
            context = authority.get("scholarship_context")
            if not isinstance(context, dict):
                errors.append(f"{prefix}.scholarship_context: required for scholarship")
                context = {}
            if not true(context.get("authorship_checked")):
                errors.append(f"{prefix}.scholarship_context.authorship_checked: must be true")
            if not true(context.get("bibliography_checked")):
                errors.append(f"{prefix}.scholarship_context.bibliography_checked: must be true")

    if ranks and sorted(ranks) != list(range(1, len(authorities) + 1)):
        errors.append("authorities[*].rank: ranks must be unique and consecutive starting at 1")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", help="JSON packet path, or '-' for stdin")
    parser.add_argument(
        "--require-ready",
        action="store_true",
        help="fail unless the packet declares and satisfies ready status",
    )
    parser.add_argument("--evidence", type=Path, help="per-authority verification and search records (defaults to link-evidence.json beside packet)")
    parser.add_argument("--output", type=Path, help="write the validated delivery packet to a new file")
    args = parser.parse_args()

    try:
        packet = load_packet(args.packet)
        evidence = args.evidence or Path(args.packet).resolve().with_name("link-evidence.json")
        records = json.loads(evidence.read_text(encoding="utf-8")) if args.evidence or evidence.exists() else {}
        if not isinstance(records, dict):
            raise ValueError("link evidence must be an object keyed by authority ID")
        packet = build_packet(packet, records)
    except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        print(f"INVALID\n- {exc}", file=sys.stderr)
        return 1

    errors = validate(packet, args.require_ready)
    if errors:
        print("INVALID", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    if args.output:
        try:
            with args.output.open("x", encoding="utf-8") as out:
                json.dump(packet, out, ensure_ascii=False, indent=2)
                out.write("\n")
        except OSError as exc:
            print(f"INVALID\n- could not create delivery packet: {exc}", file=sys.stderr)
            return 1
    count = len(packet["authorities"])
    label = "READY" if packet.get("status") == "ready" else "LIMITED"
    print(f"{label}: {count} verified authorit{'y' if count == 1 else 'ies'}")
    return 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    raise SystemExit(main())

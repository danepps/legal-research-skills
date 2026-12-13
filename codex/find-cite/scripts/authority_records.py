"""Version 1 authority records for the Find a Cite delivery file."""

import re
import unicodedata

from build_packet import filter_fit
from citation_identity import FIELDS, citation_key, citation_parts, render
from source_links import web_address


KINDS = ("case", "article", "note", "book", "statute", "regulation", "report", "dataset", "archive", "other")
SIGNALS = ("", "See", "See, e.g.,", "See also", "Cf.", "See generally", "Accord")
SIGNAL_FORMS = {s.casefold(): s for s in SIGNALS}
SIGNAL_FORMS.update({"cf": "Cf.", "see, e.g.": "See, e.g.,"})
OPINIONS = ("majority", "per curiam", "plurality", "concurrence", "dissent", "n/a")
REASONS = ("none_returned", "not_web_address", "search_page", "unopened_text", "other_citation",
           "two_addresses", "address_end_unclear", "other_authority", "source_part_unclear")


def plain(text):
    # Fold whitespace before Markdown cleanup. Punctuation and addresses typed
    # by the source remain literal text for the app to escape exactly once.
    return " ".join(text.split())


def packet_opinion(text):
    """Normalize spelling only. Keep the packet's distinction between unanimous and other."""
    value = plain(text).casefold()
    return "per-curiam" if value == "per curiam" else value


def authority_record(raw, delivered, evidence, path):
    verified = evidence.get("verified", {"kind": "other", "citationText": raw["citation"]})
    fields = dict(verified)
    for name in FIELDS:
        if name in fields:
            fields[name] = plain(fields[name])

    kind = delivered["type"]
    if kind == "scholarship":
        kind = verified["kind"] if verified["kind"] in ("article", "note", "book") else "other"

    notes = [plain(s) for s in raw.get("limitations", [])]
    context = raw["case_context"] if kind == "case" else {}
    opinion = plain(context.get("opinion_part", "n/a"))
    part = packet_opinion(opinion)
    if part == "per-curiam":
        part = "per curiam"
    if part not in OPINIONS:
        notes.append(opinion)
        part = "n/a"
    signal = raw.get("signal", "")
    if not isinstance(signal, str):
        raise ValueError(f"{path}.signal: expected text")
    signal = plain(signal)
    canonical = SIGNAL_FORMS.get(signal.casefold(), "")
    if signal and not canonical:
        notes.append(signal)

    link = delivered["link"]
    match = ""
    if link["kind"] == "search":
        # The gate accepted either the exact citation or one of the two
        # bibliographic matches in candidate_matches.
        if citation_key(evidence["search"]["citation"]) != citation_key(render(verified)):
            match = "book" if verified["kind"] == "book" else "journal"

    check = delivered["verification"]
    support = delivered["support"]
    quoted = support["mode"] == "quote"
    partial = context.get("current_validity_required", True) and context.get("current_validity_checked") is False
    result = {
        "rank": delivered["rank"],
        "kind": kind,
        "citation": citation_parts(fields),
        "pin": delivered["pinpoint"] if "quoteReceipt" in evidence else plain(raw["pinpoint"]),
        "support": {"mode": "quotation" if quoted else "paraphrase",
                    "text": support["text"] if quoted else plain(raw["support"]["text"])},
        "fit": filter_fit(plain(raw["fit"]), fields) or "Fit not established.",
        "treatment": plain(context.get("validity_basis", "")),
        "verification": {"level": "partial" if partial else "verified",
                         "basis": plain(raw["verification"]["basis"]),
                         "opened": check["opened"], "quotationChecked": check.get("quote_checked") is True},
        "signal": canonical,
        "opinionPart": part,
        "notes": notes,
        "source": {"address": delivered["url"], "kind": link["kind"], "opened": check["opened"],
                   "match": match, "reason": link["reason"]},
    }
    if delivered["record_url"]:
        result["record"] = {"address": delivered["record_url"]}
    return result


def build_records(raw, delivered, evidence):
    # Pair by position before sorting. The legacy array can arrive out of
    # rank order, and the evidence keys use IDs before Markdown cleanup.
    pairs = zip(raw["authorities"], delivered["authorities"])
    authorities = []
    for original, final in sorted(pairs, key=lambda pair: pair[1]["rank"]):
        path = f"records.authorities[{len(authorities)}]"
        authorities.append(authority_record(original, final, evidence.get(original["id"], {}), path))
    return {
        "proposition": plain(raw["proposition"]),
        "breadth": delivered.get("breadth", "leading"),
        "limits": [plain(s) for s in raw.get("limitations", [])],
        "gaps": [],
        "authorities": authorities,
    }


def has_content(text):
    return any(not c.isspace() and unicodedata.category(c) not in ("Cc", "Cf") for c in text)


def require(condition, path, message):
    if not condition:
        raise ValueError(f"{path}: {message}")


def field(obj, name, path, expected, allowed=None):
    value = obj.get(name)
    path = f"{path}.{name}"
    require(type(value) is expected, path, f"expected {expected.__name__}")
    if expected is str:
        require(not re.search(r"[\ud800-\udfff]", value), path, "invalid Unicode")
    if allowed is not None:
        require(value in allowed, path, f"unsupported value {value!r}")
    return value


def texts(obj, name, path):
    for i, text in enumerate(field(obj, name, path, list)):
        require(isinstance(text, str) and has_content(text) and not re.search(r"[\ud800-\udfff]", text),
                f"{path}.{name}[{i}]", "expected nonempty text")


def address(obj, path):
    value = field(obj, "address", path, str)
    if value:
        require(web_address(value)[0] == value and not re.search(r"%(?![0-9a-fA-F]{2})", value),
                path + ".address", "invalid web address")
    return value


def validate_records(delivery):
    """Check the generated fields before opening the exclusive output file."""
    require(type(delivery.get("recordsVersion")) is int and delivery["recordsVersion"] == 1,
            "recordsVersion", "expected version 1")
    records = delivery.get("records")
    require(isinstance(records, dict), "records", "expected object")
    require(has_content(field(records, "proposition", "records", str)), "records.proposition", "empty")
    if "authorityTypeBasis" in records:
        field(records, "authorityTypeBasis", "records", str)
    if "breadth" in records:
        field(records, "breadth", "records", str, ("leading", "across"))
    if "counts" in records:
        for name, count in field(records, "counts", "records", dict).items():
            require(isinstance(name, str) and has_content(name), "records.counts", "empty count name")
            require(type(count) is int and count >= 0, f"records.counts.{name}", "expected nonnegative integer")
    for name in ("limits", "gaps"):
        texts(records, name, "records")
    entries = field(records, "authorities", "records", list)
    require(len(entries) == len(delivery["authorities"]), "records.authorities", "expected one per authority")
    for i, entry in enumerate(entries):
        path = f"records.authorities[{i}]"
        require(isinstance(entry, dict), path, "expected object")
        require(field(entry, "rank", path, int) == i + 1, path + ".rank", "expected consecutive ranks from 1")
        field(entry, "kind", path, str, KINDS)
        parts = field(entry, "citation", path, list)
        for j, part in enumerate(parts):
            part_path = f"{path}.citation[{j}]"
            require(isinstance(part, dict), part_path, "expected object")
            field(part, "text", part_path, str)
            field(part, "italic", part_path, bool)
        require(any(has_content(p["text"]) for p in parts), path + ".citation", "empty")
        for name in ("pin", "fit", "treatment"):
            field(entry, name, path, str)
        support = field(entry, "support", path, dict)
        mode = field(support, "mode", path + ".support", str, ("quotation", "paraphrase"))
        text = field(support, "text", path + ".support", str)
        require(mode != "quotation" or has_content(text), path + ".support.text", "empty quotation")
        check = field(entry, "verification", path, dict)
        field(check, "level", path + ".verification", str, ("verified", "partial"))
        field(check, "basis", path + ".verification", str)
        for name in ("opened", "quotationChecked"):
            field(check, name, path + ".verification", bool)
        field(entry, "signal", path, str, SIGNALS)
        field(entry, "opinionPart", path, str, OPINIONS)
        texts(entry, "notes", path)
        source = field(entry, "source", path, dict)
        if "record" in entry:
            address(field(entry, "record", path, dict), path + ".record")
        path += ".source"
        url = address(source, path)
        kind = field(source, "kind", path, str, ("text", "record", "doi", "search", "none"))
        require((kind == "none") == (not url), path + ".address", "inconsistent with source.kind")
        field(source, "opened", path, bool)
        field(source, "match", path, str, ("", "book", "journal") if kind == "search" else ("",))
        field(source, "reason", path, str, ("",) if url else REASONS)

"""Review an opening brief on its own terms, optionally against the order under review."""

import argparse
from collections import Counter, defaultdict
from html import escape
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brief_review import (anchor_list, array, coverage, encoded, fields, literal, prose,
                          publish, read, require, sha, snapshot, verify, write_new)
from utf8_stdio import use_utf8


ROLES = {"opening": "Opening brief", "order": "Order under review"}
KINDS = ("threshold", "preservation", "standard", "record", "merits", "alternative", "prejudice", "remedy")
PRIORITIES = ("high", "medium", "low")
STATUSES = {"gap": "Gap", "tension": "Tension", "check": "Verify",
            "unassessed": "Not assessed", "covered": "Addressed"}


def evidence(item, blocks, allowed):
    return {role: anchor_list(item.get(role, []), role, blocks, allowed, required=role == "opening")
            for role in ROLES}


def identify(item, prefix, existing):
    key = prose(item["id"])
    require(re.fullmatch(prefix + r"[1-9][0-9]*", key) and key not in existing,
            f"Expected a unique {prefix} ID followed by a positive integer.")
    return key


def distinct(value, seen, field):
    token = " ".join(prose(value).casefold().split())
    require(token not in seen, f"Repeated {field}. Consolidate duplicates.")
    seen.add(token)


def build_map(packet, inventory):
    fields(inventory, ["packet", "scope", "routes"])
    require(inventory["packet"] == packet["packet"], "Inventory belongs to another packet.")
    blocks = {role: {p["id"]: p for p in items} for role, items in packet["passages"].items()}
    fields(inventory["scope"], blocks.keys())
    allowed, documents = {}, []
    for role, passages in blocks.items():
        allowed[role], skips = coverage(role, passages, inventory["scope"][role])
        info = packet["sources"][role]
        documents.append(dict(role=role, sha256=info["sha256"], total=len(passages), reviewed=len(allowed[role]),
                              partial=info["partial"] or bool(skips), limitations=info["limitations"], skips=skips))

    routes, theories = {}, set()
    for route in array(inventory["routes"]):
        fields(route, ["id", "theory", "relief", "opening"], ["order"])
        key = identify(route, "A", routes)
        distinct(route["theory"], theories, "argument")
        prose(route["relief"])
        routes[key] = dict(route, **evidence(route, blocks, allowed))
    require(routes, "No argument identified. Do not issue an empty assessment.")
    index = dict(index=sha(encoded(inventory)), packet=packet["packet"], documents=documents,
                 routes=list(routes.values()))
    return index, blocks, allowed


def validate_screens(screens, route_ids, links):
    """Every issue on every argument needs a finding or an explicit scope note."""
    fields(screens, route_ids)
    for route in route_ids:
        fields(screens[route], KINDS)
        require(any((route, kind) in links for kind in KINDS), f"No finding assesses {route}.")
        for kind in KINDS:
            item = screens[route][kind]
            expected = links.get((route, kind))
            if expected:
                require(type(item) is list and all(type(entry) is str for entry in item)
                        and sorted(item) == sorted(expected), f"Check finding references for {route} {kind}.")
            else:
                prose(item)


def distinct_passages(item, blocks):
    """A quote nested inside a second quote is still a single piece of evidence."""
    spans = []
    for role in ROLES:
        for ref in item[role]:
            start = blocks[role][ref["at"]]["text"].index(ref["text"])
            end = start + len(ref["text"])
            for prev_role, at, left, right in spans:
                if (role, ref["at"]) != (prev_role, at) or start >= right or end <= left:
                    return True
            spans.append((role, ref["at"], start, end))
    return False


def assess(index, blocks, allowed, review):
    fields(review, ["index", "findings", "screens"])
    require(review["index"] == index["index"], "Assessment belongs to a different argument map.")
    routes = {r["id"] for r in index["routes"]}
    partial = {d["role"] for d in index["documents"] if d["partial"]}
    links, questions, findings = defaultdict(list), set(), {}
    for item in array(review["findings"]):
        fields(item, ["id", "routes", "kind", "priority", "status", "question", "assessment",
                      "action", "opening"], ["order"])
        key = identify(item, "F", findings)
        owners = array(item["routes"])
        require(owners and all(type(r) is str and r in routes for r in owners) and len(set(owners)) == len(owners),
                f"Missing, unknown or duplicate argument on {key}.")
        kind, status = item["kind"], prose(item["status"])
        require(kind in KINDS and item["priority"] in PRIORITIES and status in STATUSES,
                f"Check category, status and priority for {key}.")
        distinct(item["question"], questions, "question")
        prose(item["assessment"])
        prose(item["action"])
        row = dict(item, **evidence(item, blocks, allowed))
        if status == "gap":
            require("opening" not in partial, f"Opening coverage is incomplete. Use unassessed for {key}.")
        if status == "tension":
            require(distinct_passages(row, blocks), f"Supply two distinct passages for {key}.")
        findings[key] = row
        for route in owners:
            links[route, kind].append(key)

    validate_screens(review["screens"], routes, links)
    if "order" in blocks and "order" not in partial:
        require(any(item["order"] for item in [*index["routes"], *findings.values()]),
                "The supplied order has no supporting excerpt. Check the scope or assignment.")
    # Keep related questions together in the reviewer's order within a priority.
    ordered = sorted(findings.values(), key=lambda r: (r["status"] == "covered",
                     PRIORITIES.index(r["priority"])))
    limited = bool(partial) or any(f["status"] == "unassessed" for f in ordered)
    return dict(version=1, packet=index["packet"], limited=limited, documents=index["documents"],
                routes=index["routes"], findings=ordered)


def plain(value):
    """Let prose wrap normally without interpreting embedded HTML or Markdown."""
    return re.sub(r"([\\`*_{}\[\]|~!#])", r"\\\1", escape(value, quote=False))


def markdown(result):
    lines = ["# Argument review", "",
             "These questions test the draft before opposing briefing. They are hypothetical. "
             "The law and underlying record have not been independently checked.", ""]
    if result["limited"]:
        lines += ["**Limited review.** See scope and omissions below.", ""]
    if len(result["documents"]) == 1:
        lines += ["Only the opening brief was supplied. No separate order was checked.", ""]

    def show_evidence(item):
        for role, label in ROLES.items():
            for ref in item[role]:
                lines.append(f"- **{label}** · {ref['location']} ({ref['at']}) · " + literal(ref["text"]))
        lines.append("")

    lines += ["## Arguments and requested relief", ""]
    for route in result["routes"]:
        lines += ["### " + route["id"], "", plain(route["theory"]), "",
                  "**Relief** " + plain(route["relief"]), ""]
        show_evidence(route)
    lines += ["## Questions for counsel", ""]
    for f in result["findings"]:
        lines += [f"### {f['id']} · {STATUSES[f['status']]} · {f['priority']} priority · {f['kind']}",
                  "", "**Arguments** " + ", ".join(f["routes"]), "", plain(f["question"]), ""]
        show_evidence(f)
        lines += ["**Assessment** " + plain(f["assessment"]), "", "**Suggested action** " + plain(f["action"]), ""]
    lines += ["## Review scope", ""]
    for doc in result["documents"]:
        lines += [f"**{ROLES[doc['role']]}** · {doc['reviewed']} of {doc['total']} extracted blocks reviewed", ""]
        lines += ["- " + literal(note) for note in doc["limitations"] + doc["skips"]]
        lines += ["", "Snapshot SHA-256 " + literal(doc["sha256"]), ""]
    return "\n".join(lines).encode("utf-8")


def run(action, folder):
    packet, _ = snapshot(folder, action == "prepare", ROLES, ["opening"], "packet.json")
    if action == "prepare":
        return dict(packet=packet["packet"], sources=list(packet["sources"]))
    index, blocks, allowed = build_map(packet, read(folder, "inventory.json"))
    if action == "index":
        write_new(folder, {"map.json": encoded(index)})
        return dict(index=index["index"], routes=len(index["routes"]))
    require(encoded(index) == encoded(read(folder, "map.json")), "Argument map changed. Start a fresh run.")
    review = read(folder, "review.json")
    result = assess(index, blocks, allowed, review)
    request = dict(review=sha(encoded([index["index"], review["screens"], result])),
                   recheck=[r["id"] for r in result["findings"]], limited=result["limited"],
                   counts=dict(Counter(r["status"] for r in result["findings"])))
    if action == "check":
        return request
    verify(request, read(folder, "verification.json"))
    from argument_html import render
    publish(folder, action, result, markdown, render)
    return request


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "index", "check", "render", "validate"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.action, args.folder)))
    except (OSError, TypeError, KeyError, UnicodeError, json.JSONDecodeError, RecursionError):
        cli.error("Check private inputs, structure and permissions.")
    except ValueError as error:
        cli.error(str(error))


if __name__ == "__main__":
    use_utf8()
    main()

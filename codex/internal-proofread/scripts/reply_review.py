"""Check a reply review against the supplied briefs. Never writes to a brief."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brief_review import (anchor_list, array, coverage, encoded, fields, literal, prose,
                          publish, read, require, sha, snapshot, verify, write_new)
from utf8_stdio import use_utf8


ROLES = ("response", "reply", "opening")
LABELS = dict(response="Opposing brief", reply="Draft reply", opening="Opening brief")
PRIORITIES = ("high", "medium", "low")
KINDS = ("threshold", "preservation", "standard", "merits", "record", "prejudice", "remedy", "other")
STATUSES = {"missing": "No answer located", "partial": "Partly answered", "unclear": "Unclear",
            "conceded": "Express concession", "unassessed": "Not assessed", "answered": "Answered"}


def sources(folder, preparing=False):
    return snapshot(folder, preparing, ROLES, ROLES[:2], "response.json", first_role="response")


def build_index(first, docs, inventory):
    fields(inventory, ["packet", "issues", "other"])
    require(inventory["packet"] == first["packet"], "Inventory belongs to another packet.")
    blocks = {p["id"]: p for p in docs["response"]}
    points, issues, matched = set(), {}, set()
    for number, item in enumerate(array(inventory["issues"]), 1):
        fields(item, ["id", "point", "kind", "priority", "response"])
        key = item["id"]
        require(re.fullmatch(r"I[1-9][0-9]*", key) and key not in issues,
                f"Bad or duplicate issue ID at item {number}.")
        require(item["priority"] in PRIORITIES and item["kind"] in KINDS, f"Check kind and priority on {key}.")
        point = " ".join(prose(item["point"]).casefold().split())
        require(point not in points, f"Duplicate point on {key}. Consolidate repeated mentions.")
        points.add(point)
        refs = anchor_list(item["response"], "response", {"response": blocks}, {"response": blocks}, True)
        matched.update(x["at"] for x in refs)
        issues[key] = dict(item, response=refs)
    require(issues, "No opposing points. Do not issue an empty review.")
    reviewed, skips = coverage("response", blocks, inventory["other"], matched)
    return dict(index=sha(encoded(inventory)), packet=first["packet"], issues=list(issues.values()),
                response_skips=skips, response_reviewed=len(reviewed), sources=first["sources"],
                passages={role: entries for role, entries in docs.items() if role != "response"})


def assess(index, review):
    fields(review, ["index", "scope", "answers", "flags"])
    require(review["index"] == index["index"], "Review belongs to a different inventory.")
    docs = {role: {p["id"]: p for p in rows} for role, rows in index["passages"].items()}
    fields(review["scope"], docs.keys())
    documents, allowed = [], {}
    for role in ROLES:
        if role not in index["sources"]:
            continue
        info = index["sources"][role]
        if role == "response":
            skips = index["response_skips"]
            # The inventory's ranges were already validated against the source.
            count = index["response_reviewed"]
        else:
            allowed[role], skips = coverage(role, docs[role], review["scope"][role])
            count = len(allowed[role])
        documents.append(dict(role=role, sha256=info["sha256"], total=info["total"], reviewed=count,
                              partial=info["partial"] or bool(skips), limitations=info["limitations"], skips=skips))

    issues = {x["id"]: x for x in index["issues"]}
    answers = {}
    for row in array(review["answers"]):
        fields(row, ["id", "status", "reply", "assessment", "action"], ["opening"])
        key, status = row["id"], row["status"]
        require(key in issues and key not in answers, "Unknown or repeated issue in answers.")
        require(status in STATUSES, f"Unknown status for {key}.")
        reply = anchor_list(row["reply"], "reply", docs, allowed, status not in {"missing", "unassessed"})
        opening = anchor_list(row.get("opening", []), "opening", docs, allowed)
        if status == "missing":
            require(not reply, f"{key} cites a reply passage. Use partial or unclear if it attempts an answer.")
            require(not documents[1]["partial"], f"{key} needs unassessed while reply coverage is incomplete.")
        answers[key] = dict(issues[key], status=status, reply=reply, opening=opening,
                            assessment=prose(row["assessment"]), action=prose(row["action"]))
    require(issues.keys() == answers.keys(), "Unanswered inventory IDs " + ", ".join(issues.keys() - answers.keys()))

    flags = {}
    for item in array(review["flags"]):
        fields(item, ["id", "concern", "action", "reply"], ["opening"])
        key = item["id"]
        require(re.fullmatch(r"F[1-9][0-9]*", key) and key not in flags, "Invalid or duplicate flag ID.")
        flags[key] = dict(id=key, concern=prose(item["concern"]), action=prose(item["action"]),
                          reply=anchor_list(item["reply"], "reply", docs, allowed, True),
                          opening=anchor_list(item.get("opening", []), "opening", docs, allowed))
    ordered = sorted(answers.values(), key=lambda r: (r["status"] == "answered",
                     PRIORITIES.index(r["priority"]), list(STATUSES).index(r["status"]), int(r["id"][1:])))
    limited = any(d["partial"] for d in documents) or any(r["status"] == "unassessed" for r in ordered)
    return dict(version=1, packet=index["packet"], limited=limited, documents=documents,
                issues=ordered, flags=list(flags.values()))


def challenge(result):
    needed = [r["id"] for r in result["issues"] if r["status"] != "answered" or r["priority"] == "high"]
    return dict(review=sha(encoded(result)), recheck=needed + [r["id"] for r in result["flags"]],
                counts=dict(Counter(r["status"] for r in result["issues"])), limited=result["limited"])


def markdown(result):
    lines = ["# Reply review", ""]
    if result["limited"]:
        lines += ["**Limited review.** See the coverage notes before relying on any gap.", ""]
    counts = challenge(result)["counts"]
    lines += [" · ".join(f"{counts[k]} {v.lower()}" for k, v in STATUSES.items() if k in counts), "",
              "A missing answer is a drafting observation. It establishes neither waiver nor agreement. "
              "Counsel decides whether to respond. Sources and record citations were not independently checked.", ""]
    if len(result["documents"]) == 2:
        lines += ["No opening brief supplied. Changes from the opening could not be checked.", ""]

    def evidence(row):
        for role in ROLES:
            for anchor in row.get(role, []):
                lines.extend([f"- **{LABELS[role]}** · {anchor['location']} ({anchor['at']}) · "
                              + literal(anchor["text"])])

    for row in result["issues"]:
        lines += [f"## {row['id']} · {STATUSES[row['status']]} · {row['priority']} priority · {row['kind']}",
                  "", "**Opposing point** " + literal(row["point"]), ""]
        evidence(row)
        lines += ["", "**Assessment** " + literal(row["assessment"]), "",
                  "**Suggested action** " + literal(row["action"]), ""]
    for row in result["flags"]:
        lines += [f"## {row['id']} · Other issue in the reply", "", literal(row["concern"]), ""]
        evidence(row)
        lines += ["", "**Suggested action** " + literal(row["action"]), ""]
    lines += ["## Review scope", ""]
    for d in result["documents"]:
        lines += [f"**{LABELS[d['role']]}** · {d['reviewed']} of {d['total']} extracted blocks reviewed", ""]
        lines += ["- " + literal(note) for note in d["limitations"] + d["skips"]]
        lines += ["", "Snapshot SHA-256 " + literal(d["sha256"]), ""]
    return "\n".join(lines).encode("utf-8")


def run(action, folder):
    first, docs = sources(folder, action == "prepare")
    if action == "prepare":
        return dict(packet=first["packet"], sources=list(first["sources"]))
    inventory = read(folder, "inventory.json")
    index = build_index(first, docs, inventory)
    if action == "index":
        write_new(folder, {"comparison.json": encoded(index)})
        return dict(index=index["index"], issues=len(index["issues"]))
    require(encoded(index) == encoded(read(folder, "comparison.json")), "Comparison changed. Start a fresh run.")
    result = assess(index, read(folder, "review.json"))
    request = challenge(result)
    if action == "check":
        return request
    verify(request, read(folder, "verification.json"))
    from reply_html import render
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
        cli.error("Check the private run folder, input structure and permissions.")
    except ValueError as error:
        cli.error(str(error))


if __name__ == "__main__":
    use_utf8()
    main()

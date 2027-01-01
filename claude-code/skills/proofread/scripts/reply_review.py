"""Check a reply review against the supplied briefs. Never writes to a brief."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reply_passages
from utf8_stdio import use_utf8


ROLES = ("response", "reply", "opening")
LABELS = dict(response="Opposing brief", reply="Draft reply", opening="Opening brief")
PRIORITIES = ("high", "medium", "low")
KINDS = ("threshold", "preservation", "standard", "merits", "record", "prejudice", "remedy", "other")
STATUSES = {"missing": "No answer located", "partial": "Partly answered", "unclear": "Unclear",
            "conceded": "Express concession", "unassessed": "Not assessed", "answered": "Answered"}
UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(value, required, optional=()):
    require(type(value) is dict and set(required) <= value.keys() <= set(required).union(optional),
            "Check required fields and remove unknown keys.")


def prose(value):
    require(type(value) is str and value.strip() and not UNSAFE.search(value),
            "Use nonempty single-line text without hidden controls.")
    return value


def array(value):
    require(type(value) is list, "Expected a list.")
    return value


def unique_fields(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "Duplicate JSON keys.")
    return data


def read(folder, name):
    return json.loads((folder / name).read_bytes().decode("utf-8-sig"), object_pairs_hook=unique_fields)


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_new(folder, files):
    require(not any((folder / key).exists() for key in files), "Output already exists. Use a fresh run.")
    for name, data in files.items():
        with (folder / name).open("xb") as f:
            f.write(data)


def sources(folder, preparing=False):
    paths = read(folder, "inputs.json")
    fields(paths, ROLES[:2], ["opening", "excerpted"])
    excerpts = array(paths.get("excerpted", []))
    require(all(role in ROLES and role in paths for role in excerpts)
            and len(set(excerpts)) == len(excerpts), "Check roles in excerpted.")
    inputs = sha(encoded(paths))
    if not preparing:
        saved = read(folder, "response.json")
        require(saved["inputs"] == inputs, "Inputs changed. Start a fresh run.")
    snapshots, docs, meta, visible = {}, {}, {}, set()
    for role in ROLES:
        if role not in paths:
            continue
        path = Path(prose(paths[role]))
        require(path.is_absolute() and path.is_file(), f"Supply an absolute {role} file path.")
        suffix = path.suffix.lower()
        data = path.read_bytes() if preparing else (folder / (role + ".snapshot")).read_bytes()
        if not preparing:
            require(data == path.read_bytes(), f"The {role} or its snapshot changed. Start a fresh run.")
        fingerprint = sha(data)
        require(all(item["sha256"] != fingerprint for item in meta.values()),
                "The same document was supplied for different roles. Check the inputs.")
        view = reply_passages.extract(data, suffix)
        docs[role] = view["passages"]
        normalized = " ".join(entry["text"] for entry in docs[role])
        require(normalized not in visible, "Two briefs have identical extracted text. Check the inputs.")
        visible.add(normalized)
        meta[role] = dict(suffix=suffix, sha256=fingerprint, view=sha(encoded(view)),
                          total=len(docs[role]), partial=view["partial"], limitations=view["limitations"])
        if role in excerpts:
            meta[role].update(excerpted=True, partial=True)
            meta[role]["limitations"].append("Only an excerpt was supplied. Other material is outside this review.")
        if preparing:
            snapshots[role + ".snapshot"] = data
    # Only the opposing text is needed to build the inventory. Bind the entire
    # comparison, including the optional opening and extraction, from the outset.
    first = dict(version=1, inputs=inputs, packet=sha(encoded(meta)), sources=meta, passages=docs["response"])
    if preparing:
        write_new(folder, {**snapshots, "response.json": encoded(first)})
    else:
        require(encoded(saved) == encoded(first), "Source snapshot or extraction changed. Start again.")
    return first, docs


def anchor_list(rows, role, documents, allowed, required=False):
    refs = []
    for item in array(rows):
        fields(item, ["at", "text"])
        at, text = item["at"], prose(item["text"])
        require(at in allowed.get(role, ()), f"Unknown or unreviewed {role} passage.")
        require(any(c.isalnum() for c in text) and text == text.strip(),
                f"Use a substantive {role} excerpt without surrounding spaces.")
        source = documents[role][at]
        full = source["text"]
        start = full.find(text)
        require(start >= 0 and full.find(text, start + 1) < 0,
                f"Absent or ambiguous {role} excerpt. Use a unique exact passage.")
        end = start + len(text)
        require(not (start and full[start-1].isalnum() and text[0].isalnum())
                and not (end < len(full) and full[end].isalnum() and text[-1].isalnum()),
                f"Truncated word in {role} excerpt.")
        ref = dict(at=at, location=source["location"], text=text)
        require(ref not in refs, f"Duplicate {role} anchor.")
        refs.append(ref)
    require(refs or not required, f"Supply exact evidence from the {role}.")
    return refs


def coverage(role, passages, ranges, anchored=()):
    # "context" means it was read and classified. "skip" means no review.
    ids = list(passages)
    position = {key: i for i, key in enumerate(ids)}
    seen, omitted, skips = set(anchored), set(), []
    for region in array(ranges):
        fields(region, ["from", "through", "status"], ["reason"])
        begin, end, status = region["from"], region["through"], region["status"]
        require(begin in position and end in position, f"Unknown {role} range.")
        group = ids[position[begin]:position[end]+1]
        require(group and seen.isdisjoint(group), f"Reversed or overlapping {role} range.")
        seen.update(group)
        require(status in ("skip", "context" if role == "response" else "read"),
                f"Invalid {role} coverage status.")
        if status != "read":
            reason = prose(region.get("reason"))
        if status == "skip":
            omitted.update(group)
            label = begin if begin == end else f"{begin}–{end}"
            skips.append(label + " · " + reason)
    missing = [at for at in ids if at not in seen]
    require(not missing, f"Unaccounted {role} passages " + ", ".join(missing[:12]))
    return seen - omitted, skips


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


def verify(request, audit):
    fields(audit, ["review", "checks"])
    require(audit["review"] == request["review"], "Review changed. Recheck the new findings.")
    pending = set(request["recheck"])
    reasons = set()
    for row in array(audit["checks"]):
        fields(row, ["id", "finding"])
        require(row["id"] in pending, "Unexpected or repeated second-pass ID.")
        pending.remove(row["id"])
        reason = " ".join(prose(row["finding"]).casefold().split())
        require(reason not in reasons, "Give an individual reason for each second-pass judgment.")
        reasons.add(reason)
    require(not pending, "Second pass still required for " + ", ".join(sorted(pending)))


def literal(text):
    fence = "`" * (1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    return f"{fence} {text} {fence}"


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
    files = {"result.json": encoded(result), "report.md": markdown(result), "review.html": render(result)}
    if action == "render":
        write_new(folder, files)
    else:
        require(all((folder / name).read_bytes() == data for name, data in files.items()),
                "A saved result has changed. Do not use this copy.")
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

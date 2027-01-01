"""Shared source snapshots, passage evidence and audit checks for brief reviews."""

import hashlib
import json
from pathlib import Path
import re

import reply_passages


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


def snapshot(folder, preparing, roles, required, filename, first_role=None):
    """Bind every document, exposing only first_role when a blind inventory is needed."""
    paths = read(folder, "inputs.json")
    fields(paths, required, [*roles, "excerpted"])
    excerpts = array(paths.get("excerpted", []))
    require(all(type(role) is str and role in roles and role in paths for role in excerpts)
            and len(set(excerpts)) == len(excerpts), "Check roles in excerpted.")
    inputs = sha(encoded(paths))
    if not preparing:
        saved = read(folder, filename)
        require(saved["inputs"] == inputs, "Inputs changed. Start a fresh run.")
    snapshots, docs, meta, visible = {}, {}, {}, set()
    for role in roles:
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
    visible_passages = docs[first_role] if first_role else docs
    first = dict(version=1, inputs=inputs, packet=sha(encoded(meta)), sources=meta, passages=visible_passages)
    if preparing:
        write_new(folder, {**snapshots, filename: encoded(first)})
    else:
        require(encoded(saved) == encoded(first), "Source snapshot or extraction changed. Start again.")
    return first, docs


def anchor_list(rows, role, documents, allowed, required=False):
    refs = []
    for item in array(rows):
        fields(item, ["at", "text"])
        at, text = item["at"], prose(item["text"])
        require(isinstance(at, str) and at in allowed.get(role, ()), f"Unknown or unreviewed {role} passage.")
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
        require(isinstance(begin, str) and isinstance(end, str) and begin in position and end in position, f"Unknown {role} range.")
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


def verify(request, audit):
    fields(audit, ["review", "checks"])
    require(audit["review"] == request["review"], "Review changed. Recheck the new findings.")
    pending = set(request["recheck"])
    reasons = set()
    for row in array(audit["checks"]):
        fields(row, ["id", "finding"])
        require(type(row["id"]) is str and row["id"] in pending, "Unexpected or repeated second-pass ID.")
        pending.remove(row["id"])
        reason = " ".join(prose(row["finding"]).casefold().split())
        require(reason not in reasons, "Give an individual reason for each second-pass judgment.")
        reasons.add(reason)
    require(not pending, "Second pass still required for " + ", ".join(sorted(pending)))


def literal(text):
    fence = "`" * (1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    return f"{fence} {text} {fence}"


def publish(folder, action, result, markdown, render):
    files = {"result.json": encoded(result), "report.md": markdown(result), "review.html": render(result)}
    if action == "render":
        write_new(folder, files)
    else:
        require(action == "validate", "Unknown action.")
        require(all((folder / name).read_bytes() == data for name, data in files.items()),
                "A saved result has changed. Do not use this copy.")

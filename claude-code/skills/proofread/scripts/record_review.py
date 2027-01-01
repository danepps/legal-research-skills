"""Bind factual assertions to the selected record volumes and the approved page map."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brief_review import (anchor_list, array, coverage, encoded, fields, prose, publish, read,
                          require, sha, verify, write_new)
from utf8_stdio import use_utf8
from xref_review import LABEL, document_scope, manual_call, physical, plain, prepare
from xref_scan import expand_pages
import xref_html


STATUS = {"contradicted": "Contradicted", "qualified": "Needs qualification", "unsupported": "Not supported here",
          "unverified": "Not verified", "supported": "Supported"}
KINDS = {"cited": "Cited assertion", "uncited": "Uncited assertion"}
TYPES = ("allegation", "testimony", "finding", "stipulation", "argument", "exhibit", "order", "other")


def setup(folder, creating):
    # Require named volumes and an explicit per-volume mapping before reading their files.
    inputs, volumes = read(folder, "inputs.json"), read(folder, "volumes.json")
    fields(volumes, set(inputs) - {"draft", "excerpted"})
    require(volumes, "Select record volumes and their page labels for a record review.")
    names = set()
    for key, volume in volumes.items():
        fields(volume, ["label", "ranges"])
        label = prose(volume["label"]).strip().casefold()
        require(label not in names, "Use distinct record labels.")
        names.add(label)
        for segment in array(volume["ranges"]):
            fields(segment, ["first", "last", "pdf"])
            require(all(type(n) is int and n > 0 for n in segment.values())
                    and segment["first"] <= segment["last"], "Check the approved numbering ranges.")
    if not creating:
        saved = read(folder, "record.json")
        require(saved["map"] == sha(encoded(volumes)), "Record map changed. Start again.")
    sources, docs, scan = prepare(folder, creating)
    maps = {}
    for key, volume in volumes.items():
        positions = {physical(row["id"]) for row in docs[key]} - {None}
        mapping, used = {}, set()
        for segment in volume["ranges"]:
            first, last, pdf = (segment[k] for k in ("first", "last", "pdf"))
            require(last - first < len(positions), "The range exceeds the extracted PDF.")
            for n in range(first, last + 1):
                pos = pdf + n - first
                require(pos in positions and n not in mapping and pos not in used,
                        "Missing PDF page or overlapping approved page ranges.")
                require(scan["printed"][key].get(str(n)) == pos,
                        "The map disagrees with a visible printed label or the label is ambiguous. "
                        "Verify the volume and omit unconfirmed ranges.")
                mapping[n] = pos
                used.add(pos)
        maps[key] = mapping
    candidates = [row for row in scan["candidates"] if row["kind"] == "appendix"]
    state = dict(packet=sha(encoded([scan["packet"], volumes])), map=sha(encoded(volumes)), candidates=candidates)
    if creating:
        write_new(folder, {"record.json": encoded(state)})
    else:
        require(encoded(state) == encoded(saved), "Record packet changed. Start again.")
    return sources, docs, volumes, maps, state


def excerpts(rows, blocks, allowed, volumes, labels, seen):
    result, locations = [], set()
    for entry in array(rows):
        fields(entry, ["doc", "at", "text", "type", "speaker"])
        doc = prose(entry["doc"])
        require(doc in volumes and entry["type"] in TYPES, "Identify the record volume and character of the proof.")
        speaker = prose(entry["speaker"])
        ref = anchor_list([dict(at=entry["at"], text=entry["text"])], doc, blocks, allowed, True)[0]
        position = physical(ref["at"])
        require(position in labels[doc], "No agreed label for the evidence page.")
        printed = labels[doc][position]
        identity = (doc, ref["at"], ref["text"])
        require(identity not in seen, "Duplicate passage in a single claim.")
        seen.add(identity)
        require(not LABEL.fullmatch(blocks[doc][ref["at"]]["text"])
                and any(c.isalpha() for c in ref["text"]) and not re.fullmatch(
            r"(?:J\.?\s*A\.?|App\.?|Page|A)?\s*[-–]?\s*\d+", ref["text"], re.I),
            "A page label alone is not evidence.")
        locations.add((doc, printed))
        loc = f"{volumes[doc]['label']} {printed} · {ref['location']} · {entry['type']} · {speaker}"
        result.append(dict(ref, location=loc, doc=doc, page=printed, type=entry["type"], speaker=speaker))
    return result, locations


def cited_pages(row, candidates, blocks, allowed, maps, used):
    pages, linked, unknown, spans = set(), [], False, set()
    for pin in array(row["pins"]):
        if "id" in pin:
            fields(pin, ["id", "doc"])
            key = prose(pin["id"])
            require(key in candidates, "Unknown record citation.")
            used.add(key)
            source = candidates[key]
        else:
            fields(pin, ["call", "doc", "pin"])
            source = manual_call(pin["call"], blocks["draft"], locator=True)
            text = prose(pin["pin"])
            require(text in source["text"] and re.findall(r"\d+", text) == re.findall(r"\d+", source["text"])
                    and re.search(r"(?<!\w)" + re.escape(text) + r"(?!\w)", source["text"]),
                    "Manual page pin must match the full locator.")
            source["pages"] = expand_pages(text)
        require(source["at"] in allowed["draft"], "The citation is outside the read passages.")
        span = (source["at"], source["start"], source["end"])
        require(span not in spans, "Duplicate citation in a single claim.")
        spans.add(span)
        doc = pin["doc"]
        require(doc is None or (isinstance(doc, str) and doc in maps), "Unknown volume.")
        linked.append(dict(doc=doc, at=source["at"], text=source["text"]))
        if not source["pages"] or doc is None or any(p not in maps[doc] for p in source["pages"]):
            unknown = True
        else:
            pages.update((doc, p) for p in source["pages"])
    return pages, linked, unknown


def assess(prepared, review):
    sources, docs, volumes, maps, state = prepared
    fields(review, ["packet", "documents", "claims", "context", "dismissed"])
    require(review["packet"] == state["packet"], "Assessment belongs to another record packet.")
    blocks = {key: {p["id"]: p for p in rows} for key, rows in docs.items()}
    documents, allowed = document_scope(sources, blocks, review["documents"])
    labels, complete = {}, set()
    for key, volume in volumes.items():
        require(documents[key]["role"] == "appendix" and documents[key]["label"] == volume["label"],
                "Record role or label changed.")
        labels[key] = {v: k for k, v in maps[key].items()}
        skipped = {physical(at) for at in blocks[key] if at not in allowed[key]}
        complete.update((key, page) for page, pos in maps[key].items() if pos not in skipped)
    candidates = {r["id"]: r for r in state["candidates"]}
    citations = defaultdict(list)
    for ref in candidates.values():
        citations[ref["at"]].append((ref["start"], ref["end"]))
    for row in array(review["dismissed"]):
        fields(row, ["id", "reason"])
        require(prose(row["id"]) in candidates, "Unknown or repeated dismissal.")
        candidates.pop(row["id"])
        prose(row["reason"])
    findings, used, claimed, spans = {}, set(), set(), set()
    for row in array(review["claims"]):
        fields(row, ["id", "assertion", "pins", "status", "evidence", "context", "assessment", "action"])
        key, status = prose(row["id"]), prose(row["status"])
        require(re.fullmatch(r"R[1-9][0-9]*", key) and key not in findings and status in STATUS,
                "Use a unique R ID and a valid support assessment.")
        call = manual_call(row["assertion"], blocks["draft"])
        at = call["at"]
        require(any(c.isalpha() and not any(a <= pos < b for a, b in citations[at])
                    for pos, c in enumerate(call["text"], call["start"])) and not LABEL.fullmatch(call["text"]),
                "Identify a factual assertion separate from its citation.")
        span = (at, call["start"], call["end"])
        require(at in allowed["draft"] and span not in spans, "Repeated or unread draft assertion.")
        spans.add(span)
        claimed.add(at)
        call.update(context=blocks["draft"][at]["text"], location=blocks["draft"][at]["location"])
        pages, pins, unknown = cited_pages(row, candidates, blocks, allowed, maps, used)
        seen = set()
        proof, cited = excerpts(row["evidence"], blocks, allowed, volumes, labels, seen)
        extra, nearby = excerpts(row["context"], blocks, allowed, volumes, labels, seen)
        require((cited | nearby) <= complete, "Read every block on an evidence page.")
        if status != "unverified":
            require(not unknown and proof, "Unresolved volume, page or evidence. Use unverified.")
            require(not pins or pages == cited, "Evidence must cover exactly the cited pages. Put other pages in context.")
            require(pins or status != "unsupported", "An uncited assertion cannot fail a specific citation.")
        else:
            require(cited <= pages, "Use context for material outside the identified pages.")
        target = " · ".join(f"{p['text']} ({p['at']})" for p in pins) or "Uncited in draft"
        findings[key] = dict(id=key, call=call, pins=pins, kind="cited" if pins else "uncited", target=target,
                             status=status, evidence=proof, correction=extra,
                             assessment=prose(row["assessment"]), action=prose(row["action"]))
    require(findings, "No factual assertions assessed.")
    require(used == candidates.keys(), "Unassigned record references " + ", ".join(sorted(candidates.keys() - used)))
    for region in array(review["context"]):
        require(region.get("status") == "context", "Use context only for read draft material.")
    coverage("response", {k: v for k, v in blocks["draft"].items() if k in allowed["draft"]},
             review["context"], claimed)
    ordered = sorted(findings.values(), key=lambda r: list(STATUS).index(r["status"]))
    limited = any(d["partial"] for d in documents.values()) or any(r["status"] == "unverified" for r in ordered)
    return dict(version=1, packet=state["packet"], limited=limited, documents=list(documents.values()),
                findings=ordered, dismissed=len(review["dismissed"]))


def markdown(result):
    lines = ["# Record review", "", "Each conclusion concerns the supplied record passages. "
             "Allegations and testimony are attributed to their speakers.", ""]
    if result["limited"]:
        lines += ["**Limited review.** Check the scope and unverified assertions.", ""]
    for row in result["findings"]:
        lines += [f"## {row['id']} · {STATUS[row['status']]}", "", row["call"]["location"] + " · "
                  + plain(row["call"]["text"]), "", plain(row["target"]), ""]
        for field, heading in (("evidence", "Record evidence"), ("correction", "Additional context")):
            for ref in row[field]:
                lines += [f"- **{heading}** · " + plain(ref["location"]) + " · " + plain(ref["text"])]
        lines += ["", plain(row["assessment"]), "", "**Action** " + plain(row["action"]), ""]
    lines += ["## Scope", ""]
    for doc in result["documents"]:
        lines += [f"**{plain(doc['label'])}** · {doc['reviewed']} of {doc['total']} blocks · {doc['sha256']}", ""]
        lines += ["- " + plain(note) for note in doc["limitations"] + doc["skips"]] + [""]
    return "\n".join(lines).encode("utf-8")


def render(result):
    return xref_html.render(result, record=True, statuses=STATUS, kinds=KINDS)


def run(action, folder):
    prepared = setup(folder, action == "prepare")
    if action == "prepare":
        return dict(packet=prepared[-1]["packet"], candidates=len(prepared[-1]["candidates"]))
    review = read(folder, "review.json")
    result = assess(prepared, review)
    request = dict(review=sha(encoded([review, result])), recheck=[r["id"] for r in result["findings"]],
                   limited=result["limited"], counts=dict(Counter(r["status"] for r in result["findings"])))
    if action == "check":
        return request
    verify(request, read(folder, "verification.json"))
    publish(folder, action, result, markdown, render)
    return request


if __name__ == "__main__":
    use_utf8()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "check", "render", "validate"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.action, args.folder)))
    except (OSError, TypeError, KeyError, UnicodeError, json.JSONDecodeError, RecursionError, AttributeError):
        cli.error("Check private inputs, structure and permissions.")
    except ValueError as error:
        cli.error(str(error))

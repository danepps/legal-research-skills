"""Check a brief's cross-references against its text and the supplied documents."""

import argparse
from collections import Counter, defaultdict
from html import escape
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brief_review import (anchor_list, array, coverage, encoded, fields, prose, publish, read, require,
                          sha, snapshot, verify, write_new)
from utf8_stdio import use_utf8
from xref_scan import continues_pin, expand_pages, scan

STATUS = {"wrong": "Mismatch", "missing": "Missing target", "uncertain": "Ambiguous",
          "unverified": "Not verified", "correct": "Verified"}
KINDS = ("internal", "roadmap", "brief", "appendix")
LABEL = re.compile(r"[-–—]?\s*(?:(?:J\.?\s*A\.?|App\.?|Page|A)\s*[-–:]?\s*)?"
                   r"0*([1-9][0-9]{0,7})(?:\s+of\s+\d+)?\s*[-–—]?", re.I)


def physical(at):
    match = re.fullmatch(r"P([1-9]\d*)\.\d+", at)
    return int(match[1]) if match else None


def page_labels(items):
    """Accept only isolated, unambiguous decimal labels on a PDF page boundary."""
    pages, labels, occurrences = defaultdict(list), defaultdict(set), defaultdict(set)
    for entry in items:
        number = physical(entry["id"])
        if number is not None:
            pages[number].append(entry["text"])
    for number, texts in pages.items():
        if len(texts) < 2:
            continue
        for edge in (texts[0], texts[-1]):
            match = LABEL.fullmatch(edge)
            if match:
                label = int(match[1])
                labels[number].add(label)
                occurrences[label].add(number)
    return {str(label): next(iter(nums)) for label, nums in occurrences.items()
            if len(nums) == 1 and len(labels[next(iter(nums))]) == 1}


def prepare(folder, creating):
    paths = read(folder, "inputs.json")
    require(type(paths) is dict, "Supply an inputs object.")
    others = sorted(set(paths) - {"draft", "excerpted"})
    require(all(re.fullmatch(r"D[1-9][0-9]*", d) for d in others), "Use D1, D2, etc. for destination documents.")
    packet, docs = snapshot(folder, creating, ["draft", *others], ["draft"], "packet.json", first_role="draft")
    data = dict(candidates=scan(docs["draft"]), printed={d: page_labels(rows) for d, rows in docs.items()})
    data["packet"] = sha(encoded([packet["packet"], data]))
    if creating:
        write_new(folder, {"scan.json": encoded(data), **{d + ".json": encoded(docs[d]) for d in others}})
    else:
        require(encoded(read(folder, "scan.json")) == encoded(data), "Scan changed. Start a fresh run.")
        for d in others:
            require((folder / (d + ".json")).read_bytes() == encoded(docs[d]), f"{d} changed. Start again.")
    return packet["sources"], docs, data


def document_scope(sources, blocks, declarations):
    fields(declarations, blocks.keys())
    allowed, documents, names = {}, {}, set()
    for doc, passages in blocks.items():
        spec, info = declarations[doc], sources[doc]
        fields(spec, ["role", "label", "scope"])
        role, label = spec["role"], prose(spec["label"])
        require(role in (("draft",) if doc == "draft" else ("brief", "appendix")), f"Invalid role for {doc}.")
        key = " ".join(label.casefold().split())
        require(key not in names, "Document labels must be distinct.")
        names.add(key)
        allowed[doc], skips = coverage(doc, passages, spec["scope"])
        documents[doc] = dict(id=doc, label=label, role=role, sha256=info["sha256"],
                              total=len(passages), reviewed=len(allowed[doc]), partial=info["partial"] or bool(skips),
                              limitations=info["limitations"], skips=skips)
    require(allowed["draft"], "No draft coverage.")
    return documents, allowed


def manual_call(call, blocks, *, locator=False):
    fields(call, ["at", "text"], ["occurrence"])
    at, text = prose(call["at"]), prose(call["text"])
    require(at in blocks and text == text.strip() and any(c.isalnum() for c in text),
            "Check the reference block and text.")
    context = blocks[at]["text"]
    matches = list(re.finditer(re.escape(text), context))
    n = call.get("occurrence", 1)
    require(type(n) is int and 0 < n <= len(matches) and (len(matches) == 1 or "occurrence" in call),
            "Missing or ambiguous reference. Specify the 1-based occurrence.")
    start, end = matches[n-1].span()
    require(not (start and context[start-1].isalnum() and text[0].isalnum())
            and not (end < len(context) and context[end].isalnum() and text[-1].isalnum()),
            "Use complete words in the reference.")
    if locator:
        # Dismissing the suggestion and retyping one endpoint must not
        # make evidence for that page sufficient for the whole reference.
        message = "Use the complete page locator, including every range and list entry."
        require(not continues_pin(context, end), message)
        for ref in scan([dict(id=at, text=context)]):
            a, b = ref["start"], ref["end"]
            if ref["kind"] in ("brief", "appendix") and a < end and start < b:
                require(not re.search(r"\d", context[a:start] + context[end:b]), message)
    return dict(at=at, start=start, end=end, text=text, pages=[])


def choose_call(item, pending, blocks, allowed, occupied):
    require(("candidate" in item) != ("call" in item), "Choose one candidate ID or one manual call.")
    if "candidate" in item:
        key = prose(item["candidate"])
        require(key in pending, "Unknown or reused candidate.")
        selected = pending.pop(key)
    else:
        selected = manual_call(item["call"], blocks, locator="pin" in item)
    at, start, end = selected["at"], selected["start"], selected["end"]
    require(at in allowed, "Cannot review a reference in skipped text.")
    require(all(end <= a or b <= start for a, b in occupied[at]), "Overlapping reference calls.")
    occupied[at].append((start, end))
    return dict(at=at, start=start, end=end, text=selected["text"], context=blocks[at]["text"],
                location=blocks[at]["location"]), selected["pages"]


def page_proof(call, detected, item, mapping, evidence, correction, blocks, allowed):
    """Validate every cited page, keeping replacement passages separate."""
    text = call["text"]
    if "pin" in item:
        pin = prose(item["pin"])
        require(pin in text and re.findall(r"\d+", pin) == re.findall(r"\d+", text)
                and re.search(r"(?<![\w.:/])" + re.escape(pin) + r"(?![\w:/]|\.\d)", text)
                and expand_pages(pin) and (not detected or expand_pages(pin) == detected),
                "The page pin must match the reference.")
        detected = expand_pages(pin)
    external = item["kind"] in ("brief", "appendix")
    numeric = bool(re.search(r"\d", text))
    looks_paged = external or re.search(r"\b(?:at|pages?|pp?)\.?\s*\d", text, re.I)
    if not detected and numeric and looks_paged:
        require(item["status"] in ("uncertain", "unverified"),
                "Page reference unresolved. Supply an exact numeric pin or mark it unverified.")
    if not detected:
        return
    require(item["status"] != "missing", "An unmapped page is not proof of absence.")
    if item["status"] not in ("correct", "wrong"):
        return
    require(all(str(p) in mapping for p in detected), "Unverified printed page. Check labels or mark unverified.")
    cited = {mapping[str(p)] for p in detected}
    require({physical(ref["at"]) for ref in evidence} == cited,
            "Cite the current destination on every cited page, with no replacement pages in evidence.")
    require(all(not LABEL.fullmatch(blocks[ref["at"]]["text"]) for ref in evidence + correction),
            "A page label alone does not support the reference.")
    require(all(at in allowed for at in blocks if physical(at) in cited), "A cited page is only partly reviewed.")
    if correction:
        require(all(physical(ref["at"]) in mapping.values() for ref in correction),
                "A corrected page also needs a printed label.")


def destination(item, call, pins, documents, blocks, allowed, printed):
    doc, status, kind = item["doc"], item["status"], item["kind"]
    require(kind in KINDS and type(status) is str and status in STATUS, "Unknown reference kind or status.")
    role = "draft" if kind in ("internal", "roadmap") else kind
    if doc is None:
        require(role != "draft" and status == "unverified" and not array(item["evidence"])
                and not array(item["correction"]), "Absent materials cannot substantiate a finding.")
        return "Not supplied", [], []
    require(type(doc) is str and doc in documents and documents[doc]["role"] == role,
            "Destination is absent or has the wrong document role.")
    source = documents[doc]
    evidence = anchor_list(item["evidence"], doc, blocks, allowed, status in ("correct", "wrong"))
    correction = anchor_list(item["correction"], doc, blocks, allowed)
    require(not correction or status in ("wrong", "missing"), "A correction needs a confirmed problem.")
    if status == "missing":
        require(not source["partial"] and not evidence, "Missing needs a complete search and no current destination.")
    if status == "unverified":
        require(not evidence, "Do not present unverified material as proof.")
    if doc == "draft" and status == "correct" and call["at"].startswith("B"):
        direction = re.search(r"\b(supra|infra|above|below)\b", call["text"], re.I)
        if direction:
            before = direction[1].lower() in ("supra", "above")
            for ref in evidence:
                if ref["at"].startswith("B") and ref["at"] != call["at"]:
                    require((int(ref["at"][1:]) < int(call["at"][1:])) == before,
                            "The cited passage is in the opposite direction.")
    if doc == "draft" and status in ("correct", "wrong", "missing") and re.search(
            r"\b(?:notes?|footnotes?|nn?\.)\s*\d", call["text"], re.I):
        require(not any(at.startswith(("F", "E")) for at in blocks[doc]),
                "Note reference order cannot establish displayed Word note numbers. Check a paginated copy.")
    reverse = {v: k for k, v in printed[doc].items()}
    for ref in evidence + correction:
        if doc == "draft" and ref["at"] == call["at"]:
            start = call["context"].index(ref["text"])
            require(start >= call["end"] or start + len(ref["text"]) <= call["start"],
                    "The reference cannot serve as its own destination.")
        page = physical(ref["at"])
        if page in reverse:
            ref["location"] = f"Printed {reverse[page]} · " + ref["location"]
    require(not any(ref in evidence for ref in correction), "The proposed destination repeats the current one.")
    page_proof(call, pins, item, printed[doc], evidence, correction, blocks[doc], allowed[doc])
    return source["label"], evidence, correction


def assess(sources, docs, scan_data, review):
    fields(review, ["packet", "documents", "findings", "dismissed"])
    require(review["packet"] == scan_data["packet"], "Different reference scan. Start again.")
    blocks = {d: {row["id"]: row for row in rows} for d, rows in docs.items()}
    documents, allowed = document_scope(sources, blocks, review["documents"])
    pending = {c["id"]: c for c in scan_data["candidates"]}
    rejected = array(review["dismissed"])
    for entry in rejected:
        fields(entry, ["id", "reason"])
        key = prose(entry["id"])
        require(key in pending, "Unknown or repeated dismissed candidate.")
        prose(entry["reason"])
        pending.pop(key)

    results, occupied = {}, defaultdict(list)
    for item in array(review["findings"]):
        fields(item, ["id", "kind", "doc", "status", "evidence", "correction", "assessment", "action"],
               ["candidate", "call", "pin"])
        key = prose(item["id"])
        require(re.fullmatch(r"X[1-9][0-9]*", key) and key not in results, "Use distinct X IDs.")
        call, pins = choose_call(item, pending, blocks["draft"], allowed["draft"], occupied)
        target, evidence, correction = destination(item, call, pins, documents, blocks, allowed, scan_data["printed"])
        results[key] = dict(id=key, kind=item["kind"], status=item["status"], call=call, target=target,
                            evidence=evidence, correction=correction, assessment=prose(item["assessment"]),
                            action=prose(item["action"]))
    require(not pending, "Unresolved candidates " + ", ".join(list(pending)[:12]))
    require(results, "No references assessed. Report the scope directly without a clearance report.")
    positions = {at: i for i, at in enumerate(blocks["draft"])}
    ordered = sorted(results.values(), key=lambda r: (list(STATUS).index(r["status"]),
                     positions[r["call"]["at"]], r["call"]["start"]))
    limited = any(r["partial"] for r in documents.values()) or any(
        r["status"] in ("uncertain", "unverified") for r in ordered)
    return dict(version=1, packet=scan_data["packet"], limited=limited, documents=list(documents.values()),
                findings=ordered, dismissed=len(rejected))


def plain(value):
    return re.sub(r"([\\`*_{}\[\]|~!#])", r"\\\1", escape(value, quote=False))


def markdown(result):
    lines = ["# Cross-reference review", "", "Findings refer to the supplied versions and reviewed passages. "
             "Recheck page references after repagination.", ""]
    if result["limited"]:
        lines += ["**Limited review.** Check unresolved items and coverage below.", ""]
    for row in result["findings"]:
        call = row["call"]
        lines += [f"## {row['id']} · {STATUS[row['status']]} · {row['kind']}", "",
                  f"**{call['location']}** · " + plain(call["text"]), "", plain(call["context"]), "",
                  "**Target** " + plain(row["target"]), ""]
        for name, label in (("evidence", "Current destination"), ("correction", "Proposed destination")):
            for ref in row[name]:
                lines += [f"- **{label}** · {ref['location']} · " + plain(ref["text"])]
        lines += ["", plain(row["assessment"]), "", "**Action** " + plain(row["action"]), ""]
    lines += ["## Scope", "", f"Dismissed scanner suggestions · {result['dismissed']}", ""]
    for doc in result["documents"]:
        lines += [f"**{plain(doc['label'])}** · {doc['reviewed']} of {doc['total']} blocks · {doc['sha256']}", ""]
        lines += ["- " + plain(note) for note in doc["limitations"] + doc["skips"]] + [""]
    return "\n".join(lines).encode("utf-8")


def run(action, folder):
    sources, docs, data = prepare(folder, action == "prepare")
    if action == "prepare":
        return dict(packet=data["packet"], candidates=len(data["candidates"]))
    review = read(folder, "review.json")
    result = assess(sources, docs, data, review)
    request = dict(review=sha(encoded([review, result])), recheck=[r["id"] for r in result["findings"]],
                   limited=result["limited"], counts=dict(Counter(r["status"] for r in result["findings"])))
    if action == "check":
        return request
    verify(request, read(folder, "verification.json"))
    from xref_html import render
    publish(folder, action, result, markdown, render)
    return request


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "check", "render", "validate"))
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

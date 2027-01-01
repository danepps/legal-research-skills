"""Read-only brief-citation companion to the existing Cite-check inventory."""

import argparse
from datetime import date
import hashlib
from html import escape
import json
from pathlib import Path
import re
import sys
from xml.etree.ElementTree import ParseError
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utf8_stdio import use_utf8


def require(ok, why):
    if not ok:
        raise ValueError(why)


def prose(text):
    require(isinstance(text, str) and text.strip() and not re.search(
        r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]", text),
        "Use visible, single-line text.")
    return text


def unique(items):
    obj = dict(items)
    require(len(obj) == len(items), "Duplicate JSON key.")
    return obj


def load(raw):
    return json.loads(raw, object_pairs_hook=unique)


def dump(data):
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def claude_body(snapshot):
    # Claude's extract.json includes note anchors but omits the full body.
    # Reuse its existing reader on the same snapshot, without fetching sources.
    import extract_cites as reader
    if snapshot.suffix.lower() == ".docx":
        with zipfile.ZipFile(snapshot) as archive:
            root = reader._load_xml(archive, "word/document.xml")
            return reader.parse_body_xml(root)[0]
    return reader.parse_markdown(str(snapshot))[1]


def inventory(work):
    run = work.parent
    codex = (run / "extraction.json").is_file()
    require(codex != (run / "extract.json").is_file(), "Use one existing Cite-check run.")
    require(codex != (Path(__file__).parent / "citation_ledger.py").is_file(),
            "Use this provider's own Cite-check artifacts.")
    extract = (run / ("extraction.json" if codex else "extract.json")).read_bytes()
    data = load(extract)
    require(not data.get("blocking_issues"), "Resolve extraction failures in Cite-check first.")
    snapshot = Path(data["input_path" if codex else "source"])
    if not snapshot.is_absolute():
        snapshot = run / snapshot.name
    require(snapshot.resolve().parent == run.resolve() and not snapshot.is_symlink()
            and snapshot.suffix.lower() in (".docx", ".md", ".markdown", ".txt"),
            "Use the existing snapshot in the parent run.")
    fingerprint = digest(snapshot.read_bytes())
    index = (run / ("citation-units.jsonl" if codex else "ledger.json")).read_bytes()
    rows, blocks = {}, {}
    focused = None
    if codex:
        require(fingerprint == data["input_sha256"], "Snapshot changed.")
        manifest = run / "run-manifest.json"
        if manifest.exists():
            focused = load(manifest.read_bytes()).get("selected_footnotes")
        body, notes = data["paragraphs"], data["footnotes"]
        if focused is not None:
            body, notes = [], [n for n in notes if n["number"] in focused]
        units = [load(line) for line in index.decode("utf-8-sig").splitlines() if line.strip()]
    else:
        require((work / "snapshot.sha256").read_bytes().decode("utf-8-sig").strip() == fingerprint,
                "Use the frozen snapshot hash from the Claude run.")
        body = claude_body(snapshot)
        notes = [*data["footnotes"].values(), *data.get("custom_mark_footnotes", [])]
        units = load(index)["instances"]
    for i, text in enumerate(body, 1):
        blocks[f"B{i}"] = text
    customs = {}
    # Word stores footnotes in XML order, which may differ from their call order.
    notes = sorted(notes, key=lambda n: (n["number"] is None, n["number"] or 0))
    for note in notes:
        number = note["number"]
        if number is None:
            key = f"M{len(customs)+1}"
            customs[note.get("note_id", note.get("xml_id"))] = key
        else:
            key = f"N{number}"
        require(key not in blocks, "Ambiguous note numbering. Reconcile the parent inventory.")
        blocks[key] = note["text"]
    for i, unit in enumerate(units, 1):
        if codex:
            if unit.get("location") == "body":
                at = "B" + str(unit["paragraph_number"])
            elif unit.get("footnote_number") is None:
                at = customs[unit["note_id"]]
            else:
                at = "N" + str(unit["footnote_number"])
            original, hint = unit["unit_id"], unit["draft_citation_text"]
        else:
            at = "N" + str(unit["note"])
            original, hint = unit["i"], unit["text"]
        require(at in blocks, "Ledger row points outside extraction.")
        rows[f"L{i}"] = dict(at=at, parent=original, hint=hint, pin=unit.get("pincite"),
                             source=unit.get("source_id"), kind=unit.get("kind"),
                             target=unit.get("xref_target"), nested=unit.get("nested", False))
    return dict(snapshot=fingerprint, inventory=digest(index), extraction=digest(extract),
                provider="Codex" if codex else "Claude", blocks=blocks, rows=rows,
                warnings=data.get("warnings", []), focused=focused)


def anchor(ref, blocks):
    at, text = ref["at"], prose(ref["text"])
    require(at in blocks, "Unknown or skipped block.")
    hits = list(re.finditer(re.escape(text), blocks[at]))
    n = ref.get("occurrence", 1)
    require(type(n) is int and 0 < n <= len(hits) and (len(hits) == 1 or "occurrence" in ref),
            "Use exact words and specify the occurrence for a repeated passage.")
    return hits[n-1].start()


def assess(packet, review):
    require(set(review) == {"packet", "skips", "excluded", "citations", "observations", "guidance"}
            and review["packet"] == digest(dump(packet)), "Check the packet and review fields.")
    blocks, sources = packet["blocks"], packet["rows"]
    skips, excluded = review["skips"], review["excluded"]
    require(type(skips) is dict and type(excluded) is dict and set(skips) <= blocks.keys()
            and set(excluded) <= sources.keys(), "Invalid scope or exclusion.")
    for reason in [*skips.values(), *excluded.values()]:
        prose(reason)
    active = {k: v for k, v in blocks.items() if k not in skips}
    guidance = review["guidance"]
    if guidance is not None:
        require(set(guidance) == {"court", "source", "date"}, "Name the selected guidance and court.")
        for value in guidance.values():
            prose(value)
        require(date.fromisoformat(guidance["date"]).isoformat() == guidance["date"], "Give a dated profile.")

    require(type(review["citations"]) is list and type(review["observations"]) is list,
            "Use arrays for citations and observations.")
    pending = set(sources) - excluded.keys()
    entries, spots, alerts = {}, set(), []
    order = {k: i for i, k in enumerate(blocks)}
    for c in review["citations"]:
        key, at, form = c["id"], c["at"], c["form"]
        require(re.fullmatch(r"C[1-9]\d*", key) and key not in entries, "Use unique C IDs.")
        pos = anchor(c, active)
        require((at, pos, c["text"]) not in spots, "Duplicate citation.")
        spots.add((at, pos, c["text"]))
        require(form in ("full", "short", "id", "nested"), "Invalid citation form.")
        source = prose(c["source"])
        row = c["row"]
        if row is not None:
            require(row in pending and sources[row]["at"] == at, "Missing, duplicate or misplaced ledger row.")
            hint = sources[row]["hint"]
            if hint in active[at]:
                require(c["text"] in hint or hint in c["text"], "Wrong inventory excerpt.")
            expected = sources[row]["source"]
            require(not expected or source == expected, "Use the parent source ID. Reconcile disagreements there.")
            pending.remove(row)
        pin = c.get("pin")
        if pin is not None:
            require(re.search(r"(?<!\d)" + re.escape(prose(pin)) + r"(?!\d)", c["text"]),
                    "Preserve the exact pin.")
        if "quote" in c:
            anchor(c["quote"], active)
        require(c.get("via") is None or form in ("short", "id"), "Only short forms take antecedents.")
        entries[key] = dict(c, pos=pos)
    require(not pending, "Unaccounted parent rows " + ", ".join(sorted(pending)[:10]))
    require(entries, "No citation assessed. Report the limitation directly.")
    ordered = sorted(entries.values(), key=lambda x: (order[x["at"]], x["pos"]))
    previous, seen, repeated, compounds = {}, {}, {}, set()
    for c in ordered:
        key, at, form, source = c["id"], c["at"], c["form"], c["source"]
        via = c.get("via")
        stream = at[0]
        if form in ("short", "id"):
            if via is None:
                alerts.append((key, "Chain", "No reliable antecedent. Locate a full citation or use a clear short name."))
            else:
                require(via in seen and seen[via]["form"] != "nested", "Choose a preceding, independent citation.")
                if seen[via]["source"] != source:
                    alerts.append((key, "Chain", f"The intended source differs from {via}. Resolve identity first."))
                if form == "id" and previous.get(stream) != via:
                    prior = previous.get(stream, "no earlier entry")
                    alerts.append((key, "Chain", f"Id. points to {via}. Check the preceding citation in this stream ({prior})."))
                if form == "id" and via in compounds:
                    alerts.append((key, "Chain", f"{via} ends a possible string of authorities. Check whether Id. is clear."))
        if form != "nested":
            last = seen.get(previous.get(stream))
            if last and last["at"] == at:
                gap = blocks[at][last["pos"] + len(last["text"]):c["pos"]]
                if gap.strip() == ";":
                    compounds.add(key)
            previous[stream] = key
        seen[key] = c
        if "quote" in c:
            token = (source, " ".join(c["quote"]["text"].split()))
            if not c.get("pin"):
                alerts.append((key, "Pin", "Quoted passage without a recorded pinpoint. Check pagination and the citation."))
            elif token in repeated and repeated[token]["pin"] != c["pin"]:
                prior = repeated[token]["id"]
                alerts.append((key, "Pin", f"The same passage cites a different pinpoint at {prior}. Compare versions and occurrences."))
            else:
                repeated[token] = c

    for issue in review["observations"]:
        key, kind = issue["id"], issue["kind"]
        require(key in entries and kind in ("form", "chain", "pin", "quotation", "court", "identity"),
                "Unknown citation or category. Support judgments stay in the parent report.")
        require(kind != "court" or guidance, "A court convention requires selected dated guidance.")
        reason = prose(issue["reason"])
        if kind == "court":
            reason = prose(issue["locator"]) + " · " + reason
        alerts.append((key, kind.capitalize(), reason + " " + prose(issue["action"])))
    return ordered, alerts


def plain(value):
    return re.sub(r"([\\`*_{}\[\]|~!#])", r"\\\1", escape(str(value), quote=False))


def report(packet, review, ordered, alerts):
    lines = ["# Brief citations", "", "## Questions for counsel", ""]
    rows = {r["id"]: r for r in ordered}
    for key, category, note in alerts:
        c = rows[key]
        lines += [f"- **{category} · {key} · {c['at']}** {plain(c['text'])} — {plain(note)}"]
    if not alerts:
        lines += ["No additional issue was flagged in the recorded citations."]
    lines += ["", "## Scope", "", "B denotes a body paragraph, N a numbered note and M a custom note.",
              "", f"{len(ordered)} citation occurrences. {len(review['skips'])} skipped blocks. "
              f"{len(review['excluded'])} excluded inventory rows.", "",
              "This supplement flags drafting questions. It does not confirm authority identity, printed pages, "
              "quotation fidelity or proposition support. See the separate Cite-check evidence and scope.", ""]
    guidance = review["guidance"]
    lines += ["Selected guidance · " + " · ".join(plain(guidance[k]) for k in ("court", "source", "date"))
              if guidance else "No court-specific guidance applied.", ""]
    if packet["focused"] is not None:
        lines += ["Focused note selection only. Body and other notes were outside scope.", ""]
    for item in packet["warnings"]:
        lines.append("- " + plain(item))
    for key, reason in {**review["skips"], **review["excluded"]}.items():
        lines.append(f"- {plain(key)} · {plain(reason)}")
    lines += ["", "## Citation sequence", ""]
    for c in ordered:
        via = " → " + c["via"] if c.get("via") else ""
        lines.append(f"- **{c['id']} · {c['at']} · {c['form']}{via}** {plain(c['text'])}")
        if "quote" in c:
            q = c["quote"]
            lines.append(f"  - Draft quotation · {q['at']} · {plain(q['text'])}")
    lines += ["", f"{packet['provider']} · Draft SHA-256 {packet['snapshot']}", ""]
    return "\n".join(lines).encode("utf-8")


def run(action, work):
    data = inventory(work)
    packet = work / "brief-packet.json"
    output = work / "brief-citations.md"
    if action == "prepare":
        with packet.open("xb") as f:
            f.write(dump(data))
        return {"packet": digest(dump(data)), "inventory": len(data["rows"]), "blocks": len(data["blocks"])}
    require(packet.read_bytes() == dump(data), "Snapshot or inventory changed. Start a new review.")
    review = load((work / "brief-review.json").read_bytes())
    ordered, alerts = assess(data, review)
    rendered = report(data, review, ordered, alerts)
    result = {"review": digest(dump(review)), "alerts": alerts, "citations": len(ordered)}
    if action == "check":
        return result
    audit = load((work / "brief-checks.json").read_bytes())
    require(audit["review"] == result["review"] and type(audit["checks"]) is list and len(audit["checks"]) == len(alerts),
            "Recheck each question against this review.")
    reasons = [" ".join(prose(value).casefold().split()) for value in audit["checks"]]
    require(len(set(reasons)) == len(reasons), "Record a separate verification for each question.")
    if action == "render":
        with output.open("xb") as f:
            f.write(rendered)
    else:
        require(action == "validate" and output.read_bytes() == rendered, "Report changed. Check the original.")
    return {"citations": len(ordered), "questions": len(alerts)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "check", "render", "validate"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.action, args.folder), ensure_ascii=False))
    except (OSError, KeyError, TypeError, UnicodeError, json.JSONDecodeError, ParseError, zipfile.BadZipFile):
        cli.error("Check the parent run, companion files and permissions.")
    except ValueError as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    use_utf8()
    main()

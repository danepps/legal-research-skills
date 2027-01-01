"""Build a review-only cut list. No model-generated counts, edits or file paths are executed."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from html import escape
from pathlib import Path
from string import Template

sys.path.insert(0, str(Path(__file__).resolve().parent))
from length_passages import extract
from utf8_stdio import use_utf8

LEVELS = ("tighten", "recast", "compress")
# Tripwires, not a citation parser or a test of equivalent meaning. The reviewer
# must also mark the draft's own protected passages and check the surrounding text.
PROTECTED = re.compile(
    r'⟦[^⟧]*⟧|\[[^\]]*\]|[§¶”“"‘⟦⟧]|\d+|\bv\.'
    r'|\b(?:id\.|ibid\.|supra\b|infra\b|J\.?A\b|ER\b|App\.|Tr\.|Dkt\.|ECF\b|U\.S\.)',
    re.I,
)
QUALIFIERS = re.compile(
    r"\b(?:no|nor|not|only|never|none|unless|except|without|if|even if|assuming|"
    r"may|might|could|can|cannot|must|shall|should|would|allegedly|alleged|"
    r"almost|nearly|often|typically|potentially|generally|ordinarily|sometimes|"
    r"arguably|at least|at most|waived|forfeited|conceded|alternatively)\b|n['’]t\b", re.I
)
UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes().decode("utf-8-sig"))


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    # Never replace a report, source, user file, or previous run.
    with path.open("xb") as stream:
        stream.write(data)


def goal_words(goal):
    require(type(goal) is dict and all(type(n) is int and 0 <= n < 2**53 for n in goal.values()),
            "Use whole nonnegative word counts.")
    if set(goal) == {"current", "limit"} and goal["limit"] > 0:
        return max(0, goal["current"] - goal["limit"])
    if set(goal) == {"reduce_by"}:
        return goal["reduce_by"]
    require(goal == {}, "Supply reduce_by, current and limit together, or an empty goal.")
    return None


def packet(data, suffix, goal):
    require(type(suffix) is str, "Missing draft format.")
    target = goal_words(goal)
    passages, limitations = extract(data, suffix)
    require(passages, "No readable passages. Check the draft.")
    doc = dict(version=1, source_sha256=digest(data), suffix=suffix, goal=goal,
               target=target, passages=passages, limitations=limitations)
    doc["packet"] = digest(encode(doc))
    return doc


def prepare(folder):
    raw = (folder / "draft-path.txt").read_bytes().decode("utf-8-sig").removesuffix("\n").removesuffix("\r")
    source = Path(raw)
    require(source.is_absolute() and "\n" not in raw and "\r" not in raw, "Supply one absolute draft path.")
    data = source.read_bytes()
    doc = packet(data, source.suffix.lower(), read(folder / "goal.json"))
    save(folder / "snapshot", data)
    save(folder / "passages.json", encode(doc))
    return dict(packet=doc["packet"], target=doc["target"], passages=len(doc["passages"]))


def checked_packet(folder):
    supplied = read(folder / "passages.json")
    fresh = packet((folder / "snapshot").read_bytes(), supplied["suffix"], read(folder / "goal.json"))
    require(encode(supplied) == encode(fresh), "Draft, passages or target changed. Prepare a fresh run.")
    return fresh


def line(value, empty=False):
    require(type(value) is str and (value or empty) and value == " ".join(value.split())
            and not UNSAFE.search(value), "Use normalized single-line text.")
    return value


def scope_of(blocks, scope):
    # Consecutive ranges refer to extraction order, including context blocks.
    ids = list(blocks)
    reviewed, seen, omitted = set(), set(), []
    for entry in scope:
        start, end = entry["from"], entry["through"]
        require(start in blocks and end in blocks, "Unknown passage in scope.")
        group = ids[ids.index(start):ids.index(end) + 1]
        require(group and seen.isdisjoint(group), "Reversed or overlapping scope.")
        seen.update(group)
        if entry["status"] == "reviewed":
            reviewed.update(group)
        else:
            require(entry["status"] == "skip", "Use reviewed or skip.")
            omitted.append(dict(first=start, last=end, reason=line(entry["reason"])))
    require(len(seen) == len(ids), "Account for every passage. Mark unread regions skip.")
    return reviewed, omitted


def anchor(blocks, where, text):
    require(where in blocks and line(text), "Unknown or empty anchor.")
    source = blocks[where]["text"]
    pos = source.find(text)
    require(pos >= 0 and source.find(text, pos + 1) < 0,
            "Excerpt absent or ambiguous in its passage. Expand the anchor.")
    return pos, pos + len(text)


def overlaps(span, existing):
    left, right = span
    return any(left < end and start < right for start, end in existing)


def quote_spans(text, closing=None):
    """Carry an outer quotation across paragraphs in the same story."""
    spans, start = [], 0
    for match in re.finditer(r"""["“”‘’']""", text):
        pos, mark = match.start(), match.group()
        left, right = text[max(0, pos-1):pos], text[pos+1:pos+2]
        if mark in "'’" and left.isalnum() and right.isalnum():
            continue  # possessive or contraction
        if closing:
            if mark == closing:
                spans.append((start, pos + 1))
                closing = None
        elif mark in "”’" or (mark == "'" and left.isalnum()):
            # An unmatched closer could end a quotation that started in
            # omitted material. Plural possessives may also trigger this.
            spans.append((0, pos + 1))
        else:
            closing = {"“": "”", "‘": "’"}.get(mark, mark)
            start = pos
    if closing:
        spans.append((start, len(text)))
    return spans, closing


def checked_cuts(blocks, reviewed, review):
    locked = {i: [m.span() for m in PROTECTED.finditer(b["text"])] for i, b in blocks.items()}
    closing = {}
    for i, b in blocks.items():
        story = "B" if i.startswith("B") else i.split(".")[0]
        spans, closing[story] = quote_spans(b["text"], closing.get(story))
        locked[i].extend(spans)
    cuts, ids, used = [], set(), {i: [] for i in blocks}
    for protected in review["locks"]:
        at = protected["at"]
        span = anchor(blocks, at, protected["text"])
        locked[at].append(span)

    def check_one(row):
        cid, at, level = row["id"], row["at"], row["level"]
        require(re.fullmatch(r"C[1-9][0-9]*", cid) and cid not in ids, "Use unique C1, C2, … cut IDs.")
        ids.add(cid)
        require(at in reviewed and blocks[at]["editable"] and level in LEVELS,
                f"{cid} is outside review or has an invalid level.")
        before, after = line(row["before"]), line(row["after"], empty=True)
        left, right = span = anchor(blocks, at, before)
        original = blocks[at]["text"]
        require((not left or original[left-1].isspace()) and
                (right == len(original) or original[right].isspace()),
                f"{cid} needs complete space-delimited words including adjacent punctuation.")
        require(not overlaps(span, locked[at]) and not PROTECTED.search(after) and not quote_spans(after)[0],
                f"{cid} touches protected material.")
        require(not overlaps(span, used[at]), f"{cid} overlaps another cut.")
        revised = " ".join((original[:left] + after + original[right:]).split())
        require(QUALIFIERS.findall(original.casefold()) == QUALIFIERS.findall(revised.casefold()),
                f"{cid} changes a possible qualifier.")
        saved = len(before.split()) - len(after.split())
        require(saved > 0, f"{cid} must save at least one word.")
        require(after or level == "compress", f"{cid} needs compression review for a deletion.")
        keep = row.get("keep", [])
        require(type(keep) is list and (level != "compress" or keep),
                f"{cid} needs an exact passage that carries the point.")
        retained = []
        for ref in keep:
            other = ref["at"]
            require(other in reviewed, f"{cid} relies on a skipped passage.")
            retained.append((other, anchor(blocks, other, ref["text"])))
        cuts.append(dict(id=cid, at=at, location=blocks[at]["location"], level=level,
                         start=left, end=right, before=before, after=after, saved=saved,
                         why=line(row["why"]), check=line(row["check"]), keep=keep))
        used[at].append(span)
        for other, keep_span in retained:
            locked[other].append(keep_span)

    # One round of feedback for a long brief. Never echo unvalidated IDs or prose.
    errors = []
    for index, row in enumerate(review["cuts"], 1):
        try:
            check_one(row)
        except (TypeError, KeyError):
            errors.append(f"Item {index} has missing or invalid fields.")
        except ValueError as error:
            errors.append(f"Item {index} · {error}")
    require(not errors, "\n".join(errors))
    # A later proposal may rely on an earlier passage. Protect in both directions.
    for at, spans in used.items():
        require(not any(overlaps(span, locked[at]) for span in spans),
                "A cut removes material another suggestion needs.")
    return cuts


def rank(cuts, target):
    # Prefer lighter intervention. Within a tier take the smallest cut that
    # closes the gap, otherwise the largest available saving. Keep spare choices.
    ranked, total = [], 0
    for level in LEVELS:
        available = sorted((r for r in cuts if r["level"] == level), key=lambda r: -r["saved"])
        while available:
            need = None if target is None else target - total
            pick = available[0]
            if need and need > 0:
                pick = min((r for r in available if r["saved"] >= need),
                           key=lambda r: r["saved"], default=pick)
            available.remove(pick)
            recommended = need is None or need > 0
            if recommended:
                total += pick["saved"]
            ranked.append(dict(pick, recommended=recommended))
    return ranked


def summary(cuts, goal, selected):
    target = goal_words(goal)
    saved = sum(r["saved"] for r in cuts if r["id"] in selected)
    result = dict(selected=[r["id"] for r in cuts if r["id"] in selected], saved=saved,
                  remaining=None if target is None else max(0, target - saved))
    if "current" in goal:
        require(saved <= goal["current"], "Estimated cuts exceed the supplied count. Check scope.")
        result["projected"] = goal["current"] - saved
    return result


def evaluate(doc, review):
    require(review["packet"] == doc["packet"], "Review belongs to another packet.")
    require(all(type(review[k]) is list for k in ("scope", "cuts", "locks")),
            "Use lists for scope, cuts and locks.")
    blocks = {b["id"]: b for b in doc["passages"]}
    reviewed, skipped = scope_of(blocks, review["scope"])
    cuts = rank(checked_cuts(blocks, reviewed, review), doc["target"])
    all_ids = {r["id"] for r in cuts}
    recommended = {r["id"] for r in cuts if r["recommended"]}
    return dict(version=1, packet=doc["packet"], source_sha256=doc["source_sha256"],
                review_sha256=digest(encode(review)), goal=doc["goal"], target=doc["target"],
                recommended=summary(cuts, doc["goal"], recommended),
                available=summary(cuts, doc["goal"], all_ids)["saved"], cuts=cuts,
                reviewed=sum(blocks[i]["editable"] for i in reviewed), total=len(blocks), skipped=skipped,
                context=[i for i, b in blocks.items() if not b["editable"]],
                limitations=doc["limitations"])


def literal(value):
    # The draft and model's prose are data even in a Markdown renderer.
    fence = "`" * (1 + max((len(m) for m in re.findall(r"`+", value)), default=0))
    return f"{fence} {value} {fence}"


def coverage(result):
    scope = [f"Reviewed {result['reviewed']} of {result['total']} extracted passages for cuts. "
             "Locations use normalized text. Note labels follow reference order."]
    if result["context"]:
        scope.append("Context only · " + ", ".join(result["context"]))
    for row in result["skipped"]:
        label = row["first"] if row["first"] == row["last"] else f"{row['first']}–{row['last']}"
        scope.append(f"Skipped {label} · " + row["reason"])
    scope.extend(result["limitations"])
    scope.append("Source SHA-256 " + result["source_sha256"])
    return scope


def report(result):
    goal, plan = result["goal"], result["recommended"]
    target = result["target"]
    lines = ["# Edit for length"]
    if "current" in goal:
        lines.append("")
        lines.append(f"Supplied count {goal['current']:,} · Limit {goal['limit']:,} · "
                     f"Projected count {plan['projected']:,}")
    goal_label = "No numerical goal" if target is None else f"Goal {target:,} words"
    remaining = "" if target is None else f" · **{plan['remaining']:,} still needed**"
    lines += ["", f"{goal_label} · **{plan['saved']:,} words saved if accepted**{remaining}", "",
              "These are proposals. No changes have been applied. Savings use whitespace-separated words. "
              "Check the count and exclusions in the filing editor before certification.", ""]
    if not result["cuts"]:
        lines += ["No cuts proposed.", ""]
    for recommended, title in ((True, "Recommended"), (False, "Other cuts")):
        rows = [r for r in result["cuts"] if r["recommended"] == recommended]
        if rows:
            lines += [f"## {title}", ""]
        for r in rows:
            lines += [f"### {r['id']} · {r['location']} ({r['at']}) · {r['level']} · save {r['saved']}", "",
                      "**Find** " + literal(r["before"]), "",
                      "**Use** " + (literal(r["after"]) if r["after"] else "Delete this passage."), "",
                      "**Why** " + literal(r["why"]), "", "**Check** " + literal(r["check"]), ""]
            for ref in r["keep"]:
                lines += [f"**Retain in {ref['at']}** " + literal(ref["text"]), ""]
    lines += ["## Scope", "", "After editing, recheck affected propositions, citations, "
              "cross-references and page numbers.", ""]
    for item in coverage(result):
        lines += [literal(item), ""]
    return "\n".join(lines).encode("utf-8")


def interactive_report(result):
    """Interpolate draft text only in escaped text nodes. JS gets integers or null."""
    template = Path(__file__).resolve().parents[1] / "references" / "length-review.html"
    target, plan, goal = result["target"], result["recommended"], result["goal"]
    saved, left = plan["saved"], plan["remaining"]
    gap = f"{saved:,} words saved" if left is None else f"{left:,} words still needed"
    if left == 0:
        gap = "Goal met on estimate"
    elif left == 1:
        gap = "1 word still needed"
    totals = f"{len(plan['selected'])} of {len(result['cuts'])} selected"
    if target is not None:
        totals += f" · {saved:,} of {target:,} words saved"
    if "current" in goal:
        totals += f" · Projected {plan['projected']:,} · Limit {goal['limit']:,}"
    meter = (f'<progress id="meter" value="{min(saved, target)}" max="{target}" '
             'aria-label="Progress toward word reduction"></progress>') if target else ""
    cards = []
    for recommended, heading in ((True, "Recommended"), (False, "Other cuts")):
        group = [r for r in result["cuts"] if r["recommended"] == recommended]
        if group:
            cards.append(f"<h2>{heading}</h2>")
        for r in group:
            checked = "checked" if recommended else ""
            retained = "".join(f"<p><b>Retain in {escape(ref['at'])}</b> {escape(ref['text'])}</p>"
                               for ref in r["keep"])
            cards.append(f"""<article>
<label><input type="checkbox" value="{r['saved']}" {checked}>
{r['id']} · {escape(r['location'])} ({r['at']}) · {r['level']}
<span class="delta">−{r['saved']} {"word" if r['saved'] == 1 else "words"}</span></label>
<div class="copy">
<div><small>Original</small><p>{escape(r['before'])}</p></div>
<div class="new"><small>Proposed</small><p>{escape(r['after']) or "Delete this passage."}</p></div>
</div>
<details><summary>Why this cut?</summary><p>{escape(r['why'])}</p>
<p><b>Check</b> {escape(r['check'])}</p>{retained}</details>
</article>""")
    return Template(template.read_text(encoding="utf-8")).substitute(
        gap=gap, totals=totals, meter=meter, cards="\n".join(cards) or "<p>No cuts proposed.</p>",
        scope="".join(f"<p>{escape(s)}</p>" for s in coverage(result)), target=json.dumps(target),
        current=json.dumps(goal.get("current")), limit=json.dumps(goal.get("limit"))).encode("utf-8")


def run(action, folder):
    if action == "prepare":
        return prepare(folder)
    result = evaluate(checked_packet(folder), read(folder / "review.json"))
    if action == "check":
        return dict(result["recommended"], available=result["available"])
    if action == "render":
        require(not any((folder / name).exists() for name in ("report.md", "review.html")),
                "Report already exists.")
        interactive = interactive_report(result)
        save(folder / "result.json", encode(result))
        save(folder / "report.md", report(result))
        save(folder / "review.html", interactive)
        return dict(result["recommended"], review_sha256=result["review_sha256"])
    require((folder / "result.json").read_bytes() == encode(result)
            and (folder / "report.md").read_bytes() == report(result)
            and (folder / "review.html").read_bytes() == interactive_report(result),
            "Saved report or review changed. Prepare a fresh run.")
    choice = read(folder / "selection.json")
    selected = choice["selected"]
    require(choice["review_sha256"] == result["review_sha256"] and type(selected) is list
            and len(set(selected)) == len(selected)
            and set(selected) <= {r["id"] for r in result["cuts"]}, "Stale or invalid selection.")
    return summary(result["cuts"], result["goal"], set(selected))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "check", "render", "select"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.action, args.folder)))
    except (OSError, KeyError, TypeError, UnicodeError, json.JSONDecodeError, RecursionError):
        cli.error("Check the private run files, their structure and permissions. Use a fresh folder for each run.")
    except ValueError as error:
        cli.error(str(error))


if __name__ == "__main__":
    use_utf8()
    main()

"""Render a validated cross-reference report, including a usable script-free version."""

from collections import Counter
from html import escape
from pathlib import Path
from string import Template


STATUS = {"wrong": "Mismatch", "missing": "Missing target", "uncertain": "Ambiguous",
          "unverified": "Not verified", "correct": "Verified"}
KINDS = {"internal": "Internal", "roadmap": "Roadmap", "brief": "Other brief", "appendix": "Appendix"}
ROLES = {"draft": "Draft", "brief": "Other brief", "appendix": "Appendix"}


def _evidence(label, entries):
    content = "".join(
        f'<p class="location">{escape(a["location"])} · {escape(a["at"])}</p>'
        f'<blockquote>{escape(a["text"])}</blockquote>' for a in entries
    )
    return f'<div><small>{label}</small>{content}</div>' if content else ""


def _finding(row, number, statuses, kinds, record):
    call = row["call"]
    context, start, end = call["context"], call["start"], call["end"]
    if not (0 <= start < end <= len(context) and context[start:end] == call["text"]):
        raise ValueError("Cross-reference does not match the draft context.")
    marked = f'{escape(context[:start])}<mark>{escape(call["text"])}</mark>{escape(context[end:])}'
    evidence = (_evidence("Record evidence" if record else "Cited destination", row["evidence"])
                + _evidence("Additional context" if record else "Possible correction", row["correction"]))
    comparison = f'<div class="comparison">{evidence}</div>' if evidence else ""
    key = escape(row["id"])
    kind, status = row["kind"], row["status"]
    return f"""<article id="ref-{number}" data-status="{status}" data-kind="{kind}">
<div class="meta"><small>{key} · {kinds[kind]}</small><span class="badge">{statuses[status]}</span></div>
<h2>{escape(call["text"])}</h2>
<p class="location">Draft · {escape(call["location"])} · {escape(call["at"])}</p>
<blockquote>{marked}</blockquote>
<p class="target"><b>Target</b> {escape(row["target"])}</p>
{comparison}
<p>{escape(row["assessment"])}</p>
<p class="action"><b>Suggested action</b> {escape(row["action"])}</p>
<div class="choice">
<label>Counsel decision
<select autocomplete="off" aria-label="Counsel decision for {key}">
<option value="pending">Undecided</option>
<option value="revise">Revise</option>
<option value="check">Check source</option>
<option value="leave">Leave as drafted</option>
<option value="done">Done</option>
</select></label>
<p><b>Counsel decision</b> <span>________________________</span></p>
</div>
</article>"""


def _options(labels, counts):
    return "".join(f'<option value="{key}">{label} ({counts[key]})</option>'
                   for key, label in labels.items() if counts[key])


def render(result: dict, *, record=False, statuses=STATUS, kinds=KINDS) -> bytes:
    template = Path(__file__).resolve().parents[1] / "references" / "cross-reference-review.html"
    scope, sources = [], []
    limited = result["limited"]
    for doc in result["documents"]:
        title = f'{escape(doc["id"])} · {ROLES[doc["role"]]} · {escape(doc["label"])}'
        limit = " · Limited coverage" if doc["partial"] else ""
        limited = limited or doc["partial"]
        scope.append(f'<h3>{title}</h3><p>{doc["reviewed"]:,} of {doc["total"]:,} extracted blocks reviewed{limit}</p>')
        scope.extend(f'<p class="note">{escape(note)}</p>' for note in doc["limitations"] + doc["skips"])
        sources.append(f'<p>{title} · <code>{escape(doc["sha256"])}</code></p>')

    rows = result["findings"]
    counts = Counter(r["status"] for r in rows)
    type_counts = Counter(r["kind"] for r in rows)
    first = [(i, r) for i, r in enumerate(rows, 1) if r["status"] != ("supported" if record else "correct")][:3]
    links = "".join(f'<a href="#ref-{i}">{escape(r["id"])} · {escape(r["call"]["text"])}</a>'
                    for i, r in first)
    notice = ('<p class="notice">Limited review. <a href="#scope">Check coverage and omissions.</a></p>'
              if limited or counts["unverified"] else "")
    return Template(template.read_text(encoding="utf-8")).substitute(
        title="Record review" if record else "Cross-reference review",
        items="assertions" if record else "references",
        filter_label="Citation" if record else "Reference type",
        description=("This comparison checks the selected record passages. An allegation or testimony does "
                     "not establish a judicial finding. Unavailable material remains unverified." if record else
                     "Each finding concerns a particular reference in the supplied draft. Verification covers the "
                     "cited destination only. Legal authorities and the underlying facts require separate checks."),
        notice=notice,
        counts=" · ".join(f"{label} ({counts[key]})" for key, label in statuses.items() if counts[key]),
        quick=f'<nav id="quick" aria-label="Review first"><small>Review first</small>{links}</nav>' if links else "",
        scope="".join(scope), sources="".join(sources), packet=escape(result["packet"]),
        dismissed=f'{result["dismissed"]:,}', statuses=_options(statuses, counts), kinds=_options(kinds, type_counts),
        findings="".join(_finding(r, i, statuses, kinds, record) for i, r in enumerate(rows, 1)) or
                 "<p>No cross-references were identified in the reviewed passages. Inspect the coverage notes.</p>",
    ).encode("utf-8")

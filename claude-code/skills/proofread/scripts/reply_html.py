"""Render a validated reply review as a self-contained, printable HTML file."""

from collections import Counter
from html import escape
from pathlib import Path
from string import Template


ROLES = {"response": "Opposing brief", "reply": "Draft reply", "opening": "Opening brief"}
STATUS = {
    "missing": "No answer located", "partial": "Partly answered", "unclear": "Unclear",
    "conceded": "Express concession", "unassessed": "Not assessed", "answered": "Answered",
    "flag": "Other issues in the reply",
}


def _evidence(role, anchors):
    if not anchors:
        return ""
    quotes = "".join(
        f'<p class="location">{escape(a["location"])} · {escape(a["at"])}</p>'
        f'<blockquote>{escape(a["text"])}</blockquote>' for a in anchors
    )
    return f'<div class="{role}"><small>{ROLES[role]}</small>{quotes}</div>'


def _card(item, *, flag):
    number = escape(item["id"])
    status = "flag" if flag else item["status"]
    priority = "" if flag else item["priority"]
    label = "Reply issue" if flag else f'{escape(item["kind"].replace("_", " "))} · {escape(priority)} priority'
    badge = "" if flag else f'<span class="status">{STATUS[status]}</span>'
    heading = escape(item["concern" if flag else "point"])
    evidence = "".join(_evidence(role, item.get(role)) for role in ROLES)
    assessment = "" if flag else f'<p><b>Assessment</b> {escape(item["assessment"])}</p>'
    leave = "Leave unanswered by choice" if status == "missing" else "Leave as drafted"
    return f"""<article data-status="{escape(status)}" data-priority="{escape(priority)}">
<div class="meta"><small>{number} · {label}</small>{badge}</div>
<h3>{heading}</h3>
<div class="evidence">{evidence}</div>
<div class="analysis">{assessment}<p><b>Suggested action</b> {escape(item["action"])}</p></div>
<div class="choice">
<label>Counsel decision
<select autocomplete="off" aria-label="Counsel decision for {number}">
<option value="pending">Undecided</option>
<option value="rework">Rework</option>
<option value="leave">{leave}</option>
<option value="done">Done</option>
</select></label>
<p><b>Counsel decision</b> <span>________________________</span></p>
</div>
</article>"""


def render(result: dict) -> bytes:
    """Keep excerpts and review text in escaped HTML, outside the static script."""
    template = Path(__file__).resolve().parents[1] / "references" / "reply-review.html"
    scope, sources = [], []
    for doc in result["documents"]:
        title = ROLES[doc["role"]]
        partial = " · Limited coverage" if doc["partial"] else ""
        scope.append(f'<p><b>{title}</b> · {doc["reviewed"]:,} of {doc["total"]:,} extracted blocks reviewed{partial}</p>')
        for note in doc["limitations"] + doc["skips"]:
            scope.append(f'<p class="warning">{escape(note)}</p>')
        sources.append(f'<p>{title} · <code>{escape(doc["sha256"])}</code></p>')
    if not any(doc["role"] == "opening" for doc in result["documents"]):
        scope.append("<p>No opening brief supplied. Changes from the opening could not be checked.</p>")
    sections = []
    counts = Counter(item["status"] for item in result["issues"])
    for key, title in (("issues", "Points in the opposing brief"), ("flags", STATUS["flag"])):
        if result[key]:
            cards = "".join(_card(item, flag=key == "flags") for item in result[key])
            sections.append(f'<section><h2>{title} · {len(result[key])} total</h2>{cards}</section>')
    return Template(template.read_text(encoding="utf-8")).substitute(
        scope_title="Limited review" if result["limited"] else "Review scope",
        counts=" · ".join(f"{label} ({counts[key]})" for key, label in STATUS.items() if counts[key]),
        scope="".join(scope), sources="".join(sources), packet=escape(result["packet"]),
        sections="".join(sections) or "<p>No issues were listed in the reviewed passages.</p>",
        filters="".join(f'<option value="{key}">{label}</option>' for key, label in STATUS.items()
                        if counts[key] or (key == "flag" and result["flags"])),
    ).encode("utf-8")

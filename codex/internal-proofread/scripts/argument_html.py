"""Present an Argument review without loading external assets or storing choices."""

from collections import Counter
from html import escape
from pathlib import Path
from string import Template


ROLES = {"opening": "Opening brief", "order": "Order under review"}
STATUS = {"gap": "Gap", "tension": "Tension", "check": "Verify",
          "covered": "Addressed", "unassessed": "Not assessed"}
KINDS = {"threshold": "Threshold issue", "preservation": "Preservation",
         "standard": "Standard of review", "record": "Record",
         "merits": "Merits", "alternative": "Alternative ground",
         "prejudice": "Prejudice", "remedy": "Remedy"}


def _evidence(item):
    parts = []
    for role, label in ROLES.items():
        anchors = item.get(role)
        if not anchors:
            continue
        excerpts = "".join(
            f'<p class="location">{escape(a["location"])} · {escape(a["at"])}</p>'
            f'<blockquote>{escape(a["text"])}</blockquote>' for a in anchors
        )
        parts.append(f'<div class="{role}"><small>{label}</small>{excerpts}</div>')
    return '<div class="evidence">' + "".join(parts) + '</div>' if parts else ""


def _route(row):
    number = escape(row["id"])
    return f"""<div class="route" data-route="{number}">
<h3><span>{number}</span> {escape(row["theory"])}</h3>
<p><b>Relief sought</b> {escape(row["relief"])}</p>
{_evidence(row)}
</div>"""


def _finding(row):
    number = escape(row["id"])
    status, priority = row["status"], escape(row["priority"])
    routes = [escape(r) for r in row["routes"]]
    return f"""<article id="{number}" data-status="{escape(status)}" data-priority="{priority}" data-routes="{' '.join(routes)}">
<div class="meta"><small>{number} · {KINDS[row["kind"]]} · {priority} priority · {', '.join(routes)}</small>
<span class="status">{STATUS[status]}</span></div>
<h3>{escape(row["question"])}</h3>
<p>{escape(row["assessment"])}</p>
{_evidence(row)}
<p class="action"><b>Suggested action</b> {escape(row["action"])}</p>
<div class="choice">
<label>Counsel decision
<select autocomplete="off" aria-label="Counsel decision for {number}">
<option value="pending">Undecided</option>
<option value="revise">Revise</option>
<option value="verify">Check sources</option>
<option value="keep">Leave as drafted</option>
<option value="done">Done</option>
</select></label>
<p><b>Counsel decision</b> <span>________________________</span></p>
</div>
</article>"""


def render(result: dict) -> bytes:
    template = Path(__file__).resolve().parents[1] / "references" / "argument-review.html"
    scope, sources = [], []
    for doc in result["documents"]:
        title = ROLES[doc["role"]]
        limit = " · Limited coverage" if doc["partial"] else ""
        scope.append(f'<p><b>{title}</b> {doc["reviewed"]:,} of {doc["total"]:,} extracted blocks reviewed{limit}</p>')
        scope.extend(f'<p class="warning">{escape(note)}</p>' for note in doc["limitations"] + doc["skips"])
        sources.append(f'<p>{title} · <code>{escape(doc["sha256"])}</code></p>')
    has_order = any(doc["role"] == "order" for doc in result["documents"])
    counts = Counter(row["status"] for row in result["findings"])
    labels = [(key, label) for key, label in STATUS.items() if counts[key]]
    focus = [f for f in result["findings"] if f["status"] != "covered"][:2]
    focus += [f for f in result["findings"] if f["status"] == "covered"][:1]
    overview = "".join(
        f'<p><b>{STATUS[f["status"]]}</b> <a href="#{escape(f["id"])}">{escape(f["question"])}</a></p>'
        for f in focus)
    limited = result["limited"] or any(doc["partial"] for doc in result["documents"])
    return Template(template.read_text(encoding="utf-8")).substitute(
        overview=overview,
        coverage='<p class="notice">Limited review. Check the coverage notes before relying on a gap.</p>'
                 if limited else "",
        materials="Opening brief and order under review." if has_order else "Opening brief only. No order supplied.",
        counts=" · ".join(f"{label} ({counts[key]})" for key, label in labels),
        scope="".join(scope), sources="".join(sources), packet=escape(result["packet"]),
        routes="".join(_route(row) for row in result["routes"]),
        route_options="".join(f'<option value="{escape(r["id"])}">{escape(r["id"])}</option>'
                              for r in result["routes"]),
        filters="".join(f'<option value="{key}">{label}</option>' for key, label in labels),
        findings="".join(_finding(row) for row in result["findings"]) or
                 "<p>No findings were listed for the reviewed passages.</p>",
    ).encode("utf-8")

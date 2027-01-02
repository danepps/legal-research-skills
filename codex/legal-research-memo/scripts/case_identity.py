"""Pure CourtListener identity rules. The Claude legal-research copy is authoritative.

Also bundled with Codex cite-check and legal-research-memo. A search candidate
may be inspected by a reviewer. Only a unique lookup can choose it automatically.
"""
import re


_BLANK_PAGE = re.compile(r"\b\d+\s+[A-Za-z.'’]+(?:\s+[A-Za-z.'’]+)*(?:\s*\d+(?:d|th))?"
                         r"\s+(?:_+|[-–—]+)(?![\w–—-])")


def blank_page(text):
    return isinstance(text, str) and bool(_BLANK_PAGE.search(text))


def positive_id(value):
    """CourtListener ids are positive decimal integers, sometimes serialized as strings."""
    return int(value) if re.fullmatch(r"[1-9][0-9]*", str(value)) else None


def lookup_state(result, requested=""):
    status = result.get("status")
    clusters = result.get("clusters") or []
    if status == 300 or (isinstance(clusters, list) and len(clusters) > 1):
        return "ambiguous"
    if status == 404:
        return "not_found_in_index"
    if status == 429:
        return "rate_limited"
    if (status == 200 and isinstance(clusters, list) and len(clusters) == 1
            and isinstance(clusters[0], dict) and not blank_page(requested)
            and not blank_page(result.get("citation"))):
        record = clusters[0]
        name = record.get("case_name")
        if positive_id(record.get("id")) or (isinstance(name, str) and name.strip()):
            return "matched"
    return "unresolved"


def lookup_details(result, requested=""):
    """Keep ambiguous candidates visible without attributing the first one's metadata."""
    state = lookup_state(result, requested)
    out = {"lookup_state": state}
    clusters = result.get("clusters") or []
    if state == "matched":
        record = clusters[0]
        out.update(case_name=record.get("case_name"), date_filed=record.get("date_filed"))
        cid = positive_id(record.get("id"))
        if cid:
            out["cluster_id"] = cid
        if record.get("absolute_url"):
            out["url"] = "https://www.courtlistener.com" + record["absolute_url"]
    elif isinstance(clusters, list) and clusters:
        out["candidates"] = [
            {k: c[k] for k in ("id", "case_name", "date_filed", "absolute_url", "docket_number") if k in c}
            for c in clusters if isinstance(c, dict)]
        if state == "ambiguous":
            out["ambiguous_matches"] = len(clusters)
    return out


def cluster_for_history(target, rows=None):
    """One inspected id or one successful, unambiguous response to a single citation."""
    if target.lower().startswith("cluster:"):
        cid = positive_id(target.split(":", 1)[1])
    elif (isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)
          and lookup_state(rows[0], target) == "matched"):
        cid = positive_id(rows[0]["clusters"][0].get("id"))
    else:
        cid = None
    if cid is None:
        raise ValueError("Unresolved or ambiguous case. Inspect candidates before supplying cluster:ID.")
    return cid


_DOCKET = re.compile(
    r"(?<!\d)(?:(\d+)\s*:\s*)?(\d{2})\s*-?\s*(cv|cr|mc|md|bk|ap)\s*-?\s*(\d+)\b", re.I)


def docket_core(text):
    """Search without the office or judge suffix, including forms like '04cv2688'."""
    match = _DOCKET.search(text or "")
    return "-".join(match.groups()[1:]).lower() if match else None


def docket_office(text):
    match = _DOCKET.search(text or "")
    return match[1] if match else None


def object_id(value):
    return str(value).rstrip("/").split("/")[-1] if value is not None else None


def recap_twin(packet, court_id, docket_number, linked_id):
    """Only a complete search and one distinct same-court replacement can select a docket."""
    core = docket_core(docket_number)
    office = docket_office(docket_number)
    rows = packet.get("results") or []
    count = packet.get("count")
    if packet.get("status", "checked") != "checked":
        raise ValueError("RECAP twin search unavailable")
    if (packet.get("truncated") or packet.get("next")
            or (isinstance(count, int) and count > len(rows))):
        raise ValueError("Truncated RECAP docket search. Inspect candidates before choosing a twin.")
    matches = {}
    for row in rows:
        # A scraper can omit the office. Two explicit, different offices
        # identify different dockets even when the court and number agree.
        candidate_office = docket_office(row.get("docketNumber"))
        if office and candidate_office and office != candidate_office:
            continue
        did = positive_id(object_id(row.get("docket_id")))
        if (did and did != positive_id(object_id(linked_id))
                and court_id and object_id(row.get("court_id")) == court_id
                and core and docket_core(row.get("docketNumber")) == core):
            matches[did] = row
    if len(matches) > 1:
        raise ValueError("Ambiguous RECAP docket search. Inspect candidates before choosing a twin.")
    return next(iter(matches.values()), None)


def decision_keys(row):
    """Stable links between records, including slip and bound versions of one opinion."""
    keys = []
    cid = positive_id(row.get("cluster_id"))
    if cid:
        keys.append(f"cluster:{cid}")
    date = row.get("date_filed") or row.get("date")
    if row.get("court_id") and date:
        for cite in row.get("citations") or row.get("cites") or []:
            # A series number, caption or blank page cannot link two decisions.
            if not isinstance(cite, str) or blank_page(cite) or not re.fullmatch(
                    r"\s*\d+\s+[A-Za-z].*?\s+\d+\s*", cite):
                continue
            normalized = re.sub(r"[^a-z0-9]", "", cite.casefold())
            keys.append(f"cite:{row['court_id']}:{date}:{normalized}")
    url = row.get("absolute_url") or row.get("url")
    if url:
        keys.append("url:" + url)
    return keys


def decision_key(row):
    return next(iter(decision_keys(row)), None)


def dedupe_decisions(rows):
    # Union overlapping IDs/citations, including a later row bridging two groups.
    parents = list(range(len(rows)))
    aliases = {}

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for i, row in enumerate(rows):
        for key in decision_keys(row):
            if key in aliases:
                parents[root(i)] = root(aliases[key])
            aliases[key] = i
    groups = {}
    for i, row in enumerate(rows):
        group = root(i)
        if group not in groups:
            groups[group] = dict(row)
            groups[group]["cluster_ids"] = [row["cluster_id"]] if row.get("cluster_id") is not None else []
        else:
            old = groups[group]
            if not old.get("docket_number") and row.get("docket_number"):
                old["docket_number"] = row["docket_number"]
            for field in ("routes", "signals", "opinion_ids", "citations", "cites"):
                if field in row or field in old:
                    old[field] = list(dict.fromkeys([*old.get(field, []), *row.get(field, [])]))
            if row.get("cluster_id") is not None and row["cluster_id"] not in old["cluster_ids"]:
                old["cluster_ids"].append(row["cluster_id"])
            if row.get("snippet") and row["snippet"] != old.get("snippet"):
                old["additional_snippets"] = list(dict.fromkeys([*old.get("additional_snippets", []), row["snippet"]]))
    return list(groups.values())

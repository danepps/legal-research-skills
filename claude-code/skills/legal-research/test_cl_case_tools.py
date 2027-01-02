#!/usr/bin/env python3
"""Offline tests for cl_case_tools.py's pure helpers (no network): court-level
classification, party-word extraction, name queries and phrases, docket-entry
history flags, docket-number cores, deduplication, SCOTUS-cite detection."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("clt", os.path.join(HERE, "cl_case_tools.py"))
clt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clt)

fails = 0


def check(name, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails += 1


# court levels
for cid, want in [("scotus", "scotus"), ("ca1", "circuit"), ("cadc", "circuit"), ("cafc", "circuit"),
                  ("mad", "district"), ("cand", "district"), ("nysd", "district"), ("dcd", "district"),
                  ("innd", "district"), ("mab", "bankruptcy"), ("nysb", "bankruptcy"),
                  ("ind", "state"), ("md", "state"), ("tex", "state"), ("calctapp", "state"), ("", "unknown")]:
    check(f"court_level {cid!r} -> {want}", clt.court_level(cid) == want)
check("circuit reviews district", clt.above("district", "ca1") is True)
check("scotus reviews district", clt.above("district", "scotus") is True)
check("district reviews bankruptcy", clt.above("bankruptcy", "mad") is True)
check("another district does not review a district", clt.above("district", "nysd") is False)
check("only scotus reviews a circuit", clt.above("circuit", "scotus") and not clt.above("circuit", "ca2"))
check("state origin: no federal chain", clt.above("state", "scotus") is False)

# party words / queries / phrases
n = "Students for Fair Admissions, Inc. v. President and Fellows of Harvard College"
check("party_words drops noise and keeps order", clt.party_words(n) == [["Students", "Fair"], ["Harvard", "College"]])
check("party_keys one distinctive word per side", clt.party_keys(n) == ["Students", "Harvard"])
check("name_query ANDs caseName words", clt.name_query(n) == "caseName:Students AND caseName:Harvard")
ph = clt.name_phrases(n)
check("name_phrases: full name first", ph[0] == n)
check("name_phrases: ampersand variant", "President & Fellows" in ph[1])
check("name_phrases: short form", ph[-1] == "Students v. Harvard")
check("name_phrases: Fought short form", clt.name_phrases("Fought v. City of Wilkes-Barre") == ["Fought v. City of Wilkes-Barre", "Fought v. Wilkes-Barre"])
check("In re caption has no sides", clt.name_query("In re Brayden Crook") == "caseName:Brayden")
check("empty name", clt.name_phrases("") == [] and clt.party_keys("") == [])

# history flags on docket-entry text
check("mandate flagged", "mandate" in clt.flag_entry("MANDATE of USCA as to 674 Notice of Appeal filed by SFFA. Appeal 674 Terminated"))
check("notice of appeal flagged", clt.flag_entry("NOTICE OF APPEAL 672 FINDINGS OF FACT by Students") == ["notice_of_appeal"])
check("cert granted flagged", set(clt.flag_entry("Order from the Supreme Court of the United States: The petition for a writ of certiorari is granted.")) >= {"appealed_to_supreme_court", "cert_granted"})
check("cert denied flagged", "cert_denied" in clt.flag_entry("Supreme Court order: certiorari denied"))
check("amended opinion flagged", "amended_or_substituted_opinion" in clt.flag_entry("ORDER re motion (Attachments: # 1 Amended Opinion)"))
check("errata flagged", "amended_or_substituted_opinion" in clt.flag_entry("ERRATA to opinion"))
check("Rule 59 flagged as reconsideration", "reconsideration" in clt.flag_entry("MOTION to Alter or Amend Judgment under Rule 59(e)"))
check("vacated and remanded flagged", {"vacated", "remanded"} <= set(clt.flag_entry("USCA JUDGMENT: VACATED and REMANDED")))
check("notice of appearance is routine", clt.flag_entry("NOTICE of Withdrawal of Appearance by Felicia H. Ellsworth") == [])
check("pro hac vice is routine", clt.flag_entry("MOTION for Leave to Appear Pro Hac Vice; mandate fee paid") == [])
check("plain scheduling order unflagged", clt.flag_entry("ELECTRONIC ORDER entered: scheduling conference set") == [])
check("attachments parenthetical extracted", clt.attachments_of("ORDER (Attachments: # 1 Amended Opinion, # 2 Errata) (x)") == "# 1 Amended Opinion, # 2 Errata")
check("no attachments -> empty", clt.attachments_of("ORDER entered") == "")

# docket number cores
for raw, want in [("Civil Action No. 14-cv-14176-ADB", "14-cv-14176"), ("1:14-cv-14176", "14-cv-14176"),
                  ("4:20-cr-00123-ABC", "20-cr-00123"), ("No. 2:19-cv-1234", "19-cv-1234"), ("19-2005P", None), ("", None)]:
    check(f"docket_core {raw!r} -> {want!r}", clt.docket_core(raw) == want)

# dedupe + scotus detection
rows = [{"cluster_id": 1, "case": "A v. B", "date": "2020"}, {"cluster_id": 1, "case": "A v. B (dissent)", "date": "2020"},
        {"cluster_id": None, "case": "C v. D", "date": "2021"}, {"cluster_id": None, "case": "c v d", "date": "2021"},
        {"cluster_id": 2, "case": "E v. F", "date": "2022"}]
check("dedupe_rows: cluster id merges, name and date alone do not",
      [r["case"] for r in clt.dedupe_rows(rows)] == ["A v. B", "C v. D", "c v d", "E v. F"])
check("is_scotus_cite U.S.", clt.is_scotus_cite("600 U.S. 181") and clt.is_scotus_cite("143 S. Ct. 2141") and clt.is_scotus_cite("216 L. Ed. 2d 857"))
check("is_scotus_cite lower", not clt.is_scotus_cite("980 F.3d 157") and not clt.is_scotus_cite("397 F. Supp. 3d 126"))
check("signals scan", clt.scan_signals("we conclude Roe was overruled by Dobbs and is no longer good law") == ["overruled", "no_longer_good_law"])

# merging a head (oldest-first) and a tail (newest-first) read of a long docket
head = [{"entry": 1, "date": "2017-06-02", "description": "ORDER a"}, {"entry": 2, "date": "2017-07-01", "description": "ORDER b"}]
tail = [{"entry": 9, "date": "2020-12-03", "description": "MANDATE of USCA"}, {"entry": 2, "date": "2017-07-01", "description": "ORDER b"}]
merged = clt.merge_entries(head, tail)
check("merge_entries: union in date order, no duplicate", [e["entry"] for e in merged] == [1, 2, 9])
check("merge_entries: empty tail is a no-op", clt.merge_entries(head, []) == head)

# citing: the treatment rows print before the recent-citing listing (2026-11-27). A cite-check
# history agent cut each output at 3,500 bytes and saw only the recent rows.
import argparse, contextlib, io, json  # noqa: E402
row = lambda i, snippet="": {"cluster_id": i, "case": f"Case {i} v. Other", "date": "2020-01-01", "snippet": snippet, "url": ""}
stubs = {
    "resolve_cluster": lambda case, name=None: {"cluster_id": 1, "case_name": "Mathews v. United States", "date_filed": "1988-02-24", "how": "stub"},
    "opinions_for_cluster": lambda cid: [{"id": 11}],
    "search_citing": lambda ids, terms, limit, by_date=True: (5, [row(100 + k, "x" * 2000) for k in range(5)]) if terms is None
                     else (1, [row(200, "declined to follow Mathews")]),
    "search_name_route": lambda name, date, terms, limit, by_date=True: ("q", 1, [row(300, "Mathews limited")] if terms else [row(301)]),
}
saved = {k: getattr(clt, k) for k in stubs}
for k, v in stubs.items():
    setattr(clt, k, v)
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf):
        clt.cmd_citing(argparse.Namespace(case="485 U.S. 58", name="Mathews v. United States", limit=10))
finally:
    for k, v in saved.items():
        setattr(clt, k, v)
text = buf.getvalue()
keys = list(json.loads(text))
check("citing: treatment_probe and name_search_treatment_probe come before recent_citing",
      keys.index("treatment_probe") < keys.index("recent_citing") and keys.index("name_search_treatment_probe") < keys.index("recent_citing"))
check("citing: the treatment row is inside the first 3,500 bytes", "declined to follow Mathews" in text[:3500])

# docket entries: the v4 API returns `count` as a URL (the query with count=on), not a number
# (seen live 2026-12-10). history compared it to integers: the empty-docket fallback never ran and
# a docket with entries raised TypeError.
COUNT_URL = "https://www.courtlistener.com/api/rest/v4/docket-entries/?count=on&docket=7"
entry = lambda n: {"entry_number": n, "date_filed": "2021-01-%02d" % n, "description": "ORDER", "recap_documents": []}


def stub_request(pages, total=None, fail_count=False):
    calls = []

    def fake(url, data=None, timeout=45, retries=3):
        calls.append(url)
        if "count=on" in url:
            if fail_count:
                raise ValueError("count refused")
            return {"count": total}
        return pages[sum(1 for c in calls if "count=on" not in c) - 1]
    return fake, calls


real_request = clt.request
try:
    clt.request, calls = stub_request([{"count": COUNT_URL, "next": None, "results": [entry(1), entry(2)]}], total=2)
    got = clt.fetch_entries(7, "2021-01-01", 40)
    check("entries: a URL count is followed to the number", got[0] == 2 and len(got[1]) == 2 and got[2] is False)
    check("entries: one page call and one count call", len(calls) == 2 and calls[1] == COUNT_URL)
    clt.request, calls = stub_request([{"count": COUNT_URL, "next": None, "results": []}], total=0)
    check("entries: an empty docket gives total 0 and no rows", clt.fetch_entries(7, "2021-01-01", 40) == (0, [], False))
    clt.request, calls = stub_request([{"count": COUNT_URL, "next": None, "results": [entry(k) for k in range(1, 31)]}], total=30)
    got = clt.fetch_entries(7, "2021-01-01", 10)
    check("entries: a page longer than the cap is cut and marked as having more", got[0] == 30 and len(got[1]) == 10 and got[2] is True)
    clt.request, calls = stub_request([{"count": COUNT_URL, "next": "https://www.courtlistener.com/next", "results": [entry(k) for k in range(1, 11)]}], fail_count=True)
    got = clt.fetch_entries(7, "2021-01-01", 10)
    check("entries: no total and pages left unread -> total None, more True", got[0] is None and got[2] is True)
    clt.request, calls = stub_request([{"count": COUNT_URL, "next": None, "results": [entry(1)]}], fail_count=True)
    check("entries: no total but everything read -> total is the rows read", clt.fetch_entries(7, "2021-01-01", 40)[0] == 1)
    clt.request, calls = stub_request([{"count": 3, "next": None, "results": [entry(1), entry(2), entry(3)]}])
    check("entries: an integer count is still accepted, with no extra call", clt.fetch_entries(7, "2021-01-01", 40)[0] == 3 and len(calls) == 1)
    check("entry_total: junk is None", clt.entry_total(True) is None and clt.entry_total("http://x/?count=on") is None and clt.entry_total(None) is None)
    # end to end: history on a district case whose docket has entries (the case that raised TypeError)
    def route(url, data=None, timeout=45, retries=3):
        if "/clusters/" in url:
            return {"id": 1, "case_name": "Doe v. Roe", "date_filed": "2021-01-01", "docket_id": 7, "citations": []}
        if "/dockets/" in url:
            return {"id": 7, "court_id": "nysd", "docket_number": "1:20-cv-01234"}
        if "count=on" in url:
            return {"count": 2}
        if "/docket-entries/" in url:
            return {"count": COUNT_URL, "next": None, "results": [entry(1), dict(entry(2), description="NOTICE OF APPEAL")]}
        return {"count": 0, "results": []}
    clt.request = route
    saved_rc = clt.resolve_cluster
    clt.resolve_cluster = lambda case, name=None, year=None: {"cluster_id": 1, "case_name": "Doe v. Roe", "date_filed": "2021-01-01", "how": "stub"}
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = clt.cmd_history(argparse.Namespace(case="1", name=None, year=None, max_entries=150, max_other=12, limit=10, json=True))
    finally:
        clt.resolve_cluster = saved_rc
    out = buf.getvalue()
    check("history: a docket with entries runs to the end", rc == 0)
    check("history: the count is the number and both entries were read", '"entries_after_decision": 2' in out and '"entries_read": 2' in out and '"truncated": false' in out)
finally:
    clt.request = real_request

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

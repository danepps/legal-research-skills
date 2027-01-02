"""Case candidates shared by the two standalone Cite-check packages."""
import re

# Reporters outside the form check's list, including spellings used in older
# drafts. The Bluebook JSON has T10.1 (state names), not a T1 reporter list.
_EXTRA = {"Fed.Cl.", "F.Cas.", "F.Appx.", "F.App'x.", "Fed.Appx.", "Fed.App'x.",
          "N.W.3d", "S.E.3d", "Ohio St.", "Ohio St. 2d", "Ohio St. 3d", "Mass. App. Ct.",
          "U.S.Dist.LEXIS", "U.S.App.LEXIS", "U.S.LEXIS"}
_NOMINATIVE = {"Dall.", "Cranch", "Wheat.", "Pet.", "How.", "Black", "Wall."}
_BARE = {"A.", "P.", "So."}
_BLANK = r"(?:_+|[-–—]+)(?![\w–—-])"


def _alternatives(names):
    """Allow open or closed spacing between abbreviations and before series."""
    def pattern(name):
        parts = re.findall(r"[^.\s]+\.?", name)
        return r"\s*".join(re.escape(p).replace("'", "['’]") for p in parts)
    return "|".join(pattern(n) for n in sorted(names, key=lambda n: (-len(n), n)))


def reporter_patterns(form):
    """Build once from the same reporters and state abbreviations as _rep_kind."""
    if hasattr(form, "_REPORTERS"):
        reporters = set().union(*form._REPORTERS.values())
    else:
        # A standalone Claude installation can lack the sibling form library.
        reporters = {"U.S.", "S.Ct.", "L.Ed.", "L.Ed.2d", "F.", "F.2d", "F.3d", "F.4th",
                     "F.Supp.", "F.Supp.2d", "F.Supp.3d", "F.App'x", "F.Appx", "B.R.",
                     "Fed.App'x", "Fed.Appx", "F.R.D."}
        reporters.update(base + suffix for base in ("A.", "P.", "So.", "N.E.", "N.W.", "S.E.",
                                                      "S.W.", "N.Y.S.", "Cal.Rptr.")
                         for suffix in ("", "2d", "3d"))
    states = {"Cal.", "N.Y.", "Mass.", "Va.", "Tex.", "Ill.", "Ohio", "Pa."}
    if hasattr(form, "_maps"):
        try:
            states.update(form._maps()["state_abbrs"])
        except (OSError, UnicodeError, ValueError, KeyError):
            pass  # The form check reports a missing/unreadable data file.
    # As in _rep_kind, allow a state alone or with App. and an optional
    # series. Keep the regex factored instead of listing every combination.
    series = ("2d", "3d", "4th", "5th")
    state = r"(?:%s)(?:\s*App\.)?(?:\s*(?:%s))?" % (_alternatives(states), "|".join(series))
    names = reporters | _EXTRA | _NOMINATIVE | {
        " ".join(filter(None, (st, app, suffix)))
        for st in states for app in ("", "App.") for suffix in ("", *series)
    }
    official = _alternatives((reporters | _EXTRA) - _BARE) + "|" + state
    bare = _alternatives(_BARE)
    ordinary = official + "|" + _alternatives(_NOMINATIVE)
    any_reporter = ordinary + "|" + bare

    # Both orders of a parallel nominative cite have one lookup identity:
    # "4 Wheat. (17 U.S.) 316" and "17 U.S. (4 Wheat.) 316" -> "17 U.S. 316".
    vol = r"\b\d{1,4}\s+"
    page = r"\d{1,10}\b"
    inverted = (vol + r"[A-Z][\w.'’]{0,12}\.?\s+\((?P<official>" + vol +
                r"(?:" + official + r"))\)\s+(?P<page>" + page + ")")
    full = vol + r"(?:" + ordinary + r")\s+(?P<parallel>\([^)]{1,24}\)\s+)?" + page
    # A short reporter name in "Vol. 3 A. 5" is not a legal citation.
    regional = (r"(?<!Vol\.\s)(?<!vol\.\s)(?<!No\.\s)(?<!\bat\s)" + vol +
                r"(?:" + bare + r")\s+" + page + r"(?=\s*[,();.]|\s+at\b|\s*$)")
    blank = vol + r"(?:" + any_reporter + r")\s+" + _BLANK
    westlaw = r"\b(?:18|19|20)\d{2}\s+WL\s+\d+\b"
    cases = re.compile("|".join((inverted, full, regional, blank, westlaw)))
    # The short-cite and pincite readers also recognize Westlaw references.
    return names, any_reporter + "|WL", cases, re.compile(blank)

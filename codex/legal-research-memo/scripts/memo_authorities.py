"""Match a rendered citation to the authority and address recorded in this run's ledger."""
import re
from array import array
from collections import defaultdict
from ipaddress import IPv4Address

from memo_markdown import attributes, decode_entities, delink, excluded_address, sentences, sentence_ends


CITE_TRIPLE = re.compile(r"""\b(\d{1,3})\s+(U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?|F\.\s?App'?x|B\.R\.|So\.(?:\s?[23]d)?|P\.(?:\s?[23]d)?|A\.(?:\s?[23]d)?|N\.[EW]\.(?:\s?[23]d)?|S\.[EW]\.(?:\s?[23]d)?|N\.Y\.S\.(?:\s?[23]d)?|Cal\.\s?(?:App\.\s?)?[2-5]th)\s+(?:\([^)]{1,20}\)\s+)?(\d{1,5})\b""")
OWN_CUT = re.compile(r"""\s*[(\[]\s*(?:quoting|citing|quoted in|cited in|in turn quoting|internal quotation)\b|,?\s*\b(?:aff'?d|rev'?d|vacated|cert\.\s*(?:denied|granted|dismissed)|overruled|abrogated|superseded|aff'?g|rev'?g)\b|;""", re.I)
PLAIN_TITLE = re.compile(r"""^([A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){1,3}(?:\s+(?:&|and)\s+[A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){1,3})?),\s+([^,()\d*]{12,200}?)\s*(?:,|\(|$)""")
SHORT_LOOSE = re.compile(r"""\b(\d{1,3})\s+([A-Z][A-Za-z0-9.' ]{0,18}?)\s*,?\s+at\s+(\d{1,5})\b""")
JOURNAL_G = re.compile(r"""\b(\d{1,4})\s+((?:(?:[A-Z][A-Za-z0-9_.&'’]*|on|of|the|and|for|&)\s+){1,7}?)(\d{1,5})\b""")
PERIODICAL = re.compile(r"""\b(?:L\.|Rev\.|J\.|Q\.|Law\b|Journal|Review)""")
SIGNAL_WORDS = re.compile(r"""^(?:(?:see(?: also| generally)?|e\.g\.|cf\.|compare|accord|contra|but(?: see| cf\.)?|and|with|also)[,]?\s+)+""", re.I)
YEAR_G = re.compile(r"""\b(?:1[5-9]|20)\d\d\b""")
AUTOLINK_G = re.compile(r"""<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^<>\s]*)>|<([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+)>""")
ADDRESS = re.compile(r"""(^|[^A-Za-z0-9+.\-/@\\])((?:[A-Za-z][A-Za-z0-9+.\-]{0,31}:\/\/|www\.)[^\s<>"\x60|\]-]+|(?:mailto|javascript|vbscript|data|file|tel|sms):[^\s<>"\x60|\]-]+)""", re.I)
GENERIC_PARTY = {'commonwealth', 'doe', 'ex parte', 'in re', 'jane doe', 'john doe', 'people', 'state', 'the state',
 'united states', 'united states of america', 'unknown'}
STATE_ABBR = {'new hampshire': 'nh',
 'new jersey': 'nj',
 'new mexico': 'nm',
 'new york': 'ny',
 'north carolina': 'nc',
 'north dakota': 'nd',
 'rhode island': 'ri',
 'south carolina': 'sc',
 'south dakota': 'sd',
 'west virginia': 'wva',
 'district of columbia': 'dc',
 'alabama': 'ala',
 'arizona': 'ariz',
 'arkansas': 'ark',
 'california': 'cal',
 'colorado': 'colo',
 'connecticut': 'conn',
 'delaware': 'del',
 'florida': 'fla',
 'georgia': 'ga',
 'hawaii': 'haw',
 'illinois': 'ill',
 'indiana': 'ind',
 'kansas': 'kan',
 'kentucky': 'ky',
 'louisiana': 'la',
 'maine': 'me',
 'maryland': 'md',
 'massachusetts': 'mass',
 'michigan': 'mich',
 'minnesota': 'minn',
 'mississippi': 'miss',
 'missouri': 'mo',
 'montana': 'mont',
 'nebraska': 'neb',
 'nevada': 'nev',
 'oklahoma': 'okla',
 'oregon': 'or',
 'pennsylvania': 'pa',
 'tennessee': 'tenn',
 'texas': 'tex',
 'vermont': 'vt',
 'virginia': 'va',
 'washington': 'wash',
 'wisconsin': 'wis',
 'wyoming': 'wyo'}
CODE_WORD = {'statutes': 'stat',
 'statute': 'stat',
 'revised': 'rev',
 'general': 'gen',
 'consolidated': 'consol',
 'compiled': 'comp',
 'annotated': '',
 'ann': ''}
ORDINAL_WORDS = {'first': 1,
 'second': 2,
 'third': 3,
 'fourth': 4,
 'fifth': 5,
 'sixth': 6,
 'seventh': 7,
 'eighth': 8,
 'ninth': 9,
 'tenth': 10,
 'eleventh': 11,
 'twelfth': 12,
 'thirteenth': 13,
 'fourteenth': 14,
 'fifteenth': 15,
 'sixteenth': 16,
 'seventeenth': 17,
 'eighteenth': 18,
 'nineteenth': 19,
 'twentieth': 20}
FORMAT_WORDS = {'digital', 'e-book', 'ebook', 'electronic', 'hardback', 'hardcover', 'kindle', 'paperback', 'pbk', 'repr',
 'reprint'}
ED_DESIGNATORS = {'abridged', 'abridgement', 'american', 'anniversary', 'annotated', 'british', 'centennial', 'classic',
 'college', 'complete', 'concise', 'critical', 'definitive', 'deluxe', 'english', 'expanded', 'illustrated',
 'international', 'library', 'new', 'pocket', 'popular', 'revised', 'school', 'special', 'standard',
 'student', 'students', 'teacher', "teacher's", 'teachers', 'uk', 'unabridged', 'updated', 'us'}
MONTHS_ALL = {'apr', 'april', 'aug', 'august', 'dec', 'december', 'feb', 'february', 'jan', 'january', 'jul', 'july',
 'jun', 'june', 'mar', 'march', 'may', 'nov', 'november', 'oct', 'october', 'sep', 'sept', 'september'}
NAME_PARTICLE = {'van', 'von', 'da', 'du', 'la', 'bin', 'der', 'den', 'le', 'del', 'de', 'di', 'ibn'}
AUTHOR_OPENERS = {'a', 'accord', 'accordingly', 'after', 'also', 'although', 'an', 'and', 'as', 'because', 'before', 'but',
 'by', 'cf', 'compare', 'contra', 'for', 'from', 'further', 'furthermore', 'generally', 'here', 'however',
 'if', 'in', 'indeed', 'moreover', 'of', 'on', 'or', 'see', 'similarly', 'since', 'so', 'that', 'the', 'then',
 'there', 'these', 'this', 'those', 'thus', 'to', 'under', 'when', 'where', 'which', 'while', 'with'}
OPENERS = {'accord', 'after', 'also', 'although', 'and', 'applying', 'as', 'because', 'before', 'both', 'but', 'by',
 'cf', 'citing', 'compare', 'contra', 'discussing', 'eg', 'following', 'from', 'here', 'holding', 'ibid',
 'id', 'if', 'in', 'like', 'of', 'per', 'quoting', 'see', 'since', 'so', 'that', 'the', 'then', 'there',
 'this', 'thus', 'to', 'under', 'unlike', 'when', 'where', 'whether', 'which', 'while', 'with'}
TRIPLE = re.compile(r"\b(\d{1,3})\s+([A-Z][A-Za-z.' ]{0,18}?)\s+(\d{1,5})\b")
SECTION = re.compile(r"(?:§+|\bsec(?:tion|s?\.)\s)\s*(\d[\w.:-]*(?:\([A-Za-z0-9]{1,4}\))*)", re.I | re.ASCII)
FEDERAL = re.compile(r"\b(\d{1,3})\s+(U\.?\s?S\.?\s?C|C\.?\s?F\.?\s?R)\.?\s*(?:A\.?\s*)?§+\s*([0-9][\w.-]*(?:\([A-Za-z0-9]{1,4}\))*)", re.ASCII)
STATES = re.compile(r"\b(?:" + "|".join(STATE_ABBR) + r")\b")
ED_HIT = re.compile(r"(?<![^\W_])(ed|edn|edition|eds)(?![^\W_])\.?", re.I)
PARENS = re.compile(r"\([^()\n]{0,200}\)")
CAPTION = re.compile(r"\sv\s|^(?:in re|ex parte|in the matter of|matter of)\s")
DATE_WORDS = MONTHS_ALL | FORMAT_WORDS | ORDINAL_WORDS.keys() | set("supp ed eds edn edition rev revised st nd rd th book and de la le van von der du del di da".split())
EXPLAINS = re.compile(r"\s*(?:discussing|discussed|noting|noted|holding|held|quoting|quoted|citing|cited|explaining|describing|finding|concluding|stating|observing|arguing|recognizing|addressing|applying|rejecting|adopting|reaffirming|construing|interpreting|criticizing|emphasizing|suggesting|see|cf|e\.g|as|on|in|at|for|by|from|after|before|since|during|about|regarding|concerning)(?![^\W\d_])", re.I)
HTML_TAG = re.compile(r"""</?[A-Za-z][A-Za-z0-9:-]*(?:\s(?:"[^"]*"|'[^']*'|[^<>"'])*)?/?>""")
REF_LINK = re.compile(r"\[(?!\^)((?:\\.|[^\\\[\]\n])*)\]\[(?:\\.|[^\\\[\]\n])*\]")
SHORT_STRICT = re.compile(CITE_TRIPLE.pattern.replace(r"\s+(?:\([^)]{1,20}\)\s+)?(\d{1,5})\b", r"\s*,?\s+at\s+(\d{1,5})\b"))


def no_address(text):
    text = delink(text)
    if "<" in text:
        def alt(m):
            if m[0][:4].lower() == "<img":
                return next((decode_entities(v) for k, v in attributes(m[0]) if k == "alt"), "")
            return ""
        text = HTML_TAG.sub(alt, text)
    if "][" in text:
        text = REF_LINK.sub(r"\1", text)
    text = AUTOLINK_G.sub("", text)
    text = ADDRESS.sub(r"\1", text)
    text = re.sub(r"[\ue000-\ue003]|\(\s*\)", "", text)
    text = re.sub(r"(?<!\s)\s+([,.;:)])", r"\1", text)
    text = re.sub(r"(?:,\s*)+(?=[,.;)]|$)", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def key(m):
    return f"{m[1]} {re.sub('[^a-z0-9]', '', m[2].lower())} {m[3]}"


def section_key(text):
    head, start, tail = text.partition("(")
    return head.rstrip(".:-").lower() + start + tail


def text_keys(text):
    text = delink(text)
    keys = {key(m) for rx in (CITE_TRIPLE, TRIPLE) for m in rx.finditer(text)}
    for m in SECTION.finditer(text):
        words = []
        for token in reversed(text[max(0, m.start()-80):m.start()].split()):
            if len(words) == 6 or token.endswith((",", ";", ":")) or not re.match(r"[A-Z&]", token):
                break
            words.append(token)
        name = re.sub("[.'’]", "", " ".join(reversed(words)).lower())
        name = STATES.sub(lambda hit: STATE_ABBR[hit[0]], name)
        code = [w for token in name.split() if (w := CODE_WORD.get(token, token))][-3:]
        if code and not {"usc", "usca", "uscs", "cfr"}.intersection(code):
            keys.add(f"stat {' '.join(code)} {section_key(m[1])}")
    for m in FEDERAL.finditer(text):
        code = re.sub(r"[^A-Za-z]", "", m[2]).lower()
        keys.add(f"{code} {m[1]} {section_key(m[3])}")
    return keys


def journals(text):
    return (m for m in JOURNAL_G.finditer(text) if PERIODICAL.search(m[2]) and
            not re.search(r"\bNos?\.\s?$", text[max(0, m.start()-5):m.start()]))


def name_keys(text):
    lead = re.split(r",\s*(?=\d|No\.)|\s+\(", text, 1)[0].translate(str.maketrans("", "", "*_"))
    first = norm(lead.split(",")[0])
    whole = [first] if " " in first and len(first.replace(" ", "")) >= 6 and first not in GENERIC_PARTY else []
    if not re.search(r"\sv\.?\s", lead):
        return whole
    parties = [norm(p) for p in re.split(r"\s+v\.?\s+", lead)]
    return list(dict.fromkeys([norm(lead), *whole, *(p for p in parties if len(p.replace(" ", "")) >= 4 and p not in GENERIC_PARTY)]))


def names_in(text):
    text = re.sub(r",?\s+et\s+al\.?\s*$", "", text.translate(str.maketrans("", "", "*_")), flags=re.I)
    return [part.split() for part in re.split(r"\s*,\s*(?:and\s+|&\s*)?|\s+&\s+|\s+and\s+", text) if part.strip()]


def ordinal(word):
    m = re.fullmatch(r"(\d{1,3})(?:st|nd|rd|th|d)", word)
    return int(m[1]) if m else ORDINAL_WORDS.get(word)


def name_token(word):
    return (word[:1].isupper() and bool(re.fullmatch(r"[^\W\d_](?:[^\W\d_]|['’-])*\.?", word)) or
            bool(re.fullmatch(r"(?:[^\W\d_]\.)+", word)) and word.isupper())


def read_edition(text):
    result = set()
    # The punctuation between edition statements bounds both the words read and the work per hit.
    for seg in re.finditer(r"[^(),;]+", text):
        part = seg[0]
        for hit in ED_HIT.finditer(part):
            before = part[:hit.start()].strip()
            words = before.split()
            lower = [w.lower().removesuffix(".") for w in words]
            rest = part[hit.end():].strip()
            editors = (any(name_token(w) and len(w.rstrip(".")) > 1 and "." not in w.rstrip(".") for w in words)
                       and all((name_token(w) or w in NAME_PARTICLE or w in {"&", "and"}) and
                               not ordinal(v) and v not in ED_DESIGNATORS for w, v in zip(words, lower)))
            unread = ("unread", (norm(before)+" ed").strip())
            if hit[1].lower() == "eds":
                if not editors or rest:
                    result.add(unread)
            elif not all(YEAR_G.fullmatch(w) or re.fullmatch(r"\d{1,2},?", w) or w.lower().rstrip(".") in MONTHS_ALL for w in rest.split()):
                result.add(("unread", norm(before+" ed "+rest)))
            elif len(lower) == 1 and ordinal(lower[0]):
                result.add(("number", ordinal(lower[0])))
            elif lower and FORMAT_WORDS.issuperset(lower):
                continue
            elif lower in (["rev"], ["revised"]):
                result.add(("revised", ""))
            elif not (text.startswith(",", seg.end()) and not rest and editors):
                result.add(unread)
    return result


def date_paren(p):
    if not YEAR_G.search(p) or EXPLAINS.match(p[1:]):
        return False
    return all(w in DATE_WORDS for w in re.findall(r"(?<![^\W\d_])([^\W\d_]{2,})(?![^\W\d_])", p) if w[0].islower())


def citation_dates(label, after):
    parens = PARENS.findall(label)
    p = after.find("(")
    if 0 <= p <= 120 and not re.search(r"[;:!?]|(?:^|[\s,])[a-z]{3,}(?![a-z.])", after[:p]):
        first = PARENS.match(after, p)
        if first:
            parens.append(first[0])
    return " ".join(p for p in parens if date_paren(p))


def edition_fits(work, edition, text, dates=None):
    own = set(YEAR_G.findall(text if dates is None else dates))
    prose = set(YEAR_G.findall(text)) if dates is not None else set()
    if edition:
        kind, value = next(iter(edition))
        listed = work.edition
        if kind == "unread":
            if edition != listed:
                return False
        elif any(k == "unread" for k, _ in listed):
            return False
        elif kind == "number" and (("revised", "") in listed or listed and not edition.intersection(listed)):
            return False
        elif kind == "revised" and any(k == "number" for k, _ in listed):
            return False
    if own:
        return not work.years or bool(own & work.years)
    if prose and work.years and not work.years & prose:
        return "prose"
    return True if edition else None


def author_slot(clause):
    text = " ".join(SIGNAL_WORDS.sub("", clause.lstrip(" \t\n,;.")).split())
    if not re.search(r"(?:,|['’]s)$", text):
        return None
    body = re.sub(r"(?:,|['’]s)$", "", text).strip()
    if not any(w[0].isupper() and w.lower().rstrip(".,") not in AUTHOR_OPENERS for w in body.split()):
        return None
    people = names_in(body)
    if people and all(len(p) <= 6 and name_token(p[-1]) and all(name_token(w) or w in NAME_PARTICLE for w in p) for p in people):
        return people
    return norm(body)


def author_fits(stated, work):
    if isinstance(stated, str):
        return stated == work.author
    return all(any(p[-1].lower().rstrip(".") == q[-1].lower().rstrip(".") and
                   (len(p) == 1 or p[0][0].lower() == q[0][0].lower()) for q in work.people) for p in stated)


HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.?", re.I | re.ASCII)
WEB = re.compile(r"(https?)://([^/?#:]+)(?::([0-9]{1,5}))?([/?#].*)?", re.I | re.ASCII)


def link_dest(url):
    return url.replace("(", "%28").replace(")", "%29")


def origin_host(host):
    """Match URL.origin for a dotted numeric host, including short IPv4 and octal components."""
    parts = host.rstrip(".").split(".")
    if not re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]*)", parts[-1]):
        return host
    if len(parts) > 4:
        return None
    numbers = []
    for part in parts:
        if part.startswith("0x"):
            digits, base = part[2:] or "0", 16
            if not re.fullmatch(r"[0-9a-f]+", digits):
                return None
        elif part.startswith("0"):
            digits, base = part, 8
        elif part.isdecimal():
            digits, base = part, 10
        else:
            return None
        try:
            numbers.append(int(digits, base))
        except ValueError:
            return None
    if any(n > 255 for n in numbers[:-1]) or numbers[-1] >= 256 ** (5-len(parts)):
        return None
    return str(IPv4Address(numbers[-1] + sum(n << (24-8*i) for i, n in enumerate(numbers[:-1]))))


def address_key(url):
    if not isinstance(url, str) or len(url) > 2000 or re.search(r'[\s<>"\\`\x00-\x1f\x7f]', url):
        return None
    if len(url.encode("utf-16-le", errors="surrogatepass")) > 4000:
        return None
    m = WEB.fullmatch(url)
    if not m or not HOST.fullmatch(m[2]):
        return None
    scheme, host, port, tail = m.groups()
    host, scheme, tail = host.lower(), scheme.lower(), tail or ""
    if re.search(r"(?:^|\.)courtlistener\.com\.?$", host) and re.match(r"/api(?:[/?#]|$)", tail, re.I):
        return None
    if port and int(port) > 65535:
        return None
    host = origin_host(host)
    if host is None:
        return None
    origin = scheme + "://" + host
    if port and int(port) != {"http":80, "https":443}[scheme]:
        origin += ":" + str(int(port))
    return origin + link_dest(tail)


def host_of(url):
    m = WEB.fullmatch(url)
    return m[2].lower().removeprefix("www.") if m else ""


class Work:
    def __init__(self, source):
        self.citation = source.get("citation") or ""
        self.location = source.get("location") or ""
        self.zotero = source.get("zotero_item_key")
        full = delink(self.citation)
        cut = OWN_CUT.search(full)
        self.own = full[:cut.start()] if cut and cut.start() else full
        self.keys = text_keys(self.own)
        self.names = name_keys(self.own)
        self.caption = self.names[0] if self.names and CAPTION.search(self.names[0]) else ""
        plain = PLAIN_TITLE.match(self.own) if "*" not in self.own else None
        italics = re.search(r"\*([^*\n]{12,200})\*", self.own)
        title = italics[1] if italics else plain[2] if plain else ""
        self.title = norm(title) if not re.search(r"\bv\.\s", title) else ""
        author = self.own[:self.own.index("*")] if self.own.find("*") > 0 else plain[1] if plain else ""
        self.author = norm(author)
        self.people = names_in(author.rstrip(" ,"))
        tail = self.own.rsplit("*", 1)[-1]
        self.edition = read_edition(tail)
        self.years = set(YEAR_G.findall(" ".join(re.findall(r"\(([^()]*)\)", tail))))
        m = re.search(r"\b(\d+)\s*(?:st|nd|rd|th|d)\s+ed\b", tail, re.I)
        self.number = int(m[1]) if m else None
        self.urls = {}

    def same(self, other):
        if self.keys and other.keys:
            return bool(self.keys & other.keys)
        if norm(self.own) and norm(self.own) == norm(other.own):
            return True
        return bool(self.title and self.title == other.title
                    and not (self.author and other.author and self.author != other.author)
                    and not (self.number and other.number and self.number != other.number)
                    and not (self.years and other.years and not self.years & other.years))


class Authorities:
    def __init__(self, sources, excluded=()):
        for i, source in enumerate(sources, 1):
            if not isinstance(source, dict) or not isinstance(source.get("citation"), str) or not source["citation"].strip():
                raise ValueError(f"source ledger row {i} needs an identifying citation")
            urls = source.get("urls")
            if urls is not None and (not isinstance(urls, list) or not all(isinstance(u, str) for u in urls)):
                raise ValueError(f"source ledger row {i} needs a list of text addresses in urls")
            if any(source.get(k) is not None and not isinstance(source[k], str) for k in ("location", "url", "record_url")):
                raise ValueError(f"source ledger row {i} has an unreadable address")
        self.works = [Work(s) for s in sources]
        urls = defaultdict(dict)
        excluded_citations = set()
        for src, work in zip(sources, self.works):
            for candidate in (src.get("location"), src.get("url"), src.get("record_url"), *(src.get("urls") or [])):
                url = (candidate or "").strip()
                if excluded_address(url, excluded):
                    excluded_citations.add(delink(work.citation))
                    continue
                k = address_key(url)
                if k:
                    urls[delink(work.citation)].setdefault(k, url)
        self.owners = defaultdict(set)
        self.names, self.titles = defaultdict(list), defaultdict(list)
        for work in self.works:
            work.urls = urls[delink(work.citation)]
            work.excluded_only = not work.urls and delink(work.citation) in excluded_citations
            for k in work.urls:
                self.owners[k].add(work)
            for label, index in [*((n, self.names) for n in work.names), (work.title, self.titles)]:
                if label and not any(work.same(w) for w in index[label]):
                    index[label].append(work)

    def short(self, m):
        volume, reporter, page = key(m).split()
        prefix = f"{volume} {reporter} "
        best, first = None, -1
        for work in self.works:
            for k in work.keys:
                if k.startswith(prefix):
                    start = int(k[len(prefix):])
                    if first < start <= int(page):
                        best, first = work, start
        return best

    def identify(self, label, after, before=""):
        """Return a work, or the following citation keys only if the label identified no work."""
        words = no_address(label)
        name = norm(SIGNAL_WORDS.sub("", words.translate(str.maketrans("", "", "*_"))))
        rest = after.lstrip(" ,")
        p = PARENS.match(rest)
        if re.match(r"[\d§]", rest) or p and ED_HIT.search(p[0]):
            after = rest
        else:
            after = p[0] if p and YEAR_G.search(p[0]) else ""
        keys = text_keys(after)
        if not name:
            return None, keys
        if "*" in words or "_" in words:
            tail = words[max(words.rfind("*"), words.rfind("_"))+1:]
        else:
            tail = words[words.find(", "):] if ", " in words else ""
        edition = read_edition(" ; ".join([after, *PARENS.findall(words), tail]))
        if len(edition) > 1:
            return None, set()
        wkeys = text_keys(words)
        short_labels = [self.short(m) for m in SHORT_LOOSE.finditer(words)]
        short_after = [self.short(m) for m in SHORT_LOOSE.finditer(after)]
        candidates = []
        for w in self.works:
            if ((wkeys and wkeys <= w.keys) or w in short_labels or name in (w.caption, w.title)
                    or not w.title and not wkeys and name in w.names):
                if not any(w.same(other) for other in candidates):
                    candidates.append(w)
        if not candidates:
            return None, keys
        dates = citation_dates(words, after)
        fits = {w: edition_fits(w, edition, words+" "+after, dates) for w in candidates}
        candidates = [w for w in candidates if fits[w] is not False]
        if "prose" in fits.values() or not candidates:
            return None, set()
        if len(candidates) > 1 and all(w.title for w in candidates):
            candidates = [w for w in candidates if fits[w] is True]
            if len(candidates) != 1:
                return None, set()
        cited = {w for w in self.works if w.keys & keys} | {w for w in short_after if w}
        shared_name = len(candidates) > 1
        if shared_name:
            candidates = [w for w in candidates if any(w.same(c) for c in cited)]
        if len(candidates) != 1:
            return None, set()
        w = candidates[0]
        caption = re.split(r",\s*(?=\d|No\.)|\s\(", SIGNAL_WORDS.sub("", delink(words).translate(str.maketrans("", "", "*_"))), 1)[0].strip()
        if (re.search(r"\sv\.?\s", caption) or CAPTION.match(norm(caption))) and norm(caption) != w.caption:
            return None, set()
        if (re.search(r"[(\[]\s*(?:quoting|citing|quoted in|cited in)\b", words, re.I)
                or any((wkeys - w.keys) & other.keys for other in self.works if not w.same(other))
                or any(other is None or not w.same(other) for other in [*short_labels, *short_after])
                or (keys or cited) and not any(w.same(other) for other in cited)
                or not shared_name and not w.title and name != w.caption and not wkeys and len(self.names[name]) > 1):
            return None, set()
        author = author_slot(before)
        if author and w.title and not author_fits(author, w):
            return None, set()
        return w, set()

    def tie(self, key, label, after, before=""):
        owners = self.owners.get(key, ())
        work, keys = self.identify(label, after, before)
        if work is not None:
            return work if work in owners else "other"
        if keys and owners and not any(w.keys & keys for w in owners):
            return "other"
        return None


def clause_before(text, at):
    prefix = text[max(0, at-300):at]
    start = max(prefix.rfind(ch) for ch in ";:()[]") + 1
    parts = list(sentences(prefix[start:]))
    return (parts[-1] if parts else "").translate(str.maketrans("", "", "*_"))


class CitationContext:
    """Index punctuation once per unit, including sentence ends shared by adjacent links."""
    def __init__(self, text):
        self.text = text.replace("\n", " ")
        limits = {m.start(): m.start() for m in re.finditer(r"[;|\[]|\(\s*(?:quoting|citing)\b", self.text, re.I)}
        for m in sentence_ends(self.text):
            limits[m.start()] = m.start()+1
        length = len(text)
        self.stop = array("l", [length]) * (length+1)
        stop = length
        for pos in range(length-1, -1, -1):
            stop = limits.get(pos, stop)
            self.stop[pos] = stop
        # Every citation key needs an uppercase publication/code word, an ampersand,
        # or a section sign. A bare URL with none following cannot name another work.
        self.last_key_char = max((m.start() for m in re.finditer(r"[A-Z&§]", text)), default=-1)
        self.remaining = 16 * length

    def following(self, end, bare):
        if bare and end > self.last_key_char:
            return ""
        stop = self.stop[end]
        self.remaining -= stop-end
        if self.remaining < 0:
            raise ValueError("overlapping citation contexts cannot be resolved; separate the citations into sentences")
        return self.text[end:stop]


def context_after(unit, end, bare=False):
    # Ordinary prose and the next link cannot begin the immediately following citation.
    if not re.compile(r"[ ,\n]*(?=[0-9§(])").match(unit.text, end):
        return ""
    if unit.citation_context is None:
        unit.citation_context = CitationContext(unit.text)
    return unit.citation_context.following(end, bare)


def named_works(authorities, text):
    keys = text_keys(text)
    short = {authorities.short(m) for m in SHORT_LOOSE.finditer(text)}
    words = " "+re.sub(r"[^A-Za-z0-9]+", " ", text).strip()+" "
    lower = words.lower()

    def named(w):
        if w in short or w.keys & keys:
            return True
        if w.caption and len(authorities.names[w.caption]) == 1:
            for m in re.finditer(" "+re.escape(w.caption)+"(?= )", lower):
                end = m.start()
                previous = words[words.rfind(" ", 0, end)+1:end]
                if not previous[:1].isupper() or previous.lower() in OPENERS:
                    return True
        if w.keys:
            return False
        if w.title and " "+w.title+" " in lower:
            if len(authorities.titles[w.title]) <= 1:
                return True
            for m in re.finditer(" "+re.escape(w.title)+"(?= )", lower):
                near = lower[m.end():m.end()+30]
                editions = {("number", int(n)) for n in re.findall(r"\b(\d+)\s*(?:st|nd|rd|th|d)\s+ed\b", near)}
                fit = edition_fits(w, editions, near)
                if fit is True or fit is None and w.author and " "+w.author+" " in lower[max(0, m.start()-60):m.start()+1]:
                    return True
            return False
        lead = norm(w.own.split(",")[0])
        return " " in lead and " "+lead+" " in lower

    seen = set()
    for w in authorities.works:
        if w.citation not in seen and named(w):
            seen.add(w.citation)
            yield w


def unlisted_count(authorities, text):
    listed = {k for w in authorities.works for k in w.keys}
    reporters = list(CITE_TRIPLE.finditer(text))
    clusters = []
    last = 0
    for m in reporters:
        if clusters and re.fullmatch(r",\s*(?:\d{1,5}(?:[-–]\d{1,5})?,\s*)?", text[last:m.start()]):
            clusters[-1].append(key(m))
        else:
            clusters.append([key(m)])
        last = m.end()
    missing = {c[0] for c in clusters if listed.isdisjoint(c)}
    volumes = {" ".join(k.split()[:2]) for k in [*listed, *(k for c in clusters for k in c)]}
    for m in SHORT_STRICT.finditer(text):
        volume = key(m).rsplit(" ", 1)[0]
        if volume not in volumes:
            missing.add(volume+" at")
    listed_journals = {key(m) for w in authorities.works for m in journals(w.own)}
    i = 0
    for m in journals(text):
        while i < len(reporters) and reporters[i].end() <= m.start():
            i += 1
        if i < len(reporters) and reporters[i].start() < m.end():
            continue
        k = key(m)
        if k not in listed_journals and k not in listed:
            missing.add(k)
    for k in text_keys(text) - listed:
        if k.startswith(("usc ", "cfr ")) or (k.startswith("stat ") and not k.startswith("stat id ")
            and re.search(r"\b(?:code|stat|laws?|rev|comp|gen|consol|regs?|admin|ordinances?|rules?)\b", k)):
            missing.add(k)
    return len(missing)

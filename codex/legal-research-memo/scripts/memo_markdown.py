"""Read the rendered Markdown spans used by both the finishing guard and the link check."""
import re
import string
import unicodedata
from array import array
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from urllib.parse import unquote


MD_LINK = re.compile(r"""(!?)\[(?!\^)((?:\\.|[^\\[\]\n]|\n(?![ \t]*\n)|\[(?:\\.|[^\\[\]\n])*\](?!\())*)\]\(\s*(<(?:\\.|[^\\<>\n])*>|(?:\\.|[^\\\s()<>]|\((?:\\.|[^\\\s()<>])*\))+)(?:\s+(?:"(?:\\.|[^\\"\n])*"|'(?:\\.|[^\\'\n])*'|\((?:\\.|[^\\()\n])*\)|“[^”\n]*”|‘[^’\n]*’))?\s*\)""")
OPEN_TAG = re.compile(r"""<([A-Za-z][A-Za-z0-9-]*)((?:\s+[A-Za-z_:][A-Za-z0-9_.:-]*(?:\s*=\s*(?:[^\s"'=<>`]+|'[^']*'|"[^"]*"))?)*)\s*/?>""")
CLOSE_TAG = re.compile(r"""</([A-Za-z][A-Za-z0-9-]*)\s*>""")
HTML_OTHER = re.compile(r"""(?:<!-->|<!--->|<!--[\s\S]*?-->|<\?[\s\S]*?\?>|<![A-Za-z][^>]*>|<!\[CDATA\[[\s\S]*?\]\]>)""")
THEMATIC = re.compile(r"""^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$""")
ATX = re.compile(r"""^ {0,3}(#{1,6})(?:[ \t]+|$)""")
FENCE_OPEN = re.compile(r"""^( {0,3})(`{3,}|~{3,})(.*)$""")
DELIM_ROW = re.compile(r"""^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$""")
PIN = re.compile(r"""(\b\d{1,4}\s+[A-Z][A-Za-z0-9.']*(?:\s+[A-Z0-9][A-Za-z0-9.']*){0,3}\s+\d{1,5})(?:,\s*\d{1,5}(?:\s*[-–]\s*\d{1,5})?)?(?=$|[\s,;.)\]])|(\bat\s+)\d{1,5}(?:\s*[-–]\s*\d{1,5})?(?=$|[\s,;.)\]])""")
SENT_END = re.compile(r"""[.!?]["”’)\]*_]*\s+(?=[\[*_“"‘'(]*[A-Z])""")
BLOCK_TAGS = set("address article aside base basefont blockquote body caption center col colgroup dd details dialog dir div dl dt fieldset figcaption figure footer form frame frameset h1 h2 h3 h4 h5 h6 head header hr html iframe legend li link main menu menuitem nav noframes ol optgroup option p param search section summary table tbody td tfoot th thead title tr track ul".split())
URL_ATTRS = set("href src srcset action formaction poster cite background longdesc data xlink:href ping manifest codebase lowsrc dynsrc icon usemap".split())
ENTITIES = {'colon': ':', 'sol': '/', 'period': '.', 'lpar': '(', 'rpar': ')', 'amp': '&', 'quot': '"', 'apos': "'", 'lt': '<', 'gt': '>', 'num': '#', 'percnt': '%', 'commat': '@', 'lsqb': '[', 'rsqb': ']', 'lbrack': '[', 'rbrack': ']', 'excl': '!', 'quest': '?', 'equals': '=', 'plus': '+', 'hyphen': '-', 'dash': '-', 'bsol': '\\', 'comma': ',', 'semi': ';', 'ast': '*', 'lowbar': '_', 'grave': '`', 'tilde': '~', 'dollar': '$', 'verbar': '|', 'lcub': '{', 'rcub': '}', 'nbsp': '\xa0', 'Tab': '\t', 'NewLine': '\n'}


def decode_entities(text):
    def entity(match):
        dec, hex_value, name = match.groups()
        if name:
            return ENTITIES.get(name, match[0])
        value = int(dec or hex_value, 10 if dec else 16)
        return chr(value) if 0 < value <= 0x10ffff else "\ufffd"

    return re.sub(r"&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([A-Za-z][A-Za-z0-9]{1,31}));", entity, text)


def decode_md(text):
    return decode_entities(re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text))


def bare_dest(text):
    text = text.strip()
    return text[1:-1].strip() if text.startswith("<") and text.endswith(">") else text


def delink(text):
    return MD_LINK.sub(r"\2", text) if "](" in text else text


def label_key(text):
    return " ".join(text.split()).lower()


ATTR = re.compile(r"""\s+([A-Za-z_:][A-Za-z0-9_.:-]*)(?:\s*=\s*([^\s"'=<>`]+|'[^']*'|"[^"]*"))?""")
WS = re.compile(r"[ \t]*(?:\n[ \t]*)?")
ANGLE_DEST = re.compile(r"<(?:\\.|[^\\<>\n])*>")
TITLE = re.compile(r"""(?:"(?:\\.|[^\\"])*"|'(?:\\.|[^\\'])*'|\((?:\\.|[^\\()])*\))""")
DEF_END = re.compile(r"[ \t]*(?=\n|$)")
LABEL = re.compile(r"\[((?:\\.|[^\[\]\\]){0,999})\]")
EMAIL = re.compile(r"<([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*)>")
AUTO = re.compile(r"<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>\x00-\x1f]*)>")
EXT = re.compile(r"(^|[\s*_~(])(www\.[A-Za-z0-9_-]+[^\s<]*)|(^|[^A-Za-z0-9])([A-Za-z][A-Za-z0-9+.-]{0,31}://[A-Za-z0-9_-]+[^\s<]*)")
# Anchor the left edge so a long ordinary word without an @ is scanned only once.
PLAIN_EMAIL = re.compile(r"(?<![A-Za-z0-9._+-])([A-Za-z0-9._+-]+)@([A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+)")


def attributes(text):
    return [(m[1].lower(), (m[2] or "")[1:-1] if (m[2] or "")[:1] in ("'", '"') else m[2] or "")
            for m in ATTR.finditer(text)]


def destination_end(text, pos):
    if text.startswith("<", pos):
        m = ANGLE_DEST.match(text, pos)
        return m.end() if m else None
    depth = 0
    while pos < len(text):
        ch = text[pos]
        if ch == "\\" and text[pos+1:pos+2] and text[pos+1] in string.punctuation:
            pos += 2
            continue
        if ch.isspace() or ord(ch) < 32:
            break
        if ch == "(":
            depth += 1
        if ch == ")":
            if not depth:
                break
            depth -= 1
        pos += 1
    return None if depth else pos


def read_title(text, pos):
    m = TITLE.match(text, pos)
    return m if m and not re.search(r"\n[ \t]*\n", m[0]) else None


@dataclass(eq=False)
class Definition:
    label: str
    dest: str
    start: int
    end: int
    used: bool = False


def definitions(text):
    result = []
    pos = 0
    while pos < len(text):
        start = pos
        indent = re.compile(r" {0,3}").match(text, pos).end()
        m = LABEL.match(text, indent)
        if not m or len(m[1]) > 999 or not m[1].strip() or m[1].startswith("^") or not text.startswith(":", m.end()):
            break
        dest_start = WS.match(text, m.end()+1).end()
        end = destination_end(text, dest_start)
        if end is None or end == dest_start:
            break
        dest = text[dest_start:end]
        title_start = WS.match(text, end).end()
        title = read_title(text, title_start) if title_start > end else None
        finish = DEF_END.match(text, title.end()) if title else None
        if not finish:
            finish = DEF_END.match(text, end)
        if not finish:
            break
        result.append(Definition(label_key(m[1]), dest, start, finish.end()))
        pos = min(finish.end()+1, len(text))
    return result, pos


@dataclass(eq=False)
class Unit:
    kind: str
    lines: list
    note: str = ""
    dead: bool = False
    atx: bool = False
    renders: bool = False
    start: int = 0
    tokens: list = field(default_factory=list)

    def __post_init__(self):
        self.text = "\n".join(t for _, t in self.lines)
        self.offset = self.lines[0][0]
        self.positions = None
        if len(self.lines) > 1:
            self.positions = array("l")
            for offset, line in self.lines:
                self.positions.extend(range(offset, offset + len(line) + 1))
        self.mask = bytearray(len(self.text) + 1)
        self.citation_context = None

    def at(self, pos):
        return self.offset + pos if self.positions is None else self.positions[pos]


@dataclass(eq=False)
class Token:
    unit: Unit
    kind: str
    start: int
    end: int
    label_start: int = 0
    label_end: int = 0
    dest: str = ""
    definition: Definition = None
    title: str = ""
    name: str = ""
    attrs: tuple = ()
    close: object = None
    email: str = ""
    www: bool = False

    @property
    def label(self):
        return self.unit.text[self.label_start:self.label_end]


def html_start(line, in_paragraph):
    t = re.sub(r"^ {0,3}", "", line)
    if not t.startswith("<"):
        return None
    if re.match(r"<(?:script|pre|style|textarea)(?:\s|>|$)", t, re.I):
        return re.compile(r"</(?:script|pre|style|textarea)>", re.I)
    for start, end in (("<!--", "-->"), ("<?", "?>"), ("<![CDATA[", "]]>")):
        if t.startswith(start):
            return re.compile(re.escape(end))
    if re.match(r"<![A-Za-z]", t):
        return re.compile(">")
    tag = re.match(r"</?([A-Za-z][A-Za-z0-9-]*)(?:\s|/?>|$)", t)
    if tag and tag[1].lower() in BLOCK_TAGS:
        return "blank"
    if not in_paragraph:
        tag = OPEN_TAG.match(t) or CLOSE_TAG.match(t)
        if tag and tag[1].lower() not in {"script", "pre", "style", "textarea"} and not t[tag.end():].strip():
            return "blank"
    return None


def fence(t):
    m = FENCE_OPEN.match(t)
    return m if m and not (m[2][0] == "`" and "`" in m[3]) else None


def starts_leaf(t):
    return THEMATIC.match(t) or ATX.match(t) or fence(t) or html_start(t, True) or re.match(r" {0,3}>", t)


def cells(text):
    start = re.match(r"\s*\|?", text).end()
    for m in re.compile(r"\\.|[|]").finditer(text, start):
        if m[0] == "|":
            yield start, m.start()
            start = m.end()
    if text[start:].strip():
        yield start, len(text)


def column_after(text, col):
    for ch in text:
        col += 4 - col % 4 if ch == "\t" else 1
    return col


def quote_marker(t, col):
    m = re.match(r" {0,3}>", t)
    if m:
        end = m.end()
        col += end
        ch = t[end:end+1]
        if ch in (" ", "\t"):
            return end + int(ch == " " or col % 4 == 3), col + 1
        return end, col
    return None


def indentation(t, col):
    white = re.match(r"[ \t]*", t)[0]
    return column_after(white, col) - col


@dataclass
class Leaf:
    kind: str
    depth: int
    note: str
    lines: list = field(default_factory=list)
    start: int = 0
    last: int = 0
    delimiter: str = ""
    width: int = 0
    end: object = None


def blocks(text):
    units, code, notes, stack = [], [], set(), []
    leaf = None

    def close(end=0):
        nonlocal leaf
        if leaf:
            if leaf.kind in {"para", "heading", "html"}:
                units.append(Unit(leaf.kind, leaf.lines, leaf.note))
            elif leaf.kind in {"fence", "icode"}:
                code.append((leaf.start, leaf.last if leaf.kind == "icode" else end))
            leaf = None

    line_end = -1
    for line in text.split("\n"):
        line_start = line_end + 1
        line_end = line_start + len(line)
        t, off, col = line, line_start, 0
        matched = 0
        for kind, width, _ in stack:
            if kind == "bq":
                mark = quote_marker(t, col)
                if not mark:
                    break
                k, col = mark
            elif not t.strip():
                k = 0
            else:
                target = col + width
                initial_col = col
                k = 0
                while k < len(t) and col < target and t[k] in " \t":
                    step = 4 - col % 4 if t[k] == "\t" else 1
                    col += step
                    if col > target:
                        col = target
                        break
                    k += 1
                if col < target:
                    col = initial_col
                    break
            t, off = t[k:], off + k
            matched += 1
        if matched == len(stack) and leaf and leaf.depth == matched:
            if leaf.kind == "fence":
                end = re.fullmatch(r" {0,3}(`{3,}|~{3,})[ \t]*", t)
                if end and end[1].startswith(leaf.delimiter):
                    close(line_end)
                continue
            if leaf.kind == "html":
                if leaf.end == "blank" and not t.strip():
                    close()
                    continue
                leaf.lines.append((off, t))
                if leaf.end != "blank" and leaf.end.search(t):
                    close()
                continue
        opened = False
        while indentation(t, col) < 4:
            mark = quote_marker(t, col)
            if mark:
                entry = ("bq", 0, "")
                k, next_col = mark
            elif (m := re.match(r"( {0,3})\[\^([^\]\s]+)\]:[ \t]?", t)):
                label = m[2].lower()
                entry = ("fn", len(m[1])+4, label if label not in notes else f"{label}\0dup{line_start}")
                notes.add(label)
                k, next_col = m.end(), column_after(m[0], col)
            elif not THEMATIC.match(t) and (m := re.match(r"( {0,3})([-+*]|\d{1,9}[.)])([ \t]+|$)", t)):
                empty = not t[m.end():].strip()
                if leaf and leaf.kind == "para" and not opened and (empty or m[2][0].isdigit() and m[2][:-1] != "1"):
                    break
                mc = col + m.start(3)
                width = column_after(m[3], mc) - mc
                if width >= 5 or empty:
                    k = m.start(3) + int(m[3].startswith(" ") or m[3].startswith("\t") and mc % 4 == 3)
                    width = 1
                else:
                    k = m.end()
                next_col = mc + width
                entry = ("li", next_col - col, "")
            else:
                break
            close(line_start)
            del stack[matched:]
            stack.append(entry)
            t, off, col = t[k:], off+k, next_col
            opened, matched = True, len(stack)
        stripped = t.lstrip(" \t")
        content_line = (off + len(t)-len(stripped), stripped)
        if not opened and matched < len(stack) and leaf and leaf.kind == "para" and t.strip() and not starts_leaf(t):
            leaf.lines.append(content_line)
            continue
        del stack[matched:]
        depth = len(stack)
        note = next((label for kind, _, label in reversed(stack) if kind == "fn"), "")
        if leaf and leaf.depth != depth:
            close(line_start)
        if leaf and leaf.kind == "icode":
            if not t.strip() or indentation(t, col) >= 4:
                if t.strip():
                    leaf.last = line_end
                continue
            close()
        if leaf and leaf.kind == "table":
            if t.strip() and not starts_leaf(t) and re.search(r"(?:^|[^\\])(?:\\\\)*\|", t):
                for i, (a, b) in enumerate(cells(t)):
                    units.append(Unit("cell", [(off+a, t[a:b])], note, dead=i >= leaf.width))
                continue
            close()
        if leaf and leaf.kind == "para":
            if not t.strip():
                close()
                continue
            if re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", t):
                paragraph = "\n".join(value for _, value in leaf.lines)
                if definitions(paragraph)[1] < len(paragraph):
                    leaf.kind = "heading"
                    close()
                    continue
            if "|" in t and DELIM_ROW.match(t):
                last, header = leaf.lines[-1]
                spans = list(cells(header))
                if len(spans) == len(list(cells(t))):
                    leaf.lines.pop()
                    if leaf.lines:
                        close()
                    units.extend(Unit("cell", [(last+a, header[a:b])], note) for a, b in spans)
                    leaf = Leaf("table", depth, note, width=len(spans))
                    continue
            if not starts_leaf(t):
                leaf.lines.append(content_line)
                continue
            close()
        if not t.strip():
            continue
        if indentation(t, col) >= 4:
            leaf = Leaf("icode", depth, note, start=off, last=line_end)
        elif (m := fence(t)):
            leaf = Leaf("fence", depth, note, start=off, delimiter=m[2])
        elif (m := ATX.match(t)):
            body = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", t[m.end():]).rstrip(" \t")
            units.append(Unit("heading", [(off+m.end(), body)], note, atx=True))
        elif THEMATIC.match(t):
            continue
        elif (end := html_start(t, False)):
            leaf = Leaf("html", depth, note, [(off, t)], end=end)
            if end != "blank" and end.search(t):
                close()
        else:
            leaf = Leaf("para", depth, note, [content_line])
    close(len(text))
    return units, code, notes

def gfm_tail(text):
    end = len(text)
    extra = text.count(")") - text.count("(")
    while end:
        ch = text[end-1]
        if ch == ")" and extra > 0:
            extra -= 1
        elif ch == ";":
            k = end-1
            while k and text[k-1].isascii() and text[k-1].isalnum():
                k -= 1
            if k == end-1 or not k or text[k-1] != "&":
                break
            end = k-1
            continue
        elif ch not in "?!.,:*_~":
            break
        end -= 1
    return end


def bare_destination_ends(text):
    """At every offset, the first space or unmatched ')' after balanced, escaped groups.

    A failed attempt at an inline destination can contain the start of another attempt.
    Compute the suffix answers once so a chain of unclosed '[x](' costs one scan.
    """
    ends = array("l", [len(text)]) * (len(text)+1)
    for i in range(len(text)-1, -1, -1):
        ch = text[i]
        if ch == ")" or ch.isspace() or ord(ch) < 32:
            ends[i] = i
        elif ch == "\\" and i+1 < len(text) and text[i+1] in string.punctuation:
            ends[i] = ends[i+2]
        elif ch == "(":
            close = ends[i+1]
            ends[i] = ends[close+1] if 0 <= close < len(text) and text[close] == ")" else -1
        else:
            ends[i] = ends[i+1]
    return ends


def inline_link(text, pos, ends):
    start = WS.match(text, pos).end()
    end = destination_end(text, start) if text.startswith("<", start) else ends[start]
    if end is None or end < 0:
        return None
    stop = WS.match(text, end).end()
    title = read_title(text, stop) if stop > end else None
    if title:
        stop = WS.match(text, title.end()).end()
    if text.startswith(")", stop):
        return dict(end=stop+1, dest=text[start:end], title=title[0] if title else "")
    return None


def tag_at(unit, pos, terminators):
    text = unit.text
    if unit.kind != "html":
        for pattern, field_name in ((AUTO, "dest"), (EMAIL, "email")):
            m = pattern.match(text, pos)
            if m:
                return m.end(), Token(unit, "autolink", pos, m.end(), **{field_name: m[1]})
    # A missing terminator applies to every later opener, too.
    end_marker = next((end for prefix, end in (("<!--", "-->"), ("<?", "?>"), ("<![CDATA[", "]]>"), ("<!", ">"))
                       if text.startswith(prefix, pos)), None)
    m = HTML_OTHER.match(text, pos) if end_marker and (
        terminators[end_marker] >= pos or text.startswith(("<!-->", "<!--->"), pos)) else None
    if m:
        return m.end(), Token(unit, "comment", pos, m.end()) if m[0].startswith("<!--") else None
    m = OPEN_TAG.match(text, pos)
    if m:
        return m.end(), Token(unit, "tag", pos, m.end(), name=m[1].lower(), attrs=attributes(m[2]))
    m = CLOSE_TAG.match(text, pos)
    if m:
        return m.end(), Token(unit, "close", pos, m.end(), name=m[1].lower())
    return pos+1, None


def inline_scan(unit, defs, notes, code, refs):
    text, mask = unit.text, unit.mask
    stack = []
    inline = unit.kind != "html"
    terminators = {end: text.rfind(end) for end in ("-->", "?>", "]]>", ">")} if "<" in text else {}
    ends = None
    tick_runs = defaultdict(deque)
    for m in re.finditer(r"`+", text):
        tick_runs[len(m[0])].append(m.start())
    pos = unit.start
    last_link = -1
    special = re.compile(r"[\\`<\[\]!]") if inline else re.compile("<")
    while (m := special.search(text, pos)):
        pos = m.start()
        ch = text[pos]
        end = pos+1
        token = None
        if ch == "\\" and end < len(text) and text[end] in string.punctuation:
            end += 1
        elif ch == "`":
            run = re.compile(r"`+").match(text, pos)
            end = run.end()
            queue = tick_runs[end-pos]
            while queue and queue[0] < end:
                queue.popleft()
            if queue:
                end = queue.popleft() + len(run[0])
                code.append((unit.at(pos), unit.at(end-1)+1))
                mask[pos:end] = b"\1" * (end-pos)
        elif ch == "<":
            end, token = tag_at(unit, pos, terminators)
            if end > pos+1:
                mask[pos:end] = b"\1" * (end-pos)
        elif ch == "[" or text.startswith("![", pos):
            if stack:
                stack[-1][2] = True
            stack.append([pos, ch == "!", False])
            end += ch == "!"
        elif ch == "]" and stack:
            start, image, nested = stack.pop()
            ls = start + (2 if image else 1)
            if image or start > last_link:
                # Only a shortcut label or a defined note needs the words before a destination is known.
                label = text[ls:pos] if pos-ls <= 1000 or notes and text.startswith("^", ls) else ""
                if not image and label.startswith("^") and label[1:].lower() in notes:
                    refs.append((unit, start, end, label[1:].lower()))
                else:
                    dest = None
                    if text.startswith("(", end):
                        if ends is None:
                            ends = bare_destination_ends(text)
                        dest = inline_link(text, end+1, ends)
                    if dest is None and defs:
                        ref = LABEL.match(text, end)
                        key = ref[1] if ref and ref[1] else (label if not nested else "")
                        definition = defs.get(label_key(key)) if key and not key.strip().startswith("^") else None
                        if definition:
                            definition.used = True
                            dest = dict(end=ref.end() if ref else end, dest=definition.dest, definition=definition)
                    if dest:
                        token = Token(unit, "image" if image else "link", start, label_start=ls, label_end=pos, **dest)
                        if not image:
                            last_link = pos
                        end = token.end
                        mask[start:end] = b"\1" * (end-start)
        if token:
            unit.tokens.append(token)
        pos = end

    if inline:
        for m in EXT.finditer(text):
            group = 2 if m[2] else 4
            start = m.start(group)
            raw = m[group]
            end = start + gfm_tail(raw)
            if start < unit.start or end <= start or mask.find(1, start, end) >= 0:
                continue
            www = group == 2
            unit.tokens.append(Token(unit, "ext", start, end, dest=("http://" if www else "")+text[start:end], www=www))
            mask[start:end] = b"\1" * (end-start)
        for m in PLAIN_EMAIL.finditer(text, unit.start):
            if m[2].endswith(("-", "_")) or mask.find(1, *m.span()) >= 0:
                continue
            unit.tokens.append(Token(unit, "email", *m.span(), label_end=m.end(1), email=m[0]))
            mask[m.start():m.end()] = b"\1" * len(m[0])
    anchors = deque()
    unit.tokens.sort(key=lambda t: t.start)
    for t in unit.tokens:
        if t.name == "a":
            if t.kind == "tag":
                anchors.append(t)
            elif anchors:
                anchors.popleft().close = t


def reachable_notes(refs, in_body):
    edges = defaultdict(list)
    for unit, _, _, label in refs:
        if not unit.dead and (unit.note or in_body(unit)):
            edges[unit.note].append(label)
    live = set()
    pending = list(edges[""])
    while pending:
        label = pending.pop()
        if label not in live:
            live.add(label)
            pending.extend(edges[label])
    return live


class Scan:
    def __init__(self, text):
        self.units, self.code, self.notes = blocks(text)
        self.refs = []
        defs, definitions_by_unit = {}, {}
        for unit in self.units:
            if unit.kind == "para" or unit.kind == "heading" and not unit.atx:
                rows, unit.start = definitions(unit.text)
                definitions_by_unit[unit] = rows
                for d in rows:
                    defs.setdefault(d.label, d)
        for unit in self.units:
            inline_scan(unit, defs, self.notes, self.code, self.refs)
        live = reachable_notes(self.refs, lambda unit: True)
        self.tokens = []
        for unit in self.units:
            unit.renders = not unit.dead and (not unit.note or unit.note in live)
            prefix = [Token(unit, "def", d.start, d.end, dest=d.dest, definition=d)
                      for d in definitions_by_unit.get(unit, ())]
            unit.tokens[:0] = prefix
            self.tokens.extend(unit.tokens)


def sentence_ends(text):
    for m in SENT_END.finditer(text):
        before = text[max(0, m.start()-4):m.start()]
        if re.search(r"""(?:[a-z]{2}|[)\d"”’])$""", before[-3:]) and not re.search(r"\b(?:al|ed|eds|cf|ch|no|op|pt|at|ct|cir)$", before, re.I):
            yield m


def sentences(text):
    start = 0
    for m in sentence_ends(text):
        yield text[start:m.start()+1]
        start = m.end()
    if text[start:].strip():
        yield text[start:]


def link_host_of(url):
    """Match the workflow's linkHostOf, including forms the ledger won't accept."""
    s = url.strip().replace("\\", "/")
    m = (re.match(r"(?:(?:https?|ftp):/*|[a-z][a-z0-9+.-]*://|//)(?:[^/?#\s]*@)?([^/?#:\s@]+)", s, re.I)
         or re.match(r"(www\.[^/?#:\s]+)", s, re.I))
    if not m:
        return ""
    host = m[1]
    if not re.search(r"%(?![0-9a-fA-F]{2})", host):
        try:
            host = unquote(host, errors="strict")
        except UnicodeDecodeError:
            pass
    return unicodedata.normalize("NFKC", host).lower().rstrip(".")


def excluded_address(url, excluded):
    if not excluded:
        return False
    host = link_host_of(url)
    return any(host == h or host.endswith("." + h) for h in excluded)


def check_excluded_addresses(text, excluded):
    """Report locations only. Check authored text before rewriting and the whole output afterward."""
    if not excluded:
        return
    scan = Scan(text)
    hits = set()
    for t in scan.tokens:
        destinations = []
        if t.dest:
            destinations.append(decode_md(bare_dest(t.dest)))
        for name, raw in t.attrs:
            if name in URL_ATTRS:
                value = decode_entities(raw)
                if name == "srcset":
                    destinations.extend(part.split()[0] for part in value.split(",") if part.strip())
                else:
                    destinations.append(value)
        if any(excluded_address(url, excluded) for url in destinations):
            hits.add(t.unit.at(t.start))
    # Literal addresses, including code and the generated removal rows. A bare
    # host name in code is permissible in Limits and the settings disclosure.
    literal = re.compile(r"""(?<![\w+.-])(?:(?:https?|ftp):[/\\]*|[a-z][a-z0-9+.-]{0,31}:[/\\]{2}|[/\\]{2}|www\.)[^\s<>"'\x60|\[\]]+""", re.I)
    code = bytearray(len(text))
    for a, b in scan.code:
        code[a:b] = b"\1" * (b-a)
    for m in literal.finditer(text):
        url = m[0].rstrip(".,;:!?)*_~”’")
        if code[m.start()] and url in excluded:
            continue
        if excluded_address(url, excluded):
            hits.add(m.start())
    if hits:
        lines = set()
        start, number = 0, 1
        for at in sorted(hits):
            number += text.count("\n", start, at)
            lines.add(number)
            start = at
        raise ValueError("settings.excludedSources: excluded link or address on line(s) "
                         + ", ".join(map(str, sorted(lines))) + ". Remove the address and keep the citation.")


def rendered_links(scan):
    for t in scan.tokens:
        if not t.unit.renders:
            continue
        if t.kind == "link":
            yield " ".join(t.label.split()), decode_md(bare_dest(t.dest)).strip(), t.unit.note
        elif t.kind in {"autolink", "ext"}:
            yield None, "mailto:"+t.email if t.email else t.dest, t.unit.note
        elif t.kind == "tag" and t.name == "a":
            href = next((v for k, v in t.attrs if k == "href"), None)
            if href is not None:
                words = None
                if t.close:
                    words = " ".join(decode_entities(re.sub(r"<[^<>]*>", "", t.unit.text[t.end:t.close.start])).split())
                yield words, decode_entities(href).strip(), t.unit.note


def pinless(words):
    return PIN.sub(lambda m: m[1]+", #" if m[1] else m[2]+"#", words) if words is not None else None


def note_contexts(scan, links, signature_ids):
    signatures = defaultdict(list)
    for words, addr, note in links:
        if note:
            signatures[note].append((pinless(words), addr))
    ids = {label: signature_ids.setdefault((label, tuple(values)), len(signature_ids))
           for label, values in signatures.items()}

    def contexts(text):
        plain = delink(re.sub(r"\[\^[^\]\s]+\]", " ", text)).translate(str.maketrans("", "", "*_`"))
        return [frozenset(re.findall(r"[^\W_]+", s.lower())) for s in sentences(" ".join(plain.split()))]

    refs, nearby, last = [], [], {}
    for u, a, b, label in scan.refs:
        if not u.renders:
            continue
        pos = last.get(u, u.start)
        words = contexts(u.text[pos:a])
        last[u] = b
        if label in signatures:
            refs.append((u.at(a), u.at(b-1)+1, ids[label], words.pop() if words else frozenset()))
        nearby.extend((u.at(pos), ctx) for ctx in words)
    for u in scan.units:
        if u.renders and not u.note and u.kind in {"para", "cell"}:
            pos = last.get(u, u.start)
            nearby.extend((u.at(pos), ctx) for ctx in contexts(u.text[pos:]))
    return refs, nearby


def alike(left, right):
    return 2 * len(left & right) / (len(left)+len(right)) if left and right else 0


def preserve_links(before, after, excluded=()):
    if before == after:
        return
    old, new = Scan(before), Scan(after)
    original, proposed = list(rendered_links(old)), list(rendered_links(new))
    if excluded:
        # The lead must be able to remove a refused link from the preceding draft.
        original = [link for link in original if not excluded_address(link[1], excluded)]
    pos = 0
    for words, address, _ in proposed:
        if pos < len(original):
            prior, url, _ = original[pos]
            if url == address and (prior is None or prior == words or pinless(prior) == pinless(words)):
                pos += 1
    if pos != len(original):
        raise ValueError("finishing edit changes or hides a rendered link")
    if not old.refs and not new.refs:
        return
    a, b, n = 0, len(before), len(after)
    while a < min(b, n) and before[a] == after[a]:
        a += 1
    while b > a and n > a and before[b-1] == after[n-1]:
        b -= 1
        n -= 1
    signature_ids = {}
    old_refs, nearby = note_contexts(old, original, signature_ids)
    new_refs, _ = note_contexts(new, proposed, signature_ids)
    if Counter(r[2] for r in old_refs) != Counter(r[2] for r in new_refs):
        raise ValueError("finishing edit adds or removes a reference to a linked footnote")
    message = "finishing edit changes which footnote a passage cites"
    if [s for lo, hi, s, _ in old_refs if hi <= a or lo >= b] != [s for lo, hi, s, _ in new_refs if hi <= a or lo >= n]:
        raise ValueError(message)
    reordered = any(o[2] != p[2] for o, p in zip(old_refs, new_refs))
    by_signature, by_context = defaultdict(set), defaultdict(set)
    for _, _, sig, ctx in old_refs:
        by_signature[sig].add(ctx)
        by_context[ctx].add(sig)
    nearby_contexts = {ctx for at, ctx in nearby if a-400 <= at <= b+400}
    # Exact matches are indexed. Bound comparisons for an extensive rewrite of similar
    # sentences. If uniqueness cannot be established in that budget, ask for a smaller edit.
    budget = 8 * (len(before) + len(after))

    def similarity(left, right):
        nonlocal budget
        budget -= 1 + min(len(left), len(right))
        if budget < 0:
            raise ValueError("cannot uniquely match linked footnotes in this rewrite; use smaller finishing edits")
        return alike(left, right)

    for (_, _, _, prior), (lo, hi, sig, ctx) in zip(old_refs, new_refs):
        if not reordered and (ctx and ctx == prior or not ctx and not prior and (hi <= a or lo >= n)):
            continue
        if ctx and (ctx in by_signature[sig] if reordered else ctx == prior):
            if len(by_context[ctx]) > 1 or ctx in nearby_contexts:
                raise ValueError(message)
            continue
        best = max((similarity(c, ctx) for c in by_signature[sig]), default=0) if reordered else similarity(prior, ctx)
        threshold = max(0.5, best)
        if reordered and best < 0.5:
            raise ValueError(message)
        if any(similarity(c, ctx) >= threshold and (len(ids) != 1 or sig not in ids) for c, ids in by_context.items()):
            raise ValueError(message)
        if any(similarity(c, ctx) >= threshold for c in nearby_contexts):
            raise ValueError(message)

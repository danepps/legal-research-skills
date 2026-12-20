#!/usr/bin/env python3
"""Minimal, dependency-free Markdown -> .docx converter (stdlib only).
Handles: #/##/### headings, **bold**, *italic*, `code`, bullet & numbered lists,
blockquotes, horizontal rules, and [^n]-style footnote markers/defs (rendered inline).
An inline link [text](https://...) becomes a real Word hyperlink when its address is an http or
https address with a host, no user name or password, and no white space or control character
(1.6.44); a link with any other address is written as its text alone. So do the other forms the
memo link check counts (1.6.44, second review): a reference-style link ([text][label], [text][]
or [text], with a definition "[label]: address" on its own line where a paragraph starts, which
is not printed), an autolink <https://...> and a bare http(s):// or www. address. An image is its
alt text, never a hyperlink, and nothing in its alt text is read as an address (third review); an
HTML anchor <a href=...>text</a> is its text alone. A link in a code span (of any number of
backticks, which may begin any number of lines earlier in the paragraph), a fenced block (inside a
quotation or a list item too) or an indented code block is printed
as written; each line of such a block, its fences too, is one Consolas paragraph of the line as
written, with nothing in it read as Markdown (sixth review), its blank lines and trailing white space
kept; a fence indented four spaces or more neither opens nor closes a block (seventh review); a link or code span that runs across lines of a paragraph joins those lines into one.
A backslash before a punctuation mark is an escape: the mark is printed and starts nothing. A
link's destination, inline or in a definition, is read as Pandoc reads it (third review): a
backslash escape gives its mark, and a character reference ("&amp;", "&#38;") written with its
semicolon gives its character. test_md2docx.py checks that one document with no link converts byte
for byte as plugin 1.6.43's converter did; that does not hold for every document (lines a code
span runs across are now joined, for one).
Usage: python3 md2docx.py input.md output.docx ["Document Title" | --title-file FILE]
--title-file reads the title from a UTF-8 file (a byte-order mark and one final line break dropped,
nothing else changed); giving it and the third argument together is an error (exit status 2).
"""
import sys, re, zipfile, html, bisect
from html.entities import html5 as HTML5_ENTITIES

def esc(s):
    return html.escape(s, quote=False)

# An inline link or image: [label](destination) or [label](destination "title"); not a footnote
# marker. The same shape check_memo_quotes.py reads.
LINK = re.compile(r'!?\[(?!\^)((?:[^\[\]\n]|\[[^\[\]\n]*\](?!\())*)\]\(\s*(<[^<>\n]*>|(?:[^\s()<>]|\([^\s()<>]*\))+)'
                  r'(?:\s+(?:"[^"\n]*"|\'[^\'\n]*\'|\([^()\n]*\)|“[^”\n]*”|‘[^’\n]*’))?\s*\)')
LINK_DEST = re.compile(r'^(?:[A-Za-z][A-Za-z0-9+.\-]*:|/|#|\.\.?/)')
# A host name with at least one dot, as the workflow requires (1.6.44 review).
HOST = re.compile(r'^(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.?(?::\d{1,5})?$')
LINK_MARK = re.compile('(\\d+)')
LINKS = []  # (relationship id, address) of the hyperlinks in the document being built
REFS = {}  # the reference definitions of the document being built: normalized label -> address
# A reference-style use: [words][label], [words][] or [words]; not a footnote marker, and not
# followed by "(" (an inline link), ":" (a definition) or "[" .
REF_USE = re.compile(r'(!?)\[(?!\^)((?:\\.|[^\\\[\]\n])+)\](?:\[((?:\\.|[^\\\[\]\n])*)\])?(?![(:\[])')
# A definition on one line, or with its address alone on the next: [label]: address "title".
REF_DEF = re.compile(r'^ {0,3}\[(?!\^)((?:\\.|[^\\\[\]])+)\]:[ \t]*(\S*)[ \t]*(?:("[^"]*"|\'[^\']*\'|\([^()]*\))[ \t]*)?$')
AUTOLINK = re.compile(r'<([A-Za-z][A-Za-z0-9+.\-]{1,31}:[^\s<>]*)>')
BARE = re.compile(r'(^|[\s*_~(])((?:https?://|www\.)[^\s<]+)')
HTML_A = re.compile(r'<a(?:\s(?:"[^"]*"|\'[^\']*\'|[^<>"\'])*)?>(.*?)</a\s*>', re.I | re.S)
HTML_IMG = re.compile(r'<img(\s(?:"[^"]*"|\'[^\']*\'|[^<>"\'])*)/?>', re.I)
ESCAPE = re.compile(r'\\([!-/:-@\[-`{-~])')
# A destination's backslash escapes and character references, read in one pass (third review).
DEST_DECODE = re.compile(r'\\([!-/:-@\[-`{-~])|&(#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});')
# Image alt text is wrapped in these while links are found, so nothing in it is read as a link.
ALT_OPEN, ALT_CLOSE = '\ue002', '\ue003'

def decode_dest(d):
    """A link destination as Pandoc reads it: an escaped mark is the mark; "&name;" is its
    character only when the whole name is an HTML entity's (fourth review: "&notarealentity;"
    stays as written, where Python's html.unescape reads a known prefix, "&not"); "&#n;" and
    "&#xh;" are their character, or U+FFFD for 0, a surrogate or a number past U+10FFFF."""
    def one(m):
        if m.group(1) is not None:
            return m.group(1)
        ref = m.group(2)
        if ref.startswith('#'):
            n = int(ref[2:], 16) if ref[1:2] in ('x', 'X') else int(ref[1:])
            return '�' if n == 0 or n > 0x10FFFF or 0xD800 <= n <= 0xDFFF else chr(n)
        v = HTML5_ENTITIES.get(ref + ';')
        return v if v is not None else m.group(0)
    return DEST_DECODE.sub(one, d)

def ref_label(s):
    return re.sub(r'\s+', ' ', s.strip()).lower()

def escaped(text, i):
    """Whether the character at i follows an odd number of backslashes."""
    k = i - 1
    while k >= 0 and text[k] == '\\':
        k -= 1
    return (i - 1 - k) % 2 == 1

def trim_bare(u):
    """A bare address as GFM ends it: trailing ? ! . , : * _ ~ and an unmatched ) are not part of it."""
    while u:
        if u[-1] in '?!.,:*_~':
            u = u[:-1]
        elif u.endswith(')') and u.count('(') < u.count(')'):
            u = u[:-1]
        else:
            break
    return u

def outside_code(text, fn):
    """fn applied to each part of text outside its code spans."""
    out, at = [], 0
    for a, b in code_spans(text):
        out.append(fn(text[at:a]))
        out.append(text[a:b])
        at = b
    out.append(fn(text[at:]))
    return ''.join(out)

def plain_images(text):
    """A Markdown image becomes its alt text (outside code spans; an escaped one is left), so an
    image inside a link's words leaves the link around its alt text."""
    def one(t):
        out, at = [], 0
        for m in LINK.finditer(t):
            if m.group(0).startswith('!') and not escaped(t, m.start()):
                out.append(t[at:m.start()] + ALT_OPEN + m.group(1) + ALT_CLOSE)
                at = m.end()
        return ''.join(out) + t[at:]
    prev = None
    while prev != text:
        prev, text = text, outside_code(text, one)
    return text

def plain_html(text):
    """An HTML anchor becomes its words and an img its alt text (outside code spans)."""
    def alt(m):
        a = re.search(r'\salt\s*=\s*("([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+))', m.group(1) or '', re.I)
        return ALT_OPEN + html.unescape(next(g for g in a.groups()[1:] if g is not None)) + ALT_CLOSE if a else ''
    return outside_code(text, lambda t: HTML_IMG.sub(alt, HTML_A.sub(lambda m: m.group(1), t)))

def web_address(u):
    """The address if it may be a link target: http or https, a host, no user name or password, no
    white space, control character, angle bracket, double quotation mark, backslash or backtick,
    at most 2,000 characters. None otherwise."""
    u = (u or '').strip()
    if len(u) > 2000 or not re.match(r'^https?://', u, re.I) or re.search(r'[\s<>"\\`\x00-\x1f\x7f]', u):
        return None
    auth = re.match(r'^https?://([^/?#]*)', u, re.I).group(1)
    if '@' in auth or not HOST.match(auth):
        return None
    return u

def code_spans(text):
    """The code spans of one line, as CommonMark reads them (1.6.44 review): a run of n backticks
    opens a span that the next run of exactly n closes, so ``a ` b`` is one span; a backtick after
    an odd number of backslashes is text, and the rest of its run may open a span. The same rule
    the workflow's link check uses. [start, end) pairs."""
    out = []
    found = [[m.start(), len(m.group())] for m in re.finditer(r'`+', text)]
    a = 0
    while a < len(found):
        i, n = found[a]
        k = i - 1
        while k >= 0 and text[k] == '\\':
            k -= 1
        if (i - 1 - k) % 2 == 1:
            i, n = i + 1, n - 1
        b = a + 1
        if n:
            while b < len(found) and found[b][1] != n:
                b += 1
            if b < len(found):
                out.append((i, found[b][0] + n))
                a = b + 1
                continue
        a += 1
    return out

def runs(text, nolink=False):
    """Convert inline markdown to a list of w:r run XML strings. A link inside a code span, or in
    a line of a fenced code block (nolink), is written as it stands, never as a hyperlink. Each
    link is replaced by a mark while bold and italic are read, so emphasis around a link applies to
    the link's words and leaves no asterisks."""
    found = []  # (start, end, words, address or None for the words alone)
    if not nolink:
        text = plain_images(plain_html(text))
        code = code_spans(text)
        alts = [(m.start(), m.end()) for m in re.finditer(ALT_OPEN + '[^' + ALT_CLOSE + ']*' + ALT_CLOSE, text)]
        # Free: overlapping no code span or link already found, and no image's alt text unless it
        # holds the whole of it (a link around an image).
        # A code span wholly inside a link's words (fourth review) does not stop the link: Pandoc
        # makes the link, with the code in its words, so the Word link is made with the Markdown
        # destination exactly (never left to the bare-address pass, which trims a final period).
        # Indexed (fifth review: each link scanned every span found before it): the links found
        # mark their characters, and the code spans and alt texts, each sorted and not overlapping,
        # are looked up by bisection.
        taken = bytearray(len(text) + 1)
        code_at, alt_at = [x for x, _ in code], [x for x, _ in alts]

        def meeting(spans, starts, a, b):
            k = max(bisect.bisect_right(starts, a) - 1, 0)
            while k < len(spans) and spans[k][0] < b:
                if spans[k][1] > a:
                    yield spans[k]
                k += 1

        def free(a, b, inner=()):
            return (taken.find(1, a, b) < 0 and all(sp in inner for sp in meeting(code, code_at, a, b))
                    and all(a <= x and y <= b for x, y in meeting(alts, alt_at, a, b)))

        def take(a, b):
            taken[a:b] = b'\x01' * (b - a)

        inside = lambda a, b: {(x, y) for x, y in meeting(code, code_at, a, b) if a <= x and y <= b}
        for m in LINK.finditer(text):
            img = m.group(0).startswith('!')
            if not free(m.start(), m.end(), inside(m.start(1), m.end(1))) or escaped(text, m.start() + (1 if img else 0)):
                continue
            dest = m.group(2).strip()
            if dest.startswith('<') and dest.endswith('>'):
                dest = dest[1:-1].strip()
            dest = decode_dest(dest)
            if img:  # an image is its alt text, never a hyperlink (1.6.44, second review)
                found.append((m.start(), m.end(), m.group(1), None))
            elif LINK_DEST.match(dest):
                found.append((m.start(), m.end(), m.group(1), dest))
            else:
                continue
            take(m.start(), m.end())
        for m in REF_USE.finditer(text):
            label = m.group(3) if m.group(3) else m.group(2)
            if not free(m.start(), m.end(), inside(m.start(2), m.end(2))) or escaped(text, m.start() + len(m.group(1))) or ref_label(label) not in REFS:
                continue
            found.append((m.start(), m.end(), m.group(2), None if m.group(1) else REFS[ref_label(label)]))
            take(m.start(), m.end())
        for m in AUTOLINK.finditer(text):
            if free(m.start(), m.end()) and not escaped(text, m.start()):
                found.append((m.start(), m.end(), m.group(1), m.group(1)))
                take(m.start(), m.end())
        for m in BARE.finditer(text):
            u = trim_bare(m.group(2))
            a = m.start(2)
            if u and free(a, a + len(u)):
                found.append((a, a + len(u), u, u if u.lower().startswith('http') else 'http://' + u))
                take(a, a + len(u))
        found.sort()
    if not found:
        return _runs(text)
    marked, at = [], 0
    for n, (a, b, _, _) in enumerate(found):
        marked.append(text[at:a] + '%d' % n)
        at = b
    marked.append(text[at:])

    def link_runs(n, props):
        _, _, words, dest = found[n]
        target = web_address(dest) if dest else None
        if not target:
            return _runs(words, extra=props)
        rid = 'rIdLink%d' % (len(LINKS) + 1)
        LINKS.append((rid, target))
        return f'<w:hyperlink r:id="{rid}">{_runs(words, True, props)}</w:hyperlink>'

    return _runs(''.join(marked), links=link_runs)

def _runs(text, link=False, extra=(), links=None):
    # tokenize on **bold**, *italic*/_italic_, `code`; extra: properties from emphasis around a
    # link; links(n, props): the runs for the link at mark n
    pattern = re.compile(r'(\*\*.+?\*\*|\*[^*]+?\*|_[^_]+?_|`[^`]+?`)')
    out = []
    for part in pattern.split(text):
        if not part:
            continue
        b = i = c = False
        t = part
        if part.startswith('**') and part.endswith('**') and len(part) > 4:
            b, t = True, part[2:-2]
        elif part.startswith('`') and part.endswith('`') and len(part) > 2:
            c, t = True, part[1:-1]
        elif part.startswith('*') and part.endswith('*') and len(part) > 2:
            i, t = True, part[1:-1]
        elif part.startswith('_') and part.endswith('_') and len(part) > 2:
            i, t = True, part[1:-1]
        props = list(extra)
        if b and '<w:b/>' not in props: props.append('<w:b/>')
        if i and '<w:i/>' not in props: props.append('<w:i/>')
        if links and LINK_MARK.search(t):
            at = 0
            for m in LINK_MARK.finditer(t):
                if m.start() > at:
                    out.append(_runs(t[at:m.start()], link, props))
                out.append(links(int(m.group(1)), props))
                at = m.end()
            if at < len(t):
                out.append(_runs(t[at:], link, props))
            continue
        if (b or i) and re.search(r'`[^`]+?`', t):
            out.append(_runs(t, link, props))  # code inside emphasis (fourth review: '*Fern v. `Pines`*')
            continue
        if c: props.append('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>')
        if link: props.append('<w:color w:val="0563C1"/><w:u w:val="single"/>')
        rpr = f'<w:rPr>{"".join(props)}</w:rPr>' if props else ''
        t = t.replace(ALT_OPEN, '').replace(ALT_CLOSE, '')
        if not c:
            t = ESCAPE.sub(r'\1', t)  # an escaped mark is printed without its backslash
        out.append(f'<w:r>{rpr}<w:t xml:space="preserve">{esc(t)}</w:t></w:r>')
    return ''.join(out) or '<w:r><w:t/></w:r>'

def code_para(text):
    """A line of a code block (sixth review): one run in Consolas of the line as written, with no
    list, heading, rule, quotation, emphasis, link or escape read in it."""
    return f'<w:p><w:pPr></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/></w:rPr><w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'

def para(text, style=None, ind=False, nolink=False):
    ppr = '<w:pPr>'
    if style:
        ppr += f'<w:pStyle w:val="{style}"/>'
    if ind:
        ppr += '<w:ind w:left="360" w:hanging="360"/>'
    ppr += '</w:pPr>'
    return f'<w:p>{ppr}{runs(text, nolink)}</w:p>'

BLOCK_START = re.compile(r'^(?:#{1,6}\s|>\s?|[-*+]\s|\d+[.)]\s|(?:\*\*\*|---|___)\s*$|`{3,}|~{3,}|\[\^[^\]]*\]:)')

def continues(s, nxt):
    """Whether line nxt continues the paragraph line s is in (not blank, not a heading, list item,
    quotation, rule, fence or footnote)."""
    t = nxt.strip()
    return bool(t and s.strip() and not BLOCK_START.match(t))

def join_lines(lines, i, s, cache=None):
    """The lines a link or code span starting at line i (read as s) runs across, joined by spaces,
    and the index of the last line taken (third review: a code span may run across any number of
    lines). Lines no link or code span crosses into are left as they are.
    The paragraph is read once (fourth review: reading the rest of it again from each of its lines
    was quadratic): every piece of it, from each line no link or code span runs into, goes into
    cache, keyed by its first line, and a later call for one of those lines takes it from there.
    A piece read from a line where no span runs in is the same whichever earlier line the reading
    began at, since every span lies wholly before or wholly after that line."""
    if cache is not None and i in cache:
        return cache[i]
    parts, j = [s], i
    while j + 1 < len(lines) and continues(parts[-1], lines[j + 1]):
        parts.append(lines[j + 1].strip())
        j += 1
    joined = ' '.join(parts)
    spans = code_spans(joined) + [(m.start(), m.end()) for m in LINK.finditer(joined)]
    # The joins between parts, and how many spans run across each (a difference array).
    bounds, off = [], len(parts[0])
    for p in parts[1:]:
        bounds.append(off)
        off += 1 + len(p)
    depth = [0] * (len(bounds) + 1)
    for a, b in spans:
        lo, hi = bisect.bisect_right(bounds, a), bisect.bisect_left(bounds, b)
        if lo < hi:
            depth[lo] += 1
            depth[hi] -= 1
    pieces, start, run = {}, 0, 0
    for k in range(len(parts)):
        if k < len(bounds):
            run += depth[k]
            if run > 0:
                continue
        pieces[i + start] = (' '.join(parts[start:k + 1]), i + k)
        start = k + 1
    if cache is not None:
        cache.update(pieces)
    return pieces[i]

def _indent(t, c0=0):
    """Columns of t's leading white space, t starting at column c0 (a tab runs to the next
    multiple of four)."""
    n = c0
    for ch in t:
        if ch == ' ':
            n += 1
        elif ch == '\t':
            n += 4 - n % 4
        else:
            break
    return n - c0

def _strip(t, cols, c0=0):
    """(t with cols columns of leading white space taken off, the column it then starts at). A tab
    that spans past them is left, its remaining columns counted from the new column."""
    n, k = c0, 0
    while k < len(t) and n - c0 < cols and t[k] in ' \t':
        w = 4 - n % 4 if t[k] == '\t' else 1
        if n + w - c0 > cols:
            return t[k:], c0 + cols
        n += w
        k += 1
    return t[k:], n

# Fences (seventh review): an opening or closing fence is indented at most three spaces (a tab is
# four columns, so it is never one); a closing fence is a run of the opening's character at least as
# long, with nothing after it but white space. A line indented further is a line of the block.
FENCE_OPEN_RE = re.compile(r'^( {0,3})(`{3,}|~{3,})(.*)$')
FENCE_CLOSE_RE = re.compile(r'^ {0,3}(`{3,}|~{3,})[ \t]*$')

def fence_opens(line):
    """(the fence's run, its indentation) when line opens a fenced block, else None."""
    f = FENCE_OPEN_RE.match(line)
    if not f or (f.group(2)[0] == '`' and '`' in f.group(3)):
        return None
    return f.group(2), len(f.group(1))

def fence_closes(line, run):
    """Whether line closes the fenced block opened with the run of fence characters run."""
    f = FENCE_CLOSE_RE.match(line)
    return bool(f and f.group(1)[0] == run[0] and len(f.group(1)) >= len(run))

LEAF_START = re.compile(r'(?:#{1,6}(?:[ \t]|$)|>|(?:\*[ \t]*){3,}$|(?:-[ \t]*){3,}$|(?:_[ \t]*){3,}$|`{3,}|~{3,}|[-*+](?:[ \t]|$)|1[.)](?:[ \t]|$))')
LIST_MARK = re.compile(r'( {0,3})([-+*]|\d{1,9}[.)])([ \t]+|$)')
THEMATIC_T = re.compile(r' {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$')

def indented_code(lines):
    """The lines of indented code blocks, as Pandoc's GFM reader reads them (fourth review): block
    quotes and list items are read as containers, with tabs counted in columns, so a line indented
    four columns past its container's content (a list item's text, or the text after '>') that
    does not continue a paragraph is code, inside a list item or a quotation too; a line that
    continues a list item's text is not. The lines of a fenced block opened inside a list item or a
    quotation, its fences included, are returned too (fifth review).
    Returned as line index -> the line's text as a code line (sixth review): its containers' marks
    and indentation taken off, then an indented code line's four columns, or as much of a fenced
    line's indentation as the opening fence had; a fence line is given without its indentation."""
    out = {}
    stack = []  # ('bq', 0) or ('li', the item's content column, relative to its container's)
    leaf = None  # 'para', 'code' or None
    fence = None  # (character, length, depth, indentation) of an open fenced block
    pending = []  # blank lines inside an indented code block, kept if a line of the block follows
    for i, line in enumerate(lines):
        t, tc, matched = line, 0, 0
        for kind, col in stack:
            if kind == 'bq':
                m = re.match(r' {0,3}>', t)
                if not m:
                    break
                k, c = m.end(), tc + m.end()
                if t[k:k + 1] == ' ':
                    k, c = k + 1, c + 1
                elif t[k:k + 1] == '\t':
                    k, c = (k + 1 if 4 - c % 4 == 1 else k), c + 1
                t, tc = t[k:], c
            elif t.strip() and _indent(t, tc) < col:
                break
            elif t.strip():
                t, tc = _strip(t, col, tc)
            matched += 1
        if fence is not None:
            if matched >= fence[2]:
                # A fence opened inside a block quote or list item (fifth review): its lines, the
                # closing one too, are code, which the line-by-line reading below does not see as a
                # fence. One opened at the top level is left to it.
                f = re.match(r'^ {0,3}(`{3,}|~{3,})[ \t]*$', t)
                closes = bool(f and f.group(1)[0] == fence[0] and len(f.group(1)) >= fence[1])
                if fence[2]:
                    out[i] = t.strip() if closes else re.sub(r'^ {0,%d}' % fence[3], '', t)
                if closes:
                    fence = None
                continue
            fence = None
        # A lazy continuation line of a paragraph keeps its containers and is never code.
        if matched < len(stack) and leaf == 'para' and t.strip() and not (_indent(t, tc) < 4 and LEAF_START.match(t.lstrip())):
            continue
        if matched < len(stack):
            stack, leaf = stack[:matched], None
        # New containers.
        while _indent(t, tc) < 4:
            m = re.match(r' {0,3}>', t)
            if m:
                k, c = m.end(), tc + m.end()
                if t[k:k + 1] == ' ':
                    k, c = k + 1, c + 1
                elif t[k:k + 1] == '\t':
                    k, c = (k + 1 if 4 - c % 4 == 1 else k), c + 1
                stack.append(('bq', 0))
                t, tc, leaf = t[k:], c, None
                continue
            m = LIST_MARK.match(t)
            if not m or THEMATIC_T.match(t):
                break
            empty = not t[m.end():].strip()
            if leaf == 'para' and (empty or (m.group(2)[0].isdigit() and not re.match(r'1[.)]$', m.group(2)))):
                break
            mc = tc + len(m.group(1)) + len(m.group(2))
            w = _indent(m.group(3), mc) if m.group(3) else 0
            if w >= 5 or empty:
                k = len(m.group(1)) + len(m.group(2)) + (1 if m.group(3)[:1] == ' ' or (m.group(3)[:1] == '\t' and 4 - mc % 4 == 1) else 0)
                stack.append(('li', len(m.group(1)) + len(m.group(2)) + 1))
                t, tc = t[k:], mc + 1
            else:
                stack.append(('li', len(m.group(1)) + len(m.group(2)) + w))
                t, tc = t[m.end():], mc + w
            leaf = None
        s = t.strip()
        # A blank line inside an indented code block is part of it (seventh review), but only when
        # a line of the block follows: blank lines after the block's last line are not.
        if leaf == 'code' and not s:
            pending.append((i, _strip(t, 4, tc)[0]))
            continue
        if leaf == 'code' and _indent(t, tc) >= 4:
            out.update(pending)
            pending = []
            out[i] = _strip(t, 4, tc)[0]
            continue
        pending = []
        if not s:
            leaf = None
            continue
        if _indent(t, tc) >= 4 and leaf != 'para':
            out[i] = _strip(t, 4, tc)[0]
            leaf = 'code'
            continue
        f = re.match(r'^( {0,3})(`{3,}|~{3,})(.*)$', t)
        if f and not (f.group(2)[0] == '`' and '`' in f.group(3)):
            fence, leaf = (f.group(2)[0], len(f.group(2)), len(stack), len(f.group(1))), None
            if stack:
                out[i] = t.strip()
            continue
        leaf = None if re.match(r'^ {0,3}(?:#{1,6}(?:[ \t]|$))', t) or THEMATIC_T.match(t) else 'para'
    return out

def read_defs(lines, skip=frozenset()):
    """The reference definitions (1.6.44, second review): a line "[label]: address" (or with the
    address alone on the next line, and a title after it) outside fenced blocks, where a paragraph
    starts: after a blank line, a heading, a rule, a fence or another definition, or first in the
    document. A first definition of a label counts. Returns (label -> address, the lines they take)."""
    refs, used = {}, set()
    fence = None
    prev = ''  # what the line before was: 'blank', 'def', 'block' or 'text'
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        f = fence_opens(lines[i]) if fence is None else None
        if i in skip:  # indented code defines nothing
            prev = 'block'
        elif f:
            fence, prev = f[0], 'block'
        elif fence is not None:
            if fence_closes(lines[i], fence):  # indented at most three spaces (seventh review)
                fence = None
        elif not s:
            prev = 'blank'
        else:
            m = REF_DEF.match(lines[i]) if prev in ('', 'blank', 'def', 'block') else None
            take = 0
            if m and m.group(2) and (m.group(2)[0] != '<' or m.group(2).endswith('>')):
                take, dest = 1, m.group(2)
            elif m and not m.group(2) and not m.group(3) and i + 1 < len(lines):
                n = re.match(r'^[ \t]*(\S+)[ \t]*(?:("[^"]*"|\'[^\']*\'|\([^()]*\))[ \t]*)?$', lines[i + 1])
                if n:
                    take, dest = 2, n.group(1)
            if take:
                dest = dest[1:-1] if dest.startswith('<') and dest.endswith('>') else dest
                refs.setdefault(ref_label(m.group(1)), decode_dest(dest))
                used.update(range(i, i + take))
                i += take
                prev = 'def'
                continue
            prev = 'block' if re.match(r'^(?:#{1,6}\s|(?:\*\*\*|---|___)\s*$)', s) else 'text'
        i += 1
    return refs, used

def convert(md):
    body = []
    lines = md.split('\n')
    icode = indented_code(lines)
    refs, def_lines = read_defs(lines, icode)
    REFS.clear()
    REFS.update(refs)
    i = 0
    fence = None  # the opening fence of the code block the line is in, if any
    joins = {}  # join_lines's pieces, read once per paragraph
    while i < len(lines):
        raw = lines[i]
        # A line of a code block, fenced or indented, its fences too, is printed as written, in one
        # Consolas run (sixth review: it was laid out as Markdown, so a numbered line became a list
        # item, '---' a rule and underscores emphasis); a link in it is never a hyperlink. Its blank
        # lines and trailing white space are part of it and kept (seventh review), and a fence
        # indented four spaces or more neither opens nor closes a block: inside one it is a line
        # of the block.
        if i in icode:
            body.append(code_para(icode[i]))
            i += 1
            continue
        if fence is not None:
            if fence_closes(raw, fence):
                fence = None
                body.append(code_para(raw.strip()))
            else:
                body.append(code_para(re.sub(r'^ {0,%d}' % find, '', raw)))
            i += 1
            continue
        line = raw.rstrip()
        s = line.strip()
        if not s or i in def_lines:  # a definition renders as nothing
            i += 1
            continue
        f = fence_opens(raw)
        if f:
            fence, find = f
            body.append(code_para(s))
            i += 1
            continue
        nl = False
        # A link or code span that runs onto later lines of the paragraph (1.6.44 review; any number
        # of lines, third review): those lines are read as one, joined by spaces, so the link is a
        # hyperlink and the code span code. Only then; any other line break is laid out as before.
        if not nl and fence is None:
            s, i = join_lines(lines, i, s, joins)
        if s.startswith('### '):
            body.append(para(s[4:], 'Heading3', nolink=nl))
        elif s.startswith('## '):
            body.append(para(s[3:], 'Heading2', nolink=nl))
        elif s.startswith('# '):
            body.append(para(s[2:], 'Heading1', nolink=nl))
        elif re.match(r'^(\*\*\*|---|___)\s*$', s):
            body.append('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="999999"/></w:pBdr></w:pPr></w:p>')
        elif s.startswith('> '):
            body.append(para(s[2:], 'Quote', nolink=nl))
        elif re.match(r'^[-*+]\s+', s):
            body.append(para(re.sub(r'^[-*+]\s+', '', s), 'ListBullet', ind=True, nolink=nl))
        elif re.match(r'^\d+[.)]\s+', s):
            body.append(para('• ' + re.sub(r'^\d+[.)]\s+', '', s), 'ListNumber', ind=True, nolink=nl))
        else:
            body.append(para(s, nolink=nl))
        i += 1
    return '\n'.join(body)

def build(md, title):
    LINKS.clear()
    parts = []
    if title:
        parts.append(para(title, 'Title'))
    parts.append(convert(md))
    body = '\n'.join(parts)
    # The relationships namespace is declared only when the document has a hyperlink, so a
    # document without one is unchanged.
    rns = ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"' if LINKS else ''
    document = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"{rns}>
<w:body>{body}<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:bottom="1440" w:left="1440" w:right="1440"/></w:sectPr></w:body></w:document>'''
    return document

def document_rels():
    """The document's relationships part: the styles, and one external relationship per hyperlink
    in the document build() last made."""
    if not LINKS:
        return DOC_RELS
    extra = ''.join(f'\n<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
                    f'Target="{html.escape(url, quote=True)}" TargetMode="External"/>' for rid, url in LINKS)
    return DOC_RELS.replace('\n</Relationships>', extra + '\n</Relationships>')

STYLES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:after="160" w:line="276" w:lineRule="auto"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:pPr><w:spacing w:after="240"/><w:jc w:val="center"/></w:pPr><w:rPr><w:b/><w:sz w:val="40"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:pPr><w:keepNext/><w:spacing w:before="320" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="30"/><w:color w:val="1F3864"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="120"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="26"/><w:color w:val="2E5496"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:pPr><w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="2"/></w:pPr><w:rPr><w:b/><w:i/><w:sz w:val="23"/><w:color w:val="2E5496"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:pPr><w:ind w:left="720" w:right="720"/><w:spacing w:after="160"/></w:pPr><w:rPr><w:i/><w:color w:val="404040"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/><w:pPr><w:spacing w:after="80"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="ListNumber"><w:name w:val="List Number"/><w:pPr><w:spacing w:after="80"/></w:pPr></w:style>
</w:styles>'''

CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>'''

RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''

DOC_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>'''

def main():
    # The title is words from a memo or a report: the SKILLs write it to a file with the Write tool
    # and pass --title-file FILE (WIN9), so no shell changes its quotation marks, $ or backticks.
    # The third argument still works; both at once is an error.
    from utf8_stdio import text_argument
    args = sys.argv[1:]
    title_file = None
    if '--title-file' in args:
        i = args.index('--title-file')
        if i + 1 >= len(args):
            print('--title-file needs a file name', file=sys.stderr)
            sys.exit(2)
        title_file = args[i + 1]
        args = args[:i] + args[i + 2:]
    if len(args) < 2:
        print('usage: md2docx.py input.md output.docx ["Document Title" | --title-file FILE]', file=sys.stderr)
        sys.exit(2)
    inp, outp = args[0], args[1]
    try:
        title = text_argument(args[2] if len(args) > 2 else None, title_file,
                              'the third argument (the title)', '--title-file') or ''
    except (OSError, ValueError) as e:
        print(str(e), file=sys.stderr)
        sys.exit(2)
    with open(inp, encoding='utf-8') as f:
        md = f.read()
    document = build(md, title)
    with zipfile.ZipFile(outp, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', CONTENT_TYPES)
        z.writestr('_rels/.rels', RELS)
        z.writestr('word/document.xml', document)
        z.writestr('word/styles.xml', STYLES)
        z.writestr('word/_rels/document.xml.rels', document_rels())
    print(f'Wrote {outp}')

if __name__ == '__main__':
    # python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
    import os
    import sys
    _here = os.path.dirname(os.path.realpath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    main()

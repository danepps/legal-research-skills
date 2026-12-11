#!/usr/bin/env python3
"""Minimal, dependency-free Markdown -> .docx converter (stdlib only).
Handles: #/##/### headings, **bold**, *italic*, `code`, bullet & numbered lists,
blockquotes, horizontal rules, and [^n]-style footnote markers/defs (rendered inline).
An inline link [text](https://...) becomes a real Word hyperlink when its address is an http or
https address with a host, no user name or password, and no white space or control character
(1.6.44); a link with any other address is written as its text alone. A document with no link
gives the same document.xml and relationships part as before.
Usage: python3 md2docx.py input.md output.docx ["Document Title"]
"""
import sys, re, zipfile, html

def esc(s):
    return html.escape(s, quote=False)

# An inline link or image: [label](destination) or [label](destination "title"); not a footnote
# marker. The same shape check_memo_quotes.py reads.
LINK = re.compile(r'!?\[(?!\^)((?:[^\[\]\n]|\[[^\[\]\n]*\](?!\())*)\]\(\s*(<[^<>\n]*>|(?:[^\s()<>]|\([^\s()<>]*\))+)'
                  r'(?:\s+(?:"[^"\n]*"|\'[^\'\n]*\'|\([^()\n]*\)|“[^”\n]*”|‘[^’\n]*’))?\s*\)')
LINK_DEST = re.compile(r'^(?:[A-Za-z][A-Za-z0-9+.\-]*:|/|#|\.\.?/)')
# A host name with at least one dot, as the workflow requires (1.6.44 review).
HOST = re.compile(r'^(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.?(?::\d{1,5})?$')
CODE_SPAN = re.compile(r'`[^`]+?`')  # the code spans _runs() writes in code type
LINK_MARK = re.compile('(\\d+)')
LINKS = []  # (relationship id, address) of the hyperlinks in the document being built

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

def runs(text, nolink=False):
    """Convert inline markdown to a list of w:r run XML strings. A link inside a code span, or in
    a line of a fenced code block (nolink), is written as it stands, never as a hyperlink. Each
    link is replaced by a mark while bold and italic are read, so emphasis around a link applies to
    the link's words and leaves no asterisks."""
    found = []
    if not nolink:
        code = [m.span() for m in CODE_SPAN.finditer(text)]
        for m in LINK.finditer(text):
            if any(a <= m.start() < b for a, b in code):
                continue
            dest = m.group(2).strip()
            if dest.startswith('<') and dest.endswith('>'):
                dest = dest[1:-1].strip()
            if LINK_DEST.match(dest):
                found.append((m, dest))
    if not found:
        return _runs(text)
    marked, at = [], 0
    for n, (m, _) in enumerate(found):
        marked.append(text[at:m.start()] + '%d' % n)
        at = m.end()
    marked.append(text[at:])

    def link_runs(n, props):
        m, dest = found[n]
        target = web_address(dest)
        if not target:
            return _runs(m.group(1), extra=props)
        rid = 'rIdLink%d' % (len(LINKS) + 1)
        LINKS.append((rid, target))
        return f'<w:hyperlink r:id="{rid}">{_runs(m.group(1), True, props)}</w:hyperlink>'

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
        if c: props.append('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>')
        if link: props.append('<w:color w:val="0563C1"/><w:u w:val="single"/>')
        rpr = f'<w:rPr>{"".join(props)}</w:rPr>' if props else ''
        out.append(f'<w:r>{rpr}<w:t xml:space="preserve">{esc(t)}</w:t></w:r>')
    return ''.join(out) or '<w:r><w:t/></w:r>'

def para(text, style=None, ind=False, nolink=False):
    ppr = '<w:pPr>'
    if style:
        ppr += f'<w:pStyle w:val="{style}"/>'
    if ind:
        ppr += '<w:ind w:left="360" w:hanging="360"/>'
    ppr += '</w:pPr>'
    return f'<w:p>{ppr}{runs(text, nolink)}</w:p>'

def convert(md):
    body = []
    lines = md.split('\n')
    i = 0
    fence = None  # the opening fence of the code block the line is in, if any
    while i < len(lines):
        line = lines[i].rstrip()
        s = line.strip()
        if not s:
            i += 1
            continue
        # A line of a fenced code block is laid out as before, but a link in it is never a hyperlink.
        f = re.match(r'^(`{3,}|~{3,})(.*)$', s)
        if fence is None and f and not (f.group(1)[0] == '`' and '`' in f.group(2)):
            fence, nl = f.group(1), False
        elif fence is not None and f and f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence) and not f.group(2).strip():
            fence, nl = None, False
        else:
            nl = fence is not None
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
    inp, outp = sys.argv[1], sys.argv[2]
    title = sys.argv[3] if len(sys.argv) > 3 else ''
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
    main()

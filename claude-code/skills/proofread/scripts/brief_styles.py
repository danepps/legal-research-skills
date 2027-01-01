"""Add paragraph styles for a brief without editing any existing definition."""
from dataclasses import dataclass
from xml.dom import XMLNS_NAMESPACE

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


@dataclass(frozen=True)
class _Style:
    ident: str
    name: str
    points: int = 14
    bold: bool = False
    italic: bool = False
    center: bool = False
    keep: bool = False
    # Paragraph dimensions are twips, except for line spacing in 240ths.
    before: int = 0
    after: int = 0
    line: int = 240
    left: int = 0
    right: int = 0
    first: int = 0
    outline: int = 9  # Body level. Only the three headings enter the outline.
    index: bool = False


_STYLES = {
    "normal": _Style("Normal", "Normal"),
    "body": _Style("BriefBody", "Brief Body", line=480, first=720),
    "court": _Style("CourtName", "Court Name", bold=True, center=True, keep=True, after=160),
    "docket": _Style("DocketNumber", "Docket Number", center=True, keep=True, before=360, after=320),
    "caption": _Style("CaseCaption", "Case Caption", center=True, keep=True, before=180, after=80),
    "title": _Style("Title", "Title", 17, bold=True, center=True, keep=True, before=480, after=280),
    "subtitle": _Style("Subtitle", "Subtitle", center=True, after=220),
    "h1": _Style("Heading1", "heading 1", 15, bold=True, center=True, keep=True,
                 before=280, after=140, outline=0),
    "h2": _Style("Heading2", "heading 2", bold=True, keep=True, before=220, after=100, outline=1),
    "h3": _Style("Heading3", "heading 3", italic=True, keep=True, before=160, after=80,
                 left=360, outline=2),
    "quote": _Style("Quote", "Quote", before=120, after=120, left=720, right=720),
    "signature": _Style("Signature", "Signature", before=60),
    "footnote": _Style("FootnoteText", "footnote text", 12, after=80, first=360),
    "endnote": _Style("EndnoteText", "endnote text", 12, after=80, first=360),
    "toc_heading": _Style("TOCHeading", "TOC Heading", 15, bold=True, center=True, keep=True, after=240),
    "toc1": _Style("TOC1", "toc 1", bold=True, before=160, after=80, index=True),
    "toc2": _Style("TOC2", "toc 2", after=100, left=360, index=True),
    "toc3": _Style("TOC3", "toc 3", after=100, left=720, index=True),
    "toa_heading": _Style("TOAHeading", "TOA Heading", 15, bold=True, center=True, keep=True, after=240),
    "toa": _Style("TableofAuthorities", "table of authorities", after=100, left=360, first=-360, index=True),
    "footer": _Style("Footer", "footer", 12, center=True),
}
ROLES = tuple(_STYLES)
# Word regenerates index results and notes using their native style names.
_FIXED = {"normal", "body", "toc1", "toc2", "toc3", "toa", "footnote", "endnote"}
_CUSTOM = {"court", "docket", "caption", "body"}


def _children(parent, tag):
    return (n for n in parent.childNodes if n.namespaceURI == W and n.localName == tag)


def _catalog(doc):
    root = doc.documentElement
    if root.namespaceURI != W or root.localName != "styles":
        raise ValueError("Expected a Word styles part")
    names, ids, styles = {}, set(), {}
    for node in _children(root, "style"):
        ident = node.getAttributeNS(W, "styleId")
        if ident and ident in styles:
            raise ValueError(f"Ambiguous style ID {ident}")
        styles[ident] = node
        ids.add(ident.casefold())
        name = next(_children(node, "name"), None)
        if name is not None:
            key = " ".join(name.getAttributeNS(W, "val").casefold().split())
            paragraph = node.getAttributeNS(W, "type") in ("", "paragraph")
            # A non-paragraph or ambiguous name is occupied but unsafe to use.
            names[key] = ident if paragraph and key not in names else None
    return names, ids, styles


def _name(role, names, fresh):
    name = _STYLES[role].name
    if role not in _FIXED:
        alternate = "Brief " + name[:1].upper() + name[1:]
        if alternate.casefold() in names or (fresh and name.casefold() in names):
            return alternate
    return name


def existing_styles(doc):
    """Recognize roles by paragraph style name, including user-defined IDs."""
    names, _, _ = _catalog(doc)
    return {role: ident for role in ROLES if (ident := names.get(_name(role, names, False).casefold()))}


def ensure_styles(doc, roles, width=9360, *, fresh=False):
    """Return requested role IDs. Pass fresh=True for a draft with dormant styles.

    New definitions use the document's own Normal and next-body IDs if present.
    A fresh layout uses a separate Brief variant for occupied names where Word
    permits it. Never replace an existing style, even when its ID looks familiar.
    """
    requested = set(roles)
    if requested.difference(ROLES):
        raise ValueError("Unknown brief paragraph role")
    if type(width) is not int or width <= 0:
        raise ValueError("Expected a positive text width in twips")
    names, used, styles = _catalog(doc)
    empty = not used
    resolved, additions = {}, {}
    for role, spec in _STYLES.items():
        if role not in requested:
            continue
        name = _name(role, names, fresh)
        key = name.casefold()
        # A previous pass may have added an absent native style, while
        # disambiguating others. Reuse an exact match even in fresh mode.
        current = names.get(spec.name.casefold())
        if fresh and current and name != spec.name and key not in names:
            expected = _style(doc, role, current, spec.name, role in _CUSTOM, width,
                              names.get("normal"), names.get("brief body"), False)
            if styles[current].toxml() == expected.toxml():
                resolved[role] = current
                continue
        if key in names:
            if not names[key]:
                raise ValueError(f"Cannot safely reuse paragraph style {name}")
            resolved[role] = names[key]
            continue
        custom = role in _CUSTOM or name != spec.name
        ident = spec.ident if name == spec.name else "Brief" + spec.ident
        while ident.casefold() in used:
            ident = "Alt" + ident
        used.add(ident.casefold())
        resolved[role] = ident
        additions[role] = (name, custom)
    normal = resolved.get("normal") or names.get("normal")
    body = resolved.get("body") or names.get("brief body")
    for role, (name, custom) in additions.items():
        el = _style(doc, role, resolved[role], name, custom, width, normal, body, empty)
        doc.documentElement.appendChild(el)
    return resolved


def _style(doc, role, ident, name, custom, width, normal, body, empty):
    root = doc.documentElement
    prefix = (root.prefix or "w") + ":"

    def add(parent, tag, **attrs):
        el = doc.createElementNS(W, prefix + tag)
        if parent is None and not root.prefix:
            # An unprefixed default namespace does not apply to attributes.
            el.setAttributeNS(XMLNS_NAMESPACE, "xmlns:w", W)
        for k, v in attrs.items():
            el.setAttributeNS(W, prefix + k, str(v))
        if parent is not None:
            parent.appendChild(el)
        return el

    spec = _STYLES[role]
    flags = {"customStyle": 1} if custom else {}
    if role == "normal" and empty:
        flags["default"] = 1
    style = add(None, "style", type="paragraph", styleId=ident, **flags)
    add(style, "name", val=name)
    if normal and role != "normal":
        add(style, "basedOn", val=normal)
    if body and role in {"h1", "h2", "h3", "quote"}:
        add(style, "next", val=body)
    if not spec.index:
        add(style, "qFormat")
    p = add(style, "pPr")
    if spec.keep:
        add(p, "keepNext")
    if spec.keep or spec.index:
        add(p, "keepLines")
    add(p, "widowControl")
    if spec.index:
        add(add(p, "tabs"), "tab", val="right", leader="dot", pos=width)
    add(p, "spacing", before=spec.before, after=spec.after, line=spec.line, lineRule="auto")
    indent = {"firstLine": spec.first} if spec.first >= 0 else {"hanging": -spec.first}
    add(p, "ind", left=spec.left, right=spec.right, **indent)
    add(p, "jc", val="center" if spec.center else "left")
    add(p, "outlineLvl", val=spec.outline)
    r = add(style, "rPr")
    font = "Times New Roman"
    add(r, "rFonts", ascii=font, hAnsi=font, eastAsia=font, cs=font)
    if spec.bold:
        add(r, "b")
        add(r, "bCs")
    if spec.italic:
        add(r, "i")
        add(r, "iCs")
    add(r, "color", val="000000")
    add(r, "sz", val=spec.points * 2)
    add(r, "szCs", val=spec.points * 2)
    return style

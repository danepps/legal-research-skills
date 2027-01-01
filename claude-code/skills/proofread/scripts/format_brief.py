"""Inspect, style a copy of, and verify a brief. Local files only."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from xml.dom import minidom
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brief_review import encoded, fields, prose, read, require, sha, write_new
from brief_source import new_package
from brief_styles import W, ROLES, ensure_styles
from utf8_stdio import use_utf8

MAIN = "word/document.xml"
STYLES = "word/styles.xml"
LIMIT = 96 * 1024 * 1024
HEADINGS = ("h1", "h2", "h3")
BODY_ROLES = {"title", "subtitle", "court", "docket", "caption", "body", *HEADINGS,
              "quote", "signature", "toc_heading", "toc1", "toc2", "toc3", "toa_heading", "toa"}
CONTENT_LABELS = {"contents", "table of contents"}
MAJOR = {"argument", "introduction", "jurisdiction", "jurisdictional statement",
         "statement of jurisdiction", "questions presented", "question presented",
         "issues presented", "statement of the issues", "statement of the case",
         "statement of facts", "standard of review", "summary of argument",
         "summary of the argument", "conclusion", "preliminary statement"}


def word(node, name):
    return node.namespaceURI == W and node.localName == name


def children(node, name):
    return [e for e in node.childNodes if word(e, name)]


def one(node, name):
    if node is None:
        return None
    matches = children(node, name)
    require(len(matches) <= 1, "Duplicate Word properties. Repair the original first.")
    return matches[0] if matches else None


def attr(node, key="val"):
    return node.getAttributeNS(W, key) if node is not None else ""


def xml(data, root):
    require(b"\0" not in data and b"<!DOCTYPE" not in data.upper(), "Unsupported XML in the Word document.")
    doc = minidom.parseString(data)
    require(word(doc.documentElement, root), "Expected a standard Word DOCX part.")
    return doc


def pack(parts):
    # Stable timestamps let validation reconstruct the exact output independently.
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, value in parts.items():
            archive.writestr(ZipInfo(name), value, compress_type=ZIP_DEFLATED)
    return stream.getvalue()


def unpack(data):
    with ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        require(len(members) <= 4096 and sum(m.file_size for m in members) <= LIMIT,
                "The Word package is too large for this formatter.")
        names = {m.filename.casefold() for m in members}
        require(len(names) == len(members) and not any(m.flag_bits & 1 for m in members),
                "Ambiguous or encrypted Word package.")
        require(not any("_xmlsignatures/" in n or "vbaproject" in n for n in names),
                "Do not format a signed or macro-enabled document.")
        require(all(n in archive.namelist() for n in (MAIN, STYLES, "[Content_Types].xml",
                                                      "word/_rels/document.xml.rels", "_rels/.rels")),
                "Expected a Word DOCX with a styles part.")
        parts = {m.filename: archive.read(m) for m in members}
    require(b"macroenabled" not in parts["[Content_Types].xml"].lower(), "Unsupported macro-enabled document.")
    if "word/settings.xml" in parts:
        settings = xml(parts["word/settings.xml"], "settings")
        for tag in ("writeProtection", "documentProtection", "trackRevisions"):
            for item in settings.getElementsByTagNameNS(W, tag):
                key = "enforcement" if tag == "documentProtection" else "val"
                require(attr(item, key) in ("false", "off", "0"),
                        "Use a separate, editable copy with change tracking off. Do not bypass protection.")
    return parts


def hidden(node):
    return any(node.getElementsByTagNameNS(W, tag) for tag in ("vanish", "webHidden", "specVanish"))


def hidden_styles(styles):
    """Include both paragraph and character style chains. Err on the side of hiding."""
    items = children(styles.documentElement, "style")
    unsafe = {attr(s, "styleId") for s in items if hidden(s)}
    while True:
        extra = {attr(s, "styleId") for s in items if attr(one(s, "basedOn")) in unsafe}
        if extra <= unsafe:
            break
        unsafe.update(extra)
    defaults = one(styles.documentElement, "docDefaults")
    if (defaults and hidden(defaults)) or any(attr(s, "styleId") in unsafe and
            attr(s, "default") in ("true", "1", "on") for s in items):
        unsafe.add("")
    return unsafe


def style_info(styles):
    info = {}
    unsafe = hidden_styles(styles)
    for s in children(styles.documentElement, "style"):
        if attr(s, "type") not in ("", "paragraph"):
            continue
        key = attr(s, "styleId")
        require(key and key not in info, "Ambiguous paragraph styles.")
        pp = one(s, "pPr")
        info[key] = dict(hidden=key in unsafe, name=attr(one(s, "name")), base=attr(one(s, "basedOn")),
                         outline=attr(one(pp, "outlineLvl")), numbered=one(pp, "numPr") is not None,
                         default=attr(s, "default") in ("1", "true", "on"))
    return info


def inherited(info, key, prop):
    seen = set()
    while key in info and key not in seen:
        seen.add(key)
        if info[key][prop]:
            return info[key][prop]
        key = info[key]["base"]
    return ""


def outline_level(info, key):
    """Honor explicit and inherited levels before Word's built-in heading names."""
    level = inherited(info, key, "outline")
    if level:
        return level
    name = info.get(key, {}).get("name", "")
    match = re.fullmatch(r"heading ([1-3])", " ".join(name.casefold().split()))
    return str(int(match[1]) - 1) if match else ""


def label(text):
    return " ".join(text.lower().split()).rstrip(":")


def propose(text):
    name = label(text)
    if name in MAJOR:
        return "h1"
    if name in CONTENT_LABELS:
        return "toc_heading"
    if name == "table of authorities":
        return "toa_heading"
    if re.fullmatch(r"no\. [0-9][\w.—–-]*", name):
        return "docket"
    if re.match(r"^(reply |opening |answering |response |principal )?brief (of|for|in) ", name) and len(name) < 120:
        return "title"
    if re.match(r"^(?:respectfully submitted|/s/ )", name):
        return "signature"
    return "body"


def visible(p):
    marks = {"tab": "\t", "ptab": "\t", "cr": "\n", "br": "\n", "noBreakHyphen": "\u2011"}
    output = []
    for element in p.getElementsByTagNameNS(W, "*"):
        if word(element, "t"):
            output.extend(t.data for t in element.childNodes if t.nodeType in (t.TEXT_NODE, t.CDATA_SECTION_NODE))
        elif element.localName in marks and word(element.parentNode, "r"):
            output.append(marks[element.localName])
    return "".join(output)


def field_ranges(body):
    """Account for split instructions, nested fields and multi-paragraph results."""
    stack, protected, authorities = [], set(), set()
    live = False
    for block in body.childNodes:
        if block.nodeType != block.ELEMENT_NODE:
            continue
        for e in block.getElementsByTagNameNS(W, "*"):
            if not (word(e, "fldSimple") or word(e, "fldChar") or word(e, "instrText")):
                continue
            protected.add(block)
            if word(e, "instrText"):
                require(stack, "Word instruction outside a field.")
                stack[-1][0] += "".join(t.data for t in e.childNodes if t.nodeType == t.TEXT_NODE)
                continue
            if word(e, "fldSimple"):
                instruction, blocks = attr(e, "instr"), [block]
            elif attr(e, "fldCharType") == "begin":
                stack.append(["", [block]])
                continue
            elif attr(e, "fldCharType") == "end":
                require(stack, "Unbalanced Word fields.")
                instruction, blocks = stack.pop()
                blocks.append(block)
            else:
                continue
            if re.match(r"\s*TOC\b", instruction, re.I):
                live = True
            elif re.match(r"\s*TOA\b", instruction, re.I):
                authorities.update(blocks)
        for _, blocks in stack:
            protected.add(block)
            blocks.append(block)
    require(not stack, "Unbalanced Word fields.")
    return protected, live, authorities


def possible_contents(paragraphs, info, authorities):
    """A lone tab on a cover can precede a docket number or even 'DC'."""
    from brief_pages import ROMAN
    from filing_review import AUTHORITIES

    headings, tabbed = set(), set()
    in_authorities = previous_row = False
    for p in paragraphs:
        text = visible(p).strip()
        title = label(text)
        style = attr(one(one(p, "pPr"), "pStyle"))
        name = label(info.get(style, {}).get("name", ""))
        if title in CONTENT_LABELS or re.fullmatch(r"toc\s*[1-9]|toc heading", name):
            return True
        if not text:
            continue
        if AUTHORITIES.fullmatch(title):
            in_authorities = True
        elif title in MAJOR:
            in_authorities = False
        match = re.search(r"(\.{3}|\t)\s*(\d+|[ivxlcdm]+)$", text, re.I)
        if not match or not (match[2].isdigit() or ROMAN.fullmatch(match[2])):
            headings.add(title)
            previous_row = False
            continue
        block = p
        while not word(block.parentNode, "body"):
            block = block.parentNode
        entry = label(text[:match.start()].rstrip(". "))
        if (block in authorities or name == "table of authorities" or not entry
                or entry in ("case no", "docket no", "no", "case number", "docket number")):
            previous_row = False
            continue
        if entry in MAJOR or AUTHORITIES.fullmatch(entry):
            return True
        if in_authorities:
            continue
        if match[1] == "..." or previous_row:
            return True
        tabbed.add(entry)
        previous_row = True
    return bool(tabbed & headings)


def inventory(body, styles, hints):
    info = style_info(styles)
    protected, live, authorities = field_ranges(body)
    unsafe = hidden_styles(styles)
    paras = children(body, "p")
    nested = body.getElementsByTagNameNS(W, "p")
    manual = possible_contents(nested, info, authorities)
    gallery = any(label(attr(e)) in CONTENT_LABELS for e in body.getElementsByTagNameNS(W, "docPartGallery"))
    rows = {}
    default = next((key for key, s in info.items() if s["default"]), "")
    for index, p in enumerate(paras):
        pp, text = one(p, "pPr"), visible(p)
        style = attr(one(pp, "pStyle")) or default
        name = info.get(style, {}).get("name", "")
        outline = attr(one(pp, "outlineLvl")) or outline_level(info, style)
        reasons = []
        if ("" in unsafe or style in unsafe or hidden(p) or
                any(attr(e) in unsafe for e in p.getElementsByTagNameNS(W, "rStyle"))):
            reasons.append("hidden content")
            text = ""
        if not text.strip():
            reasons.append("empty")
        if p in protected:
            reasons.append("field")
        if one(pp, "numPr") or inherited(info, style, "numbered"):
            reasons.append("list")
        if any(p.getElementsByTagNameNS(W, n) for n in (
                "ins", "del", "moveFrom", "moveTo", "pPrChange", "rPrChange", "drawing",
                "object", "pict", "sdt", "sectPr", "altChunk", "delText", "contentPart", "sym", "ruby")):
            reasons.append("complex content")
        direct = any(p.getElementsByTagNameNS(W, n) for n in ("rFonts", "sz", "color"))
        formatted = bool(direct or (style and style != default and name.lower() != "normal")
                         or outline or (pp and any(e.nodeType == e.ELEMENT_NODE and
                         e.localName not in ("pStyle", "proofErr") for e in pp.childNodes)))
        hint = hints[index] if hints else "auto"
        suggested = "keep" if formatted or reasons else propose(text) if hint == "auto" else hint
        rows[f"P{index+1}"] = dict(text=text, style=style, outline=outline, formatted=formatted,
                                   protected=reasons, suggested=suggested)
    toc = "field" if live else "possible existing contents" if gallery or manual else "none detected"
    require(any(v["text"].strip() for v in rows.values()), "No main-story text found.")
    # A Normal paragraph can be intentional in a styled document. Fill gaps only by explicit ID.
    existing = hints is None and (any(r["formatted"] for r in rows.values()) or live or manual or gallery)
    if existing:
        for row in rows.values():
            row["suggested"] = "keep"
    return dict(paragraphs=rows, styles=info, toc=toc, nested_paragraphs=len(nested)-len(paras),
                preserve_by_default=existing)


def load_source(folder):
    inputs = read(folder, "inputs.json")
    fields(inputs, ["draft"])
    path = Path(prose(inputs["draft"]))
    require(path.is_absolute() and path.is_file(), "Supply an absolute path to the draft.")
    suffix = path.suffix.lower()
    require(suffix in (".txt", ".md", ".markdown", ".docx"), "Use a DOCX, Markdown or plain-text brief.")
    require(path.stat().st_size <= LIMIT, "Draft exceeds the size limit.")
    source = path.read_bytes()
    hints = None
    if suffix == ".docx":
        parts = unpack(source)
    else:
        parts, hints = new_package(source.decode("utf-8-sig"), suffix != ".txt")
    main, styles = xml(parts[MAIN], "document"), xml(parts[STYLES], "styles")
    body = one(main.documentElement, "body")
    require(body is not None, "Missing Word document body.")
    packet = dict(version=1, inputs=sha(encoded(inputs)), source=sha(source), kind=suffix,
                  **inventory(body, styles, hints))
    return packet, source, parts, body, styles


def insert(parent, tag, reference=None, **attrs):
    doc = parent.ownerDocument
    prefix = doc.documentElement.prefix
    require(prefix, "Use a Word document with an explicit WordprocessingML prefix.")
    child = doc.createElementNS(W, prefix + ":" + tag)
    for key, value in attrs.items():
        child.setAttributeNS(W, prefix + ":" + key, str(value))
    parent.insertBefore(child, reference)
    return child


def properties(p):
    return one(p, "pPr") or insert(p, "pPr", p.firstChild)


def set_style(p, ident):
    pp = properties(p)
    old = one(pp, "pStyle")
    insert(pp, "pStyle", pp.firstChild, val=ident)
    if old is not None:
        pp.removeChild(old)


def page_before(p):
    pp = properties(p)
    if one(pp, "pageBreakBefore") is None:
        after = next((e for e in pp.childNodes if e.nodeType == e.ELEMENT_NODE
                      and e.localName not in ("pStyle", "keepNext", "keepLines")), None)
        insert(pp, "pageBreakBefore", after)


def start_field(p, command):
    insert(insert(p, "r"), "fldChar", fldCharType="begin", dirty="true")
    instruction = insert(insert(p, "r"), "instrText")
    instruction.setAttribute("xml:space", "preserve")
    instruction.appendChild(p.ownerDocument.createTextNode(" " + command + " "))
    insert(insert(p, "r"), "fldChar", fldCharType="separate")


def end_field(p):
    insert(insert(p, "r"), "fldChar", fldCharType="end")


def section_numbers(body, anchor, cover):
    """For fresh drafts only. Keep section breaks outside the replaceable TOC field."""
    main = one(body, "sectPr")
    if cover is not None:
        first = main.cloneNode(True)
        first.removeChild(one(first, "footerReference"))
        properties(cover).appendChild(first)
    front = main.cloneNode(True)
    insert(front, "pgNumType", fmt="lowerRoman", start=1)
    stop = insert(body, "p", anchor)
    pp = properties(stop)
    insert(pp, "spacing", line=20, lineRule="exact", after=0, before=0)
    pp.appendChild(front)
    insert(main, "pgNumType", fmt="decimal", start=1)


def style_chain(by_id, ident):
    seen = set()
    while ident in by_id and ident not in seen:
        seen.add(ident)
        yield by_id[ident]
        ident = attr(one(by_id[ident], "basedOn"))


def printed_forms(styles, paragraphs, entries, ids):
    """Predict only capitalization that the heading runs and cached TOC row request."""
    by_id = {attr(s, "styleId"): s for s in children(styles.documentElement, "style")}
    defaults = one(one(one(styles.documentElement, "docDefaults"), "rPrDefault"), "rPr")

    def rendered(text, paragraph_style, direct=None):
        char_style = attr(one(direct, "rStyle"))
        props = [direct]
        for ident in (char_style, paragraph_style):
            props.extend(one(s, "rPr") for s in style_chain(by_id, ident))
        props.append(defaults)
        for tag in ("caps", "smallCaps"):
            for prop in props:
                flag = one(prop, tag)
                if flag is not None:
                    if attr(flag) not in ("false", "off", "0"):
                        return text.upper()
                    break
        return text

    forms = []
    for key, level, text in entries:
        p = paragraphs[key]
        style = attr(one(one(p, "pPr"), "pStyle"))
        runs = p.getElementsByTagNameNS(W, "r")
        shown = "".join(rendered(visible(run), style, one(run, "rPr")) for run in runs)
        forms.append((" ".join(shown.split()), rendered(text, ids[f"toc{level}"])))
    return forms


def earlier_tabs(styles, ident, width):
    """Find inherited stops that could intercept the row's one page-number tab."""
    by_id = {attr(s, "styleId"): s for s in children(styles.documentElement, "style")}
    chain = [one(one(styles.documentElement, "docDefaults"), "pPrDefault"), *style_chain(by_id, ident)]
    positions = set()
    for style in chain:
        tabs = one(one(style, "pPr"), "tabs")
        if tabs is not None:
            for tab in children(tabs, "tab"):
                pos = attr(tab, "pos")
                if pos.isdecimal() and 0 < int(pos) < width:
                    positions.add(int(pos))
    return sorted(positions)


def contents(body, anchor, headings, ids, labels, split, width, styles):
    """Add a refreshable TOC and linked cached titles. No assumed page numbers."""
    taken = {attr(b, "name").casefold() for b in body.getElementsByTagNameNS(W, "bookmarkStart")}
    used = {attr(b, "id") for tag in ("bookmarkStart", "bookmarkEnd")
            for b in body.getElementsByTagNameNS(W, tag)}
    previous = [e for e in body.childNodes[:body.childNodes.index(anchor)] if e.nodeType == e.ELEMENT_NODE]
    title = insert(body, "p", anchor)
    set_style(title, ids["toc_heading"])
    if not split:
        if previous:
            page_before(title)
        page_before(anchor)
    insert(insert(title, "r"), "t").appendChild(body.ownerDocument.createTextNode("Table of Contents"))
    clear = {level: earlier_tabs(styles, ids[f"toc{level}"], width) for level in (1, 2, 3)}
    number = 0
    for index, (target, level, text) in enumerate(headings):
        while True:
            number += 1
            name = f"BriefPoint{number}"
            if str(number) not in used and name.casefold() not in taken:
                break
        # A collapsed bookmark locates the page without rewrapping runs, links or comments.
        pp = one(target, "pPr")
        first = pp.nextSibling if pp else target.firstChild
        insert(target, "bookmarkStart", first, id=number, name=name)
        insert(target, "bookmarkEnd", first, id=number)
        row = insert(body, "p", anchor)
        set_style(row, ids["toc" + str(level)])
        # Set the page column only on new rows. Leave the original styles alone.
        tabs = insert(properties(row), "tabs")
        for pos in clear[level]:
            insert(tabs, "tab", val="clear", pos=pos)
        insert(tabs, "tab", val="right", leader="dot", pos=width)
        if index == 0:
            start_field(row, r'TOC \o "1-3" \h \z \u')
        link = insert(row, "hyperlink", anchor=name)
        insert(insert(link, "r"), "t").appendChild(body.ownerDocument.createTextNode(text))
        insert(insert(row, "r"), "tab")
        start_field(row, f"PAGEREF {name} \\h")
        cache = insert(insert(row, "r"), "t")
        if labels:
            cache.appendChild(body.ownerDocument.createTextNode(labels[index]))
        end_field(row)
    end_field(row)
    if split:
        section_numbers(body, anchor, previous[-1] if previous else None)


def text_width(body, anchor):
    section = None
    for elem in body.childNodes[body.childNodes.index(anchor):]:
        if word(elem, "sectPr"):
            section = elem
        elif word(elem, "p"):
            section = one(one(elem, "pPr"), "sectPr")
        if section is not None:
            break
    margins = one(section, "pgMar")
    width = int(attr(one(section, "pgSz"), "w") or "12240")
    for key in ("left", "right", "gutter"):
        width -= int(attr(margins, key) or ("0" if key == "gutter" else "1440"))
    return width


def select(packet, choices):
    fields(choices, ["changes", "toc_before"], ["accept_suggestions", "style_map", "split_numbering"])
    rows, info = packet["paragraphs"], packet["styles"]
    accept = choices.get("accept_suggestions", False)
    require(type(accept) is bool, "accept_suggestions must be a boolean.")
    changes = choices["changes"]
    require(type(changes) is dict and changes.keys() <= rows.keys(), "Unknown paragraph ID.")
    actions = {}
    for key, row in rows.items():
        role = changes.get(key, row["suggested"] if accept else "keep")
        if role == "keep":
            continue
        require(not row["protected"], f"{key} is protected. Keep it as supplied.")
        require(type(role) is str and role in BODY_ROLES, "Unknown brief style.")
        actions[key] = role
    mapping = choices.get("style_map", {})
    require(type(mapping) is dict and mapping.keys() <= BODY_ROLES, "Unknown style mapping.")
    for role, ident in mapping.items():
        require(isinstance(ident, str) and ident in info and not info[ident]["hidden"]
                and not inherited(info, ident, "numbered"),
                "Map only to an existing, unnumbered paragraph style.")
        outline = outline_level(info, ident)
        expected = str(HEADINGS.index(role)) if role in HEADINGS else "9"
        require((outline or "9") == expected, "Check the mapped style's outline level.")
    before = choices["toc_before"]
    split = choices.get("split_numbering", False)
    require(type(split) is bool and (not split or (before is not None and packet["kind"] != ".docx")),
            "Split numbering is available only for text or Markdown with a new TOC.")
    if before is not None:
        require(isinstance(before, str) and before in rows and not rows[before]["protected"],
                "Choose an eligible main-story paragraph for the contents.")
        require(packet["toc"] == "none detected", "Possible existing contents. Do not insert a second table.")
        require(not any(role.startswith("toc") for role in actions.values()), "Do not create duplicate contents.")
    return actions, mapping, before, split


def apply(packet, source, parts, body, styles, choices, labels=None, *, forms=None):
    actions, mapping, before, split = select(packet, choices)
    new = packet["kind"] != ".docx"
    if not (new or actions or before):
        return source, {}, []
    paragraphs = dict(zip(packet["paragraphs"], children(body, "p")))
    anchor = paragraphs[before] if before else next(iter(paragraphs.values()))
    wanted = set(ROLES) if new else set(actions.values())
    if before:
        wanted.update(("toc_heading", "toc1", "toc2", "toc3"))
    width = text_width(body, anchor) if any(role.startswith("to") for role in wanted) else 9360
    count = len(children(styles.documentElement, "style"))
    ids = ensure_styles(styles, wanted - mapping.keys(), width,
                        fresh=not new and not packet["preserve_by_default"])
    ids.update(mapping)
    info = style_info(styles)
    require(all(not info[i]["hidden"] and not inherited(info, i, "numbered") for i in ids.values()),
            "Refusing a hidden or numbered paragraph style.")
    changed = {}
    for key, role in actions.items():
        ident = ids[role]
        if packet["paragraphs"][key]["style"] != ident:
            set_style(paragraphs[key], ident)
            changed[key] = ident
    entries = []
    if before:
        for key, p in paragraphs.items():
            row = packet["paragraphs"][key]
            pp = one(p, "pPr")
            outline = attr(one(pp, "outlineLvl")) or outline_level(info, changed.get(key, row["style"]))
            if outline in ("0", "1", "2"):
                if row["protected"] == ["empty"]:
                    continue  # Leave the empty paragraph untouched in the body.
                require(not row["protected"], f"{key} needs manual review before a new TOC.")
                entries.append((key, int(outline) + 1, " ".join(row["text"].split())))
        # Existing TOA fields and their headings stay in place. Permit a new
        # TOC immediately before the authorities if they precede the argument.
        before_toa = (not split and label(packet["paragraphs"][before]["text"]) == "table of authorities"
                      and entries and list(paragraphs).index(before) < list(paragraphs).index(entries[0][0]))
        require(entries and entries[0][1] == 1 and (entries[0][0] == before or before_toa),
                "Insert contents before the first top-level heading or a preceding authorities title.")
        if forms is not None:
            forms.extend(printed_forms(styles, paragraphs, entries, ids))
        rows = [(paragraphs[k], level, text) for k, level, text in entries]
        contents(body, anchor, rows, ids, labels, split, width, styles)
    if changed or before:
        parts[MAIN] = serialize(body.ownerDocument, "document")
    if count != len(children(styles.documentElement, "style")):
        parts[STYLES] = serialize(styles, "styles")
    return pack(parts) if new or changed or before else source, changed, [k for k, _, _ in entries]


def serialize(doc, root):
    data = doc.toxml(encoding="utf-8")
    require(xml(data, root).toxml() == doc.toxml(), "Cannot safely round-trip this Word XML.")
    return data


def paginate(action, folder, result, packet, choices, forms):
    """Cache only observed labels, then verify the exported copy after possible reflow."""
    from brief_pages import check_entries, printed_pages
    require(result["contents"], "Only a newly inserted table can be paginated.")
    titles = [packet["paragraphs"][k]["text"] for k in result["contents"]]
    pdf = (folder / "formatted.pdf").read_bytes()
    labels = printed_pages(pdf, titles, forms=forms)
    fresh = load_source(folder)
    require(fresh[0] == packet, "The draft changed during pagination.")
    data, _, _ = apply(*fresh, choices, labels)
    record = dict(initial=sha(pdf), output=sha(data), labels=labels, formatted=result["output"])
    files = {"paginated.docx": data, "pagination.json": encoded(record)}
    if action == "paginate":
        write_new(folder, files)
    else:
        require(all((folder / name).read_bytes() == value for name, value in files.items()),
                "Pagination inputs changed. Start again.")
        check_entries((folder / "paginated.pdf").read_bytes(), titles, labels, forms=forms)
    return dict(pages_checked=action == "verify-pages", entries=len(labels))


def run(action, folder):
    packet, source, parts, body, styles = load_source(folder)
    if action == "prepare":
        write_new(folder, {"packet.json": encoded(packet)})
        return dict(source=packet["source"], paragraphs=len(packet["paragraphs"]), toc=packet["toc"])
    require((folder / "packet.json").read_bytes() == encoded(packet),
            "Draft, input paths or inventory changed. Prepare again.")
    choices = read(folder, "decisions.json")
    forms = [] if action in ("paginate", "verify-pages") else None
    data, changed, entries = apply(packet, source, parts, body, styles, choices, forms=forms)
    result = dict(source=packet["source"], output=sha(data), decisions=sha(encoded(choices)),
                  identical=data == source, applied=changed, contents=entries,
                  previous_contents=packet["toc"], nested_paragraphs=packet["nested_paragraphs"])
    outputs = {"formatted.docx": data, "result.json": encoded(result)}
    if action == "format":
        write_new(folder, outputs)
    else:
        require(action in ("validate", "paginate", "verify-pages") and all((folder / path).read_bytes() == value for path, value in outputs.items()),
                "Result or decisions changed. Use a fresh run.")
        if action != "validate":
            return paginate(action, folder, result, packet, choices, forms)
    return dict(identical=result["identical"], styles_applied=len(changed), new_toc_entries=len(entries))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "format", "validate", "paginate", "verify-pages"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.action, args.folder)))
    except (BadZipFile, ExpatError, UnicodeError, OSError, RecursionError, NotImplementedError):
        cli.error("Check draft format, Word package, permissions and private inputs.")
    except ValueError as error:
        cli.error(str(error))


if __name__ == "__main__":
    use_utf8()
    main()

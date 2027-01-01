"""Make a fresh Word document from text, without inventing brief content or page pins."""

import re
from xml.etree import ElementTree as ET


_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPES = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_BLOCK = re.compile(r"^(#{1,4}|>) (?=\S)")
_ROLES = {"#": "title", "##": "h1", "###": "h2", "####": "h3", ">": "quote"}
_EMPHASIS = re.compile(r"(?<![\w*\\])(\*{1,2})(?![\s*])([^*]+)(?<![\s\\])\1(?![\w*])")
_FENCE = re.compile(r"^ {0,3}(```+|~~~+)")


def _run(paragraph, text, emphasis=""):
    if not text:
        return
    run = ET.SubElement(paragraph, "w:r")
    if emphasis:
        ET.SubElement(ET.SubElement(run, "w:rPr"), "w:i" if emphasis == "*" else "w:b")
    for i, piece in enumerate(text.split("\t")):
        if i:
            ET.SubElement(run, "w:tab")
        if piece:
            ET.SubElement(run, "w:t", {"xml:space": "preserve"}).text = piece


def _paragraph(body, line, markdown):
    paragraph = ET.SubElement(body, "w:p")
    role = "auto" if line.strip() else "keep"
    pos = 0
    if markdown:
        match = _BLOCK.match(line)
        if match:
            role = _ROLES[match[1]]
            line = line[match.end():]
        # Leave lines containing inline code literal rather than changing its stars.
        if "`" not in line:
            for span in _EMPHASIS.finditer(line):
                _run(paragraph, line[pos:span.start()])
                _run(paragraph, span[2], span[1])
                pos = span.end()
    _run(paragraph, line[pos:])
    return role


def new_package(text: str, markdown: bool) -> tuple[dict[str, bytes], list[str]]:
    """Return unstyled DOCX parts and one proposed role for each body paragraph.

    A physical line is a paragraph. In Markdown only, a single empty line
    separating two nonempty lines is syntax. Preserve larger gaps, whitespace,
    fenced blocks, tabs and hard wraps. Never resolve links or read resources.
    """
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", text):
        raise ValueError("The draft contains a character that Word XML cannot represent.")
    document = ET.Element("w:document", {"xmlns:w": _W, "xmlns:r": _R})
    body = ET.SubElement(document, "w:body")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n").split("\n")
    roles = []
    fence = ""
    for i, line in enumerate(lines):
        literal = bool(fence)
        if markdown:
            if fence:
                closing = line.strip()
                if closing.startswith(fence) and not closing.strip(fence[0]):
                    fence = ""
            elif match := _FENCE.match(line):
                fence = match[1]
                literal = True
            elif not line and 0 < i < len(lines) - 1 and lines[i-1].strip() and lines[i+1].strip():
                continue
        roles.append(_paragraph(body, line, markdown and not literal))

    section = ET.SubElement(body, "w:sectPr")
    ET.SubElement(section, "w:footerReference", {"w:type": "default", "r:id": "rId2"})
    ET.SubElement(section, "w:pgSz", {"w:w": "12240", "w:h": "15840"})
    ET.SubElement(section, "w:pgMar", {
        "w:top": "1440", "w:right": "1440", "w:bottom": "1440", "w:left": "1440",
        "w:header": "720", "w:footer": "720", "w:gutter": "0",
    })
    parts = {
        "[Content_Types].xml": f"""<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="{_TYPES}.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="{_TYPES}.styles+xml"/>
<Override PartName="/word/footer1.xml" ContentType="{_TYPES}.footer+xml"/>
</Types>""".encode("utf-8"),
        "_rels/.rels": f"""<Relationships xmlns="{_RELS}">
<Relationship Id="rId1" Type="{_R}/officeDocument" Target="word/document.xml"/>
</Relationships>""".encode("utf-8"),
        "word/_rels/document.xml.rels": f"""<Relationships xmlns="{_RELS}">
<Relationship Id="rId1" Type="{_R}/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="{_R}/footer" Target="footer1.xml"/>
</Relationships>""".encode("utf-8"),
        "word/document.xml": ET.tostring(document, encoding="utf-8", xml_declaration=True),
        "word/styles.xml": f'<w:styles xmlns:w="{_W}"/>'.encode("utf-8"),
        "word/footer1.xml": f"""<w:ftr xmlns:w="{_W}"><w:p>
<w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/></w:pPr>
<w:r><w:fldChar w:fldCharType="begin" w:dirty="true"/></w:r>
<w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>
<w:r><w:fldChar w:fldCharType="separate"/></w:r>
<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/><w:sz w:val="28"/></w:rPr><w:t/></w:r>
<w:r><w:fldChar w:fldCharType="end"/></w:r>
</w:p></w:ftr>""".encode("utf-8"),
    }
    return parts, roles

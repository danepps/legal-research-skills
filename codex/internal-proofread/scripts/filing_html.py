"""Offline printable output. No links, scripts or remote content from the PDF."""

from html import escape


def render(result):
    def checklist(row):
        excerpt = f'<blockquote>{escape(row["excerpt"])}</blockquote>' if row["excerpt"] else ""
        return f"""<article><label><input type="checkbox" autocomplete="off">
<b>{row["status"]}</b> · {escape(row["where"])}</label>
<p>{escape(row["message"])}</p>{excerpt}</article>"""

    basis = " · ".join(escape(line) for line in result["basis"])
    if not basis:
        basis = "No dated rule profile selected. No required-section, format or limit comparison."
    sections = " · ".join(escape(s) for s in result["sections"])
    if sections:
        basis += "<br>Heading candidates checked · " + sections
    rows = "".join(f'<tr><td>{p["physical"]}</td><td>{escape(p["printed"] or "—")}</td>'
                   f'<td>{escape(p["sample"] or "No extracted text")}</td></tr>' for p in result["pages"])
    checks = "".join(checklist(item) for item in result["findings"])
    sources = "".join(f'<p>{label} · <code>{escape(digest)}</code></p>'
                      for label, digest in result["hashes"].items())
    stale = "" if result["prior"] else "<p>No prior review fingerprints supplied.</p>"
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Filing copy review · Brief tools</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;padding:24px;max-width:900px;color:#20333a;background:#f5f7f7;
font:16px/1.52 system-ui,sans-serif;overflow-wrap:anywhere}}h1,h2{{font:normal 38px/1.2 Georgia,serif;margin:10px 0}}
h2{{font-size:26px;margin-top:26px}}small,b{{color:#176559}}p{{margin:6px 0}}
article,section,table{{background:white;border:1px solid #d4dfe2;padding:16px;border-radius:10px;margin:10px 0}}
label{{display:block;cursor:pointer}}input{{width:17px;height:17px;vertical-align:middle;accent-color:#176559}}
blockquote{{border-left:3px solid #bd7f4d;padding-left:14px;margin:10px 0;font:17px/1.5 Georgia,serif}}
table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{padding:8px;text-align:left;vertical-align:top;
border-bottom:1px solid #d4dfe2}}footer{{margin-top:24px;font-size:13px;color:#425562}}
@media print{{body{{background:white;padding:0}}article,tr{{break-inside:avoid}}h2{{break-after:avoid}}}}
</style><main>
<small>BRIEF TOOLS</small><h1>Filing copy review</h1>
<p>{len(result["pages"])} physical pages · {len(result["findings"])} review items</p>
<p>This is a review of one export. It does not certify compliance or submit anything.</p>
<section><b>Comparison basis</b><p>{basis}</p>{stale}</section>
<h2>Review items</h2><p>Mark an item after checking it in the original. Print to keep your choices.
The checkboxes do not change the PDF.</p>
{checks or '<p>No automated flags. Review the copy visually.</p>'}
<h2>Page map</h2><p>Labels are candidates from the first or last line. A dash means the label
could not be identified. Confirm page breaks, numbering, headings and contents in the original.</p>
<table><thead><tr><th scope="col">PDF</th><th scope="col">Printed</th><th scope="col">First extracted text</th>
</tr></thead><tbody>{rows}</tbody></table>
<h2>Manual checks</h2>
<p>Check layout, signatures, certificate text, attachments, redactions and any requirements absent from the profile.
No OCR, legal research or check of font, spacing, metadata, hidden text or redaction security ran.
Wrapped headings and unrecognized page labels can escape detection.</p>
<footer><b>Source fingerprints · SHA-256</b>{sources}
<p>A matching draft fingerprint cannot establish that this PDF was exported from it. Recheck after changes.</p>
</footer></main></html>""".encode("utf-8")

"""Build the offline delivery packet from the model packet and its verification records."""
import re
import unicodedata

from citation_identity import FIELDS, citation_key, render
from citation_vocab import REPORTER
from source_links import choose_link, one_line, source_parts, word_key


def clean(value):
    if isinstance(value, str):
        return one_line(value)
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(x) for x in value]
    return value


def filter_fit(text, verified):
    """Keep the same source-specific sentences in plain and Markdown delivery."""
    own = source_parts(dict(verified, subsequentHistory=""))[0]
    def triples(s):
        return {tuple(word_key(x) for x in m.groups()) for m in REPORTER.finditer(s)}
    own_keys, words = triples(own), set(word_key(own + " " + verified.get("pincite","")).split())
    kept, pending = [], ""
    for piece in re.split(r"(?<=[.;])\s+",text):
        pending = (pending + " " + piece).strip()
        if re.search(r"\b(?:v|U\.S|S\.\s?Ct|L|Rev|J|Ct|Cir|F|Supp|App|e\.g|i\.e|cf|Inc|Co|No|Nos|ed|eds|al|Jr|St|Dist|[A-Z])\.$", pending):
            continue
        kept.append(pending)
        pending = ""
    if pending:
        kept.append(pending)
    return " ".join(s for s in kept if not triples(s) or
                    triples(s) <= own_keys and not set(word_key(s).split()) <= words)


def fit_text(text, verified):
    text = one_line(text).translate(str.maketrans({'“':'‘','”':'’','"':"'"}))
    return one_line(filter_fit(text, verified))


def compact_match(q, rc):
    q = q.strip(" \t\r\n")
    if not q or len(q.encode("utf-16-le")) > 500 or re.search(r'[\r\n\u0085\u2028\u2029"“”]',q) or any(unicodedata.category(c)=="Cc" for c in q):
        return False
    h = 0x811c9dc5
    raw = q.encode("utf-16-le")
    for i in range(0,len(raw),2):
        h = ((h ^ int.from_bytes(raw[i:i+2],"little")) * 0x01000193) & 0xffffffff
    def fold(s):
        s = unicodedata.normalize("NFKC", s).replace("\u00ad","")
        s = re.sub(r"\[\*{1,3}\d{1,4}\]|(?<!\S)\*{1,3}\d{1,4}(?!\S)", " ", s)
        s = re.sub(r"([A-Za-z])-\s*\n\s*([A-Za-z])",r"\1\2",s)
        return " ".join(re.sub(r"[‘’‚‛′`]", "'", re.sub("[‐-―−]", "-",s)).lower().split())
    return rc.get("quote_hash") == f"{h:08x}" and fold(q) in fold(rc.get("match_excerpt",""))


def prepare(authority, record, provided):
    if not isinstance(authority, dict) or not isinstance(authority.get("citation"),str):
        raise ValueError("missing verified citation record")
    if provided and (not isinstance(record,dict) or not isinstance(record.get("verified"),dict)):
        raise ValueError("missing verified citation record")
    v = record["verified"] if provided else {"kind":"other","citationText":authority["citation"]}
    if citation_key(render(v)) != citation_key(authority["citation"]):
        raise ValueError("verified citation differs from packet citation")
    cleaned = dict(v)
    for field in FIELDS:
        if isinstance(v.get(field),str):
            raw = " ".join(v[field].split())
            value = one_line(raw,"")
            cleaned[field] = value.rstrip(" ,;:") if value != raw else value
    changed = any(cleaned.get(k) != " ".join(v[k].split()) for k in FIELDS if isinstance(v.get(k),str))
    verification = authority.get("verification")
    opened = isinstance(verification,dict) and verification.get("opened") is True
    search = record.get("search",{}) if provided else {}
    if not isinstance(search,dict) or any(not isinstance(search[k],str) for k in ("url","citation") if k in search):
        raise ValueError("malformed search citation record")
    link = choose_link(v,search,opened,changed) if provided else ("none","","","none_returned")
    result = clean(authority)
    result["url"], result["record_url"] = link[1:3]
    result["link"] = {"kind":link[0],"reason":link[3]}
    result["citation"] = re.sub(r"^(\[[^\]\n]{1,256}\]):",r"\1 :",render(cleaned))
    if isinstance(authority.get("fit"),str):
        result["fit"] = fit_text(authority["fit"],cleaned) or ("Fit not established." if authority["fit"].strip() else "")
    support = authority.get("support")
    q = support.get("text") if isinstance(support,dict) and support.get("mode")=="quote" else None
    if q is not None and result["support"]["text"] != q:
        raise ValueError("quotation contains link syntax or would change in delivery; supply a verified paraphrase")
    if provided and "quoteReceipt" in record:
        rc = record["quoteReceipt"]
        page = rc.get("page") if isinstance(rc,dict) else None
        first = re.search(r"(\d+)\s*$", v.get("reporterCite" if v["kind"]=="case" else "firstPage",""))
        if (not isinstance(q,str) or not q or type(page) is not int or not first
                or not int(first[1]) <= page < int(first[1])+400 or rc.get("status") not in {"verbatim","normalized"}
                or not isinstance(rc.get("match_excerpt"),str) or rc.get("requires_judgment")
                or not (rc.get("quote")==q and q in rc["match_excerpt"] or compact_match(q,rc))):
            raise ValueError("receipt does not establish a page for this quotation")
        result["pinpoint"] = str(page)
    return result


def build_packet(packet,evidence):
    if not isinstance(packet.get("authorities"),list):
        raise ValueError("authorities must be a list")
    out = clean(packet)
    out["authorities"] = []
    for a in packet["authorities"]:
        if not isinstance(a,dict) or not isinstance(a.get("id"),str):
            raise ValueError("authority must have a string ID")
        out["authorities"].append(prepare(a,evidence.get(a["id"]),a["id"] in evidence))
    return out

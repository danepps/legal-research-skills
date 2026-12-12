import { createHash } from 'node:crypto'
export const digest = value => createHash('sha256').update(value).digest('hex')

// The scanner, source-credit rules and block writer are packaged locally so that the
// skill also works when installed on its own. The source ledger owns the URL-to-work map.
export function checkMemo(memo, sources, runIdentity, note = '', addLinks = false) {
const tagged = sources.map(s => ({citation: s.citation, url: s.location, zoteroKey: s.zotero_item_key}))
const norm = (s) => (s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

// ---- Addresses (1.6.44, T22) ------------------------------------------------------------------
// A memo links each source it cites to an address an agent of this run reported for it. These
// helpers decide what counts as a web address and when two addresses are the same page. Regular
// expressions only: the workflow's sandbox is not known to provide URL.
// webAddress: the address, trimmed, if it may be a link: http or https, a host name with a dot, no
// user name or password, no white space or control character, none of < > " \ and the backtick,
// at most 2,000 characters, and not CourtListener's API. '' otherwise.
const webAddress = (u) => {
  const s = String(u || '').trim()
  if (!s || s.length > 2000 || !/^https?:\/\//i.test(s) || /[\s<>"\\`\u0000-\u001f\u007f]/.test(s)) return ''
  const auth = s.match(/^https?:\/\/([^/?#]*)/i)[1]
  if (auth.includes('@') || !/^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.?(?::\d{1,5})?$/i.test(auth)) return ''
  if (/(^|\.)courtlistener\.com$/i.test(auth.replace(/:\d+$/, '').replace(/\.$/, '')) && /^https?:\/\/[^/?#]+\/api(?:[/?#]|$)/i.test(s)) return ''
  return s
}
// Compare the recorded address in full, including its path, query, fragment and final slash.
const addrKey = (u) => {
  if (!webAddress(u)) return ''
  try {
    const parsed = new URL(u)
    const tail = u.slice(u.indexOf('//') + 2).replace(/^[^/?#]*/, '')
    return parsed.origin + linkDest(tail)
  } catch { return '' }
}
// An address as it is written into a Markdown link: parentheses escaped, so the link cannot end early.
const linkDest = (u) => String(u).replace(/\(/g, '%28').replace(/\)/g, '%29')
const hostOf = (u) => ((String(u).match(/^https?:\/\/([^/?#:]*)/i) || [])[1] || '').toLowerCase().replace(/^www\./, '')
// An inline Markdown link: [label](destination) or [label](destination "title"), not a footnote
// marker; the same shape check_memo_quotes.py and md2docx.py read. A label may run onto a second
// line and hold one level of brackets, and label and destination may hold backslash escapes; a
// title may be in straight or curly quotation marks or in parentheses.
const MD_LINK = /(!?)\[(?!\^)((?:\\.|[^\\[\]\n]|\n(?![ \t]*\n)|\[(?:\\.|[^\\[\]\n])*\](?!\())*)\]\(\s*(<(?:\\.|[^\\<>\n])*>|(?:\\.|[^\\\s()<>]|\((?:\\.|[^\\\s()<>])*\))+)(?:\s+(?:"(?:\\.|[^\\"\n])*"|'(?:\\.|[^\\'\n])*'|\((?:\\.|[^\\()\n])*\)|“[^”\n]*”|‘[^’\n]*’))?\s*\)/
const destOf = (raw) => { const d = raw.trim(); return d.startsWith('<') && d.endsWith('>') ? d.slice(1, -1).trim() : d }
// Backslash escapes and character references decoded, as a Markdown reader decodes a destination
// before following it: "https\://x" and "https&#58;//x" are the address https://x.
const ENTITY = { colon: ':', sol: '/', period: '.', lpar: '(', rpar: ')', amp: '&', quot: '"', apos: "'", lt: '<', gt: '>', num: '#', percnt: '%', commat: '@', lsqb: '[', rsqb: ']', lbrack: '[', rbrack: ']', excl: '!', quest: '?', equals: '=', plus: '+', hyphen: '-', dash: '-', bsol: '\\', comma: ',', semi: ';', ast: '*', lowbar: '_', grave: '`', tilde: '~', dollar: '$', verbar: '|', lcub: '{', rcub: '}', nbsp: ' ', Tab: '\t', NewLine: '\n' }
const decodeMd = (s) => String(s || '')
  .replace(/\\([!-/:-@[-`{-~])/g, '$1')
  .replace(/&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([A-Za-z][A-Za-z0-9]{1,31}));/g, (m, d, h, n) => {
    if (d || h) { const c = parseInt(d || h, d ? 10 : 16); return c > 0 && c <= 0x10ffff ? String.fromCodePoint(c) : '�' }
    return Object.prototype.hasOwnProperty.call(ENTITY, n) ? ENTITY[n] : m
  })
// Character references only (an HTML attribute value is not read for backslash escapes).
const decodeEnt = (s) => String(s || '').replace(/&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([A-Za-z][A-Za-z0-9]{1,31}));/g, (m, d, h, n) => {
  if (d || h) { const c = parseInt(d || h, d ? 10 : 16); return c > 0 && c <= 0x10ffff ? String.fromCodePoint(c) : '�' }
  return Object.prototype.hasOwnProperty.call(ENTITY, n) ? ENTITY[n] : m
})
// A citation with any Markdown link reduced to its words.
const delinkText = (s) => String(s || '').replace(new RegExp(MD_LINK.source, 'g'), (m, bang, label) => label)
const refLabel = (l) => String(l || '').trim().replace(/\s+/g, ' ').toLowerCase()
const attrsOf = (s) => {
  const out = []
  const re = /\s+([A-Za-z_:][A-Za-z0-9_.:-]*)(?:\s*=\s*([^\s"'=<>`]+|'[^']*'|"[^"]*"))?/y
  for (let m; (m = re.exec(s));) { let v = m[2] === undefined ? '' : m[2]; if (/^["']/.test(v)) v = v.slice(1, -1); out.push({ name: m[1].toLowerCase(), value: v }) }
  return out
}

// ---- The scan -----------------------------------------------------------------------------------
// What a GitHub-flavoured Markdown reader renders (gfmScan, described at the link check below).
// Defined here, before the passes that edit the memo (sixth review), because Finalize's edit guard
// reads the memo's links with it too: the guard, the crediting pass and the last pass all read
// links through this one scan.
const BLOCK_TAGS = new Set('address article aside base basefont blockquote body caption center col colgroup dd details dialog dir div dl dt fieldset figcaption figure footer form frame frameset h1 h2 h3 h4 h5 h6 head header hr html iframe legend li link main menu menuitem nav noframes ol optgroup option p param search section summary table tbody td tfoot th thead title tr track ul'.split(' '))
const OPEN_TAG = /^<([A-Za-z][A-Za-z0-9-]*)((?:\s+[A-Za-z_:][A-Za-z0-9_.:-]*(?:\s*=\s*(?:[^\s"'=<>`]+|'[^']*'|"[^"]*"))?)*)\s*\/?>/
const CLOSE_TAG = /^<\/([A-Za-z][A-Za-z0-9-]*)\s*>/
const HTML_OTHER = /^(?:<!-->|<!--->|<!--[^]*?-->|<\?[^]*?\?>|<![A-Za-z][^>]*>|<!\[CDATA\[[^]*?\]\]>)/
// The attributes whose value a browser fetches or follows (for a tag other than <a>).
const URL_ATTRS = new Set(['href', 'src', 'srcset', 'action', 'formaction', 'poster', 'cite', 'background', 'longdesc', 'data', 'xlink:href', 'ping', 'manifest', 'codebase', 'lowsrc', 'dynsrc', 'icon', 'usemap'])
// Columns (fourth review): a tab advances to the next multiple of four, counted from the line's
// own first column, so c0 is the column at which t starts. indentOf: the columns of t's leading
// white space. stripCols: t with cols columns of its leading white space taken off; a tab that
// spans past them is left in place (its remaining columns count from the new column, col), as
// CommonMark reads a partly used tab.
const tabW = (n) => 4 - (n % 4)
const indentOf = (t, c0 = 0) => { let n = c0; for (const ch of t) { if (ch === ' ') n++; else if (ch === '\t') n += tabW(n); else break } return n - c0 }
const stripCols = (t, cols, c0 = 0) => {
  let n = c0
  let k = 0
  while (k < t.length && n - c0 < cols && (t[k] === ' ' || t[k] === '\t')) {
    const w = t[k] === '\t' ? tabW(n) : 1
    if (n + w - c0 > cols) { n = c0 + cols; break }
    n += w
    k++
  }
  return { t: t.slice(k), k, col: n }
}
const colAfter = (s, c0) => { let n = c0; for (const ch of s) n += ch === '\t' ? tabW(n) : 1; return n }
const THEMATIC = /^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$/
const ATX = /^ {0,3}(#{1,6})(?:[ \t]+|$)/
const FENCE_OPEN = /^( {0,3})(`{3,}|~{3,})(.*)$/
const DELIM_ROW = /^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$/
const htmlStart = (t, inPara) => {
  const s = t.replace(/^ {0,3}/, '')
  if (/^<(?:script|pre|style|textarea)(?:\s|>|$)/i.test(s)) return /<\/(?:script|pre|style|textarea)>/i
  if (s.startsWith('<!--')) return /-->/
  if (s.startsWith('<?')) return /\?>/
  if (/^<![A-Za-z]/.test(s)) return />/
  if (s.startsWith('<![CDATA[')) return /\]\]>/
  const m = s.match(/^<\/?([A-Za-z][A-Za-z0-9-]*)(?:\s|\/?>|$)/)
  if (m && BLOCK_TAGS.has(m[1].toLowerCase())) return 'blank'
  if (!inPara && (OPEN_TAG.test(s) || CLOSE_TAG.test(s))) {
    const mm = s.match(OPEN_TAG) || s.match(CLOSE_TAG)
    if (!/^(?:script|style|pre|textarea)$/i.test(mm[1]) && !s.slice(mm[0].length).trim()) return 'blank'
  }
  return null
}
const splitCells = (t) => {
  const cells = []
  let start = 0
  let i = 0
  const lead = t.match(/^\s*\|?/)[0].length
  start = lead
  for (i = lead; i < t.length; i++) {
    if (t[i] === '\\') { i++; continue }
    if (t[i] === '|') { cells.push([start, i]); start = i + 1 }
  }
  if (t.slice(start).trim()) cells.push([start, t.length])
  return cells
}
// Reference definitions at the start of a paragraph's text c (lines joined by "\n"): each
// { label, raw (the label as written), dest, title, a, b } (b: the end of its last line), and
// where the paragraph's own text starts.
const parseDefs = (c) => {
  const defs = []
  let p = 0
  for (;;) {
    const m = c.slice(p).match(/^ {0,3}\[/)
    if (!m) break
    let i = p + m[0].length
    let label = ''
    let ok = false
    for (; i < c.length && label.length <= 999; i++) {
      if (c[i] === '\\' && i + 1 < c.length) { label += c[i] + c[i + 1]; i++; continue }
      if (c[i] === '[') break
      if (c[i] === ']') { ok = true; break }
      label += c[i]
    }
    if (!ok || c[i + 1] !== ':' || !label.trim() || label.startsWith('^')) break
    i += 2
    const ws1 = c.slice(i).match(/^[ \t]*\n?[ \t]*/)[0]
    i += ws1.length
    let dest = null
    if (c[i] === '<') {
      const dm = c.slice(i).match(/^<((?:\\.|[^\\<>\n])*)>/)
      if (dm) { dest = c.slice(i, i + dm[0].length); i += dm[0].length }
    } else {
      let depth = 0
      let j = i
      for (; j < c.length; j++) {
        const ch = c[j]
        if (ch === '\\' && j + 1 < c.length && /[!-/:-@[-`{-~]/.test(c[j + 1])) { j++; continue }
        if (/[\s\x00-\x1f]/.test(ch)) break
        if (ch === '(') depth++
        else if (ch === ')') { if (!depth) break; depth-- }
      }
      if (j > i && !depth) { dest = c.slice(i, j); i = j }
    }
    if (dest === null) break
    const lineEnd = (k) => { const n = c.indexOf('\n', k); return n < 0 ? c.length : n }
    let end = -1
    let title = ''
    const tm = c.slice(i).match(/^([ \t]+\n?[ \t]*|[ \t]*\n[ \t]*)("(?:\\.|[^\\"])*"|'(?:\\.|[^\\'])*'|\((?:\\.|[^\\()])*\))[ \t]*(?=\n|$)/)
    if (tm && !/\n[ \t]*\n/.test(tm[2])) { end = i + tm[0].length; title = tm[2] }
    else if (/^[ \t]*(?=\n|$)/.test(c.slice(i))) end = lineEnd(i)
    if (end < 0) break
    defs.push({ label: refLabel(label), raw: label, dest, title, a: p, b: end })
    p = end < c.length ? end + 1 : end
    if (p >= c.length) break
  }
  return { defs, rest: p }
}
// The links a Markdown text renders, in order, as gfmScan reads it (sixth review: the one reading
// of what renders, which the crediting pass and the last pass use too): each { at, words, addr }.
// Compare the label and destination of every visible link. Code, comments, unused
// note definitions and cells beyond the table width have no rendered links.
const PIN = /(\b\d{1,4}\s+[A-Z][A-Za-z0-9.']*(?:\s+[A-Z0-9][A-Za-z0-9.']*){0,3}\s+\d{1,5})(?:,\s*\d{1,5}(?:\s*[-–]\s*\d{1,5})?)?(?=$|[\s,;.)\]])|(\bat\s+)\d{1,5}(?:\s*[-–]\s*\d{1,5})?(?=$|[\s,;.)\]])/g
const pinless = (w) => String(w).replace(PIN, (m, cite, at) => (cite ? `${cite}, #` : `${at}#`))
const linkMatch = (o, n) => o.addr === n.addr && (o.words === null || o.words === n.words || (n.words !== null && pinless(o.words) === pinless(n.words)))
const renderedLinksOf = (sc) => {
  const out = []
  for (const tk of sc.tokens) {
    if (!tk.u.renders) continue
    const at = tk.u.at(tk.a)
    const fn = tk.u.fn || null
    if (tk.kind === 'link') {
      const raw = tk.form === 'ref' ? tk.ref.dest : tk.dest
      out.push({ at, words: tk.u.c.slice(tk.ls, tk.le).replace(/\s+/g, ' ').trim(), addr: decodeMd(destOf(raw)).trim(), fn })
    } else if (tk.kind === 'autolink') out.push({ at, words: null, addr: tk.email ? `mailto:${tk.email}` : tk.url, fn })
    else if (tk.kind === 'ext') out.push({ at, words: null, addr: tk.url, fn })
    else if (tk.kind === 'tag' && tk.name === 'a') {
      const h = tk.attrs.find((x) => x.name === 'href')
      const shown = tk.close ? decodeEnt(tk.u.c.slice(tk.b, tk.close.a).replace(/<[^<>]*>/g, '')).replace(/\s+/g, ' ').trim() : null
      if (h) out.push({ at, words: shown, addr: decodeEnt(h.value).trim(), fn })
    }
  }
  return out
}
// A text's sentences (seventh review: for Finalize's footnote guard and for the author before a
// link). A sentence ends at a period, question or exclamation mark (closing marks after it) after a
// word of two lower-case letters or more, a digit or a closing mark, then space and a capital; not
// after 'al', 'ed', 'cf', 'no', 'at', 'ct', 'cir' and the like (the rule sentenceEnds reads by), so
// 'R. Hart' and 'Fern v. Pines' are not cut.
const SENT_END = /[.!?]["”’)\]*_]*\s+(?=[[*_“"‘'(]*[A-Z])/g
const sentencesOf = (p) => {
  const out = []
  let from = 0
  for (const m of String(p).matchAll(SENT_END)) {
    if (!/(?:[a-z]{2}|[)\d"”’])$/.test(p.slice(Math.max(0, m.index - 3), m.index)) || /\b(?:al|ed|eds|cf|ch|no|op|pt|at|ct|cir)$/i.test(p.slice(Math.max(0, m.index - 4), m.index))) continue
    out.push(p.slice(from, m.index + 1))
    from = m.index + m[0].length
  }
  out.push(p.slice(from))
  return out.filter((x) => x.trim())
}


// ---- Footnote references, for Finalize's guard (seventh review) ---------------------------------
// The links in a memo are compared before and after each edit (linksKept), but a footnote's links
// stay where its definition is while its markers move: swapping two markers in the body left every
// link in place and put each holding on the other's authority. So the guard also reads, before and
// after each edit, the rendered references to footnotes that hold a rendered link, in order: each
// as its note's links (words and whole address, the note's 'sig') and the sentence before the
// marker (from the last sentence end, footnote marker or start of its paragraph; read with links as
// their words, markers and emphasis marks taken out). Two notes with the same links are one note
// to the guard.
const NOTE_MARK = /\[\^[^\]\s]+\]/g
const notePlain = (s) => delinkText(String(s).replace(NOTE_MARK, ' ')).replace(/[*_`]/g, '').replace(/\s+/g, ' ')
const wordSet = (s) => new Set(String(s).toLowerCase().match(/[\p{L}\p{N}]+/gu) || [])
// How alike two sentences are: the share of words they have in common (Dice's coefficient), 0 to 1.
const alike = (A, B) => { if (!A.size || !B.size) return 0; let n = 0; for (const x of A) if (B.has(x)) n++; return (2 * n) / (A.size + B.size) }
function noteRefsOf(sc, links) {
  const signatures = new Map()
  for (const link of links) {
    if (!link.fn) continue
    if (!signatures.has(link.fn)) signatures.set(link.fn, [])
    signatures.get(link.fn).push([link.words === null ? null : pinless(link.words), link.addr])
  }
  const refs = [], nearby = [], last = new Map()
  for (const r of sc.fnRefs) {
    if (!r.u.renders) continue
    const from = last.get(r.u) ?? r.u.from
    last.set(r.u, r.b)
    const sentences = sentencesOf(notePlain(r.u.c.slice(from, r.a)))
    if (signatures.has(r.label)) {
      refs.push({at:r.u.at(r.a), end:r.u.at(r.b-1)+1, label:r.label,
        sig:JSON.stringify([r.label, signatures.get(r.label)]), ctx:wordSet(sentences.pop() || '')})
    }
    for (const sentence of sentences) nearby.push({at:r.u.at(from), ctx:wordSet(sentence)})
  }
  for (const u of sc.units) {
    if (!u.renders || u.fn || !['para', 'cell'].includes(u.kind)) continue
    const from = last.get(u) ?? u.from
    for (const sentence of sentencesOf(notePlain(u.c.slice(from)))) nearby.push({at:u.at(from), ctx:wordSet(sentence)})
  }
  return {refs:refs.sort((x,y) => x.at-y.at), nearby}
}
const FN_SWAP = 'the replacement changes which footnote a passage cites: keep each footnote marker with the sentence it supports'
const FN_COUNT = 'the replacement adds or removes a reference to a footnote that holds a link: keep each footnote marker where it is'
function checkNoteContexts(old, next, a, b, n) {
  const signatures = rows => JSON.stringify(rows.map(r => r.sig).sort())
  if (signatures(old.refs) !== signatures(next.refs)) throw Error(FN_COUNT)
  const outside = (rows, end) => rows.filter(r => r.end <= a || r.at >= end).map(r => r.sig)
  if (JSON.stringify(outside(old.refs, b)) !== JSON.stringify(outside(next.refs, n))) throw Error(FN_SWAP)
  const reordered = old.refs.some((r, i) => r.sig !== next.refs[i].sig)
  for (const [i, ref] of next.refs.entries()) {
    const prior = old.refs[i]
    if (!reordered && ref.sig === prior.sig && alike(ref.ctx, prior.ctx) === 1) continue
    // Empty contexts in an untouched standalone marker may also remain in place.
    if (!reordered && ref.sig === prior.sig && !ref.ctx.size && !prior.ctx.size && (ref.end <= a || ref.at >= n)) continue
    const candidates = reordered ? old.refs.filter(r => r.sig === ref.sig) : [prior]
    const best = Math.max(0, ...candidates.map(r => alike(r.ctx, ref.ctx)))
    if (reordered && best < 0.5) throw Error(FN_SWAP)
    const rival = ctx => alike(ctx, ref.ctx) >= Math.max(0.5, best)
    if (old.refs.some(r => r.sig !== ref.sig && rival(r.ctx))) throw Error(FN_SWAP)
    if (old.nearby.some(s => s.at >= a-400 && s.at <= b+400 && rival(s.ctx))) throw Error(FN_SWAP)
  }
}

// The CLI receives two complete snapshots. The common prefix and suffix identify
// unchanged references outside the replacement. Compare contexts for all markers,
// including an unchanged suffix on a sentence that moved underneath it.
function preserveLinks(before, after) {
  const scan = text => {
    const sc = gfmScan(text)
    const links = renderedLinksOf(sc)
    return { links, ...noteRefsOf(sc, links) }
  }
  const old = scan(before), next = scan(after)
  let i = 0
  for (const link of next.links) if (old.links[i] && linkMatch(old.links[i], link)) i++
  if (i !== old.links.length) throw Error('finishing edit changes or hides a rendered link')
  if (before === after) return
  let a = 0, b = before.length, n = after.length
  while (a < b && a < n && before[a] === after[a]) a++
  while (b > a && n > a && before[b-1] === after[n-1]) { b--; n-- }
  checkNoteContexts(old, next, a, b, n)
}

const TRIPLE_KEYS = (x) => [...String(x || '').matchAll(/\b(\d{1,3})\s+([A-Z][A-Za-z.' ]{0,18}?)\s+(\d{1,5})\b/g)].map((m) => `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`)

const CITE_TRIPLE = /\b(\d{1,3})\s+(U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?|F\.\s?App'?x|B\.R\.|So\.(?:\s?[23]d)?|P\.(?:\s?[23]d)?|A\.(?:\s?[23]d)?|N\.[EW]\.(?:\s?[23]d)?|S\.[EW]\.(?:\s?[23]d)?|N\.Y\.S\.(?:\s?[23]d)?|Cal\.\s?(?:App\.\s?)?[2-5]th)\s+(?:\([^)]{1,20}\)\s+)?(\d{1,5})\b/g
const citeKeys = (s) => [...String(s || '').matchAll(CITE_TRIPLE)].map((m) => `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`)

const held = new Map() // key -> { url, key, tier, citation }: the best entry for each address
const heldList = [] // every entry, for matching an authority to the addresses held for it
const hold = (url, tier, citation) => {
  const u = webAddress(url)
  if (!u) return
  const e = { url: u, key: addrKey(u), tier, citation: delinkText(citation) }
  heldList.push(e)
  const cur = held.get(e.key)
  if (!cur) held.set(e.key, e)
}

// Which source a citation names, for matching an authority to the addresses held for it: its
// reporter cites, its volume-journal-page triples and its U.S.C. or C.F.R. sections. With none of
// those, the whole citation and the italic title of anything that is not a case. Matching on these
// and not on sameSource, which treats a citation with no reporter cite as matching everything.
// A citation's own part (1.6.44 review): the text before a "(quoting ...)" or "(citing ...)"
// parenthetical, before subsequent history ("aff'd", "rev'd", ...) and before a second citation
// after a semicolon. "Alpha, 1 U.S. 2 (quoting Beta, 3 U.S. 4)" is Alpha alone.
const OWN_CUT = /\s*[([]\s*(?:quoting|citing|quoted in|cited in|in turn quoting|internal quotation)\b|,?\s*\b(?:aff'?d|rev'?d|vacated|cert\.\s*(?:denied|granted|dismissed)|overruled|abrogated|superseded|aff'?g|rev'?g)\b|;/i
const ownCite = (c) => { const s = delinkText(c); const m = s.search(OWN_CUT); return m > 0 ? s.slice(0, m) : s }
// A statute's code and section, for a citation worded another way: "Cal. Penal Code § 187(a)" and
// "California Penal Code section 187" are both "cal penal code 187". The last three words of the
// code's name before the section sign (or "section"), state names shortened as in citations,
// "Annotated" dropped; the section without its subsections. Not for U.S.C. and C.F.R., which have
// their own key with the title number.
const STATE_ABBR = { 'new hampshire': 'nh', 'new jersey': 'nj', 'new mexico': 'nm', 'new york': 'ny', 'north carolina': 'nc', 'north dakota': 'nd', 'rhode island': 'ri', 'south carolina': 'sc', 'south dakota': 'sd', 'west virginia': 'wva', 'district of columbia': 'dc', alabama: 'ala', arizona: 'ariz', arkansas: 'ark', california: 'cal', colorado: 'colo', connecticut: 'conn', delaware: 'del', florida: 'fla', georgia: 'ga', hawaii: 'haw', illinois: 'ill', indiana: 'ind', kansas: 'kan', kentucky: 'ky', louisiana: 'la', maine: 'me', maryland: 'md', massachusetts: 'mass', michigan: 'mich', minnesota: 'minn', mississippi: 'miss', missouri: 'mo', montana: 'mont', nebraska: 'neb', nevada: 'nev', oklahoma: 'okla', oregon: 'or', pennsylvania: 'pa', tennessee: 'tenn', texas: 'tex', vermont: 'vt', virginia: 'va', washington: 'wash', wisconsin: 'wis', wyoming: 'wyo' }
const CODE_WORD = { statutes: 'stat', statute: 'stat', revised: 'rev', general: 'gen', consolidated: 'consol', compiled: 'comp', annotated: '', ann: '' }
const statKeys = (s) => {
  const out = []
  for (const m of String(s || '').matchAll(/(?:§+|\bsec(?:tion|s?\.)\s)\s*(\d[\w.:-]*(?:\([A-Za-z0-9]{1,4}\))*)/gi)) {
    const words = []
    for (const tok of String(s).slice(Math.max(0, m.index - 80), m.index).trim().split(/\s+/).reverse()) {
      if (!tok || words.length >= 6 || /[,;:]$/.test(tok) || !/^[A-Z&]/.test(tok)) break
      words.unshift(tok)
    }
    let name = words.join(' ').toLowerCase().replace(/[.'’]/g, '')
    for (const [full, ab] of Object.entries(STATE_ABBR)) name = name.replace(new RegExp(`\\b${full}\\b`, 'g'), ab)
    const code = name.split(/\s+/).map((w) => (w in CODE_WORD ? CODE_WORD[w] : w)).filter(Boolean).slice(-3)
    if (!code.length || code.some((w) => /^(?:usc|usca|uscs|cfr)$/.test(w))) continue
    // The whole section, subsections included (third review: § 7(a) is not § 7(b)).
    out.push(`stat ${code.join(' ')} ${secKey(m[1].replace(/[.:-]+(?=\(|$)/, ''))}`)
  }
  return out
}
// A section as a key: the section number in lower case, its subsection identifiers as written
// (fourth review: (a)(I) is not (a)(i), and (A) is not (a)).
const secKey = (s) => { const i = s.indexOf('('); return i < 0 ? s.toLowerCase() : s.slice(0, i).toLowerCase() + s.slice(i) }
// Every key a text gives: reporter cites, volume-publication-page triples, U.S.C. and C.F.R.
// sections and other codes' sections.
const textKeys = (s) => {
  const t = delinkText(s)
  const ks = new Set([...citeKeys(t), ...TRIPLE_KEYS(t), ...statKeys(t)])
  for (const m of t.matchAll(/\b(\d{1,3})\s+(U\.?\s?S\.?\s?C|C\.?\s?F\.?\s?R)\.?\s*(?:A\.?\s*)?§+\s*([0-9][\w.-]*(?:\([A-Za-z0-9]{1,4}\))*)/g)) ks.add(`${m[2].replace(/[^A-Za-z]/g, '').toLowerCase()} ${m[1]} ${secKey(m[3].replace(/[.-]+(?=\(|$)/, ''))}`)
  return [...ks]
}
// The keys of a citation: those of its own part only.
const srcKeys = (c) => textKeys(ownCite(c))
// A work cited without italics (third review: "Lena Arbor, The Law of River Records, 1st ed.
// (2000)"): an author of two to four capitalised words, a comma, and a title of twelve characters or
// more with no digit, ending at a comma, a parenthesis or the end.
const PLAIN_TITLE = /^([A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){1,3}(?:\s+(?:&|and)\s+[A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){1,3})?),\s+([^,()\d*]{12,200}?)\s*(?:,|\(|$)/
const plainTitle = (s) => { const m = s.indexOf('*') < 0 ? s.match(PLAIN_TITLE) : null; return m && !/\bv\.\s/.test(m[2]) ? m : null }
const titleKey = (c) => {
  const s = ownCite(c)
  const t = (s.match(/\*([^*\n]{12,200})\*/) || [])[1] || (plainTitle(s) || [])[2] || ''
  return t && !/\bv\.\s/.test(t) ? norm(t) : ''
}
// The author of a work cited by title: what stands before the title.
const authorOf = (c) => { const s = ownCite(c); const i = s.indexOf('*'); if (i > 0) return norm(s.slice(0, i)); const p = plainTitle(s); return p ? norm(p[1]) : '' }
// The names of a source, for words that name it without its cite: what its citation gives before
// the first comma, if two words or more, and for a case each party with at least four letters that
// is not a word every caption shares.
const GENERIC_PARTY = new Set(['united states', 'state', 'people', 'commonwealth', 'the state', 'united states of america', 'in re', 'ex parte', 'unknown', 'doe', 'john doe', 'jane doe'])
const nameKeys = (c) => {
  const lead = ownCite(c).split(/,\s*(?=\d|No\.)|\s+\(/)[0].replace(/[*_]/g, '')
  const first = norm(lead.split(',')[0])
  const whole = first.includes(' ') && first.replace(/\s/g, '').length >= 6 && !GENERIC_PARTY.has(first) ? [first] : []
  if (!/\sv\.?\s/.test(lead)) return whole
  const out = [norm(lead), ...whole]
  for (const p of lead.split(/\s+v\.?\s+/)) { const n = norm(p); if (n.replace(/\s/g, '').length >= 4 && !GENERIC_PARTY.has(n)) out.push(n) }
  return [...new Set(out)].filter(Boolean)
}
// Editions (seventh review). The detector is broad on purpose: 'ed', 'edn', 'edition' or 'eds' as a
// word, in any case, anywhere in the text read. Each place it fires is read as a whole, from the
// comma, parenthesis or semicolon before it to the one after it, and the reading counts only if it
// accounts for all of that: one ordinal (a number, '2d', '2nd', or a word, 'Second', 'third')
// before 'ed.' is that edition; 'rev.' or 'revised' is the revised edition; format words alone
// (paperback, hardcover, reprint, Kindle, e-book: not an edition) say nothing of the edition; names
// before 'ed.,' or 'eds.' are editors, not an edition. After 'ed.' only a date may stand. Anything
// else ('Student ed.', 'First American ed.', '2d ed. rev.', a bare 'ed.') is an edition stated but
// not read: it matches only a listed edition in the identical words (case, punctuation and
// 'ed.'/'edn.'/'edition' aside), never a number and never a work that states no edition.
const ORDINAL_WORDS = { first: 1, second: 2, third: 3, fourth: 4, fifth: 5, sixth: 6, seventh: 7, eighth: 8, ninth: 9, tenth: 10, eleventh: 11, twelfth: 12, thirteenth: 13, fourteenth: 14, fifteenth: 15, sixteenth: 16, seventeenth: 17, eighteenth: 18, nineteenth: 19, twentieth: 20 }
const FORMAT_WORDS = new Set(['paperback', 'pbk', 'hardcover', 'hardback', 'reprint', 'repr', 'kindle', 'ebook', 'e-book', 'electronic', 'digital'])
const ED_DESIGNATORS = new Set(['student', 'students', 'anniversary', 'american', 'british', 'english', 'international', 'revised', 'abridged', 'unabridged', 'special', 'deluxe', 'illustrated', 'annotated', 'teacher', 'teachers', "teacher's", 'concise', 'pocket', 'library', 'new', 'updated', 'expanded', 'centennial', 'standard', 'classic', 'critical', 'complete', 'definitive', 'popular', 'school', 'college', 'abridgement', 'us', 'uk'])
const ED_HIT = /(?<![\p{L}\p{N}])(ed|edn|edition|eds)(?![\p{L}\p{N}])\.?/giu
const ordinalOf = (t) => { const m = t.match(/^(\d{1,3})(?:st|nd|rd|th|d)$/); return m ? Number(m[1]) : ORDINAL_WORDS[t] || 0 }
const tokLc = (t) => t.toLowerCase().replace(/\.$/, '')
const editorNames = (toks) => toks.length > 0 && toks.some((t) => /^\p{Lu}[\p{L}'’-]+\.?$/u.test(t))
  && toks.every((t) => /^(?:\p{Lu}[\p{L}'’-]*\.?|(?:\p{Lu}\.)+|&|and|de|van|von|der|la|le|da|di|du|del)$/u.test(t) && !ordinalOf(tokLc(t)) && !ED_DESIGNATORS.has(tokLc(t)))
const MONTHS_ALL = new Set('january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec'.split(' '))
const dateOnly = (s) => s.split(/\s+/).filter(Boolean).every((t) => /^(?:1[5-9]|20)\d\d$/.test(t) || /^\d{1,2},?$/.test(t) || MONTHS_ALL.has(tokLc(t)))
const edRead = (s0) => {
  const s = String(s0)
  const r = { nums: new Set(), rev: false, unread: new Set(), any: false }
  for (const m of s.matchAll(ED_HIT)) {
    r.any = true
    const start = Math.max(s.lastIndexOf('(', m.index), s.lastIndexOf(',', m.index), s.lastIndexOf(';', m.index), s.lastIndexOf(')', m.index)) + 1
    const hitEnd = m.index + m[0].length
    const ends = [s.indexOf(',', hitEnd), s.indexOf(')', hitEnd), s.indexOf(';', hitEnd), s.indexOf('(', hitEnd)].filter((i) => i >= 0)
    const segEnd = ends.length ? Math.min(...ends) : s.length
    const toks = s.slice(start, m.index).trim().split(/\s+/).filter(Boolean)
    const rest = s.slice(hitEnd, segEnd).trim()
    const lt = toks.map(tokLc)
    const word = m[1].toLowerCase()
    const phrase = `${norm(s.slice(start, m.index))} ed`.trim()
    if (word === 'eds') { if (!(editorNames(toks) && !rest)) r.unread.add(phrase); continue }
    if (!dateOnly(rest)) { r.unread.add(norm(`${s.slice(start, m.index)} ed ${rest}`)); continue }
    if (lt.length === 1 && ordinalOf(lt[0])) r.nums.add(String(ordinalOf(lt[0])))
    else if (lt.length && lt.every((t) => FORMAT_WORDS.has(t))) continue
    else if (lt.length === 1 && (lt[0] === 'rev' || lt[0] === 'revised')) r.rev = true
    else if (s[segEnd] === ',' && !rest && editorNames(toks)) continue
    else r.unread.add(phrase)
  }
  return r
}
const edStated = (r) => r.nums.size + (r.rev ? 1 : 0) + r.unread.size
// Whether the memo's edition reading R fits a listed work's reading L (R stated): an unread
// edition only the same unread words; a number the same number, or a work that states none; the
// revised edition a work that states no number.
const edMatch = (R, L) => {
  if (R.unread.size) return !L.nums.size && !L.rev && L.unread.size === R.unread.size && [...R.unread].every((p) => L.unread.has(p))
  if (L.unread.size) return false
  if (R.nums.size) return !L.rev && (!L.nums.size || [...R.nums].some((n) => L.nums.has(n)))
  return R.rev ? !L.nums.size : true
}
// What a work's citation gives after its title: where its edition and years are read.
const editionTail = (c) => { const s = ownCite(c); return s.slice(s.lastIndexOf('*') + 1) }
// The authors a work's citation names before its title (seventh review), each as its words: split
// at commas, '&' and 'and', 'et al.' dropped.
const namesIn = (s) => String(s).replace(/[*_]/g, '').replace(/,?\s+et\s+al\.?\s*$/i, '').split(/\s*,\s*(?:and\s+|&\s*)?|\s+&\s+|\s+and\s+/).map((p) => p.trim().split(/\s+/).filter(Boolean)).filter((p) => p.length)
const authorNames = (c) => { const s = ownCite(c); const i = s.indexOf('*'); const pre = i > 0 ? s.slice(0, i) : ((plainTitle(s) || [])[1] || ''); return namesIn(pre.replace(/[\s,]+$/, '')) }
// The edition and years a work's citation gives after its title (1.6.44 review): the edition
// ("2d ed.") and the four-digit years inside its parentheses. Two editions of one title, or one
// title in two years, are two authorities.
const editionOf = (c) => {
  const s = ownCite(c)
  const tail = s.slice(s.lastIndexOf('*') + 1)
  const parens = [...tail.matchAll(/\(([^()]*)\)/g)].map((m) => m[1]).join(' ')
  // The edition as a number (second review: "2nd ed." and "2d ed." are one edition), read wherever
  // it stands after the title, inside or outside parentheses (third review).
  const ed = (tail.match(/\b(\d+)\s*(?:st|nd|rd|th|d)\s+ed\b/i) || [])[1]
  return { ed: ed ? String(Number(ed)) : '', years: parens.match(/\b(?:1[5-9]|20)\d\d\b/g) || [] }
}
const sameEdition = (a, b) => {
  const ea = editionOf(a), eb = editionOf(b)
  if (ea.ed && eb.ed && ea.ed !== eb.ed) return false
  return !(ea.years.length && eb.years.length && !ea.years.some((y) => eb.years.includes(y)))
}
const sameAuthority = (a, b) => {
  const ka = srcKeys(a), kb = srcKeys(b)
  if (ka.length && kb.length) return ka.some((k) => kb.includes(k))
  const na = norm(ownCite(a)), nb = norm(ownCite(b))
  if (na && na === nb) return true
  // Two works with one title are one only if neither names a different author, edition or year.
  const ta = titleKey(a), tb = titleKey(b)
  const aa = authorOf(a), ab = authorOf(b)
  return !!ta && ta === tb && (!aa || !ab || aa === ab) && sameEdition(a, b)
}
// The entries held for one authority of `tagged`: those whose citation names the same source, and
// the url its own verdict reported.
const heldFor = (t) => heldList.filter(e => e.citation === delinkText(t.citation))
const heldUrlFor = (t) => {
  const es = heldFor(t)
  return es.length ? es[0].url : ''
}

const oneLine = (s, n) => { const t = String(s || '').replace(/\s+/g, ' ').trim(); return t.length > n ? t.slice(0, n) + '…' : t }

for (const src of sources) {
  for (const url of [src.location, src.url, src.record_url, ...(src.urls || [])]) hold(url, 'opened', src.citation)
}
// One model of what a reader sees (1.6.44, second review). gfmScan reads the memo as a GitHub-
// flavoured Markdown renderer does, and every decision below is made on what it returns:
//  - blocks: block quotes, list items, footnote definitions, fenced and indented code, HTML blocks,
//    ATX and setext headings, tables (a row split into cells at each unescaped pipe) and
//    paragraphs; a reference definition only where a paragraph starts;
//  - inline, in the bracket order CommonMark's reference parser uses: backslash escapes, code spans
//    (which may cross lines), autolinks, raw HTML, links and images (inline, full, collapsed and
//    shortcut reference forms; a link inside a link's words leaves the outer brackets as text; a
//    footnote marker with a definition is not a link), then the extended autolinks GFM adds for
//    www., scheme:// and a bare email address.
// Then, on each scan, until nothing changes:
//  1. Each link, image, reference definition and HTML tag is judged by its destination. One the
//     run does not hold, or a relative one (no scheme and no //: "appendices/a.pdf",
//     "example.org/page", "www.example.org" as a destination is a path to a browser), is reduced
//     to its words (an image to its alt text; an HTML tag goes and its words stay; a definition no
//     use renders is taken out). A held link is tied to a source by its words and the citation
//     right after them (tieAddress); one whose words name a listed source the run does not hold
//     the address for is reduced to its words too. Each reduction is recorded once per rendered
//     use.
//  2. Then autolinks and extended autolinks: one the run does not hold becomes REMOVED_WORDS; a
//     bare email address is made inert ('@' escaped). Plain-text addresses that do not render
//     (javascript:, mailto:, an address hidden by a character reference) become REMOVED_WORDS.
//  3. A last pass over the finished memo and block (neutralise) escapes anything that would still
//     render as a link and is not one the check keeps: a backslash before its bracket or angle
//     bracket, before the ':' of '://', the '.' after 'www' or the '@' of an email address. That
//     pass deletes nothing.
const REMOVED_WORDS = "[address removed: not from this run's sources]"
const PUA = /[-]/g // private-use characters: never published (1.6.44 review)
const heldAddress = (u) => {
  const w = webAddress(u)
  if (!w) return null
  const k = addrKey(w)
  if (held.has(k)) return { url: w, key: k, how: held.get(k).tier }
  return null
}
// What a destination is to a browser: 'anchor' (#... or empty), 'address' (a scheme, or //host,
// read as https), or 'relative' (anything else, "example.org/page" and "www.x.org" included).
const rdestDecoded = (d0) => rdestOf(String(d0).trim())
const rdest = (raw, html) => rdestOf((html ? decodeEnt(raw) : decodeMd(raw)).trim())
const rdestOf = (d) => {
  if (!d || d.startsWith('#')) return { kind: 'anchor', d }
  if (/^[a-z][a-z0-9+.-]*:/i.test(d)) return { kind: 'address', d, url: d }
  if (/^[\\/][\\/]/.test(d)) return { kind: 'address', d, url: 'https:' + d.replace(/^[\\/]+/, '//') }
  return { kind: 'relative', d }
}
// Bare addresses in plain text that do not render as links but would be read as addresses: a
// scheme with //, a leading www., or a mailto:, javascript:, data:, file:, tel: or sms: address,
// ending at a table-cell pipe. Autolinks: <scheme:...> and <email>.
const ADDR_SRC = String.raw`(^|[^A-Za-z0-9+.\-/@\\])((?:[A-Za-z][A-Za-z0-9+.\-]{0,31}:\/\/|www\.)[^\s<>"\x60|\]-]+|(?:mailto|javascript|vbscript|data|file|tel|sms):[^\s<>"\x60|\]-]+)`
const AUTOLINK_G = /<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^<>\s]*)>|<([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+)>/g
// A label that is itself an address.
const ADDRESS_LABEL = (label) => { const s = delinkText(label).replace(/[*_<>]/g, '').trim(); return !/\s/.test(s) && (/^(?:[a-z][a-z0-9+.-]*:\S+|\/\/\S+|www\.\S+)$/i.test(s) || /^(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:\/\S*)?$/i.test(s)) }
const attrOf = (tag, name) => { const a = attrsOf((tag.match(/^<[A-Za-z][A-Za-z0-9-]*([^]*?)\s*\/?>$/) || [])[1] || '').find((x) => x.name === name); return a ? decodeEnt(a.value) : '' }
// Text with every address in it taken out, for what code writes into the block and the result: a
// link becomes its words (an image its alt text), a reference-style link its words, an HTML tag
// goes (an img leaves its alt text), an autolink or bare address goes, and the punctuation left is
// tidied.
const noAddr = (s) => delinkText(String(s || ''))
  .replace(/<\/?[A-Za-z][A-Za-z0-9:-]*(?:\s(?:"[^"]*"|'[^']*'|[^<>"'])*)?\/?>/g, (tag) => (/^<img\s/i.test(tag) ? attrOf(tag, 'alt') : ''))
  .replace(/\[(?!\^)((?:\\.|[^\\[\]\n])*)\]\[(?:\\.|[^\\[\]\n])*\]/g, '$1')
  .replace(AUTOLINK_G, '')
  .replace(new RegExp(ADDR_SRC, 'gi'), '$1')
  .replace(PUA, '')
  .replace(/\(\s*\)/g, '')
  .replace(/\s+([,.;:)])/g, '$1')
  .replace(/(?:,\s*)+(?=[,.;)]|$)/g, '')
  .replace(/\s{2,}/g, ' ')
  .trim()
// The words before a removed address, for the list: footnote markers and Markdown marks taken out,
// at most 40 characters, starting at a word.
const cleanBefore = (s) => {
  const c = String(s).replace(/\[\^[^\]]*\]/g, '').replace(/-{3,}|#{1,6}|\|/g, ' ').replace(/\\/g, '').replace(/[*_`[\]<>]/g, '').replace(/\s+/g, ' ').trim()
  if (c.length <= 40) return c
  const t = c.slice(-40)
  return /\S/.test(c[c.length - 41]) && /^\S/.test(t) ? t.replace(/^\S*\s*/, '') : t.trim()
}

// ---- The scan (its constants and block helpers are defined with the helpers near the top) --------
// gfmScan and the functions it calls are function declarations (sixth review), so that Finalize's
// edit guard, which runs before this point, reads links with this same scan.
function gfmScan(text) {
  const src = String(text)
  const lines = []
  for (let at = 0; ;) { const nl = src.indexOf('\n', at); const end = nl < 0 ? src.length : nl; lines.push({ s: at, t: src.slice(at, end) }); if (nl < 0) break; at = nl + 1 }
  const units = [] // { kind: 'para' | 'heading' | 'cell' | 'html', lines: [{ s, t }] }
  const code = [] // source ranges of code: fenced and indented blocks, and code spans
  const footnotes = new Set() // footnote labels with a definition
  let stack = []
  let leaf = null
  // The footnote definition a line stands in (its label), if any: a unit in a footnote that no
  // rendered text refers to renders nothing (third review).
  const fnNow = () => { for (let k = stack.length - 1; k >= 0; k--) if (stack[k].type === 'fn') return stack[k].label; return null }
  const unitOf = (kind, ls, extra) => units.push({ kind, lines: ls, fn: fnNow(), ...(extra || {}) })
  const closeLeaf = (endAt) => {
    if (!leaf) return
    if (leaf.type === 'para') unitOf(leaf.heading ? 'heading' : 'para', leaf.lines, { fn: leaf.fn })
    else if (leaf.type === 'html') unitOf('html', leaf.lines, { fn: leaf.fn })
    else if (leaf.type === 'fence' || leaf.type === 'icode') code.push([leaf.start, leaf.type === 'icode' ? leaf.last : endAt])
    leaf = null
  }
  const startsLeaf = (t) => THEMATIC.test(t) || ATX.test(t) || FENCE_OPEN.test(t) && !(t.match(FENCE_OPEN)[2][0] === '`' && t.match(FENCE_OPEN)[3].includes('`')) || !!htmlStart(t, true) || /^ {0,3}>/.test(t)
  // A block quote's marker: '>' and one column of the white space after it (part of a tab).
  const bqMark = (t, tc) => {
    const m = t.match(/^ {0,3}>/)
    if (!m) return null
    let k = m[0].length
    let col = tc + k
    if (t[k] === ' ') { k++; col++ } else if (t[k] === '\t') { if (tabW(col) === 1) k++; col++ }
    return { k, col }
  }
  for (const line of lines) {
    let t = line.t
    let off = line.s
    let tc = 0 // the column at which t starts
    let matched = 0
    for (const c of stack) {
      if (c.type === 'bq') { const b = bqMark(t, tc); if (!b) break; t = t.slice(b.k); off += b.k; tc = b.col; matched++ } else if (!t.trim()) matched++
      else if (indentOf(t, tc) >= c.col) { const r = stripCols(t, c.col, tc); t = r.t; off += r.k; tc = r.col; matched++ } else break
    }
    const all = matched === stack.length
    if (all && leaf && (leaf.type === 'fence' || leaf.type === 'html') && leaf.depth === stack.length) {
      if (leaf.type === 'fence') {
        const m = t.match(/^ {0,3}(`{3,}|~{3,})[ \t]*$/)
        if (m && m[1][0] === leaf.ch && m[1].length >= leaf.n) closeLeaf(line.s + line.t.length)
        continue
      }
      if (leaf.end === 'blank' ? !t.trim() : false) { closeLeaf(); continue }
      leaf.lines.push({ s: off, t })
      if (leaf.end !== 'blank' && leaf.end.test(t)) closeLeaf()
      continue
    }
    // New containers.
    let opened = false
    const paraOpen = leaf && leaf.type === 'para'
    for (;;) {
      if (indentOf(t, tc) >= 4) break
      let m = null
      let c = null
      let k = 0 // the characters the marker takes
      let col = tc // the column after them
      const bq = bqMark(t, tc)
      if (bq) { c = { type: 'bq' }; k = bq.k; col = bq.col }
      else if ((m = t.match(/^( {0,3})\[\^([^\]\s]+)\]:[ \t]?/))) {
        // A second definition of a label renders nothing (fourth review): GFM keeps the first.
        const label = m[2].toLowerCase()
        c = { type: 'fn', col: m[1].length + 4, label: footnotes.has(label) ? `${label}\u0000dup${line.s}` : label }
        footnotes.add(label)
        k = m[0].length
        col = colAfter(m[0], tc)
      } else if (!THEMATIC.test(t) && (m = t.match(/^( {0,3})([-+*]|\d{1,9}[.)])([ \t]+|$)/))) {
        const rest = t.slice(m[0].length)
        const empty = !rest.trim()
        if (paraOpen && !opened && (empty || (/\d/.test(m[2]) && !/^1[.)]$/.test(m[2])))) break
        // The white space after the marker in columns (fourth review: a tab is not one column).
        const mc = tc + m[1].length + m[2].length
        const w = colAfter(m[3], mc) - mc
        if (w >= 5 || empty) {
          // One column of it opens the item; the rest belongs to the content (indented code).
          k = m[1].length + m[2].length + (m[3][0] === ' ' || (m[3][0] === '\t' && tabW(mc) === 1) ? 1 : 0)
          col = mc + 1
          c = { type: 'li', col: m[1].length + m[2].length + 1 }
        } else {
          k = m[0].length
          col = mc + w
          c = { type: 'li', col: m[1].length + m[2].length + w }
        }
      }
      if (!c) break
      if (!opened) { if (stack.length > matched) { if (leaf && leaf.depth > matched) closeLeaf(line.s); stack = stack.slice(0, matched) } }
      if (leaf && leaf.depth >= stack.length && leaf.type !== 'para') closeLeaf(line.s)
      if (leaf && leaf.type === 'para') closeLeaf()
      stack.push(c)
      t = t.slice(k)
      off += k
      tc = col
      matched = stack.length
      opened = true
    }
    // A lazy continuation line of a paragraph.
    if (!opened && matched < stack.length && leaf && leaf.type === 'para' && t.trim() && !startsLeaf(t) && !THEMATIC.test(t)) {
      const k = t.match(/^[ \t]*/)[0].length
      leaf.lines.push({ s: off + k, t: t.slice(k) })
      continue
    }
    if (stack.length > matched) { if (leaf && leaf.depth > matched) closeLeaf(line.s); stack = stack.slice(0, matched) }
    const depth = stack.length
    if (leaf && leaf.depth !== depth) closeLeaf(line.s)
    // The leaf the line belongs to.
    if (leaf && leaf.type === 'icode') {
      if (!t.trim() || indentOf(t, tc) >= 4) { if (t.trim()) leaf.last = line.s + line.t.length; continue }
      closeLeaf()
    }
    if (leaf && leaf.type === 'table') {
      // A line with no unescaped "|" ends the table and starts a paragraph, as Pandoc reads it
      // (third review; cmark-gfm would make it a row, whose cell the paragraph scan covers too).
      if (!t.trim() || startsLeaf(t) || !/(?:^|[^\\])(?:\\\\)*\|/.test(t)) closeLeaf()
      // A cell beyond the header's width renders nothing (third review).
      else { splitCells(t).forEach(([a, b], k) => unitOf('cell', [{ s: off + a, t: t.slice(a, b) }], { fn: leaf.fn, dead: k >= leaf.width })); continue }
    }
    if (leaf && leaf.type === 'para') {
      if (!t.trim()) { closeLeaf(); continue }
      if (/^ {0,3}(?:=+|-+)[ \t]*$/.test(t) && parseDefs(leaf.lines.map((l) => l.t).join('\n')).rest < leaf.lines.map((l) => l.t).join('\n').length) { leaf.heading = true; closeLeaf(); continue }
      if (DELIM_ROW.test(t) && t.includes('|')) {
        const last = leaf.lines[leaf.lines.length - 1]
        if (splitCells(last.t).length === splitCells(t).length) {
          leaf.lines.pop()
          if (leaf.lines.length) closeLeaf(); else leaf = null
          for (const [a, b] of splitCells(last.t)) unitOf('cell', [{ s: last.s + a, t: last.t.slice(a, b) }], { fn: leaf ? leaf.fn : fnNow() })
          leaf = { type: 'table', depth, width: splitCells(t).length, fn: fnNow() }
          continue
        }
      }
      if (!startsLeaf(t)) { const k = t.match(/^[ \t]*/)[0].length; leaf.lines.push({ s: off + k, t: t.slice(k) }); continue }
      closeLeaf()
    }
    if (!t.trim()) continue
    if (indentOf(t, tc) >= 4) { leaf = { type: 'icode', depth, start: off, last: line.s + line.t.length }; continue }
    let m = t.match(FENCE_OPEN)
    if (m && !(m[2][0] === '`' && m[3].includes('`'))) { leaf = { type: 'fence', depth, ch: m[2][0], n: m[2].length, start: off }; continue }
    if ((m = t.match(ATX))) {
      const k = m[0].length
      const body = t.slice(k).replace(/(?:^|[ \t]+)#+[ \t]*$/, '').replace(/[ \t]+$/, '')
      unitOf('heading', [{ s: off + k, t: body }], { atx: true }) // an ATX heading holds no definition (third review)
      continue
    }
    if (THEMATIC.test(t)) continue
    const he = htmlStart(t, false)
    if (he) { leaf = { type: 'html', depth, end: he, lines: [{ s: off, t }], fn: fnNow() }; if (he !== 'blank' && he.test(t)) closeLeaf(); continue }
    const k = t.match(/^[ \t]*/)[0].length
    leaf = { type: 'para', depth, lines: [{ s: off + k, t: t.slice(k) }], fn: fnNow() }
  }
  closeLeaf(src.length)
  // Reference definitions (the first of a label counts), then each unit's inline content.
  const defs = new Map()
  const defList = []
  for (const u of units) {
    u.c = u.lines.map((l) => l.t).join('\n')
    u.base = []
    let b = 0
    for (const l of u.lines) { u.base.push(b); b += l.t.length + 1 }
    u.at = (i) => { let k = u.base.length - 1; while (k > 0 && u.base[k] > i) k--; return u.lines[k].s + (i - u.base[k]) }
    u.from = 0
    if (u.kind === 'para' || (u.kind === 'heading' && !u.atx)) {
      const pd = parseDefs(u.c)
      for (const d of pd.defs) { d.u = u; defList.push(d); if (!defs.has(d.label)) defs.set(d.label, d) }
      u.from = pd.rest
    }
  }
  const tokens = []
  const fnRefs = [] // { label, u }: the footnote markers that have a definition
  for (const u of units) tokens.push(...(u.kind === 'html' ? htmlTokens(u) : inlineScan(u, defs, footnotes, code, fnRefs)))
  // Which units render: not a cell beyond the header's width, and not in a footnote that nothing
  // rendered refers to (Pandoc drops such a footnote). Worked out to a fixed point, since a
  // footnote may be referred to only from another footnote.
  const liveFns = new Set()
  for (let grew = true; grew;) {
    grew = false
    for (const r of fnRefs) if (!liveFns.has(r.label) && !r.u.dead && (!r.u.fn || liveFns.has(r.u.fn))) { liveFns.add(r.label); grew = true }
  }
  for (const u of units) u.renders = !u.dead && (!u.fn || liveFns.has(u.fn))
  for (const d of defList) tokens.push({ kind: 'def', u: d.u, a: d.a, b: d.b, def: d, used: false })
  for (const tk of tokens) if (tk.form === 'ref' && tk.ref) tk.ref.used = true
  for (const tk of tokens) if (tk.kind === 'def') tk.used = !!tk.def.used
  tokens.sort((x, y) => x.u.at(x.a) - y.u.at(y.a))
  return { tokens, units, code, defs, fnRefs, liveFns, footnotes }
}
// The tags in an HTML block (its Markdown is not read): comments skipped.
function htmlTokens(u) {
  const out = []
  const c = u.c
  for (let i = 0; i < c.length; i++) {
    if (c[i] !== '<') continue
    const rest = c.slice(i)
    const o = rest.match(HTML_OTHER)
    if (o) { if (o[0].startsWith('<!--')) out.push({ kind: 'comment', u, a: i, b: i + o[0].length }); i += o[0].length - 1; continue }
    const m = rest.match(OPEN_TAG)
    if (m) { out.push({ kind: 'tag', u, a: i, b: i + m[0].length, name: m[1].toLowerCase(), attrs: attrsOf(m[2]) }); i += m[0].length - 1; continue }
    const cm = rest.match(CLOSE_TAG)
    if (cm) { out.push({ kind: 'close', u, a: i, b: i + cm[0].length, name: cm[1].toLowerCase() }); i += cm[0].length - 1 }
  }
  pairAnchors(out)
  return out
}
// Each <a> with the first </a> after it in its unit.
function pairAnchors(toks) {
  for (let k = 0; k < toks.length; k++) {
    if (toks[k].kind !== 'tag' || toks[k].name !== 'a') continue
    const close = toks.slice(k + 1).find((x) => x.kind === 'close' && x.name === 'a' && !x.taken)
    if (close) { close.taken = true; toks[k].close = close }
  }
}
// An inline link's destination and title after "(" at i: { dest, title, destA, destB, end } or null.
function parseInlineDest(c, i) {
  let j = i
  const ws = () => { const m = c.slice(j).match(/^[ \t]*(?:\n[ \t]*)?/); j += m[0].length }
  ws()
  let dest = ''
  const destA = j
  if (c[j] === '<') {
    const m = c.slice(j).match(/^<((?:\\.|[^\\<>\n])*)>/)
    if (!m) return null
    dest = m[0]
    j += m[0].length
  } else {
    let depth = 0
    let k = j
    for (; k < c.length; k++) {
      const ch = c[k]
      if (ch === '\\' && k + 1 < c.length && /[!-/:-@[-`{-~]/.test(c[k + 1])) { k++; continue }
      if (/[\s\x00-\x1f]/.test(ch)) break
      if (ch === '(') depth++
      else if (ch === ')') { if (!depth) break; depth-- }
    }
    if (depth) return null
    dest = c.slice(j, k)
    j = k
  }
  const destB = j
  let title = ''
  const before = j
  ws()
  if (j > before || c[j] === ')') {
    const tm = c.slice(j).match(/^("(?:\\.|[^\\"])*"|'(?:\\.|[^\\'])*'|\((?:\\.|[^\\()])*\))/)
    if (tm && j > before && !/\n[ \t]*\n/.test(tm[0])) { title = tm[0]; j += tm[0].length; ws() }
  }
  if (c[j] !== ')') return null
  return { dest, title, destA, destB, end: j + 1 }
}
function linkLabelAt(c, i) { // "[label]" at i: its end, or -1
  if (c[i] !== '[') return -1
  for (let k = i + 1, n = 0; k < c.length && n <= 999; k++, n++) {
    if (c[k] === '\\' && k + 1 < c.length) { k++; n++; continue }
    if (c[k] === '[') return -1
    if (c[k] === ']') return k + 1
  }
  return -1
}
function inlineScan(u, defs, footnotes, code, fnRefs) {
  const c = u.c
  const out = []
  const mask = new Uint8Array(c.length + 1) // 1: not plain text (for extended autolinks)
  const brackets = []
  for (let pos = u.from; pos < c.length;) {
    const ch = c[pos]
    if (ch === '\\' && pos + 1 < c.length && /[!-/:-@[-`{-~]/.test(c[pos + 1])) { pos += 2; continue }
    if (ch === '`') {
      let n = 0
      while (c[pos + n] === '`') n++
      let k = pos + n
      let close = -1
      while (k < c.length) {
        const j = c.indexOf('`', k)
        if (j < 0) break
        let m = 0
        while (c[j + m] === '`') m++
        if (m === n) { close = j; break }
        k = j + m
      }
      if (close >= 0) { mask.fill(1, pos, close + n); code.push([u.at(pos), u.at(close + n - 1) + 1]); pos = close + n } else pos += n
      continue
    }
    if (ch === '<') {
      const rest = c.slice(pos)
      let m = rest.match(/^<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>\x00-\x1f]*)>/)
      if (m) { out.push({ kind: 'autolink', u, a: pos, b: pos + m[0].length, url: m[1] }); mask.fill(1, pos, pos + m[0].length); pos += m[0].length; continue }
      m = rest.match(/^<([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*)>/)
      if (m) { out.push({ kind: 'autolink', u, a: pos, b: pos + m[0].length, email: m[1] }); mask.fill(1, pos, pos + m[0].length); pos += m[0].length; continue }
      m = rest.match(HTML_OTHER)
      if (m) { if (m[0].startsWith('<!--')) out.push({ kind: 'comment', u, a: pos, b: pos + m[0].length }); mask.fill(1, pos, pos + m[0].length); pos += m[0].length; continue }
      m = rest.match(OPEN_TAG)
      if (m) { out.push({ kind: 'tag', u, a: pos, b: pos + m[0].length, name: m[1].toLowerCase(), attrs: attrsOf(m[2]) }); mask.fill(1, pos, pos + m[0].length); pos += m[0].length; continue }
      m = rest.match(CLOSE_TAG)
      if (m) { out.push({ kind: 'close', u, a: pos, b: pos + m[0].length, name: m[1].toLowerCase() }); mask.fill(1, pos, pos + m[0].length); pos += m[0].length; continue }
      pos++
      continue
    }
    if (ch === '!' && c[pos + 1] === '[') { if (brackets.length) brackets[brackets.length - 1].after = true; brackets.push({ pos, image: true, active: true }); pos += 2; continue }
    if (ch === '[') { if (brackets.length) brackets[brackets.length - 1].after = true; brackets.push({ pos, image: false, active: true }); pos++; continue }
    if (ch === ']') {
      const op = brackets.pop()
      if (!op) { pos++; continue }
      if (!op.active) { pos++; continue }
      const ls = op.pos + (op.image ? 2 : 1)
      const le = pos
      const labelText = c.slice(ls, le)
      // A footnote marker with a definition is not a link (its "(...)" stays text).
      if (!op.image && /^\^\S+$/.test(labelText) && footnotes.has(labelText.slice(1).toLowerCase())) { if (fnRefs) fnRefs.push({ label: labelText.slice(1).toLowerCase(), u, a: op.pos, b: pos + 1 }); pos++; continue }
      let tok = null
      if (c[pos + 1] === '(') {
        const r = parseInlineDest(c, pos + 2)
        if (r) tok = { form: 'inline', b: r.end, dest: r.dest, title: r.title, destA: r.destA, destB: r.destB }
      }
      if (!tok) {
        let reflabel = null
        let end = pos + 1
        const e = linkLabelAt(c, pos + 1)
        if (e > pos + 3) { reflabel = c.slice(pos + 2, e - 1); end = e } else if (!op.after) { reflabel = labelText; if (e === pos + 3) end = e }
        if (reflabel !== null && !/^\^/.test(reflabel.trim())) {
          const d = defs.get(refLabel(reflabel))
          if (d) tok = { form: 'ref', b: end, ref: d }
        }
      }
      if (!tok) { pos++; continue }
      out.push({ kind: op.image ? 'image' : 'link', u, a: op.pos, ls, le, ...tok })
      mask.fill(1, op.pos, tok.b)
      if (!op.image) for (const x of brackets) if (!x.image) x.active = false
      pos = tok.b
      continue
    }
    pos++
  }
  // GFM's extended autolinks, in plain text only: www. and scheme:// first, then bare email.
  const plain = (a, b) => { for (let i = a; i < b; i++) if (mask[i]) return false; return true }
  // GFM's trailing-punctuation rule. The parentheses are counted once and the counts kept as
  // characters are given back (seventh review: recounting after each ')' was quadratic, as Find a
  // Cite's addressCut was before b36d7f6); an entity at the end is found by reading back over its
  // letters and digits, which are then given back too, so each character is read a bounded number
  // of times.
  const trimTail = (s) => {
    let end = s.length
    let po = 0
    let pc = 0
    for (let i = 0; i < end; i++) { if (s[i] === '(') po++; else if (s[i] === ')') pc++ }
    for (;;) {
      const ch = s[end - 1]
      if (end && '?!.,:*_~'.includes(ch)) { end--; continue }
      if (ch === ')' && po < pc) { end--; pc--; continue }
      if (ch === ';') {
        let k = end - 2
        while (k >= 0 && /[A-Za-z0-9]/.test(s[k])) k--
        if (k < end - 2 && k >= 0 && s[k] === '&') { end = k; continue }
      }
      return s.slice(0, end)
    }
  }
  for (const m of c.matchAll(/(^|[\s*_~(])(www\.[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*[^\s<]*)|(^|[^A-Za-z0-9])([A-Za-z][A-Za-z0-9+.-]{0,31}:\/\/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*[^\s<]*)/g)) {
    const pre = m[1] !== undefined ? m[1] : m[3]
    const raw = m[2] !== undefined ? m[2] : m[4]
    const a = m.index + pre.length
    if (a < u.from) continue
    const s = trimTail(raw)
    if (!s || s.length < (m[2] !== undefined ? 5 : 4)) continue
    if (!plain(a, a + s.length)) continue
    out.push({ kind: 'ext', u, a, b: a + s.length, url: m[2] !== undefined ? 'http://' + s : s, raw: s, www: m[2] !== undefined })
    mask.fill(1, a, a + s.length)
  }
  for (const m of c.matchAll(/([A-Za-z0-9._+-]+)@([A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+)/g)) {
    let dom = m[2]
    while (dom.endsWith('.')) dom = dom.slice(0, -1)
    if (/[-_]$/.test(dom) || !dom.includes('.')) continue
    const a = m.index
    const b = a + m[1].length + 1 + dom.length
    if (a < u.from || !plain(a, b)) continue
    out.push({ kind: 'email', u, a, b, at: a + m[1].length, email: `${m[1]}@${dom}` })
    mask.fill(1, a, b)
  }
  pairAnchors(out.sort((x, y) => x.a - y.a))
  u.mask = mask
  return out
}

// ---- Tying a kept link to a source (1.6.44, second review: withhold when in doubt) ----------------
// A link counts as linking an authority only when its words, with the citation right after them,
// identify exactly one listed authority: by a reporter cite or short form (which must be that
// authority's own), by the full caption the words write (equal to a listed caption, not contained
// in a longer one: "North Fern v. Pines" is not "Fern v. Pines"), by a party name no other listed
// authority shares (only where the words write no caption), or by a work's title as written, with
// any edition or year the text gives agreeing ("2nd ed." is "2d ed."; two different editions in the
// text decide nothing). A cite and a name that disagree decide nothing.
const authIdx = tagged.map((t, i) => {
  const names = nameKeys(t.citation)
  return { i, keys: new Set(srcKeys(t.citation)), names, cap: names[0] && (/\sv\s/.test(` ${names[0]} `) || /^(?:in re|ex parte|in the matter of|matter of)\s/.test(names[0])) ? names[0] : '', title: titleKey(t.citation), ed: editionOf(t.citation), edr: edRead(editionTail(t.citation)), authors: authorNames(t.citation) }
})
// How many distinct listed authorities (duplicates of one source counted once) give each key.
const sharedBy = (pick) => {
  const m = new Map()
  for (const a of authIdx) for (const n of pick(a)) {
    if (!m.has(n)) m.set(n, [])
    const l = m.get(n)
    if (!l.some((b) => sameAuthority(tagged[b].citation, tagged[a.i].citation))) l.push(a.i)
  }
  return (n) => (m.get(n) || []).length
}
const NAME_N = sharedBy((a) => a.names)
const TITLE_N = sharedBy((a) => (a.title ? [a.title] : []))
const YEAR_G = /\b(?:1[5-9]|20)\d\d\b/g
// Numbered editions in a normalised text (the body read for which authorities it cites, named
// below, where punctuation is gone and edRead's segments cannot be found).
const edsIn = (s) => [...new Set([...String(s).matchAll(/\b(\d+)\s*(?:st|nd|rd|th|d)\s+ed\b/gi)].map((m) => String(Number(m[1]))))]
// Whether a text's edition and years fit a work: true, false, or null (the text gives neither).
// R: the edition reading of the text (edRead, seventh review). dates, the citation's own date
// parenthetical (fifth review): its years decide. Without one, years elsewhere in the text (prose
// after the citation) are no evidence of the date: when none of them is the work's the answer is
// 'prose', which withholds credit and never narrows a choice between works (it is not a 'false'
// that rules one work out); they never earn it. Called without dates (named, below, reading the
// words straight after a title in the body), the years in text are taken as the work's own.
const edFits = (a, R, text, dates) => {
  const stated = edStated(R) > 0
  const own = dates === undefined ? String(text).match(YEAR_G) || [] : String(dates).match(YEAR_G) || []
  const prose = dates === undefined ? [] : String(text).match(YEAR_G) || []
  if (!stated && !own.length && !prose.length) return null
  if (stated && !edMatch(R, a.edr)) return false
  if (own.length) return !(a.ed.years.length && !own.some((y) => a.ed.years.includes(y)))
  if (prose.length && a.ed.years.length && !prose.some((y) => a.ed.years.includes(y))) return 'prose'
  return stated ? true : null
}
// The citation's own date parenthetical in the words after a link (fifth review): the first
// parenthetical there, when nothing but citation material (volume, reporter, pages, section,
// edition: no lower-case word of three letters or more, no sentence punctuation) stands before
// it; and any parenthetical in the link's words. '' when there is none.
// A parenthetical is a date parenthetical (sixth review) only if it reads as one: a year alone,
// or court, edition or publisher matter with a year. One that opens with an explanatory word
// ('discussing', 'noting', 'quoting', 'see', 'as', ...) or holds any lower-case word of four
// letters or more that is not a month, 'ed.', 'rev.' or 'supp.' explains the citation and does not
// date it ('(discussing the flood of 2001)'): it is not read as the date, so its year is prose,
// which can withhold credit and never earns it.
const MONTHS = new Set('january february march april may june july august september october november december sept'.split(' '))
const EXPLAINS = /^\s*(?:discussing|discussed|noting|noted|holding|held|quoting|quoted|citing|cited|explaining|describing|finding|concluding|stating|observing|arguing|recognizing|addressing|applying|rejecting|adopting|reaffirming|construing|interpreting|criticizing|emphasizing|suggesting|see|cf|e\.g|as|on|in|at|for|by|from|after|before|since|during|about|regarding|concerning)(?![\p{L}])/iu
// Seventh review: '(pre-2001 law)' was read as a date, its short words passing the four-letter
// test. A date parenthetical holds no lower-case word of two letters or more other than date,
// edition and format matter (a month, 'supp', 'ed', 'eds', 'edn', 'edition', 'rev', 'revised', an
// ordinal word, a format word, an ordinal's ending, a particle of a name).
const DATE_LC = new Set([...MONTHS_ALL, 'supp', 'ed', 'eds', 'edn', 'edition', 'rev', 'revised', 'st', 'nd', 'rd', 'th', 'book', 'and', 'de', 'la', 'le', 'van', 'von', 'der', 'du', 'del', 'di', 'da', ...Object.keys(ORDINAL_WORDS), ...FORMAT_WORDS])
const ownDate = (p) => {
  const c = String(p).slice(1, -1)
  if (!/\b(?:1[5-9]|20)\d\d\b/.test(c) || EXPLAINS.test(c)) return false
  for (const m of c.matchAll(/(?<!\p{L})\p{Ll}[\p{L}]+(?!\p{L})/gu)) if (!DATE_LC.has(m[0])) return false
  return true
}
const datesOf = (w, after) => {
  const s = String(after)
  const i = s.indexOf('(')
  const pre = i >= 0 ? s.slice(0, i) : ''
  const first = i >= 0 && pre.length <= 120 && !/[;:!?]/.test(pre) && !/(?:^|[\s,])[a-z]{3,}(?![a-z.])/.test(pre) ? (s.slice(i).match(/^\([^()\n]{0,200}\)/) || [''])[0] : ''
  return [first, ...(String(w).match(/\([^()\n]{0,200}\)/g) || [])].filter(ownDate).join(' ')
}
const SHORT_LOOSE = /\b(\d{1,3})\s+([A-Z][A-Za-z0-9.' ]{0,18}?)\s*,?\s+at\s+(\d{1,5})\b/g // "411 F.3d at 52" too
const shortAuth = (vol, rep, page) => {
  let best = null
  let bestF = -1
  for (const a of authIdx) for (const k of a.keys) {
    const m = k.match(/^(\d+) (\S+) (\d+)$/)
    if (m && m[1] === vol && m[2] === rep && Number(m[3]) <= page && Number(m[3]) > bestF) { best = a.i; bestF = Number(m[3]) }
  }
  return best
}
const SIGNAL_WORDS = /^(?:(?:see(?: also| generally)?|e\.g\.|cf\.|compare|accord|contra|but(?: see| cf\.)?|and|with|also)[,]?\s+)+/i
const captionIn = (w) => {
  const s = delinkText(w).replace(/[*_]/g, '').replace(SIGNAL_WORDS, '').split(/,\s*(?=\d|No\.)|\s\(/)[0].trim()
  return /\sv\.?\s/.test(s) || /^(?:in re|ex parte|in the matter of|matter of)\s/i.test(s) ? norm(s) : ''
}
const titleIn = (w) => norm(delinkText(w).replace(/[*_]/g, '').replace(SIGNAL_WORDS, '').split(/,\s|\s\(/)[0])
// One source per group of listed duplicates.
const distinctAuths = (set) => { const out = []; for (const i of set) if (!out.some((j) => sameAuthority(tagged[i].citation, tagged[j].citation))) out.push(i); return out }
// The author slot before a link (seventh review: 'Robin Hart, [*The Law of Tides*](Arbor's address)
// (2001)' was credited to Arbor, identification reading only the words and what follows them).
// clauseBefore: the text of the link's unit from the last sentence end, ';', ':', bracket or
// parenthesis before the link up to it, emphasis marks taken out. readAuthor: the detector fires
// when that text, signals and leading punctuation aside, ends with a comma or a possessive ''s' and
// holds a capitalised word that is not a sentence opener ('For example,' 'In her treatise,' do not
// fire). The reader then reads it as names (capitalised words, initials, name particles) joined by
// commas, '&' or 'and', with 'et al.' allowed: { names }. Anything else there ('As Robin Hart
// explains,') is an author stated but not read: { unread: its words }, which matches only a work
// whose author is written in exactly those words.
const AUTHOR_OPENERS = new Set('for in as the a an this that these those thus here there similarly moreover however indeed accordingly further furthermore also but and or so then when while although because since if where which see cf compare accord contra generally on under after before with by from to of'.split(' '))
const NAME_TOKEN = /^(?:\p{Lu}[\p{L}'’-]*\.?|(?:\p{Lu}\.)+)$/u
const NAME_PARTICLE = new Set(['de', 'van', 'von', 'der', 'den', 'la', 'le', 'da', 'di', 'du', 'del', 'bin', 'ibn'])
const clauseBefore = (c, a) => {
  const s = String(c).slice(Math.max(0, a - 300), a)
  const k = Math.max(s.lastIndexOf(';'), s.lastIndexOf(':'), s.lastIndexOf('('), s.lastIndexOf(')'), s.lastIndexOf('['), s.lastIndexOf(']')) + 1
  const ss = sentencesOf(s.slice(k))
  return (ss.length ? ss[ss.length - 1] : '').replace(/[*_]/g, '')
}
const readAuthor = (clause) => {
  const t = String(clause).replace(/^[\s,;.]+/, '').replace(SIGNAL_WORDS, '').replace(/\s+/g, ' ').trim()
  if (!/(?:,|['’]s)$/.test(t)) return null
  const body = t.replace(/(?:,|['’]s)$/, '').trim()
  if (!body.split(' ').some((x) => /^\p{Lu}/u.test(x) && !AUTHOR_OPENERS.has(x.toLowerCase().replace(/[.,]+$/, '')))) return null
  const names = namesIn(body)
  const ok = names.length && names.every((p) => p.length <= 6 && p.every((x) => NAME_TOKEN.test(x) || NAME_PARTICLE.has(x.toLowerCase())) && NAME_TOKEN.test(p[p.length - 1]))
  return ok ? { names } : { unread: norm(body) }
}
// A stated name fits a listed one when their last words agree and, if the stated name has more
// than one word, their first words begin with the same letter ('L. Arbor', 'Arbor', 'Lena Arbor').
const nameFits = (st, cd) => {
  const a = st.map(tokLc), b = cd.map(tokLc)
  if (a[a.length - 1] !== b[b.length - 1]) return false
  return a.length === 1 || a[0][0] === b[0][0]
}
// Whether the author read before a link is the work x's: every stated name one of its authors;
// unread words only if they are its author's words exactly.
const authorFits = (au, x) => {
  if (au.unread !== undefined) return au.unread === authorOf(tagged[x].citation)
  const cand = authIdx[x].authors
  return cand.length > 0 && au.names.every((st) => cand.some((cd) => nameFits(st, cd)))
}
// Which listed authority a link names (third review: withheld unless positively established).
// The link's words, read without emphasis and signals, must be in full a listed authority's
// caption, a party name that is its short form, its title, or its citation; words that contain
// one of those or are contained in one name nothing ('Fern Creek Water District', 'Lark v. Reed'
// with only Fern listed). The citation read with the words is the one that starts directly after
// the link, with nothing but a comma or spaces between, or an edition parenthetical right after a
// title; a parenthetical or other words in between mean no citation is read. Editions are read
// wherever they stand. before0, the clause before the link (clauseBefore): an author read there
// that is not the work's withholds credit (seventh review). Returns { x }, { doubt } or { none, ks }
// (ks: the keys of the citation after the words, for telling an address held for another source).
const identify = (label, after0, before0) => {
  const w = noAddr(label)
  const L = norm(w.replace(/[*_]/g, '').replace(SIGNAL_WORDS, ''))
  const a0 = String(after0 || '')
  const lead = a0.match(/^[ ,]*/)[0]
  const rest = a0.slice(lead.length)
  // A parenthetical straight after the link that gives a year (fourth review: '(2021)', '(9th Cir.
  // 2006)') is read with the words, and only it.
  const yp = rest.match(/^\([^()\n]{0,200}\)/)
  const after = /^(?:\d|§)/.test(rest) ? rest : (/^\([^()]*(?<![\p{L}\p{N}])(?:ed|edn|edition|eds)(?![\p{L}\p{N}])[^()]*\)/iu.test(rest) ? rest : (yp && /\b(?:1[5-9]|20)\d\d\b/.test(yp[0]) ? yp[0] : ''))
  const ks = textKeys(after)
  const shorts = [...after.matchAll(SHORT_LOOSE)]
  const text = `${w} ${after}`
  if (!L) return { none: true, ks }
  // The edition the text states (seventh review: read by edRead, in the citation after the words,
  // the parentheticals in the words, and the words after a title's emphasis or first comma). Two
  // different editions decide nothing.
  const wTail = /[*_]/.test(w) ? w.slice(Math.max(w.lastIndexOf('*'), w.lastIndexOf('_')) + 1) : (w.indexOf(', ') >= 0 ? w.slice(w.indexOf(', ')) : '')
  const R = edRead([after, ...(w.match(/\([^()\n]{0,200}\)/g) || []), wTail].join(' ; '))
  if (edStated(R) > 1) return { doubt: true }
  // The words as a citation: their keys (or short form) name the authority.
  const wKeys = textKeys(w)
  const wShorts = [...w.matchAll(SHORT_LOOSE)]
  const byWords = new Set()
  if (wKeys.length) for (const a of authIdx) if (wKeys.every((k) => a.keys.has(k))) byWords.add(a.i)
  for (const m of wShorts) { const b = shortAuth(m[1], m[2].toLowerCase().replace(/[^a-z0-9]/g, ''), Number(m[3])); if (b !== null) byWords.add(b) }
  // The words as a caption, a short-form party name or a title, in full.
  for (const a of authIdx) {
    if (a.cap && a.cap === L) byWords.add(a.i)
    else if (!a.title && a.names.includes(L) && !(wKeys.length)) byWords.add(a.i)
    else if (a.title && a.title === L) byWords.add(a.i)
  }
  let cands = distinctAuths(byWords)
  // Editions and years decide between works that share a title, and rule out a work (a case too,
  // fourth review: '(9th Cir. 2006)' after Fern of 2005) they contradict.
  const dates = datesOf(w, after)
  if (cands.some((i) => edFits(authIdx[i], R, text, dates) === 'prose')) return { doubt: true }
  const fit = cands.filter((i) => edFits(authIdx[i], R, text, dates) !== false)
  if (cands.length && !fit.length) return { doubt: true }
  if (fit.length > 1 && fit.every((i) => authIdx[i].title)) {
    const sure = fit.filter((i) => edFits(authIdx[i], R, text, dates) === true)
    if (distinctAuths(sure).length !== 1) return { doubt: true }
    cands = distinctAuths(sure)
  } else cands = fit
  // The citation after the words: it must name the same authority, if it names one.
  const byCite = new Set()
  for (const a of authIdx) if (ks.some((k) => a.keys.has(k))) byCite.add(a.i)
  for (const m of shorts) { const b = shortAuth(m[1], m[2].toLowerCase().replace(/[^a-z0-9]/g, ''), Number(m[3])); if (b !== null) byCite.add(b) }
  if (!cands.length) return { none: true, ks }
  // What vetoes the credit for x (fourth review): a caption in the words that is not x's ('Lark v.
  // Reed, 411 F.3d 40' with only Fern listed), a quoting or citing parenthetical in the words (it
  // names another authority), a cite in the words that another listed authority gives, or a short
  // cite in the words or straight after them that is not x's ('999 F.3d at 60').
  const same = (i, j) => sameAuthority(tagged[i].citation, tagged[j].citation)
  const capW = captionIn(w)
  const shortNot = (ms, i) => ms.some((m) => { const b = shortAuth(m[1], m[2].toLowerCase().replace(/[^a-z0-9]/g, ''), Number(m[3])); return b === null || !same(b, i) })
  const vetoed = (i) => (capW && authIdx[i].cap !== capW) || /[([]\s*(?:quoting|citing|quoted in|cited in)\b/i.test(w)
    || wKeys.some((k) => !authIdx[i].keys.has(k) && authIdx.some((b) => b.keys.has(k) && !same(b.i, i))) || shortNot(wShorts, i) || shortNot(shorts, i)
  // An author written before the link (seventh review) that is not the work's withholds credit for
  // a work cited by title; it never chooses one.
  const au = before0 ? readAuthor(before0) : null
  const authorNot = (i) => !!au && !!authIdx[i].title && !authorFits(au, i)
  // Words that are in full the short form of several listed authorities: the citation after them
  // may settle which ('Pines, 412 F.3d at 52').
  if (cands.length > 1) {
    const by = cands.filter((i) => [...byCite].some((j) => same(i, j)))
    if (distinctAuths(by).length !== 1 || vetoed(by[0]) || authorNot(by[0])) return { doubt: true }
    return { x: by[0] }
  }
  const x = cands[0]
  if (vetoed(x) || authorNot(x)) return { doubt: true }
  if (byCite.size && ![...byCite].some((i) => sameAuthority(tagged[i].citation, tagged[x].citation))) return { doubt: true }
  if (ks.length && !byCite.size) return { doubt: true } // a citation after the words that no listed authority gives
  // A name that is only a party name counts only when no other listed authority shares it.
  if (!authIdx[x].title && authIdx[x].cap !== L && !wKeys.length && NAME_N(L) > 1) return { doubt: true }
  return { x }
}
const heldKeysOf = tagged.map(t => new Set(heldFor(t).map(e => e.key)))
// Sentence ends for the words after a link: a period, question or exclamation mark after a word of
// two or more lower-case letters, a digit or a closing parenthesis, then space and a capital.
const sentenceEnds = (s) => [...s.matchAll(/[.!?]["”’)\]*_]*\s+(?=[[*_“"‘'(]*[A-Z])/g)]
  .filter((m) => /(?:[a-z]{2}|[)\d"”’])$/.test(s.slice(Math.max(0, m.index - 3), m.index)) && !/\b(?:al|ed|eds|cf|ch|no|op|pt|at|ct|cir)$/i.test(s.slice(Math.max(0, m.index - 4), m.index)))
  .map((m) => [m.index, m.index + m[0].length])
// Read only as far as it can reach (sixth review: each link read the whole rest of its paragraph,
// which made a paragraph of many links quadratic): to the first ';', '|' or '[' (always a cut),
// and past it only over the characters a sentence end's look-ahead can take there, so the cuts
// found, and the result, are those the whole rest would give.
const CTX_CUT = /[;|[]/g
const ctxAfter = (str, end) => {
  CTX_CUT.lastIndex = end
  const c1 = CTX_CUT.exec(str)
  let lim = c1 ? c1.index : str.length
  while (lim < str.length && '[*_“"‘\'('.includes(str[lim])) lim++
  const s = str.slice(end, Math.min(str.length, lim + 1)).replace(/\n/g, ' ')
  const cuts = [s.search(/[;|[]/), s.search(/[([]\s*(?:quoting|citing)\b/i)].filter((i) => i >= 0)
  const se = sentenceEnds(s)[0]
  if (se) cuts.push(se[0] + 1)
  return s.slice(0, Math.min(s.length, ...cuts))
}
// How one kept address stands: tied to an authority, 'other' (its words and the citation after
// them name a listed source the run does not hold it for, or a cite the address's own sources do
// not have), or untied (anything else: no listed authority named, or the words leave a doubt).
const tieAddress = (key, label, after, how, before) => {
  const heldAuths = new Set(authIdx.filter((a) => heldKeysOf[a.i].has(key)).map((a) => a.i))
  const entries = heldList.filter((e) => e.key === key && e.citation)
  const heldForSome = entries.length > 0 || heldAuths.size > 0
  const r = identify(label, after, before)
  if (r.x !== undefined) {
    const tie = heldAuths.has(r.x) ? [r.x] : []
    if (tie.length) return { tie }
    return heldForSome || how === 'question' ? { other: true } : { untied: true }
  }
  if (r.none && r.ks.length && heldForSome) {
    const own = new Set([...entries.flatMap((e) => srcKeys(e.citation)), ...[...heldAuths].flatMap((i) => [...authIdx[i].keys])])
    if (!r.ks.some((k) => own.has(k))) return { other: true }
  }
  return { untied: true }
}

// ---- Judging what the scan found ------------------------------------------------------------------
// decide(tok, sc, s): { keep, edits: [{ a, b, t }] in the unit's text, rec: [kind, entry] or null,
// phase (1: links, images, definitions, tags, comments; 2: autolinks, extended autolinks, plain
// addresses), kept: the entry for the kept list }. A kept link is rewritten in one form, an inline
// Markdown link [words](address) (third review): a reference-style link, an autolink, a bare
// address and an HTML anchor whose address the run holds become one, so that the last pass, the
// Word export and a recount all read the same thing.
const wordsOf = (md) => noAddr(md)
// An address as the canonical inline link writes it: parentheses, spaces and angle brackets
// percent-encoded, and an ampersand that would start a character reference escaped, so a reader
// decodes the destination to the address and nothing else (third review: no second decoding).
const canonDest = (u) => linkDest(String(u)).replace(/ /g, '%20').replace(/</g, '%3C').replace(/>/g, '%3E').replace(/\\/g, '%5C').replace(/&(?=#?[A-Za-z0-9]{1,32};)/g, '\\&')
// How much of a bare address, as GFM reads it on to the next space, is the address (fourth review,
// bounded as Find a Cite bounds an address): the characters an address may hold (RFC 3986's, and
// letters, digits and marks outside ASCII), up to a footnote reference '[^'; then closing
// punctuation, and a closing bracket the address did not open, go back to the sentence.
// A double hyphen, the rule in one sentence, the same as Find a Cite's (dashCut in
// find-cite.workflow.js): a run of two or more hyphens ends an address only when nothing but
// letters (or nothing; letters may hold an internal apostrophe, straight or curly, as in 'don't')
// and closing punctuation follow it to the address's end, and that end is
// uncertain, so no address cut there is linked and the run and the words after it stay; any other
// run is part of the address. So '--only', '--draft', '-- ' and '--.' end it; '/bulletins/2020--17',
// '--a1b2', 'xn--bcher-kva' and '--b/c' do not, and a shorter address before them is never linked.
// addrPart gives { full, n, dashed }: the address's length read to the first character no address
// holds (the whole address as written, which is linked only if the run holds it exactly), its
// length under the double-hyphen rule, and whether it ended at such a run.
// One pass, with the brackets counted once, so it is linear in the address.
const ADDR_ASCII = /[A-Za-z0-9\-._~:/?#[\]@!$&'()*+,;=%]/
const ADDR_WIDE = /[\p{L}\p{N}\p{M}]/u
const CLOSING_CHAR = /[.,:;!?'")\]*_~]/
// Where the first run of two or more hyphens at or after `from` starts that only letters (any
// script) and closing punctuation follow to the end of `m`; -1 if none. Each character is looked
// at a bounded number of times.
const dashCut = (m, from) => {
  for (let i = m.indexOf('--', Math.max(0, from)); i >= 0; i = m.indexOf('--', i)) {
    let k = i
    while (m[k] === '-') k++
    // Letters, which may hold an internal apostrophe, straight or curly (sixth review: 'don't'
    // and 'o'clock' are words, so '--don't rely' ends the address as '--only' does).
    // The same steps as Find a Cite's dashCut: prevLetter says the character before was a letter.
    let prevLetter = false
    while (k < m.length) {
      const ch = String.fromCodePoint(m.codePointAt(k))
      if (/\p{L}/u.test(ch)) { prevLetter = true; k += ch.length; continue }
      if ((ch === "'" || ch === '’') && prevLetter && k + 1 < m.length && /\p{L}/u.test(String.fromCodePoint(m.codePointAt(k + 1)))) { prevLetter = false; k += 1; continue }
      break
    }
    let e = k
    while (e < m.length && CLOSING_CHAR.test(m[e])) e++
    if (e === m.length) return i
    i = k
  }
  return -1
}
const addrPart = (s) => {
  let n = 0
  while (n < s.length) {
    const ch = String.fromCodePoint(s.codePointAt(n))
    if (ch === '[' && s[n + 1] === '^') break
    if (!(ch.charCodeAt(0) < 128 ? ADDR_ASCII.test(ch) : ADDR_WIDE.test(ch))) break
    n += ch.length
  }
  const at = s.indexOf('://')
  const cut = dashCut(s.slice(0, n), at >= 0 ? at + 3 : /^www\./i.test(s) ? 4 : 0)
  // Closing punctuation, and a closing bracket the address did not open, go back to the sentence.
  const trim = (end) => {
    const opens = { ')': 0, ']': 0 }
    const closes = { ')': 0, ']': 0 }
    for (let i = 0; i < end; i++) {
      const ch = s[i]
      if (ch === '(') opens[')']++
      else if (ch === '[') opens[']']++
      else if (ch === ')' || ch === ']') closes[ch]++
    }
    while (end > 1) {
      const c = s[end - 1]
      if (/[.,:;!?'"*_~]/.test(c)) { end--; continue }
      if ((c === ')' || c === ']') && closes[c] > opens[c]) { closes[c]--; end--; continue }
      break
    }
    return end
  }
  const full = trim(n)
  return { full, n: cut >= 0 ? trim(cut) : full, dashed: cut >= 0 }
}
const decide = (tok, sc, s) => {
  const d = decideRaw(tok, sc, s)
  // What does not render keeps nothing and earns nothing: a cell beyond the header's width, a
  // footnote nothing rendered refers to. Its unheld addresses are still taken out; the last pass
  // escapes the rest. And it is no removal (fourth review): a reader is never shown it, so it is
  // neither listed nor a coverage gap.
  if (!tok.u.renders && d.keep) return { phase: d.phase, keep: false }
  if (!tok.u.renders) return { ...d, rec: null }
  return d
}
const decideRaw = (tok, sc, s) => {
  const u = tok.u
  const c = u.c
  const before = (i) => cleanBefore(noAddr(s.slice(Math.max(0, u.at(i) - 2000), u.at(i))))
  const reduce = () => [{ a: tok.a, b: tok.ls }, { a: tok.le, b: tok.b }]
  if (tok.kind === 'comment') return { phase: 1, edits: [{ a: tok.a, b: tok.b, t: '' }], rec: ['comment', {}] }
  if (tok.kind === 'link' || tok.kind === 'image') {
    const raw = tok.form === 'ref' ? tok.ref.dest : tok.dest
    const k = rdest(raw.startsWith('<') && raw.endsWith('>') ? raw.slice(1, -1) : raw)
    const label = c.slice(tok.ls, tok.le)
    const canon = (dest) => `${tok.kind === 'image' ? '!' : ''}[${ADDRESS_LABEL(label) && tok.kind === 'link' ? hostOf(dest) : label.replace(/\n/g, ' ')}](${canonDest(dest)})`
    if (k.kind === 'anchor') {
      const t = canon(k.d)
      return { keep: true, phase: 1, kept: { kind: tok.kind, url: k.d, words: wordsOf(label) }, edits: c.slice(tok.a, tok.b) === t ? null : [{ a: tok.a, b: tok.b, t }] }
    }
    if (k.kind === 'relative') return { phase: 1, edits: reduce(), rec: ['relative', { d: k.d }] }
    const a = heldAddress(k.url)
    if (!a) return { phase: 1, edits: reduce(), rec: ['removed', { url: k.d, before: before(tok.le) }] }
    if (tok.kind === 'image') {
      // Kept as written (title included) when inline; a reference-style image is made inline.
      if (tok.form === 'ref') return { keep: true, phase: 1, kept: { kind: 'image', url: a.url, words: wordsOf(label) }, edits: [{ a: tok.a, b: tok.b, t: canon(a.url) }] }
      return { keep: true, phase: 1, kept: { kind: 'image', url: a.url, words: wordsOf(label) } }
    }
    if (u.kind === 'heading') return { phase: 1, edits: reduce(), rec: null } // the app takes the memo's title from its first heading
    const d = tieAddress(a.key, label, ctxAfter(c, tok.b), a.how, clauseBefore(c, tok.a))
    if (d.other) return { phase: 1, edits: reduce(), rec: ['other', { url: k.d, words: oneLine(wordsOf(label), 80) || before(tok.a) }] }
    const t = canon(a.url)
    const kept = { kind: 'link', url: a.url, words: wordsOf(ADDRESS_LABEL(label) ? hostOf(a.url) : label), how: a.how, tie: d.tie || null, key: a.key }
    return { keep: true, phase: 1, kept, edits: c.slice(tok.a, tok.b) === t ? null : [{ a: tok.a, b: tok.b, t }] }
  }
  if (tok.kind === 'def') {
    const raw = tok.def.dest
    const k = rdest(raw.startsWith('<') && raw.endsWith('>') ? raw.slice(1, -1) : raw)
    if (k.kind === 'anchor') return tok.used ? { keep: true, phase: 1 } : { phase: 1, edits: [{ a: escapeAt(tok), b: escapeAt(tok), t: '\\' }], rec: null }
    // A held definition stays while a kept link uses it (each use is made inline); then it renders
    // nothing and is taken out.
    if (k.kind === 'address' && heldAddress(k.url)) return tok.used ? { keep: true, phase: 1 } : { phase: 1, edits: [{ a: tok.a, b: tok.b, t: '' }], rec: null }
    // An unheld or relative definition renders as nothing: taken out (each use was recorded). One
    // no link uses whose destination is not an address may be prose ("[Motion]:" on a line, then
    // "Denied."): escaped, so it reads as written, and never deleted.
    if (!tok.used && k.kind === 'relative') return { phase: 1, edits: [{ a: escapeAt(tok), b: escapeAt(tok), t: '\\' }], rec: null }
    return { phase: 1, edits: [{ a: tok.a, b: tok.b, t: '' }], rec: tok.used ? null : ['defDropped', {}] }
  }
  if (tok.kind === 'tag') {
    const isA = tok.name === 'a'
    const urlAttrs = tok.attrs.filter((x) => (isA ? x.name === 'href' : URL_ATTRS.has(x.name))) // an anchor's destination is its href alone (second review)
    const ks = []
    for (const x of urlAttrs) {
      const v = decodeEnt(x.value).trim() // decoded once (third review)
      for (const p of (x.name === 'srcset' ? v.split(',').map((y) => y.trim().split(/\s+/)[0]).filter(Boolean) : [v])) ks.push({ name: x.name, k: rdestDecoded(p) })
    }
    if (isA) { const first = ks.findIndex((x) => x.name === 'href'); if (first >= 0) ks.splice(0, ks.length, ...ks.filter((x, i) => x.name !== 'href' || i === first)) }
    const bad = ks.find((x) => x.k.kind === 'address' && !heldAddress(x.k.url))
    const rel = ks.find((x) => x.k.kind === 'relative')
    const href = isA ? ks.find((x) => x.name === 'href') : null
    const untag = (t) => [{ a: tok.a, b: tok.b, t: t || '' }, ...(tok.close ? [{ a: tok.close.a, b: tok.close.b }] : [])]
    const alt = tok.name === 'img' ? decodeEnt((tok.attrs.find((x) => x.name === 'alt') || { value: '' }).value) : ''
    if (bad || rel) return { phase: 1, edits: untag(alt), rec: bad ? ['removed', { url: bad.k.d, before: before(tok.a) }] : ['relative', { d: rel.k.d }] }
    if (isA && href && href.k.kind === 'address') {
      const words = tok.close ? c.slice(tok.b, tok.close.a) : ''
      const held = heldAddress(href.k.url)
      const shown = decodeEnt(words.replace(/<!--[^]*?-->|<[^<>]*>/g, '')).replace(/\s+/g, ' ').trim()
      if (tok.close && shown && !/[[\]\n]/.test(shown) && u.kind !== 'heading') {
        const decision = tieAddress(held.key, shown, ctxAfter(c, tok.close.b), held.how, clauseBefore(c, tok.a))
        if (decision.other) return { phase: 1, edits: untag(), rec: ['other', { url: href.k.url, words: shown }] }
        if (decision.tie) return { phase: 1, edits: [{ a: tok.a, b: tok.close.b, t: `[${shown}](${canonDest(held.url)})` }],
          rec: ['html', { url: held.url, words: shown }] }
      }
      return { phase: 1, edits: untag(), rec: ['htmlUnlinked', { url: href.k.url, words: oneLine(wordsOf(words), 80) }] }
    }
    if (tok.name === 'img') return { phase: 1, edits: untag(alt), rec: null } // an image tag becomes its alt text
    if (isA) return { phase: 1, edits: untag(), rec: null } // an anchor with no href, or a local one
    return { keep: true, phase: 1 }
  }
  if (tok.kind === 'close') return { keep: true, phase: 1 }
  if (tok.kind === 'autolink' || tok.kind === 'ext') {
    // A bare address GFM reads on to the next space is cut to the address alone (fourth review,
    // as Find a Cite bounds it): it ends at a character no address holds (an em dash, a quotation
    // mark) and at a footnote reference '[^', and closing punctuation goes back to the sentence.
    // What follows it ('—especially the dissent', '.[^1]') stays as text. The whole address as GFM
    // reads it is tried first, then as written up to that character, so a held address holding
    // '--' that the text gives exactly is kept whole. Otherwise a double
    // hyphen follows addrPart's rule: a run inside the address keeps the address whole, so a
    // shorter address before it is never the one linked; a run that ends it ('-- as the court
    // did', '--only the dissent') leaves the end uncertain, so nothing is linked.
    let end = tok.b
    let url = tok.email ? '' : tok.url
    let a = url ? heldAddress(url) : null
    let dashed = false
    if (!a && tok.kind === 'ext') {
      const p = addrPart(tok.raw)
      if (p.full < tok.raw.length) { end = tok.a + p.full; url = (tok.www ? 'http://' : '') + tok.raw.slice(0, p.full); a = heldAddress(url) }
      if (!a && p.dashed) { dashed = true; end = tok.a + p.n }
    }
    const tail = c.slice(end, tok.b)
    const shown = tok.email || (tok.www ? url.replace(/^http:\/\//, '') : url)
    if (!a) {
      // An address ended at a double hyphen whose end is uncertain: no address is linked, held or
      // not. The part before the run is taken out and the run and what follows stay as words, so
      // no word is lost ('court.example--only the dissent'); the list names that part, or the whole
      // address as written when the run holds the part (what it does not hold is the whole).
      if (dashed) {
        const part = c.slice(tok.a, end)
        const listed = heldAddress((tok.www ? 'http://' : '') + part) ? shown : part
        return { phase: 2, edits: [{ a: tok.a, b: tok.b, t: REMOVED_WORDS + tail }], rec: ['removed', { url: listed, before: before(tok.a) }] }
      }
      return { phase: 2, edits: [{ a: tok.a, b: tok.b, t: REMOVED_WORDS + tail }], rec: ['removed', { url: shown, before: before(tok.a) }] }
    }
    const d = tieAddress(a.key, '', ctxAfter(c, end), a.how)
    if (d.other) return { phase: 2, edits: [{ a: tok.a, b: tok.b, t: REMOVED_WORDS + tail }], rec: ['other', { url: shown, words: before(tok.a) }] }
    // Kept: written as an inline link on its host, judged as a link in the next pass.
    return { phase: 2, edits: [{ a: tok.a, b: tok.b, t: `[${hostOf(a.url)}](${canonDest(a.url)})${tail}` }], rec: null }
  }
  if (tok.kind === 'email') return { phase: 2, edits: [{ a: tok.at, b: tok.at, t: '\\' }], rec: ['email', {}] }
  return { keep: true, phase: 2 }
}
// The insertion that makes a token inert: a backslash before the character that makes it render.
const escapeAt = (tok) => {
  const c = tok.u.c
  if (tok.kind === 'link' || tok.kind === 'image') return tok.ls - 1
  if (tok.kind === 'def') return tok.a + c.slice(tok.a).indexOf('[')
  if (tok.kind === 'autolink' || tok.kind === 'tag') return tok.a
  if (tok.kind === 'ext') return tok.www ? tok.a + 3 : tok.a + c.slice(tok.a).indexOf('://')
  if (tok.kind === 'email') return tok.at
  return -1
}
// Plain-text addresses that do not render (javascript:, mailto:, ...) and addresses hidden by a
// character reference or an escape, outside code and outside anything the scan found.
const textAddresses = (sc) => {
  const out = []
  const ADDR_1 = new RegExp(ADDR_SRC, 'i')
  for (const u of sc.units) {
    const c = u.c
    const busy = new Uint8Array(c.length + 1)
    if (u.mask) busy.set(u.mask.subarray(0, c.length + 1))
    for (const tk of sc.tokens) if (tk.u === u) busy.fill(1, tk.a, tk.b)
    for (let i = 0; i < u.from; i++) busy[i] = 1
    const free = (a, b) => { for (let i = a; i < b; i++) if (busy[i]) return false; return true }
    for (const m of c.matchAll(/[^\s<>]+/g)) {
      if (!/[&\\]/.test(m[0]) || !free(m.index, m.index + m[0].length)) continue
      const dec = decodeMd(m[0])
      const was = (m[0].match(ADDR_1) || [])[2]
      const is = (dec.match(ADDR_1) || [])[2]
      if (is && is !== was) out.push({ u, a: m.index, b: m.index + m[0].length, t: dec, rec: null })
    }
    if (out.some((x) => x.u === u)) continue
    for (const m of c.matchAll(new RegExp(ADDR_SRC, 'gi'))) {
      // Trailing punctuation and unmatched ')' given back, the parentheses counted once (seventh
      // review: as trimTail, recounting after each ')' was quadratic in a run of closers).
      const m2 = m[2] || ''
      let end = m2.length
      let po = 0
      let pc = 0
      for (let i = 0; i < end; i++) { if (m2[i] === '(') po++; else if (m2[i] === ')') pc++ }
      while (end && ('.,;:!?\'"*_~”’'.includes(m2[end - 1]) || (m2[end - 1] === ')' && po < pc))) { if (m2[end - 1] === ')') pc--; end-- }
      const v = m2.slice(0, end)
      const a = m.index + m[1].length
      if (!v || !free(a, a + v.length)) continue
      if (heldAddress(/^www\./i.test(v) ? `http://${v}` : v)) continue
      out.push({ u, a, b: a + v.length, t: REMOVED_WORDS, rec: u.renders ? ['removed', { url: v }] : null })
    }
  }
  return out
}
// Apply edits given in unit text positions: each maps to the source (an edit that crosses a line
// takes the container marks of the lines it joins with it).
const applyUnitEdits = (s, edits) => {
  const src = edits.map((e) => ({ a: e.u.at(e.a), b: e.b > e.a ? e.u.at(e.b - 1) + 1 : e.u.at(e.a), t: e.t || '' })).sort((x, y) => y.a - x.a || y.b - x.b)
  let out = s
  let last = Infinity
  for (const e of src) { if (e.b > last) continue; out = out.slice(0, e.a) + e.t + out.slice(e.b); last = e.a }
  return out
}
// The check, on the memo's text before the block: returns the new text, the records and the kept
// links of the last scan.
const runLinkCheck = (text) => {
  let s = String(text)
  if (s.search(PUA) >= 0) throw Error("reserved Markdown scanner character in memo")
  const recs = { removed: [], other: [], relative: [], html: [], htmlUnlinked: [], email: 0, defDropped: 0, comment: 0 }
  let sc = null
  let decisions = []
  for (let pass = 0; pass < 40; pass++) {
    sc = gfmScan(s)
    decisions = sc.tokens.map((tok) => ({ tok, d: decide(tok, sc, s) }))
    let chosen = null
    for (const phase of [1, 2]) {
      const want = decisions.filter((x) => x.d.edits && x.d.phase === phase)
      const extra = phase === 2 ? textAddresses(sc) : []
      if (!want.length && !extra.length) continue
      // Inner tokens first; a token's edits apply together or not at all in this pass.
      const taken = []
      const clash = (es) => es.some((e) => taken.some((t) => t.u === e.u ? (e.a < t.b && t.a < e.b) || (e.a === e.b && t.a < e.a && e.a < t.b) || (t.a === t.b && e.a < t.a && t.a < e.b) : false))
      chosen = []
      for (const x of want.sort((p, q) => (p.tok.b - p.tok.a) - (q.tok.b - q.tok.a))) {
        const es = x.d.edits.map((e) => ({ ...e, u: x.tok.u }))
        if (clash(es)) continue
        taken.push(...es)
        chosen.push({ es, rec: x.d.rec })
      }
      for (const x of extra) { const es = [{ u: x.u, a: x.a, b: x.b, t: x.t }]; if (!clash(es)) { taken.push(...es); chosen.push({ es, rec: x.rec }) } }
      break
    }
    if (!chosen || !chosen.length) break
    s = applyUnitEdits(s, chosen.flatMap((x) => x.es))
    for (const x of chosen) {
      if (!x.rec) continue
      const [kind, entry] = x.rec
      if (kind === 'email' || kind === 'defDropped' || kind === 'comment') recs[kind]++
      else recs[kind].push(entry)
    }
  }
  const kept = decisions.filter((x) => x.d.keep && x.d.kept).map((x) => ({ ...x.d.kept, at: x.tok.u.at(x.tok.a), u: x.tok.u }))
  return { text: s, recs, kept, scan: sc }
}
// The last pass (third review: conservative by construction, so the guarantee does not rest on
// the scan reading every corner of GFM as a renderer does). Each kept link is rewritten in the
// canonical inline form at its place; then, outside code (code spans, fenced and indented blocks,
// as the scan finds them) and outside the kept links' own brackets and destinations, every
// character that could start a link is escaped with a backslash: a "]" followed by "(", "[" or
// ":" (not a footnote's "[^n]:"), a "<" followed by a letter, "/", "!" or "?", the ":" of
// "scheme://", the "." of "www.", and an "@" between the characters of an email address. Nothing
// is deleted. In the block (from blockAt on) only the links code wrote are kept: an inline link to
// a held address whose words are its host. Returns the text, how many characters were escaped,
// and the links kept.
const neutralise = (text, withBlock) => {
  let s = String(text)
  // 1. The kept links, in canonical form.
  const keptOf = (sc) => {
    const blockAt = withBlock ? blockStartOf(s) : -1
    const out = []
    for (const tok of sc.tokens) {
      if (tok.kind !== 'link' && tok.kind !== 'image') continue
      const at = tok.u.at(tok.a)
      if (blockAt >= 0 && at >= blockAt) {
        const a = tok.kind === 'link' && tok.form === 'inline' ? heldAddress(rdest(destOf(tok.dest)).url || '') : null
        if (a && !tok.title && tok.u.c.slice(tok.ls, tok.le) === hostOf(a.url)) out.push({ tok, entry: { kind: 'link', url: a.url, words: hostOf(a.url), generated: true }, t: `[${hostOf(a.url)}](${canonDest(a.url)})` })
        continue
      }
      const d = decide(tok, sc, s)
      if (!d.keep || !d.kept) continue
      const label = tok.u.c.slice(tok.ls, tok.le).replace(/\n/g, ' ')
      const t = tok.kind === 'image' && tok.form === 'inline' ? tok.u.c.slice(tok.a, tok.b).replace(/\n/g, ' ') : `${tok.kind === 'image' ? '!' : ''}[${tok.kind === 'link' && ADDRESS_LABEL(label) ? hostOf(d.kept.url) : label}](${canonDest(d.kept.url)})`
      out.push({ tok, entry: d.kept, t })
    }
    return out
  }
  let sc = gfmScan(s)
  let kept = keptOf(sc)
  const rewrite = kept.filter((k) => k.tok.u.c.slice(k.tok.a, k.tok.b) !== k.t).map((k) => ({ u: k.tok.u, a: k.tok.a, b: k.tok.b, t: k.t }))
  if (rewrite.length) { s = applyUnitEdits(s, rewrite); sc = gfmScan(s); kept = keptOf(sc) }
  // 2. Where escaping may not go: code, and each kept link's "[" (or "!["), and its "](...)".
  const shield = new Uint8Array(s.length + 1)
  for (const [a, b] of sc.code) shield.fill(1, a, b)
  for (const k of kept) {
    const tk = k.tok
    for (let i = tk.a; i < tk.ls; i++) shield[tk.u.at(i)] = 1
    for (let i = tk.le; i < tk.b; i++) shield[tk.u.at(i)] = 1
  }
  // 3. Escape what could start a link anywhere else.
  const escaped = (i) => { let n = 0; for (let k = i - 1; k >= 0 && s[k] === '\\'; k--) n++; return n % 2 === 1 }
  const at = new Set()
  const mark = (i) => { if (i >= 0 && i < s.length && !shield[i] && !escaped(i)) at.add(i) }
  // The "[" that a "]" closes (no unescaped bracket between), or -1.
  const openOf = (i) => { for (let k = i - 1; k >= 0 && i - k <= 1000; k--) { if ((s[k] === '[' || s[k] === ']') && !escaped(k)) return s[k] === '[' ? k : -1 } return -1 }
  // A line's start: after indentation, quotation marks, list markers and a heading's marks (no
  // container is a special case; a heading cannot hold a definition, but it is escaped all the same).
  // Read in one left-to-right pass (fourth review: the nested repetition this replaced tried the
  // same white space many ways and stalled on a line of leading spaces). Each line's start is
  // found once (fifth review: every label on a long line searched back for the same newline).
  const lineStart = new Int32Array(s.length + 1)
  for (let i = 0, st = 0; i <= s.length; i++) { lineStart[i] = st; if (s[i] === '\n') st = i + 1 }
  // Where a line's start ends: the first character, from the line's first, that is none of
  // those marks (sixth review: found once per line; each label rescanned the indentation before
  // it). A "[" at k starts its line exactly when that place is k: the reading that stopped at k
  // took the same steps as this one up to k, and a "[" stops this one there.
  const startEnd = new Map()
  const startEndOf = (st) => {
    let e = s.indexOf('\n', st)
    if (e < 0) e = s.length
    let i = st
    for (;;) {
      while (i < e && (s[i] === ' ' || s[i] === '\t')) i++
      if (i >= e) return i
      if (s[i] === '>' || s[i] === '-' || s[i] === '+' || s[i] === '*') { i++; continue }
      let n = 0
      while (i + n < e && n <= 9 && s[i + n] >= '0' && s[i + n] <= '9') n++
      if (n >= 1 && n <= 9 && (s[i + n] === '.' || s[i + n] === ')') && i + n < e) { i += n + 1; continue }
      n = 0
      while (i + n < e && n <= 6 && s[i + n] === '#') n++
      if (n >= 1 && n <= 6 && i + n < e && (s[i + n] === ' ' || s[i + n] === '\t')) { i += n; continue }
      return i
    }
  }
  const atLineStart = (k) => {
    const st = lineStart[k]
    if (!startEnd.has(st)) startEnd.set(st, startEndOf(st))
    return startEnd.get(st) === k
  }
  for (let i = 0; i < s.length; i++) {
    const ch = s[i]
    if (ch === ']' && /[([:]/.test(s[i + 1] || '')) {
      const open = openOf(i)
      const fn = open >= 0 && /^\[\^[^\]\s]+$/.test(s.slice(open, i)) ? s.slice(open + 2, i).toLowerCase() : null
      // A footnote marker with a definition is a footnote whatever follows it, and a footnote's
      // definition is one; a "]:" makes a definition only where its "[" starts a line.
      if (fn && sc.footnotes.has(fn) && s[i + 1] !== '[') continue
      if (s[i + 1] === ':' && (fn || open < 0 || !atLineStart(open))) continue
      mark(i)
    } else if (ch === '<' && /[A-Za-z/!?]/.test(s[i + 1] || '')) mark(i)
    else if (ch === '@' && /[A-Za-z0-9._+-]/.test(s[i - 1] || '') && /[A-Za-z0-9]/.test(s[i + 1] || '')) mark(i)
  }
  for (const m of s.matchAll(/[A-Za-z][A-Za-z0-9+.-]{0,31}:\/\//g)) mark(m.index + m[0].indexOf(':'))
  for (const m of s.matchAll(/(^|[^A-Za-z0-9_])(www)\./gi)) mark(m.index + m[1].length + 3)
  const parts = []
  let from = 0
  for (const i of [...at].sort((x, y) => x - y)) { parts.push(s.slice(from, i), '\\'); from = i }
  parts.push(s.slice(from))
  const out = parts.join('')
  // The kept list, read from the escaped text, so it is what a reader of the finished memo gets.
  const fin = gfmScan(out)
  s = out
  const keptFinal = keptOf(fin).map((k) => k.entry)
  return { text: out, n: at.size, kept: keptFinal }
}
// The memo's own text is read in two parts, its body and from a Table of Authorities heading
// (a Markdown heading or a line in bold) on; then the Table of Authorities, Limits and the notice.
// They are checked as one document, as a reader sees them: a definition anywhere serves a use
// anywhere.
// The Table of Authorities starts at a heading (fourth review: only a heading, so a sentence that
// begins with those words does not end the body): an ATX or setext heading whose words begin
// "Table of Authorities", or a paragraph that is that title in bold and nothing else.
const TOA_HEADING = /^(?:\*\*|__)?[ \t]*Table of Authorities\b/i
const TOA_BOLD = /^(?:\*\*|__)[ \t]*Table of Authorities[ \t]*:?[ \t]*(?:\*\*|__)[ \t]*:?$/i
const toaStartOf = (sc, text) => {
  let at = -1
  for (const u of sc.units) {
    if (u.fn || !((u.kind === 'heading' && TOA_HEADING.test(u.c.trim())) || (u.kind === 'para' && TOA_BOLD.test(u.c.trim())))) continue
    const s = text.lastIndexOf('\n', u.lines[0].s - 1) + 1
    if (at < 0 || s < at) at = s
  }
  return at
}
const memoText = memo.replace(/\n+$/, '')
const linkDoc = memoText
// Insert a held destination only at an exact, unlinked, rendered citation. Short
// or conflicting labels continue through the same identification check as authored links.
function addHeldLinks(text) {
  const scan = gfmScan(text)
  const occupied = new Uint8Array(text.length)
  for (const [a,b] of scan.code) occupied.fill(1, a, b)
  for (const tk of scan.tokens) occupied.fill(1, tk.u.at(tk.a), tk.u.at(tk.b-1)+1)
  const insertions = []
  for (const [i, src] of tagged.entries()) {
    const url = heldUrlFor(src)
    if (!url || !src.citation || /[\[\]\n]/.test(src.citation)) continue
    for (const u of scan.units) {
      if (!u.renders || !['para','cell'].includes(u.kind)) continue
      const at = u.c.indexOf(src.citation, u.from)
      if (at < 0 || (at && /[\p{L}\p{N}]/u.test(u.c[at-1]))) continue
      const end = at + src.citation.length
      const a = u.at(at), b = u.at(end-1)+1
      if (occupied.subarray(a,b).some(Boolean) || text.slice(a,b) !== src.citation) continue
      if (identify(src.citation, u.c.slice(end)).x !== i) continue
      occupied.fill(1,a,b)
      insertions.push({a,b,replacement: '['+src.citation+']('+canonDest(url)+')'})
      break
    }
  }
  for (const e of insertions.sort((a,b) => b.a-a.a)) text = text.slice(0,e.a)+e.replacement+text.slice(e.b)
  return text
}
const checked = runLinkCheck(addLinks ? addHeldLinks(linkDoc) : linkDoc)
const checkedText = checked.text
const toaAt = toaStartOf(checked.scan, checkedText)
const bodyEnd = toaAt >= 0 ? toaAt : checkedText.length
// The body, for counting (third review): the units the scan found before the Table of
// Authorities that render, the footnotes the body refers to wherever their definitions stand, and
// (in a recount) the text a session added after the block, which recount_links.mjs marks with
// RECOUNT_AFTER. Text that renders nothing (a cell beyond a table's header, a footnote nothing
// refers to, an HTML comment, which the check takes out) is not the body.
const RECOUNT_AFTER = 'Recount-text-after-the-block-7f3a2c'
const afterAt = checkedText.indexOf(RECOUNT_AFTER)
const bodyUnits = new Set()
{
  const sc = checked.scan
  const inBody = (u) => u.renders && (u.lines[0].s < bodyEnd || (afterAt >= 0 && u.lines[0].s > afterAt))
  const bodyFns = new Set()
  for (let grew = true; grew;) {
    grew = false
    for (const r of sc.fnRefs) if (!bodyFns.has(r.label) && r.u.renders && ((!r.u.fn && inBody(r.u)) || (r.u.fn && bodyFns.has(r.u.fn)))) { bodyFns.add(r.label); grew = true }
  }
  for (const u of sc.units) if (u.renders && (u.fn ? bodyFns.has(u.fn) : inBody(u))) bodyUnits.add(u)
}
const linksRemoved = checked.recs.removed // step 1 and 2: unheld addresses
const linksOther = checked.recs.other // held for a different source
const linksRelative = checked.recs.relative // relative destinations, reduced to their words
const keptText = checked.kept.filter((x) => x.kind === 'link' && /^https?:/i.test(x.url))
// HTML anchors whose address the run holds, rewritten as Markdown links and judged as links.
const htmlKept = checked.recs.html
const linksUntied = keptText.filter((x) => !x.tie).map((x) => ({ url: x.url, how: x.how, words: oneLine(x.words, 80) }))
const linksTied = keptText.filter((x) => x.tie && bodyUnits.has(x.u)).map((x) => ({ key: x.key, how: x.how, auths: x.tie }))
// Count. The authorities are `tagged` (the cited authorities and the gap-fill finds), less any
// the finished memo's body no longer names, one entry per source.
// Joined by a line no name runs across (a heading's words are not a statute's name: "Discussion").
const bodyPlain = noAddr([...bodyUnits].map((u) => u.c).join('\n\n#\n\n'))
const bodyKeys = new Set(textKeys(bodyPlain))
const bodyCase = bodyPlain.replace(/[^A-Za-z0-9]+/g, ' ').trim()
const bodyNorm = ` ${bodyCase.toLowerCase()} `
const bodyCaseP = ` ${bodyCase} `
const bodyShortAuths = new Set([...bodyPlain.matchAll(SHORT_LOOSE)].map((m) => shortAuth(m[1], m[2].toLowerCase().replace(/[^a-z0-9]/g, ''), Number(m[3]))).filter((x) => x !== null))
// A capitalised word just before a caption makes it part of a longer one ("North Fern v. Pines" is
// not "Fern v. Pines"), unless it is a signal or an ordinary sentence opener.
const OPENERS = new Set('see also cf accord contra compare but in under and the following after before as like unlike per by from with of to when while since because although here there thus so then applying citing quoting discussing holding id eg ibid both whether if where which that this'.split(' '))
const captionAt = (cap) => {
  for (let at = bodyNorm.indexOf(` ${cap} `); at >= 0; at = bodyNorm.indexOf(` ${cap} `, at + 1)) {
    const prev = bodyCaseP.slice(0, at).trim().split(' ').pop() || ''
    if (!/^[A-Z]/.test(prev) || OPENERS.has(prev.toLowerCase())) return true
  }
  return false
}
// A case named by its full caption alone ("Fern v. Pines", "In re Quill") counts, when no other
// listed authority shares that caption (1.6.44 review). A title several listed works share counts
// for a work only where the text gives its edition or year after the title, or its author before.
const named = (t, i) => {
  const ks = srcKeys(t.citation)
  if (ks.some((k) => bodyKeys.has(k)) || bodyShortAuths.has(i)) return true
  const cap = authIdx[i].names[0] || ''
  if (/\sv\s|^(?:in re|ex parte|in the matter of|matter of)\s/.test(cap) && NAME_N(cap) === 1 && captionAt(cap)) return true
  if (ks.length) return false
  const tk = titleKey(t.citation)
  if (tk && bodyNorm.includes(` ${tk} `)) {
    if (TITLE_N(tk) <= 1) return true
    const au = authorOf(t.citation)
    for (let at = bodyNorm.indexOf(` ${tk} `); at >= 0; at = bodyNorm.indexOf(` ${tk} `, at + 1)) {
      const near = bodyNorm.slice(at + tk.length + 1, at + tk.length + 31)
      const fit = edFits(authIdx[i], { nums: new Set(edsIn(near)), rev: false, unread: new Set() }, near)
      if (fit === true || (fit === null && au && bodyNorm.slice(Math.max(0, at - 60), at + 1).includes(` ${au} `))) return true
    }
    return false
  }
  const lead = norm(ownCite(t.citation).split(',')[0])
  return lead.includes(' ') && bodyNorm.includes(` ${lead} `)
}
const linkAuthorities = []
tagged.forEach((t, i) => { if (named(t, i) && !linkAuthorities.some((x) => x.citation === t.citation)) linkAuthorities.push(t) })
// Citations in the body that match no listed authority: reporter cites (parallel cites of one
// case taken together) none of whose cites is a listed authority's own, short forms in a volume no
// listed authority or full cite in the body is in, and journal cites, read with the pattern the
// quotation check uses (check_memo_quotes.py JOURNAL and PERIODICAL: "12 Harbor L.J. 100" too).
const listedKeys = new Set(tagged.flatMap((t) => srcKeys(t.citation)))
const SHORT_STRICT = new RegExp(CITE_TRIPLE.source.replace(String.raw`\s+(?:\([^)]{1,20}\)\s+)?(\d{1,5})\b`, String.raw`\s*,?\s+at\s+(\d{1,5})\b`), 'g')
const JOURNAL_G = /\b(\d{1,4})\s+((?:(?:[A-Z][A-Za-z0-9_.&'’]*|on|of|the|and|for|&)\s+){1,7}?)(\d{1,5})\b/g
const PERIODICAL = /\b(?:L\.|Rev\.|J\.|Q\.|Law\b|Journal|Review)/
const journalCites = (s) => [...String(s).matchAll(JOURNAL_G)].filter((m) => !/\bNos?\.\s?$/.test(String(s).slice(Math.max(0, m.index - 5), m.index)) && PERIODICAL.test(m[2]))
const jKey = (m) => `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`
const unlisted = new Set()
{
  const clusters = []
  let cur = null
  let prevEnd = -1
  for (const m of bodyPlain.matchAll(CITE_TRIPLE)) {
    const k = `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`
    if (cur && /^,\s*(?:\d{1,5}(?:[-–]\d{1,5})?,\s*)?$/.test(bodyPlain.slice(prevEnd, m.index))) cur.push(k)
    else { cur = [k]; clusters.push(cur) }
    prevEnd = m.index + m[0].length
  }
  for (const c of clusters) if (!c.some((k) => listedKeys.has(k))) unlisted.add(c[0])
  const vols = new Set([...listedKeys, ...clusters.flat()].map((k) => k.split(' ').slice(0, 2).join(' ')))
  for (const m of bodyPlain.matchAll(SHORT_STRICT)) { const v = `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')}`; if (!vols.has(v)) unlisted.add(`${v} at`) }
  const listedJ = new Set(tagged.flatMap((t) => journalCites(ownCite(t.citation)).map(jKey)))
  const reporters = [...bodyPlain.matchAll(CITE_TRIPLE)].map((m) => [m.index, m.index + m[0].length])
  for (const m of journalCites(bodyPlain)) {
    if (reporters.some(([a, b]) => m.index < b && m.index + m[0].length > a)) continue
    const k = jKey(m)
    if (!listedJ.has(k) && !listedKeys.has(k)) unlisted.add(k)
  }
  // Section cites (third review: "Ivy Code § 52"): a code's section, or a U.S.C. or C.F.R.
  // section, that no listed authority gives. A section after "Id." or with no code named is not
  // read as a citation.
  const sectionKeys = textKeys(bodyPlain).filter((k) => /^(?:usc|cfr) /.test(k) || (/^stat /.test(k) && /\b(?:code|stat|laws?|rev|comp|gen|consol|regs?|admin|ordinances?|rules?)\b/.test(k) && !/^stat id\b/.test(k)))
  for (const k of sectionKeys) if (!listedKeys.has(k)) unlisted.add(k)
}
const nUnlisted = unlisted.size
const localPath = (u) => /^(?:\/|~\/|file:|[A-Za-z]:[\\/])/.test(String(u || '').trim())
const linkRows = linkAuthorities.map((t) => {
  const linked = linksTied.some((l) => l.auths.some((i) => tagged[i] === t))
  return linked ? { t, linked: true } : unlinkedRowOf(t)
})
// The block's 'Not linked' row for an authority: why the run has no link for it.
function unlinkedRowOf(t) {
  const hs = heldFor(t)
  const citation = noAddr(oneLine(delinkText(t.citation), 300))
  if (hs.length) return { t, linked: false, citation, reason: 'not-used', url: hs[0].url }
  if (localPath(t.url)) return { t, linked: false, citation, reason: 'local-file', url: '' }
  if (t.zoteroKey) return { t, linked: false, citation, reason: 'zotero-only', url: '' }
  return { t, linked: false, citation, reason: 'no-address', url: '' }
}
const nCited = linkRows.length
const nLinked = linkRows.filter((r) => r.linked).length
const unlinkedRows = linkRows.filter((r) => !r.linked)
const REASON_WORDS = {
  'no-address': () => 'the run holds no address for it.',
  'zotero-only': () => "known from the Zotero library's record only, which gives no address.",
  'local-file': () => 'a local file.',
  'not-used': r => `not linked in the text; the run's address for it is [${hostOf(r.url)}](${linkDest(r.url)}).`,
}
// Text from the memo or an agent, as the block writes it: no address or link form (noAddr), and
// its brackets and angle brackets escaped, so no reference definition in the memo can make a
// bracketed word in it a link.
const blockText = (s) => noAddr(s).replace(/([[\]<>])/g, '\\$1')
const codeOf = (u) => { const s = String(u).replace(/[\s\u0000-\u001f\u007f]+/g, ''); const run = Math.max(0, ...(s.match(/`+/g) || []).map((x) => x.length)); const f = '`'.repeat(run + 1); return run ? `${f} ${s} ${f}` : `${f}${s}${f}` }
// Whether a row of a block an earlier recount wrote is one the block could write for this run
// (seventh review, for recount_links.mjs: a row was accepted by its shape, so a bullet holding any
// backticked text was taken for a row and dropped with the old block). A 'Not linked' row must be
// the row of one of the run's authorities, word for word; an address row must hold, as the block
// writes it, an address: for the lists of links taken out as held for another source and of links
// kept untied ('on'), one the run holds; for the list of addresses taken out ('after'), one it
// does not. The words after an address row (what the link was on, or what stood before it) are the
// memo's as it was then and are not compared.
const blockRowOk = (kind, line) => {
  if (kind === 'not-linked') return tagged.some((t) => { const r = unlinkedRowOf(t); return line === `- ${blockText(r.citation)}: ${REASON_WORDS[r.reason](r)}` })
  const m = String(line).match(/^- (`+)(.*?)\1(?:$| \((on|after): .*\)$)/)
  if (!m || (m[3] && m[3] !== (kind === 'after' ? 'after' : 'on'))) return false
  const s = m[1].length > 1 ? m[2].replace(/^ /, '').replace(/ $/, '') : m[2]
  if (!s || codeOf(s) !== m[1] + m[2] + m[1]) return false
  const k = rdestDecoded(s)
  const www = k.kind !== 'address' && /^www\./i.test(s)
  if (k.kind !== 'address' && !www) return false
  const h = heldAddress(www ? `http://${s}` : k.url)
  return kind === 'after' ? !h : !!h
}
// Where the addresses of the links kept in the text came from (only what is true of them).
const keptInText = keptText.length
const vouch = keptInText ? "Each link kept in the text has an address in this run's source ledger" : ''
// What the check does not establish; in every form of the block.
const LINK_CAVEAT = "A link is counted as linking an authority only where its words and the citation after them name that authority alone and the run holds the link's address for it; the check does not establish that the page at an address is the right one for the source, or that the address still answers."
// What recount_links.mjs needs to run this check again (written into links.recheck), and the
// check reference the block ends with (fourth review): a hash of those authorities and addresses,
// of the counts of what this check took out, and of the memo's text as the check left it (fifth
// review). A saved memo is this run's for a recount only if it carries this run's reference (a
// memo recounted after a hand edit carries it in its new block); two runs share one only if they
// wrote the same memo from the same authorities and addresses. A recount keeps the run's reference.
const linkRef = digest(JSON.stringify([runIdentity, checkedText, linksRemoved, linksOther, note]))
const linkBlockCore = (() => {
  const K = linksRemoved.length
  const J = linksOther.length
  const U = linksUntied.length
  const M = nUnlisted
  const R = linksRelative.length
  const H = htmlKept.length
  const one = (n, a, b) => (n === 1 ? a : b)
  const unheldPart = K ? `${K} ${one(K, 'link was', 'links were')} taken out of the memo because ${one(K, 'its address is not one', 'their addresses are not ones')} this run holds. ${one(K, 'It', 'They')} may be right; nothing in the run's record vouches for ${one(K, 'it', 'them')}:\n${linksRemoved.map((r) => `- ${codeOf(r.url)}${r.before ? ` (after: ${blockText(r.before)})` : ''}`).join('\n')}` : ''
  const otherPart = J ? `${J} ${one(J, 'link was', 'links were')} taken out of the memo because ${one(J, 'its words name', 'their words name')} an authority listed for this run and the run does not hold ${one(J, 'its address', 'their addresses')} for that authority: it holds ${one(J, 'it', 'them')} for a different source:\n${linksOther.map((r) => `- ${codeOf(r.url)}${r.words ? ` (on: ${blockText(r.words)})` : ''}`).join('\n')}` : ''
  const untiedPart = U ? `${U} ${one(U, 'link was', 'links were')} kept that the check could not tie to a listed source: ${one(U, 'its words and the citation after them name', 'their words and the citations after them name')} no authority listed for this run, or leave a doubt which one, or the run holds ${one(U, 'its address', 'their addresses')} for no source. ${one(U, 'It is', 'They are')} not counted as linking any authority:\n${linksUntied.map((r) => `- ${codeOf(r.url)}${r.words ? ` (on: ${blockText(r.words)})` : ''}`).join('\n')}` : ''
  const htmlPart = H ? `${H} ${one(H, 'link was', 'links were')} written as an HTML anchor to an address the run holds and ${one(H, 'was', 'were')} rewritten as a Markdown link, judged like any other.` : ''
  const relativePart = R ? `${R} ${one(R, 'link was', 'links were')} reduced to ${one(R, 'its', 'their')} words because ${one(R, 'its destination is a relative path', 'their destinations are relative paths')}, which a published memo has no base address to resolve against. ${one(R, 'It is', 'They are')} not in the lists above.` : ''
  const unlistedWords = M ? `${M} ${one(M, 'citation', 'citations')} in the text ${one(M, 'matches', 'match')} no authority listed in this run's source ledger, so ${one(M, 'it is', 'they are')} not in that count and ${one(M, 'was', 'were')} not checked for a link.` : ''
  if (!nCited && !K && !J && !U && !M && !R && !H) return "**Links to sources.** This memo cites no authority listed in the run's source ledger."
  if (nCited && nLinked === nCited && !K && !J && !U && !M && !R && !H) {
    return `**Links to sources.** ${nCited === 1 ? 'The one authority this memo cites is' : `All ${nCited} authorities this memo cites are`} linked in its text. ${vouch}; a script compared every address in the memo with those and found none that the run does not hold. ${LINK_CAVEAT}`
  }
  const count = nCited ? `Of the ${nCited} ${one(nCited, 'authority', 'authorities')} this memo cites, ${nLinked} ${one(nLinked, 'is', 'are')} linked in its text.` : (M ? 'This memo cites no authority listed in this run\'s source ledger.' : '')
  const head = `**Links to sources.** ${[count, unlistedWords, vouch ? `${vouch}.` : '', LINK_CAVEAT].filter(Boolean).join(' ')}${unlinkedRows.length ? ` Not linked:\n${unlinkedRows.map((r) => `- ${blockText(r.citation)}: ${REASON_WORDS[r.reason](r)}`).join('\n')}` : ''}`
  return [head, otherPart, unheldPart, untiedPart, htmlPart, relativePart].filter(Boolean).join('\n\n')
})()
const linkBlock = [linkBlockCore, note, `Link check reference: ${linkRef}.`].filter(Boolean).join('\n\n')
const blockStartOf = text => text.lastIndexOf(linkBlock)
const result = neutralise([checkedText, linkBlock].join('\n\n'), true)
return { memo: result.text.replace(/\n+$/, '') + '\n', block: linkBlock, ref: linkRef,
         counts: { sourcesCited: nCited, sourcesLinked: nLinked, sourcesUnlinked: unlinkedRows.length,
                   linksRemoved: linksRemoved.length, linksOther: linksOther.length, linksUntied: linksUntied.length,
                   linksRelative: linksRelative.length, citationsUnlisted: nUnlisted },
         unlinked: unlinkedRows.map(({citation, reason, url}) => ({citation, reason, url})),
         removed: [...linksRemoved, ...linksOther], preserveLinks, blockRowOk }
}

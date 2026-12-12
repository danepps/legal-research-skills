// Offline citation and address rules from the 1.6.45 Find a Cite workflow.
const QUOTE_MAX = 250
const fnv = (s) => {
  let h = 0x811c9dc5
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0 }
  return h >>> 0
}

const CITE_TRIPLE = /\b(\d{1,4})\s+(U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?|F\.\s?App'?x|So\.(?:\s?[23]d)?|P\.(?:\s?[23]d)?|A\.(?:\s?[23]d)?|N\.[EW]\.(?:\s?[23]d)?|S\.[EW]\.(?:\s?[23]d)?|Cal\.\s?(?:App\.\s?)?[2-5]th|[A-Z][A-Za-z.]{1,20}\s?L\.\s?(?:Rev|J)\.)\s+(\d{1,5})\b/g

const ADDRESS_GONE = '(address removed)'
const SCAN = 2048
const MD_LINK_RX = new RegExp(`!?\\[([^\\]\\n]{0,256})\\]\\(([^)\\n]{0,${SCAN}})\\)`, 'gu')   // [text](dest), ![alt](src)
const HTML_NAMES = 'a|abbr|address|area|article|aside|audio|b|base|bdi|bdo|blockquote|body|br|button|canvas|caption|cite|code|col|colgroup|' +
  'data|datalist|dd|del|details|dfn|dialog|div|dl|dt|em|embed|fieldset|figcaption|figure|font|footer|form|frame|frameset|h[1-6]|head|' +
  'header|hr|html|i|iframe|img|input|ins|kbd|label|legend|li|link|main|map|mark|math|meta|meter|nav|noscript|object|ol|optgroup|option|' +
  'output|p|param|picture|pre|progress|q|rp|rt|ruby|s|samp|script|section|select|small|source|span|strike|strong|style|sub|summary|sup|' +
  'svg|table|tbody|td|template|textarea|tfoot|th|thead|time|title|tr|track|u|ul|var|video|wbr'
const HTML_ATTR = ` {1,8}[A-Za-z_:][A-Za-z0-9_.:-]{0,63} {0,8}= {0,8}(?:[^\\s"'=<>\`]{1,${SCAN}}|'[^'<>]{0,${SCAN}}'|"[^"<>]{0,${SCAN}}")`
const HTML_TAG_RX = new RegExp(`<(?:(?:${HTML_NAMES})(?:${HTML_ATTR}){0,32} {0,8}\\/?|\\/(?:${HTML_NAMES}) {0,8})>`, 'giu')
const EMAIL_RX = /[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,31}/gu
const ENTITY_RX = /(?<!\\)&(?=#?[A-Za-z0-9]{1,32};)/gu                     // the reader would decode &#58; and the like
// What an address may hold: RFC 3986's characters, and letters, digits and marks outside ASCII.
// An address ends before a Markdown footnote marker, '[^' (Codex review 6:
// 'https://agency.example/rule[^1]' is the address '.../rule' and the marker '[^1]'): no address
// holds '^', so '[' followed by '^' is the marker's.
const ADDR_CHARS = "[A-Za-z0-9\\-._~:/?#\\[\\]@!$&'()*+,;=%\\p{L}\\p{N}\\p{M}]"
const ADDR_CHAR = `(?:(?!\\[\\^)${ADDR_CHARS})`
const ADDRESS_RX = new RegExp([
  `\\b[a-z][a-z0-9]{0,31}:\\/\\/${ADDR_CHAR}{0,${SCAN}}`,
  `:\\/\\/${ADDR_CHAR}{0,${SCAN}}`,
  // a protocol-relative address: '//', then a host label and a dot (looked for, not consumed, so
  // the whole is read for at most SCAN characters after the '//')
  `(?<![\\w/:])\\/\\/(?=[A-Za-z0-9-]{1,63}\\.[A-Za-z0-9-])${ADDR_CHAR}{1,${SCAN}}`,
  `\\bwww\\.${ADDR_CHAR}{1,${SCAN}}`,
  `\\b(?:mailto|xmpp|javascript|vbscript|data|file|zotero|tel|sms):${ADDR_CHAR}{1,${SCAN}}`,
].join('|'), 'giu')
const ADDRESS_ONE = new RegExp(ADDRESS_RX.source, 'iu')
const LINKED_DEST_RX = new RegExp([ADDRESS_RX, EMAIL_RX].map((r) => r.source).join('|'), 'iu')
// A backslash before ASCII punctuation, which the reader drops ('https:\/\/x' is shown as an
// address). Not before '&': '\&' is how ENTITY_RX's matches are made inert.
const ESCAPE_RX = /\\([!-%'-/:-@[-`{-~])/gu
const HAS_ADDRESS_RX = new RegExp([ADDRESS_RX, HTML_TAG_RX, EMAIL_RX, ENTITY_RX, ESCAPE_RX].map((r) => r.source)
  .concat(['\\]\\(', '\\]\\[']).join('|'), 'iu')
// The placeholder takes the address only, and trailing sentence punctuation, and a closing
// bracket the address did not open, go back after it. In a citation field the address goes with
// no placeholder (a web source's citation often ends in its address; the link is on the Source
// line). addressEnd gives where the address in a match ends.
// A double hyphen (Codex review 5). A match runs on through '-', so a run of two or more ASCII
// hyphens may be inside the address ('/bulletins/2020--17', 'xn--bcher-kva') or prose written
// against it ('https://court.example--only the dissent'). The run is prose when what follows it,
// to the end of the match, is letters (or none) and nothing else but closing punctuation
// ('--only', '--especially.', '/a-- the dissent'); then the address ends at the run and the words
// after it stay.
// Anything else after the run (a digit, '/', '.', another '-', a letter run that goes on with any
// of those) keeps it in the address. That holds in the host too ('court.example--only'). Such a
// cut is not certain (a path may end '/draft--final'), so an address cut there is never offered
// as a link (citedAddresses): its words are kept and no shorter address is linked.
// The rule in one sentence, the same as the research memo's address scanner (addrPart in
// legal-research.workflow.js): a run of two or more hyphens ends an address only when nothing but
// letters (or nothing) and closing punctuation follow it to the address's end, and that end is
// uncertain, so no address cut there is linked and the run and the words after it stay; any other
// run is part of the address. 'Letters' includes an apostrophe (' or ’) with a letter on each side
// ("--don't"). (And, apart from the hyphen rule, an address never holds '[^': see ADDR_CHAR.)
// An apostrophe between two letters is part of the word (Codex review 6:
// '.../tide--don't rely on the dissent' keeps "don't"; the address ends at the run).
// dashCut gives where the first such run starts at or after `from`, or -1.
// One pass: each character is looked at a bounded number of times.
const CLOSING_CHAR = /[.,:;!?'")\]*_~]/
const isLetter = (ch) => /\p{L}/u.test(ch)
const dashCut = (m, from) => {
  for (let i = m.indexOf('--', Math.max(0, from)); i >= 0; i = m.indexOf('--', i)) {
    let k = i
    while (m[k] === '-') k++
    let prevLetter = false
    while (k < m.length) {
      const ch = String.fromCodePoint(m.codePointAt(k))
      if (isLetter(ch)) { prevLetter = true; k += ch.length; continue }
      if ((ch === "'" || ch === '’') && prevLetter && k + 1 < m.length && isLetter(String.fromCodePoint(m.codePointAt(k + 1)))) {
        prevLetter = false; k += 1; continue
      }
      break
    }
    let e = k
    while (e < m.length && CLOSING_CHAR.test(m[e])) e++
    if (e === m.length) return i
    i = k
  }
  return -1
}
// Where the address in a match ends: before trailing sentence punctuation and before a closing
// bracket it did not open. The brackets are counted once and the counts kept as characters are
// given back (Codex review 6: recounting after each removal was quadratic). With useDash false
// the double-hyphen rule is not applied: that is how far the match reaches as one run of address
// characters, which is what the citation's structure is read around (sourceSplit).
const addressCut = (m, useDash = true) => {
  const at = m.indexOf('://')
  const from = at >= 0 ? at + 3 : m.startsWith('//') ? 2 : /^www\./i.test(m) ? 4 : m.indexOf(':') + 1
  const cut = useDash ? dashCut(m, from) : -1
  let end = cut >= 0 ? cut : m.length
  let po = 0, pc = 0, bo = 0, bc = 0
  for (let i = 0; i < end; i++) {
    const c = m[i]
    if (c === '(') po++; else if (c === ')') pc++; else if (c === '[') bo++; else if (c === ']') bc++
  }
  for (;;) {
    const c = m[end - 1]
    if (end > 1 && /[.,:;!?'"*_~]/.test(c)) { end--; continue }
    if (end > 1 && c === ')' && pc > po) { end--; pc--; continue }
    if (end > 1 && c === ']' && bc > bo) { end--; bc--; continue }
    return { end, dashed: cut >= 0 }
  }
}
const addressEnd = (m) => addressCut(m).end
const addressGone = (m, gone) => gone + m.slice(addressEnd(m))
// An email's domain is read the same way: 'x@court.example--only the clerk' keeps 'only'.
const emailGone = (m, gone) => { const cut = dashCut(m, m.indexOf('@')); return cut >= 0 ? gone + m.slice(cut) : gone }
// A Markdown link's destination is one run of characters, with white space at most around it
// (Codex review 4): '[applies](even after the stay; see https://...)' is no link, and keeps its words.
const linkDestination = (dest) => /^\s*\S+\s*$/.test(dest) && LINKED_DEST_RX.test(dest)
const stripOnce = (t, gone) => t
  .replace(ESCAPE_RX, '$1')
  .replace(ENTITY_RX, '\\&')
  // a link to an address keeps its words; any other link is made inert just below
  .replace(MD_LINK_RX, (m, words, dest) => (linkDestination(dest) ? words : m))
  .replace(/\]\(/g, '] (').replace(/\]\[/g, '] [')
  .replace(HTML_TAG_RX, '')
  .replace(ADDRESS_RX, (m) => addressGone(m, gone))
  .replace(EMAIL_RX, (m) => emailGone(m, gone))
  // the angle brackets of an autolink ('<https://...>') go with its address
  .replace(/<\s*((?:\(address removed\))?)\s*>/g, '$1')
  .replace(/\s{2,}/g, ' ')
  .trim()
const stripAddresses = (s, gone = ADDRESS_GONE) => {
  let t = String(s || '')
  for (let i = 0; i < 8 && HAS_ADDRESS_RX.test(t); i++) t = stripOnce(t, gone)
  if (HAS_ADDRESS_RX.test(t)) throw new Error('ambiguous nested link syntax in free text')
  // '<' and '>' left are ordinary text: escaped, so no reader takes them for HTML.
  return t.replace(/[<>]/g, (ch) => `\\${ch}`)
}
// Text from an agent that goes into one line of the entry: one line, no address.
const oneLine = (s, gone = ADDRESS_GONE) => stripAddresses(String(s || '').replace(/\s+/g, ' ').trim(), gone)

const ABBR_END = /\b(?:v|U\.S|S\.\s?Ct|L|Rev|J|Ct|Cir|F|Supp|App|e\.g|i\.e|cf|Inc|Co|No|Nos|ed|eds|al|Jr|St|Dist|[A-Z])\.$/
const sentences = (t) => {
  const out = []
  let cur = ''
  for (const piece of t.split(/(?<=[.;])\s+/)) {
    cur = cur ? `${cur} ${piece}` : piece
    if (!ABBR_END.test(cur)) { out.push(cur); cur = '' }
  }
  if (cur) out.push(cur)
  return out
}
// ---- addresses (T22 Part A, 2026-12-11) ---------------------------------------------------
// The only addresses in the entry are the ones code chooses below, from the checking agent's
// address fields or the search candidate's, each checked by webAddress. stripAddresses (with
// the shared text above) takes the rest out of what agents wrote.
// The source's own citation, for scrub: the reporter citations in it (as citeKey reads them) and
// its words (with the agent's pincite).
const tripleKey = (m) => `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`
const wordsOf = (s) => String(s || '').toLowerCase().match(/[\p{L}\p{N}]+/gu) || []
// The verified source is the FIRST citation (Codex review 5), and its own part is found by where
// it ends, not by a list of what may follow it (Codex review 6). Used for a case and an 'other'
// source (statutes, rules, unreported decisions, web sources), whose citations carry history and
// parentheticals; not for an article, note or book, whose title may hold such a word ('Vacated
// Judgments').
//   1. A quoting or citing parenthetical (QUOTING_OPEN: a parenthetical that begins with a word
//      introducing another authority) is taken out with everything inside it, nested parentheses
//      included, before anything else is read; so history inside one does not end the source's
//      part, and an address after it is still read.
//   2. Addresses and Markdown links are read first and held as single units, so their commas and
//      brackets are not taken for the citation's (maskAddresses).
//   3. The citation is read at its top level as parts (between commas), parentheticals and
//      semicolons (topLevel). The source's date parenthetical is the first top-level
//      parenthetical that holds a date and nothing else (isDateParen) and comes before any sign
//      of another authority: a semicolon, a part holding a history word or a signal anywhere in it
//      (not only at its start: 'judgment aff'd'), or a parenthetical holding an address, a reporter
//      citation, a signal or a history word. A parenthetical before the date holding none of those
//      is part of the title ('(Draft)').
//   4. After the date parenthetical (or, with none, after the citation's first part) the
//      source's part goes on only through a pin ('at 5', '*3', 'n.4'), a parallel citation not
//      followed by a date parenthetical of its own, the source's own address (bare, or after
//      'available at'), and a closing parenthetical of the source (SOURCE_PAREN: '(plurality
//      opinion)', '(Vale, J., dissenting)', '(unpublished)', '(available at ...)', '(last
//      visited ...)' and the like). It ends where anything else begins: 'judgment aff'd', 'and',
//      '(see ...)', another citation with its own date, a phrase never seen before.
//   5. An address is the source's own only inside that part, or, when the citation has no date
//      parenthetical, when it is the citation's only address and the citation shows no sign of a
//      second authority (step 3's signs, or two reporter citations). An address after the part of
//      a citation with a date parenthetical belongs to another authority (other_authority); in a
//      citation without one, the end of the source's part cannot be placed and no address in it is
//      used (source_part_unclear). The agent's textUrl and recordUrl, and the search address, are
//      still tried under their own rules.
// Every scan is a single pass over the citation.
const HISTORY_PHRASES = [
  "aff'd", "aff'g", 'affirmed', 'affirming', "rev'd", "rev'g", 'reversed', 'reversing', 'vacated', 'vacating',
  'cert\\. denied', 'cert\\. granted', 'cert\\. dismissed', 'certiorari denied', 'certiorari granted', 'certiorari dismissed',
  'denying cert\\.', 'petition for cert\\. filed', 'petition for certiorari filed',
  "on reh'g", "reh'g denied", "reh'g granted", "reh'g en banc", 'on rehearing', 'rehearing denied', 'rehearing granted', 'rehearing en banc',
  'on remand', 'remanded', 'modified', 'modifying', 'overruled', 'abrogated', 'superseded', 'withdrawn', 'repealed',
  'amended by', 'appeal dismissed', 'appeal denied', 'appeal docketed', 'mandamus denied', 'enforced', 'enforcing',
  'perm\\. app\\. denied', 'review denied', 'review granted',
]
// a history word anywhere in a part, as a word ('judgment aff'd', 'order summarily affirmed')
const HISTORY_WORD_RX = new RegExp(`(?<![\\p{L}\\p{N}'])(?:${HISTORY_PHRASES.join('|')})(?![\\p{L}\\p{N}])`, 'iu')
// a signal introducing another authority ('See v. City of Seattle' is a case name, not a signal)
const SIGNAL_RX = /(?:^|[\s,;(*_])(?:see(?:\s+also|\s+generally)?|cf\.?|accord|compare|contra|but\s+see|e\.g\.)(?![\p{L}\p{N}])(?!\s+v\.)/iu
const QUOTING_OPEN = /\([ *_]{0,4}(?:quoting|citing|quoted in|cited in|cited with approval in|in turn quoting|reviewing|construing|interpreting|applying|adopting|overruling|abrogating|superseding|following|discussing|distinguishing|criticizing|disapproving)(?![\p{L}\p{N}])/giu
const withoutQuoting = (s) => {
  let out = '', last = 0
  QUOTING_OPEN.lastIndex = 0
  for (let m = QUOTING_OPEN.exec(s); m; m = QUOTING_OPEN.exec(s)) {
    if (m.index < last) continue
    let depth = 0, i = m.index
    for (; i < s.length; i++) { if (s[i] === '(') depth++; else if (s[i] === ')' && --depth === 0) break }
    out += s.slice(last, m.index)
    last = Math.min(s.length, i + 1)
    QUOTING_OPEN.lastIndex = last
  }
  return out + s.slice(last)
}
// Step 2: the addresses in a citation, each { start, end, url, unclear, cls }, and the citation
// with each held as one unit. A bare address is held with the angle brackets around it, if any
// ('<https://...>', Codex review 7), as ADDR_MARK characters (cls 'bare'). A Markdown link is
// classed by its words (Codex review 7: in 'Harbor Guidance, implementing [Mooring Act](...)' the
// link is the Act's, not the guidance's):
//   'address': its words are an address; 'generic': its words say only that it is a link
//     (GENERIC_LINK_WORDS: 'here', 'link', 'available here', ...);
//   'title': its words are the source's own title or name: a case's name or one of its own
//     reporter cites, an article's or book's title (ctx.titles, ctx.cites, compared as words); for
//     an 'other' source, whose only field is its citation, a link that begins the citation, or a
//     link that is a whole part of it (between commas) whose words the searched citation holds
//     ('Harbor Commission, [Mooring Guidance](...) (2021)' searched as 'Harbor Commission, Mooring
//     Guidance (2021)');
//   'cite': (an 'other' source) its words are a reporter or WL citation, the source's own only
//     when it comes before the source's date parenthetical (citedAddresses);
//   'other': anything else: another authority's link, never the source's address.
// 'address', 'generic' and 'title' links are held as ADDR_MARK, 'cite' as CITE_MARK, 'other' as
// LINK_MARK (a sign of a second authority, sourceSplit). A link's address is its destination; a
// bare address ends where addressCut says (the double-hyphen rule gives `unclear`), and is held as
// far as its characters run (addressCut without that rule).
const ADDR_MARK = '\u0001'
const LINK_MARK = '\u0002'
const CITE_MARK = '\u0003'
const GENERIC_LINK_WORDS = new Set(['here', 'link', 'this link', 'link here', 'click here', 'available here', 'available at', 'available online',
  'online', 'full text', 'text', 'pdf', 'html', 'web', 'website', 'web page', 'webpage', 'download', 'url', 'source'])
const linkWords = (s) => wordsOf(dropEmphasis(String(s || '').replace(MD_LINK_RX, '$1').replace(/\\(.)/g, '$1'))).join(' ')
// What the source's own title is, for the link classes above: from the citation fields as written.
const linkContext = (v, searched = '') => {
  const k = v.kind
  const titles = k === 'case' ? [linkWords(v.caseName)] : (k === 'article' || k === 'note' || k === 'book') ? [linkWords(v.title)] : []
  const rep = k === 'case' ? String(v.reporterCite || '').replace(MD_LINK_RX, '$1') : ''
  const cites = rep ? [linkWords(rep), ...[...rep.matchAll(CITE_TRIPLE)].map((m) => linkWords(m[0])),
    ...[...rep.matchAll(new RegExp(WL_CITE.source, 'g'))].map((m) => linkWords(m[0]))] : []
  return { kind: k, titles: titles.filter(Boolean), cites: cites.filter(Boolean), searched: ` ${linkWords(searched)} ` }
}
function linkClass(t, start, end, rawWords, ctx) {
  const words = rawWords.trim()
  if (/^\S+$/.test(words) && LINKED_DEST_RX.test(words)) return 'address'
  const w = linkWords(words)
  if (!w) return 'other'
  if (GENERIC_LINK_WORDS.has(w)) return 'generic'
  if (!ctx) return 'other'
  if (ctx.titles.includes(w) || ctx.cites.includes(w)) return 'title'
  if (ctx.kind !== 'other') return 'other'
  const before = t.slice(Math.max(0, start - 16), start), after = t.slice(end, end + 16)
  if (start <= 16 && /^[\s*_]*$/.test(t.slice(0, start))) return 'title'
  const plain = dropEmphasis(words.replace(/\\(.)/g, '$1')).replace(/\s+/g, ' ').trim()
  if (CITE_WORDS_RX.test(plain)) return 'cite'
  // a whole part: a comma (or the citation's start, taken above) before it, and after it a comma,
  // a parenthesis, a semicolon, a full stop or the end
  if (/,[\s*_]*$/.test(before) && /^[\s*_]*(?:[,(;.]|$)/.test(after) && ctx.searched.includes(` ${w} `)) return 'title'
  return 'other'
}
function maskAddresses(t, ctx = null) {
  const addrs = []
  const links = []
  for (const m of t.matchAll(MD_LINK_RX)) {
    if (!linkDestination(m[2])) continue
    const end = m.index + m[0].length
    const cls = linkClass(t, m.index, end, m[1], ctx)
    links.push({ start: m.index, end, mark: cls === 'other' ? LINK_MARK : cls === 'cite' ? CITE_MARK : ADDR_MARK })
    const d = m[2].trim().match(ADDRESS_ONE)
    if (d) {
      const { end: e, dashed } = addressCut(d[0])
      addrs.push({ start: m.index, end, url: d[0].slice(0, e), unclear: dashed, cls })
    }
  }
  const bare = []
  let k = 0
  for (const m of t.matchAll(ADDRESS_RX)) {
    while (k < links.length && links[k].end <= m.index) k++
    if (k < links.length && links[k].start <= m.index) continue        // inside a link
    const next = k < links.length ? links[k].start : t.length
    let reach = Math.min(m.index + addressCut(m[0], false).end, next)
    const { end, dashed } = addressCut(m[0])
    // an autolink's angle brackets are the address's ('<https://...>', '< https://... >')
    let from = m.index
    const open = /<[ \t]{0,8}$/.exec(t.slice(Math.max(0, from - 9), from)), close = /^[ \t]{0,8}>/.exec(t.slice(reach, reach + 9))
    if (open && close && reach + close[0].length <= next) { from -= open[0].length; reach += close[0].length }
    addrs.push({ start: from, end: reach, url: m[0].slice(0, end), unclear: dashed, cls: 'bare' })
    bare.push({ start: from, end: reach, mark: ADDR_MARK })
  }
  const spans = links.concat(bare).sort((a, b) => a.start - b.start)
  addrs.sort((a, b) => a.start - b.start)
  let mask = '', last = 0
  for (const s of spans) { mask += t.slice(last, s.start) + s.mark.repeat(s.end - s.start); last = s.end }
  return { mask: mask + t.slice(last), addrs }
}
// Step 3: the top-level elements of a masked citation, in order: { type: text | paren | semi,
// start, end }. A part is the text between commas (or a comma and a parenthesis); a parenthetical
// runs from '(' to its matching ')', or to the end when it is not closed. One pass.
function topLevel(mask) {
  const els = []
  let i = 0, partStart = 0
  const part = (a, b) => { if (mask.slice(a, b).trim()) els.push({ type: 'text', start: a, end: b }) }
  while (i < mask.length) {
    const c = mask[i]
    if (c === ',' || c === ';') {
      part(partStart, i)
      if (c === ';') els.push({ type: 'semi', start: i, end: i + 1 })
      partStart = ++i
      continue
    }
    if (c === '(') {
      part(partStart, i)
      let depth = 0, j = i
      for (; j < mask.length; j++) { if (mask[j] === '(') depth++; else if (mask[j] === ')' && --depth === 0) break }
      const end = Math.min(mask.length, j + 1)
      els.push({ type: 'paren', start: i, end })
      i = partStart = end
      continue
    }
    i++
  }
  part(partStart, mask.length)
  return els
}
const CITE_ONE = new RegExp(CITE_TRIPLE.source)
const WL_CITE = /\b\d{4} (?:WL|U\.S\. (?:Dist\. |App\. )?LEXIS) \d{1,9}\b/
// a linked citation counts as one (CITE_MARK runs), so two of them, or one and a plain one, are two
const citeForms = (s) => [...s.matchAll(CITE_TRIPLE)].length + [...s.matchAll(new RegExp(WL_CITE.source, 'g'))].length +
  [...s.matchAll(/\u0003+/g)].length
// a link's words that are a reporter or WL citation, with at most a pin (linkClass)
const CITE_WORDS_RX = new RegExp(`^(?:${CITE_TRIPLE.source}|${WL_CITE.source})(?:,? (?:at )?\\*?\\d{1,5})?$`)
// A date parenthetical: a date and nothing else, ending in a year ('2020', '9th Cir. 2005',
// 'D. Me. Mar. 1, 2022', 'West 2020', '2d ed. 2020').
const isDateParen = (c) => c.length <= 160 && !/[()\u0001\u0002\u0003;]/.test(c) && /(?:^|[^\p{L}\p{N}])(?:1[5-9]|20)\d\d\.?$/u.test(c) &&
  !CITE_ONE.test(c) && !SIGNAL_RX.test(c) && !HISTORY_WORD_RX.test(c)
// A parenthetical that shows a sign of another authority (step 3).
const othersSign = (c) => /[\u0001\u0002\u0003;]/.test(c) || CITE_ONE.test(c) || WL_CITE.test(c) || SIGNAL_RX.test(c) || HISTORY_WORD_RX.test(c)
// The address unit (Codex review 7): an introduction ('available at', 'retrieved from', 'at'),
// then the address as maskAddresses holds it (angle brackets included), then sentence punctuation
// (ADDRESS_END). 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder.' and
// '..., <https://court.example/alder>' are the source's own address.
const ADDRESS_INTRO = '(?:(?:(?:available|archived|accessible|retrievable|obtainable)(?: online)?|retrieved|reproduced) (?:at|from)|available online|online at|at)'
const ADDRESS_END = '[.,;:!?)\\]\'"’”]*'
// The closing parentheticals of the source itself (step 4); several may be joined by ';'.
const NAME = "[\\p{Lu}][\\p{L}'.\\-]{0,40}"
const SOURCE_PAREN = new RegExp('^(?:' + [
  'plurality opinion', 'per curiam', 'en banc', 'mem\\.?', 'memorandum(?: opinion| decision)?', 'table(?: decision)?',
  'unpublished(?: table)?(?: decision| opinion| order)?', 'slip op(?:\\.|inion)?', 'order',
  `${NAME}(?: ${NAME})?, (?:C\\. ?)?J\\.(?:J\\.)?, (?:dissenting|concurring|respecting)[^()]{0,80}`,
  `statement of ${NAME}, (?:C\\. ?)?J\\.`, `opinion of ${NAME}(?:, (?:C\\. ?)?J\\.)?`,
  '(?:emphasis|alterations?|brackets?) (?:added|omitted|in original)',
  '(?:internal )?(?:quotation marks?|citations?|footnotes?)(?:(?:,| and) (?:internal )?(?:quotation marks?|citations?|footnotes?|alterations?)){0,3} omitted',
  'last (?:visited|accessed|updated|modified) [^()]{1,40}', 'on file with [^()]{1,80}',
  '(?:repealed|expired|rescinded|effective)(?: [^()]{0,40})? (?:1[5-9]|20)\\d\\d',
  `(?:${ADDRESS_INTRO}:? ?)?\\u0001+${ADDRESS_END}`,
].join('|') + ')$', 'iu')
const sourceParen = (c) => c.split(/\s*;\s*/).every((p) => SOURCE_PAREN.test(p.trim()))
const PIN_TAIL = /^(?:at )?(?:\*?\d{1,5}(?:\s?[-–—]\s?\*?\d{1,5})?(?:,\s?\*?\d{1,5}(?:\s?[-–—]\s?\*?\d{1,5})?)*(?:\s?(?:&\s?)?nn?\.\s?\d{1,4}(?:\s?[-–—]\s?\d{1,4})?)?|nn?\.\s?\d{1,4}(?:\s?[-–—]\s?\d{1,4})?|(?:¶¶?|paras?\.)\s?\d{1,5}(?:\s?[-–—]\s?\d{1,5})?)$/u
const PARALLEL_TAIL = new RegExp(`^(?:${CITE_TRIPLE.source}|${WL_CITE.source})$`)
const ADDRESS_TAIL = new RegExp(`^(?:${ADDRESS_INTRO}:? ?)?\\u0001+$`, 'iu')
// an address unit that ends a sentence, with more words after it in the same part
// ('https://court.example/alder. See also Harbor Act § 2'): the source's part ends after the stop
const ADDRESS_STOP = new RegExp(`^(?:${ADDRESS_INTRO}:? ?)?\\u0001+[.!?]+(?=\\s)`, 'iu')
// what may close a part, with nothing else, after its last word: sentence punctuation, quotation
// marks and a closing bracket (a part holds no '(': topLevel ends a part there). Walked back from
// the end, one character at a time, so a long run of such marks inside a part costs one pass.
const PART_END_CHARS = new Set([...' \t\r\n.,;:!?)]\'"’”'])
const partBody = (s) => { let e = s.length; while (e > 0 && PART_END_CHARS.has(s[e - 1])) e--; return s.slice(0, e) }
// Steps 1 to 5. Returns { own: the source's own part of the (quoting-free) citation, t: that
// citation, addrs (each with inOwn and cls), anchored: a date parenthetical was found, dateStart:
// where it begins, second: a sign of a second authority (a link on another authority's words
// included), secondPlain: the same without such links }. ctx: linkContext, for the link classes.
function sourceSplit(text, ctx = null) {
  const t = withoutQuoting(String(text || '').replace(/[‘’ʼ]/g, "'"))
  const { mask, addrs } = maskAddresses(t, ctx)
  const els = topLevel(mask)
  const piece = (e) => mask.slice(e.start, e.end)
  const inner = (e) => mask.slice(e.start + 1, mask[e.end - 1] === ')' ? e.end - 1 : e.end).trim()
  // a part with nothing but closing punctuation, and a semicolon with nothing after it but such
  // parts, end the citation and say nothing ('..., https://court.example/alder;', '... (2005).')
  const bare = (e) => e.type === 'text' && !partBody(piece(e)).trim()
  let last = els.length
  while (last > 0 && (els[last - 1].type === 'semi' || bare(els[last - 1]))) last--
  const live = els.slice(0, last)
  const signedPlain = (e) => (e.type === 'text' ? HISTORY_WORD_RX.test(piece(e)) || SIGNAL_RX.test(piece(e)) : othersSign(inner(e)))
  const signed = (e) => signedPlain(e) || (e.type === 'text' && piece(e).includes(LINK_MARK))
  // step 3: the date parenthetical, before any sign of another authority
  let dateAt = -1
  for (let k = 0; k < live.length; k++) {
    const e = live[k]
    if (e.type === 'paren' && sourceParen(inner(e))) continue
    if (e.type === 'semi' || signed(e)) break
    if (e.type === 'paren' && isDateParen(inner(e))) { dateAt = k; break }
  }
  // step 4: after it (or after the first part), only what the source's own part may hold
  let cut = t.length
  for (let k = dateAt >= 0 ? dateAt + 1 : 1; k < live.length; k++) {
    const e = live[k]
    if (e.type === 'text') {
      const raw = piece(e).trim(), s = partBody(raw.replace(/(\u0001)\[\^[^\]\s]+\]$/u, "$1"))
      const stop = ADDRESS_STOP.exec(raw)
      if (!s || ADDRESS_TAIL.test(s) || PIN_TAIL.test(s)) continue
      if (stop) { cut = e.start + piece(e).indexOf(raw) + stop[0].length; break }
      const next = live[k + 1]
      if (PARALLEL_TAIL.test(s) && !(next && next.type === 'paren' && isDateParen(inner(next)))) continue
    } else if (e.type === 'paren' && sourceParen(inner(e))) continue
    cut = e.start
    break
  }
  const sign = (f) => live.some((e) => e.type === 'semi' || (f(e) && !(e.type === 'paren' && sourceParen(inner(e))))) || citeForms(mask) > 1
  return { own: t.slice(0, cut), t, anchored: dateAt >= 0, dateStart: dateAt >= 0 ? live[dateAt].start : -1,
    second: sign(signed), secondPlain: sign(signedPlain), addrs: addrs.map((a) => ({ ...a, inOwn: a.end <= cut })) }
}
const NO_OWN = { keys: new Set(), words: new Set() }
const ownCitation = (v) => {
  const r = renderCitation({ ...v, subsequentHistory: '' }, '')
  const c = v.kind === 'case' || v.kind === 'other' ? sourceSplit(r, linkContext(v)).own : r
  return { keys: new Set([...c.matchAll(CITE_TRIPLE)].map(tripleKey)), words: new Set(wordsOf(`${c} ${v.pincite || ''}`)) }
}
const scrub = (s, own = NO_OWN) => {
  // Free text from an agent: no double quotation marks (only checked quotations carry them),
  // no web address or Markdown link (T22), and no sentence that cites another authority with a
  // reporter citation: the entry holds no citation that was not verified (1.6.11). A sentence
  // whose only reporter citations are the source's own is kept (Codex review 4: 'The panel at
  // 485 U.S. 58 expressly reserved review of harbor permits.'), unless it is that citation and
  // nothing more (every word of it is a word of the citation), which says nothing.
  let t = oneLine(s)
  t = t.replace(/“/g, '‘').replace(/”/g, '’').replace(/"/g, "'")
  const keep = (p) => {
    const found = [...p.matchAll(CITE_TRIPLE)]
    if (!found.length) return true
    if (found.some((m) => !own.keys.has(tripleKey(m)))) return false
    return !wordsOf(p).every((w) => own.words.has(w))
  }
  // once more after the sentence filter, in case what it joined forms an address
  return oneLine(sentences(t).filter(keep).join(' '))
}

// webAddress: an address may become a link only if it is an http or https address with a real
// host name, no user name or password, no white space or control character, none of the
// characters that would break a Markdown link destination (< > " \ `), a port, if any, from 1 to
// 65535, at most 2,000 characters,
// not CourtListener's API and not a page of search results. Returns { ok, url, host } or
// { ok: false, reason, why }: reason is the code the entry's wording follows, why says which rule.
const MAX_ADDRESS = 2000
const HOST_RX = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$/
const SEARCH_ENGINE_RX = /^(?:www\.)?(?:google\.[a-z.]+|bing\.com|duckduckgo\.com|html\.duckduckgo\.com|search\.yahoo\.com|search\.brave\.com|yandex\.[a-z]+|baidu\.com|ecosia\.org|startpage\.com)$/
function isSearchPage(host, path, query) {
  const p = path.toLowerCase()
  if (/^scholar\.google\.[a-z.]+$/.test(host)) return p === '/scholar' || ((p === '/' || p === '') && !!query)
  if (SEARCH_ENGINE_RX.test(host)) return /^\/(?:search|url|webhp|html)\/?$/.test(p) || ((p === '/' || p === '') && !!query) || /^search\./.test(host) || /duckduckgo/.test(host)
  if (/(?:^|\.)courtlistener\.com$/.test(host) && (p === '/' || p === '') && /(?:^|&)q=/.test(query)) return true
  const last = p.replace(/\/+$/, '').split('/').pop()
  return !!query && /^(?:search|searchresults?|results?|lucenesearch)(?:\.[a-z]+)?$/.test(last)
}
// An HTML character reference in an address ('&amp;', '&#38;', '&#x26;') is decoded once, before
// anything is checked, so what is checked is the address the agent meant (Codex review 3). One
// left after that (another named reference, or '&amp;amp;') makes the address doubtful: refused.
const CHAR_REFS = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0' }
const decodeRefs = (s) => s.replace(/&(?:#(\d{1,7})|#[xX]([0-9A-Fa-f]{1,6})|(amp|lt|gt|quot|apos|nbsp));/g, (m, d, h, n) => {
  if (n) return CHAR_REFS[n]
  const cp = d ? Number(d) : parseInt(h, 16)
  return cp > 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : m
})
// The characters percent-encoded in what is printed, so the destination cannot close the link or
// open another ('( ) [ ]'), and as the app writes a ChatGPT packet's address ('{ } | ^').
const DEST_ESCAPES = { '(': '%28', ')': '%29', '[': '%5B', ']': '%5D', '{': '%7B', '}': '%7D', '|': '%7C', '^': '%5E' }
// A percent-escape of an unreserved character (letter, digit, - . _ ~) is that character to a
// server, so the exclusions read it decoded; other escapes are left as they are.
const unreserved = (s) => s.replace(/%([0-9A-Fa-f]{2})/g, (m, h) => {
  const c = String.fromCharCode(parseInt(h, 16))
  return /[A-Za-z0-9\-._~]/.test(c) ? c : m
})
function webAddress(raw) {
  const no = (why, reason = 'not_web_address') => ({ ok: false, reason, why })
  const given = typeof raw === 'string' ? raw.trim() : ''
  if (!given) return no('empty', 'empty')
  if (given.length > MAX_ADDRESS) return no(`longer than ${MAX_ADDRESS} characters`)
  const s = decodeRefs(given)
  if (/&#?[A-Za-z0-9]{1,32};/.test(s)) return no('an HTML character reference left after decoding once')
  if (/[\s\p{C}]/u.test(s)) return no('white space or a control character')
  if (/[<>"\\`]/.test(s)) return no('a character that would break a Markdown link')
  const m = s.match(/^(https?):\/\/([^/?#]*)(.*)$/i)
  if (!m) return no(/^(?:\/|~\/|\.{1,2}\/|[A-Za-z]:[\\/])/.test(s) || /^file:/i.test(s) ? 'a local file path' : 'not an http or https address')
  // Tested before any lower-casing: the Kelvin sign lower-cases to a plain 'k'. Same rule as the
  // app's check of a ChatGPT packet's address (CodexFindCiteLink.check).
  if (/[^\x00-\x7f]/.test(m[2])) return no('a host name in characters outside plain ASCII')
  if (m[2].includes('@')) return no('a user name or password in the address')
  const hp = m[2].match(/^([^:]+)(?::(\d{1,5}))?$/)
  const host = hp ? hp[1].toLowerCase().replace(/\.$/, '') : ''
  if (!HOST_RX.test(host)) return no('no valid host name')
  // A port is 1 to 65535 (Codex review, finding 14); five digits alone would allow 70000.
  if (hp[2] !== undefined && !(Number(hp[2]) >= 1 && Number(hp[2]) <= 65535)) return no('a port outside 1 to 65535')
  // The rest is checked on the address as a browser would resolve it (Codex review 3): the
  // platform's URL parser removes dot segments ('/other/../api' is '/api'), encoded ones too,
  // lower-cases the scheme and host, drops a default port and percent-encodes what needs it.
  // That normalised form is what is printed. Without a URL parser, a dot segment is refused.
  let url, path, query
  if (typeof URL === 'function') {
    let u
    try { u = new URL(s) } catch (e) { return no('not an address a browser can open') }
    if (u.username || u.password) return no('a user name or password in the address')
    url = u.href; path = u.pathname; query = u.search.replace(/^\?/, '')
  } else {
    path = m[3].split(/[?#]/)[0]
    query = (m[3].match(/\?([^#]*)/) || ['', ''])[1]
    if (/(?:^|\/)(?:\.|%2e){1,2}(?:\/|$)/i.test(path)) return no('a dot segment in the path')
    url = `${m[1].toLowerCase()}://${m[2].toLowerCase()}${m[3].replace(/[^\x00-\x7f]/gu, (ch) => encodeURIComponent(ch))}`
  }
  // The exclusions read the path and the query, keys included, with percent-escapes of unreserved
  // characters decoded (Codex review 4: '/%61pi', '/%73earch', '&%71=Fern'). What is printed is
  // still the parser's form.
  path = unreserved(path)
  query = unreserved(query)
  if (/(?:^|\.)courtlistener\.com$/.test(host) && /^\/+api(?:\/|$)/i.test(path)) return no('the CourtListener API, not a page')
  if (isSearchPage(host, path, query)) return no('a page of search results', 'search_page')
  const at = url.indexOf('/', url.indexOf('//') + 2)
  if (at > 0) url = url.slice(0, at) + url.slice(at).replace(/[()[\]{}|^]/g, (ch) => DEST_ESCAPES[ch])
  return { ok: true, url, host: host.replace(/^www\./, '') }
}
// A DOI becomes https://doi.org/<DOI>, the one built address allowed, and only from a DOI the
// checking agent returned.
function doiAddress(raw) {
  const d = String(raw || '').trim().replace(/^(?:doi:\s*|https?:\/\/(?:dx\.)?doi\.org\/)/i, '')
  // No query, fragment or dot segment, an encoded one included ('%2e%2e', Codex review 4): each
  // would make the doi.org address something else.
  if (!/^10\.\d{4,9}\/\S+$/.test(d) || /[?#]|(?:^|\/)\.\.?(?:\/|$)/.test(unreserved(d))) return { ok: false, reason: 'not_web_address', why: 'not a DOI' }
  const w = webAddress(`https://doi.org/${d}`)
  // and the address as resolved must still begin with the DOI's own prefix
  if (w.ok && !w.url.startsWith(`https://doi.org/${d.slice(0, d.indexOf('/') + 1)}`)) return { ok: false, reason: 'not_web_address', why: 'a DOI whose address leaves its prefix' }
  return w
}
// Markdown escaping. The destination has ( ) [ ] percent-encoded, so it cannot close the link or
// open another; webAddress has already refused < > " \ ` and white space. The text is the host,
// which HOST_RX limits to letters, digits, dots and hyphens; it is escaped anyway.
// webAddress has already percent-encoded ( ) [ ] { } | ^ (done again here, to be sure). A '&' is
// written '\&', so a reader does not decode '&amp;' or the like inside the destination: what it
// recovers is exactly the address validated, cites[].link.url (Codex review 3).
const mdDest = (u) => u.replace(/[()[\]{}|^]/g, (ch) => DEST_ESCAPES[ch]).replace(/&/g, '\\&')
const mdText = (t) => String(t).replace(/[\\`*_[\]<>()!#|~]/g, (ch) => `\\${ch}`)
const mdLink = (host, url) => `[${mdText(host)}](${mdDest(url)})`
const addressKey = (u) => {
  const m = u.match(/^(https?:\/\/)([^/?#]*)(.*)$/i)
  // the fragment and one final slash do not make another page
  return m ? `${m[1].toLowerCase()}${m[2].toLowerCase()}${m[3].replace(/#.*$/, '').replace(/\/$/, '')}` : u
}
const DOI_NOUN = { article: "the article's DOI", note: "the article's DOI", book: "the book's DOI", other: "the source's DOI" }
const NOT_OPENED_TEXT = 'this run did not open the text'
const NO_TEXT_ADDRESS = 'no usable address was returned for the text this run read'
const NO_LINK = {
  none_returned: 'The checking agent returned no web address for this source.',
  not_web_address: 'The address returned for this source was not a web address.',
  search_page: 'The address returned for this source was a page of search results, not the source.',
  unopened_text: 'The only address returned was for a text the checking agent did not report opening.',
  other_citation: 'The only address held is a search result for a citation that does not match the one verified.',
  two_addresses: 'The citation verified holds more than one address, so none was chosen.',
  address_end_unclear: 'The address in the citation verified runs into the words after it, so where it ends is not certain.',
  other_authority: 'The address in the citation verified comes after the source\'s own citation, where another authority begins, so it is not used.',
  source_part_unclear: 'The citation verified names another authority, and where the source\'s own citation ends could not be placed, so no address in it is used.',
  // reported with reason other_authority (Codex review 7)
  other_link: 'The address in the citation verified is a link on words that are not the source\'s own title, so it is taken for another authority\'s and not used.',
}
const MATCH_WORDS = { book: ', matched by authors, title and year', journal: ', matched with the journal name abbreviated on one side' }
// The search candidate's address belongs to the citation the search returned. The checking agent
// may have corrected that citation (its step 1 says to), so the address is used only when the
// citation verified and the citation searched are the same string after trivial normalising
// (Codex review 3, 2026-12-11): letter case (except in subsection identifiers, Codex review 5:
// see foldCase), white space, Markdown emphasis marks (* and _),
// typographic quotation marks and dashes, and one final period. Nothing is dropped: not a
// parenthetical, a date, a subsection, a volume, an edition or an author. Any other difference
// gives no link (other_citation). Comparing reduced forms let a proposed rule, another order of
// the same court, a sole author's book and a different subsection take a search address.
// Two exceptions. A book (approved 2026-12-11): a book's citation is often written with
// another publisher, edition, editor or punctuation, so when the exact comparison fails the
// address is still used if the searched citation is recognised, field by field, as the verified
// book (sameBook below); the Source line then says the match was by authors, title and year.
// An article or note (Codex review 4): the same citation but for the journal's name, spelled out
// on one side and abbreviated on the other (sameArticle). Every other kind keeps the exact rule,
// and none applies when cleaning changed the citation verified (candidateMatches).
// Only real emphasis is ignored (Codex review 4): a run of * or _ at the edge of a word. Inside
// one ('AB_12', 'AB*12') it is a literal character and stays.
// One pass (Codex review 5): each whole run of * and _ is matched once and kept or dropped by the
// characters on its two sides, so a long run inside a word is not reconsidered from each of its
// positions.
const WORD_END = /[\p{L}\p{N}]$/u
const WORD_START = /^[\p{L}\p{N}]/u
const dropEmphasis = (s) => s.replace(/[*_]+/g, (run, at, all) =>
  (WORD_END.test(all.slice(Math.max(0, at - 2), at)) && WORD_START.test(all.slice(at + run.length, at + run.length + 2)) ? run : ''))
// Letter case is folded except in subsection identifiers (Codex review 5): '\u00A7 4(A)' and '\u00A7 4(a)'
// are different provisions, and so are '(i)' and '(I)' (a clause and a subclause in the U.S.
// Code). Every identifier after a section or rule number keeps its case, however the identifiers
// are joined (Codex review 6: '\u00A7 4(A) through (D)', '\u00A7 4(a)(1)(A), (B)', '\u00A7 4(a) (1) (A)',
// '\u00A7\u00A7 4(A), 5(B)'), so the whole ordered sequence is compared as written. An identifier is a
// parenthesised run of up to 16 characters with no space or bracket in it ('(a)', '(iv)',
// '(A-1)', '(2.5)'), anywhere after the citation's first token that begins with a digit (a section
// or rule number, '4', '12', '1395w-4', '4A'; or a volume). Everything else folds: the code's or
// reporter's name ('CAL. CIV. CODE', 'U.S.C.'), the section number itself ('4A' is '4a', as the
// memo-links key reads it), the words joining identifiers ('through', 'and'), 'Ch.', 'Art. III',
// and a parenthetical with a space in it ('(West 2020)'). One pass.
const IDENTIFIER_RX = /\([^()\s]{1,16}\)/g
const foldCase = (s) => {
  const first = /(?<![\p{L}\p{N}])\d/u.exec(s)
  if (!first) return s.toLowerCase()
  let out = s.slice(0, first.index).toLowerCase(), last = first.index
  IDENTIFIER_RX.lastIndex = first.index
  for (let m = IDENTIFIER_RX.exec(s); m; m = IDENTIFIER_RX.exec(s)) {
    out += s.slice(last, m.index).toLowerCase() + m[0]
    last = m.index + m[0].length
  }
  return out + s.slice(last).toLowerCase()
}
const citationString = (s) => foldCase(dropEmphasis(String(s || '').normalize('NFC'))
  .replace(/[\u2018\u2019\u201A\u201B\u2032]/g, "'").replace(/[\u201C\u201D\u201E\u201F\u2033]/g, '"')
  .replace(/[\u2010-\u2015\u2212]/g, '-').replace(/\s+/g, ' ').trim().replace(/\.$/, ''))
// The book match. The searched citation is read as 'AUTHORS, TITLE (DATE PARENTHETICAL)' and
// nothing else, after both sides are reduced to tokens (accents, case, emphasis marks,
// apostrophes, hyphens and dashes dropped, so 'Smith-Jones' stays one word; '&' read as 'and', ';'
// as ','; an * or _ inside a word kept as a letter; every other mark but commas and parentheses
// a space; letters outside ASCII kept):
//   - it ends with one parenthetical; just before it, after a comma, is the verified title, whole
//     (subtitle included, its punctuation ignored), so a longer title, a shorter one, a title
//     inside another, and anything between the title and the parenthetical (a pincite, a section,
//     'Volume I', an edition outside the parenthetical, ', in' for a chapter) refuse;
//   - that parenthetical holds exactly one year and it is the verified year (the verified year
//     field holds exactly one too); the rest of it (publisher, edition, editors, translators) is
//     not compared;
//   - a volume (a number before the authors, or 'vol.'/'volume' and a number in the parenthetical)
//     is allowed only when the verified book has the same volume; one verified and none searched
//     is allowed;
//   - before the title, the authors: split at commas and 'and', each person given name(s) and
//     surname, as many as verified and in the same order, each with the same surname and given
//     names that agree as far as both go (the same word, or one an initial of the other). A role
//     ('ed.', 'eds.', 'trans.', in parentheses or after a comma) and a suffix ('Jr.', 'III') are
//     set aside on both sides; 'et al.' must be on both or neither. Anything else there (a
//     chapter title, 'in', another parenthetical, a surname alone) refuses.
// Every step is a split, a slice or a comparison of strings no longer than BOOK_MAX, so the work
// is linear and nothing can backtrack.
const BOOK_MAX = 1000
// (keepCase: the same tokens with their letter case, for the editor's form below)
const bookTokens = (s, keepCase = false) => dropEmphasis(((x) => (keepCase ? x : x.toLowerCase()))(String(s || '').normalize('NFKD').replace(/\p{M}/gu, '')))
  .replace(/['\u2018\u2019\u02BC\u2010-\u2015\u2212-]/g, '').replace(/&/g, ' and ').replace(/;/g, ',')
  .replace(/([,()])/g, ' $1 ').replace(/[^\p{L}\p{N}*_,()]+/gu, ' ').replace(/\s+/g, ' ').trim()
const BOOK_ROLE = new Set(['ed', 'eds', 'editor', 'editors', 'trans', 'translator', 'translators'])
const NAME_SUFFIX = new Set(['jr', 'sr', 'ii', 'iii', 'iv'])
const isYear = (t) => /^(?:1[5-9]|20)\d\d$/.test(t)
const nameAgrees = (a, b) => a === b || (a.length === 1 && b[0] === a) || (b.length === 1 && a[0] === b)
// The people in an author string (tokens): null when it cannot be read as people.
function bookPeople(t) {
  const s = t.replace(/\( (?:eds?|editors?|trans|translators?) \)/g, ' , ')
  if (/[()]/.test(s)) return null
  const people = []
  let etAl = false, cur = []
  for (const w of `${s} ,`.split(' ')) {
    if (w !== ',' && w !== 'and') { if (w) cur.push(w); continue }
    for (let i = 0; i + 1 < cur.length; i++) if (cur[i] === 'et' && cur[i + 1] === 'al') { etAl = true; cur.splice(i, 2); i-- }
    cur = cur.filter((x) => !BOOK_ROLE.has(x) && !NAME_SUFFIX.has(x))
    if (cur.length === 1) return null
    if (cur.length) people.push(cur)
    cur = []
  }
  return people.length ? { people, etAl } : null
}
// The edition (Codex review 5): the rest of the date parenthetical is not compared, except that
// when BOTH sides state an edition they must state the same one. An edition is 'ed', 'edn' or
// 'edition' after one to four qualifiers: an ordinal ('1st', '2d', '2nd', '3rd', '4th', 'second',
// 'Third'), a year ('2020 ed.'), 'rev.'/'revised' or another edition word ('expanded', ...); so
// 'Mira Reed ed.,' (an editor) is no edition. Read as the ordinal's number and the other words, in
// order: '2nd ed.' and 'Second Edition' are '2', '2d rev. ed.' is '2 rev'. One side only (an
// edition searched, none verified, or the reverse): allowed, as before.
// An edition the reader cannot interpret is still an edition stated (Codex review 6: 'Thirteenth
// Edition' before 'thirteenth' was read, 'Anniversary ed.' and 'abr. ed.' were taken as none
// stated). Detector and reader are apart (Codex review 7: 'First American ed., 2020' was read as an
// editor, and 'Anniversary 2d ed.' as '2d ed.', because the reader took a prefix of the words):
//   - the detector is crude: any 'ed', 'eds', 'edn', 'edition' (and a few spellings) as a word
//     anywhere in a segment of the date parenthetical (segments are split at commas);
//   - the reader must account for every word of that segment: the qualifiers from its start, one
//     noun ('ed', 'edn', 'edition'), then at most a year. Anything else is an edition stated but
//     not read: 'unread' and the segment's words (the nouns and a final year left out; each
//     qualifier read as its value, so 'Anniversary 2d' and 'Anniversary Second' agree), which only
//     the same words on the other side match;
//   - an editor is only the editor's form: 'ed' or 'eds' directly followed by a comma, after two
//     or more capitalised personal-name tokens back to a comma or the start (lower-case particles
//     such as 'van der' and 'and' between names allowed), none of them a number, an ordinal, an
//     edition word or a descriptor in EDITOR_STOP ('American', 'Student', 'Anniversary', a
//     publisher's word). When unsure, it is an edition stated, unread.
// A verified edition field with no such word is read whole: its qualifiers if every word is one,
// else 'unread' and its words ('Centennial').
const ORDINAL_WORD = { first: 1, second: 2, third: 3, fourth: 4, fifth: 5, sixth: 6, seventh: 7, eighth: 8, ninth: 9, tenth: 10,
  eleventh: 11, twelfth: 12, thirteenth: 13, fourteenth: 14, fifteenth: 15, sixteenth: 16, seventeenth: 17, eighteenth: 18,
  nineteenth: 19, twentieth: 20 }
const EDITION_WORD = new Set(['rev', 'expanded', 'enlarged', 'updated', 'new', 'abridged', 'unabridged', 'international', 'student', 'concise', 'special'])
const EDITION_NOUN = new Set(['ed', 'edn', 'edition'])
const editionQualifier = (t) => {
  // a year's edition ('2020 ed.') is an edition too, comparable only with the same year's
  if (isYear(t)) return `year ${t}`
  // English and French ordinals ('2d', '2nd', '3e', '1re', '2eme'; accents are already gone)
  const m = /^(\d{1,3})(?:st|nd|rd|th|d|e|er|re|eme)$/.exec(t)
  if (m) return String(Number(m[1]))
  if (Object.prototype.hasOwnProperty.call(ORDINAL_WORD, t)) return String(ORDINAL_WORD[t])
  if (t === 'revised') return 'rev'
  if (t === 'abr') return 'abridged'
  return EDITION_WORD.has(t) ? t : null
}
const EDITION_DETECT = /^(?:ed|eds|edn|edns|edition|editions|edicion|edizione|edicao)$/
const EDITOR_STOP = new Set([
  'american', 'british', 'english', 'canadian', 'australian', 'indian', 'irish', 'scottish', 'european', 'french', 'german', 'spanish',
  'international', 'intl', 'national', 'us', 'usa', 'uk', 'north', 'south', 'asian', 'african', 'global', 'world',
  'student', 'students', 'teacher', 'teachers', 'instructor', 'instructors', 'lawyer', 'lawyers', 'practitioner', 'practitioners',
  'professional', 'desk', 'pocket', 'paperback', 'hardcover', 'hardback', 'library', 'school', 'college', 'university', 'reprint',
  'reprinted', 'annotated', 'illustrated', 'critical', 'definitive', 'popular', 'standard', 'anniversary', 'centennial',
  'bicentennial', 'jubilee', 'golden', 'silver', 'diamond', 'memorial', 'commemorative', 'facsimile', 'electronic', 'digital',
  'online', 'kindle', 'ebook', 'casebook', 'deluxe', 'limited', 'collector', 'collectors', 'complete', 'compact', 'condensed',
  'classroom', 'official', 'unofficial', 'authorized', 'final', 'draft', 'the', 'a', 'an', 'old', 'press', 'publishing',
  'publishers', 'publisher', 'books', 'west', 'thomson', 'reuters', 'lexis', 'lexisnexis', 'aspen', 'foundation', 'wolters',
  'kluwer', 'bloomberg', 'oxford', 'cambridge'])
const NAME_PARTICLE = new Set(['van', 'von', 'der', 'den', 'de', 'da', 'di', 'du', 'del', 'della', 'la', 'le', 'st', 'bin', 'ibn', 'al', 'y'])
// Two or more capitalised personal-name tokens ('Mira Reed', 'J R Reed', 'Mira Reed and Lena Arbor').
function editorNames(seg, cased) {
  let names = 0
  for (let i = 0; i < seg.length; i++) {
    const t = seg[i]
    if (t === 'and') { if (i === 0 || i === seg.length - 1 || seg[i - 1] === 'and') return false; continue }
    if (/\d/.test(t) || editionQualifier(t) != null || EDITOR_STOP.has(t) || EDITION_DETECT.test(t)) return false
    if (/^\p{Lu}/u.test(cased[i] || '')) { names++; continue }
    if (!NAME_PARTICLE.has(t)) return false
  }
  return names >= 2
}
// One segment that the detector fired on: '' for an editor, else the edition as its qualifiers
// joined, or 'unread' and its words.
function readEdition(seg, cased, next) {
  const n = seg.length
  if ((seg[n - 1] === 'ed' || seg[n - 1] === 'eds') && next === ',' && editorNames(seg.slice(0, -1), cased.slice(0, -1))) return ''
  const j = n > 1 && isYear(seg[n - 1]) ? n - 1 : n
  const nouns = seg.filter((t) => EDITION_DETECT.test(t))
  if (nouns.length === 1 && EDITION_NOUN.has(seg[j - 1])) {
    const q = seg.slice(0, j - 1).map(editionQualifier)
    if (q.length && q.every((x) => x != null)) return q.join(' ')
  }
  return ['unread', ...seg.slice(0, j - (EDITION_DETECT.test(seg[j - 1]) ? 1 : 0)).map((t) => EDITION_DETECT.test(t) ? 'edition' : editionQualifier(t) ?? t)].join(' ')
}
// The editions a list of tokens states (cased: the same tokens with their letter case).
function editionsIn(tokens, cased = tokens) {
  const found = []
  let from = 0
  for (let i = 0; i <= tokens.length; i++) {
    if (i < tokens.length && tokens[i] !== ',' && tokens[i] !== '(' && tokens[i] !== ')') continue
    const seg = tokens.slice(from, i)
    if (seg.some((t) => EDITION_DETECT.test(t))) {
      const e = readEdition(seg, cased.slice(from, i), tokens[i])
      if (e !== '') found.push(e)
    }
    from = i + 1
  }
  return found
}
// Tokens and their cased twins; the twins are used only when they line up one for one.
const casedTokens = (raw, tokens) => {
  const c = bookTokens(raw, true).split(' ').filter(Boolean)
  return c.length === tokens.length && c.every((x, i) => x.toLowerCase() === tokens[i]) ? c : tokens
}
// The verified edition: '' when none is stated, null when more than one is.
function verifiedEdition(field) {
  const t = bookTokens(field).split(' ').filter(Boolean)
  if (!t.length) return ''
  const e = editionsIn(t, casedTokens(field, t))
  if (e.length === 1) return e[0]
  if (e.length) return null
  if (t.some((x) => EDITION_DETECT.test(x))) return ''     // an editor only
  const w = t.filter((x) => x !== ',' && x !== '(' && x !== ')')
  const q = w.map(editionQualifier)
  return q.every((x) => x != null) ? q.join(' ') : ['unread', ...w.map((x) => editionQualifier(x) ?? x)].join(' ')
}
function sameBook(searchedRaw, v) {
  if (String(searchedRaw || '').length > BOOK_MAX) return false
  const s = bookTokens(searchedRaw), title = bookTokens(v.title)
  if (!title || /[()]/.test(title)) return false
  const open = s.lastIndexOf('(')
  if (open < 0 || !s.endsWith(')')) return false
  const paren = s.slice(open + 1, -1).trim().split(' ')
  if (paren.includes(')')) return false
  const before = s.slice(0, open).trim()
  if (!before.endsWith(` , ${title}`)) return false
  let authors = before.slice(0, before.length - title.length - 3).trim().split(' ')
  const years = paren.filter(isYear), verifiedYears = bookTokens(v.year).split(' ').filter(isYear)
  if (years.length !== 1 || verifiedYears.length !== 1 || years[0] !== verifiedYears[0]) return false
  const sc = casedTokens(searchedRaw, s.split(' '))
  const searchedEditions = editionsIn(paren, sc.slice(sc.length - 1 - paren.length, sc.length - 1)), edition = verifiedEdition(v.edition)
  if (searchedEditions.length && edition !== '' && searchedEditions.some((e) => e !== edition)) return false
  const volumes = []
  if (/^\d{1,4}$/.test(authors[0])) volumes.push(authors.shift())
  for (let i = 0; i + 1 < paren.length; i++) if (/^vol(?:s|umes?)?$/.test(paren[i])) volumes.push(paren[i + 1])
  const volume = bookTokens(v.volume)
  if (volumes.some((x) => x !== volume)) return false
  const a = bookPeople(authors.join(' ')), b = bookPeople(bookTokens(v.authors))
  if (!a || !b || a.etAl !== b.etAl || a.people.length !== b.people.length) return false
  return a.people.every((p, i) => {
    const q = b.people[i]
    if (p[p.length - 1] !== q[q.length - 1]) return false
    for (let j = 0; j < Math.min(p.length, q.length) - 1; j++) if (!nameAgrees(p[j], q[j])) return false
    return true
  })
}
// The journal match (Codex review 4), for an article or a note only: the searched citation is the
// verified one, after trivial normalising, everywhere but the journal's name (authors, title,
// volume, first page, year, and nothing more), and the two names are the same word for word once
// each is split at spaces, periods and commas ('L.J.' is 'L' 'J'): each word other than the small
// ones ('of', 'the', 'and'/'&', 'on', 'for', 'in', 'at') the same, or one a standard
// abbreviation of the other in JOURNAL_ABBR (from the Bluebook's tables of abbreviations, T6 and
// T13). The small words between two such words must agree too (Codex review 5: 'Journal of Law in
// Society' is not 'Journal of Law and Society'), '&' and 'and' being one word. Only when a name is
// an abbreviation (a word ending in a period, or a word that is one of the table's abbreviations,
// with or without its period: 'J Legal Stud', 'Int'l'; Codex review 6) may one side leave out
// words an abbreviation conventionally drops ('of', 'the', 'in', 'at'); a small word both sides
// state must still be the same word ('Harbor J. of Law' is not 'Harbor Journal in Law', Codex
// review 6), and 'and'/'&', 'on' and 'for' are never left out ('Harv. J. on Legis.', 'J.L. &
// Econ.'). Anything else refuses. The work is a few slices and comparisons of strings no longer
// than BOOK_MAX.
const JOURNAL_ABBR = new Map(Object.entries({
  law: ['l'], review: ['rev'], journal: ['j'], university: ['u', 'univ'], international: ["int'l"], constitutional: ['const'],
  criminal: ['crim'], policy: ["pol'y"], quarterly: ['q'], studies: ['stud'], economics: ['econ'], economic: ['econ'], society: ["soc'y"],
  american: ['am'], association: ["ass'n"], bulletin: ['bull'], business: ['bus'], comparative: ['comp', 'compar'], contemporary: ['contemp'],
  environmental: ['envtl', "env't"], environment: ["env't", 'env'], federal: ['fed'], history: ['hist'], historical: ['hist'],
  political: ['pol'], politics: ['pol'], public: ['pub'], science: ['sci'], sciences: ['sci'],
  social: ['soc'], national: ["nat'l"], government: ["gov't"], annual: ['ann'], survey: ['surv'], technology: ['tech'],
  intellectual: ['intell'], property: ['prop'], practice: ['prac'], procedure: ['proc'], regulation: ['reg', 'regul'], regulatory: ['regul'],
  research: ['rsch'], school: ['sch'], college: ['coll'], supreme: ['sup'], court: ['ct'], legislation: ['legis'], legislative: ['legis'],
  forum: ['f'], administrative: ['admin'], administration: ['admin'], affairs: ['aff'], human: ['hum'], rights: ['rts'],
  state: ['st'], saint: ['st'], communications: ["commc'ns", 'comm'], communication: ["commc'n", 'comm'], litigation: ['litig'],
  education: ['educ'], educational: ['educ'], family: ['fam'], finance: ['fin'], financial: ['fin'],
  immigration: ['immigr'], information: ['info'], institute: ['inst'], judicial: ['jud'], labor: ['lab'], management: ['mgmt'],
  medical: ['med'], medicine: ['med'], military: ['mil'], organization: ['org'], philosophy: ['phil'], problems: ['probs'],
  professional: ['pro'], psychology: ['psych'], resolution: ['resol'], resources: ['res'], security: ['sec'], taxation: ["tax'n"],
  transnational: ["transnat'l"], urban: ['urb'], dispute: ['disp'], development: ['dev'], corporate: ['corp'], corporation: ['corp'],
  european: ['eur'], foundation: ['found'], agricultural: ['agric'], agriculture: ['agric'], arbitration: ['arb'], bankruptcy: ['bankr'],
  civil: ['civ'], commercial: ['com'], computer: ['comput'], employment: ['emp'], industrial: ['indus'], juvenile: ['juv'],
  municipal: ['mun'], natural: ['nat'], negotiation: ['negot'], pacific: ['pac'], reporter: ['rep'], sociology: ['socio'],
  northern: ['n'], eastern: ['e'], western: ['w'],
  harvard: ['harv'], stanford: ['stan'], columbia: ['colum'], chicago: ['chi'], california: ['cal'], michigan: ['mich'],
  pennsylvania: ['pa'], virginia: ['va'], georgetown: ['geo'], george: ['geo'], northwestern: ['nw'], texas: ['tex'], vanderbilt: ['vand'],
  minnesota: ['minn'], washington: ['wash'], illinois: ['ill'], wisconsin: ['wis'], florida: ['fla'], southern: ['s'],
  new: ['n'], york: ['y'], boston: ['b'], william: ['wm'], indiana: ['ind'], georgia: ['ga'], maryland: ['md'], missouri: ['mo'],
  kentucky: ['ky'], arizona: ['ariz'], colorado: ['colo'], connecticut: ['conn'], houston: ['hous'], tulane: ['tul'],
  oregon: ['or'], louisiana: ['la'], massachusetts: ['mass'], tennessee: ['tenn'], oklahoma: ['okla'], nebraska: ['neb'],
  kansas: ['kan'], alabama: ['ala'], mississippi: ['miss'], arkansas: ['ark'], hawaii: ['haw'], nevada: ['nev'], montana: ['mont'],
  wyoming: ['wyo'], vermont: ['vt'], delaware: ['del'],
}))
// ('a' and 'an' are not among them: 'A.B.A. J.' reads as the initials 'a' 'b' 'a' 'j'.)
const JOURNAL_SMALL = new Set(['of', 'the', 'and', '&', 'on', 'for', 'in', 'at'])
const JOURNAL_DROPPED = new Set(['of', 'the', 'in', 'at'])
const ABBR_WORDS = new Set([...JOURNAL_ABBR.values()].flat())
// A name as its words (small words apart) and the small words in each gap between them.
const journalParts = (s) => {
  const words = [], gaps = [[]]
  for (const w of s.replace(/[.,]/g, ' ').split(' ')) {
    if (!w) continue
    if (JOURNAL_SMALL.has(w)) gaps[gaps.length - 1].push(w === '&' ? 'and' : w)
    else { words.push(w); gaps.push([]) }
  }
  return { words, gaps, abbreviated: /\p{L}\./u.test(s) || words.some((w) => ABBR_WORDS.has(w)) }
}
const abbreviates = (word, abbr) => (JOURNAL_ABBR.get(word) || []).includes(abbr)
// `short` is `long` with only droppable small words left out (the same words, in order, otherwise).
const leavesOut = (short, long) => {
  let i = 0
  for (const w of long) {
    if (i < short.length && short[i] === w) i++
    else if (!JOURNAL_DROPPED.has(w)) return false
  }
  return i === short.length
}
function sameJournal(a, b) {
  const x = journalParts(a), y = journalParts(b)
  if (!x.words.length || x.words.length !== y.words.length) return false
  if (!x.words.every((w, i) => w === y.words[i] || abbreviates(w, y.words[i]) || abbreviates(y.words[i], w))) return false
  const either = x.abbreviated || y.abbreviated
  return x.gaps.every((g, i) => {
    const h = y.gaps[i]
    if (g.join(' ') === h.join(' ')) return true
    return either && (leavesOut(g, h) || leavesOut(h, g))
  })
}
function sameArticle(searchedRaw, v) {
  if (String(searchedRaw || '').length > BOOK_MAX) return false
  const [pre, post] = renderCitation({ ...v, journal: '\u0000' }, '').split('\u0000')
  const s = citationString(searchedRaw), p = citationString(pre), x = citationString(post)
  if (!s.startsWith(`${p} `) || !s.endsWith(` ${x}`)) return false
  // (when the two overlap, what lies between is empty, and sameJournal refuses it)
  return sameJournal(s.slice(p.length + 1, s.length - x.length - 1), citationString(v.journal))
}
// 'exact' when the citations are the same string, 'book' when a book is recognised by sameBook,
// 'journal' when an article or note is recognised by sameArticle, otherwise false. When cleaning
// took anything out of the citation fields the checking agent wrote (an address, a tag, a link's
// syntax, an escape; Codex review 4), the citation verified is what it wrote: only the same
// string, compared before cleaning, matches. An address it wrote is offered as a link in its own
// right, ahead of the search address (chooseLink).
function candidateMatches(cand, v, cited) {
  const searched = citationString(cand.citation)
  if (!searched) return false
  if (cited.cleaned) return searched === citationString(renderCitation({ ...v, ...cited.raw }, '')) ? 'exact' : false
  if (searched === citationString(renderCitation(v, ''))) return 'exact'
  if (v.kind === 'book' && sameBook(cand.citation, v)) return 'book'
  return (v.kind === 'article' || v.kind === 'note') && sameArticle(cand.citation, v) ? 'journal' : false
}
// The addresses the checking agent wrote in the citation verified, each as far as addressCut reads
// it (a Markdown link's, its destination). For a case or an 'other' source only the source's own
// part counts (sourceSplit, Codex reviews 5 and 6): the citation as it is printed, without its
// subsequent history field. Returns { list, refusal }: the distinct addresses that may be the
// source's, and, when there are addresses but none of them may be, why (other_authority,
// source_part_unclear). An address whose end is a double hyphen before a word ('/draft--final')
// is kept as `unclear`: it is never linked shorter than written.
const distinct = (list) => {
  const seen = new Map()
  for (const a of list) if (!seen.has(a.url)) seen.set(a.url, { url: a.url, unclear: a.unclear })
  return [...seen.values()]
}
// A link on words that are not the source's own (cls 'other', and 'cite' where it may not be the
// source's) is never the source's address (Codex review 7). When every address in the citation is
// such a link the refusal is other_link (reported as other_authority, with its own sentence).
const LINK_OK = new Set(['bare', 'address', 'generic', 'title'])
const citedAddresses = (v, raw, searched = '') => {
  const f = { ...v, ...raw }
  const text = renderCitation({ ...f, subsequentHistory: '' }, '')
  const ctx = linkContext(f, searched)
  if (v.kind !== 'case' && v.kind !== 'other') {
    const all = maskAddresses(text, ctx).addrs, ok = all.filter((a) => LINK_OK.has(a.cls))
    return { list: distinct(ok), refusal: all.length && !ok.length ? 'other_link' : '' }
  }
  const sp = sourceSplit(text, ctx)
  // a link on a citation is the source's own only before the source's date parenthetical
  const own = (a) => LINK_OK.has(a.cls) || (a.cls === 'cite' && sp.anchored && a.end <= sp.dateStart)
  const inside = sp.addrs.filter((a) => a.inOwn && own(a))
  if (inside.length || !sp.addrs.length) return { list: distinct(inside), refusal: '' }
  const uncertain = sp.addrs.find(a => a.unclear)
  if (uncertain && sourceSplit(sp.t.slice(0, uncertain.end)).addrs.some(a => a.inOwn && a.unclear)) {
    return { list: [{ url: uncertain.url, unclear: true }], refusal: '' }
  }
  if (sp.anchored) return { list: [], refusal: 'other_authority' }
  // no date parenthetical: an address past the first part only when it is bare or a link on the
  // source's own title, generic words or the address itself, and the citation shows no sign of a
  // second authority
  const usable = sp.addrs.filter((a) => LINK_OK.has(a.cls))
  if (!usable.length) return { list: [], refusal: sp.secondPlain ? 'source_part_unclear' : 'other_link' }
  return sp.second ? { list: [], refusal: 'source_part_unclear' } : { list: distinct(usable), refusal: '' }
}
// Code chooses the link, in this order, taking the first address webAddress accepts:
//   1. textUrl, or url when textUrl is empty and the cite counts as opened: kind text;
//   2. recordUrl, or url when the cite is not opened: kind record;
//   3. the one address the checking agent wrote in the citation fields (Codex review 4): kind
//      record, said to be the address given in the citation; two or more different ones: none;
//   4. the DOI, as https://doi.org/<DOI> (not for a case): kind doi;
//   5. the search candidate's url, if the citation verified is the one the search returned, or
//      (a book only) the same authors, title and year by sameBook, or (an article or note only)
//      the same citation with the journal's name abbreviated by sameArticle: kind search;
//   6. none, with the reason.
// With kind text, a different acceptable recordUrl is kept as a second link (the Record line).
// cited: { raw, cleaned }, the citation fields as the agent wrote them and whether cleaning
// changed any.
function chooseLink(v, cand, opened, cited) {
  const str = (x) => (typeof x === 'string' ? x.trim() : '')
  const textUrl = str(v.textUrl), url = str(v.url), recordUrl = str(v.recordUrl)
  const doi = v.kind === 'case' ? '' : str(v.doi)
  const { list: inCitation, refusal: notOwn } = citedAddresses(v, cited.raw, str(cand.citation))
  const tries = []
  const refused = []
  if (opened) { if (textUrl) tries.push(['textUrl', 'text', textUrl]); else if (url) tries.push(['url', 'text', url]) }
  else if (textUrl) refused.push({ field: 'textUrl', why: 'given for a text the checking agent did not report opening', reason: 'unopened_text' })
  if (recordUrl) tries.push(['recordUrl', 'record', recordUrl])
  if (!opened && url) tries.push(['url', 'record', url])
  if (inCitation.length) {
    tries.push(['citation', inCitation.length > 1 ? 'ambiguous' : inCitation[0].unclear ? 'unclear' : 'cited', inCitation[0].url])
  } else if (notOwn) tries.push(['citation', notOwn, ''])
  if (doi) tries.push(['doi', 'doi', doi])
  if (str(cand.url)) tries.push(['candidate url', 'search', str(cand.url)])
  let chosen = null, matched = ''
  for (const [field, kind, raw] of tries) {
    if (kind === 'ambiguous') {
      refused.push({ field, why: 'more than one address in the citation verified', reason: 'two_addresses' })
      continue
    }
    if (kind === 'unclear') {
      refused.push({ field, why: 'an address that runs into a word after a double hyphen, so where it ends is not certain', reason: 'address_end_unclear' })
      continue
    }
    if (kind === 'other_authority') {
      refused.push({ field, why: 'an address after the source\'s own citation, where another authority begins', reason: kind })
      continue
    }
    if (kind === 'other_link') {
      refused.push({ field, why: 'a link on words that are not the source\'s own title, so another authority\'s link', reason: 'other_authority', text: NO_LINK.other_link })
      continue
    }
    if (kind === 'source_part_unclear') {
      refused.push({ field, why: 'an address in a citation that names another authority, where the source\'s own citation ends cannot be placed', reason: kind })
      continue
    }
    if (kind === 'search') matched = candidateMatches(cand, v, cited)
    if (kind === 'search' && !matched) {
      refused.push({ field, why: 'a search result for a citation that does not match the one verified', reason: 'other_citation' })
      continue
    }
    const w = kind === 'doi' ? doiAddress(raw) : webAddress(raw)
    if (w.ok) { chosen = { kind, url: w.url, host: w.host }; break }
    refused.push({ field, why: w.why, reason: w.reason })
  }
  if (!chosen) {
    const reason = refused.length ? refused[0].reason : 'none_returned'
    return {
      link: { kind: 'none', url: '', host: '', recordUrl: '', recordHost: '', reason, refused: refused.map(({ field, why }) => ({ field, why })) },
      line: `no link. ${(refused.length && refused[0].text) || NO_LINK[reason] || NO_LINK.not_web_address}`,
    }
  }
  let record = null
  if (chosen.kind === 'text' && recordUrl) {
    const w = webAddress(recordUrl)
    if (w.ok && addressKey(w.url) !== addressKey(chosen.url)) record = w
  }
  const tail = opened ? NO_TEXT_ADDRESS : null
  const words = chosen.kind === 'text' ? 'the text this run read'
    : chosen.kind === 'record' ? `the record that confirmed the citation; ${tail || NOT_OPENED_TEXT}`
      : chosen.kind === 'cited' ? `the address given in the citation verified; ${tail || NOT_OPENED_TEXT}`
        : chosen.kind === 'doi' ? `${DOI_NOUN[v.kind] || DOI_NOUN.other}; ${tail || NOT_OPENED_TEXT}`
          : `the address a search gave${MATCH_WORDS[matched] || ''}; ${tail || 'this run did not open it'}`
  // an address from the citation is reported as kind record (the kinds the result documents)
  if (chosen.kind === 'cited') chosen.kind = 'record'
  return {
    link: { kind: chosen.kind, url: chosen.url, host: chosen.host, recordUrl: record ? record.url : '', recordHost: record ? record.host : '',
      reason: '', refused: refused.map(({ field, why }) => ({ field, why })) },
    line: `${mdLink(chosen.host, chosen.url)} (${words})`,
  }
}

const fold = (s) => String(s || '')
  .normalize('NFKC')
  .replace(/\[\*{1,3}\d{1,4}\]/g, ' ')
  .replace(/(^|\s)\*{1,3}\d{1,4}(?=\s|$)/g, ' ')
  .replace(/­/g, '')
  .replace(/([A-Za-z])-\s*\n\s*([A-Za-z])/g, '$1$2')
  .replace(/[‘’‚‛′`]/g, "'")
  .replace(/[‐‑‒–—―−]/g, '-')
  .replace(/\s+/g, ' ')
  .trim()
  .toLowerCase()
const TRIM_RX = /^[ \t\r\n]+|[ \t\r\n]+$/g
const quoteHash = (s) => fnv(String(s).replace(TRIM_RX, '')).toString(16).padStart(8, '0')

// Returns {ok, why}. The script, not the agent, decides whether a quotation ships.
function checkQuote(q, rc) {
  const quote = String(q || '').replace(TRIM_RX, '')
  if (!quote) return { ok: false, why: '' }
  if (quote.length > QUOTE_MAX) return { ok: false, why: `longer than ${QUOTE_MAX} characters` }
  // \r and the Unicode line and paragraph separators too: the reader may start a new line at any of them
  if (/[\n\r\u0085\u{2028}\u{2029}"“”]|\p{Cc}/u.test(quote)) return { ok: false, why: 'contains a line break or a double quotation mark' }
  // T22: the reader would make an address inside a quotation clickable, unchecked.
  if (HAS_ADDRESS_RX.test(quote)) return { ok: false, why: 'contains a web address or a Markdown link' }
  if (!rc || typeof rc !== 'object') return { ok: false, why: 'no receipt from the quotation check' }
  if (rc.quote_hash !== quoteHash(quote)) return { ok: false, why: 'the receipt is for different text than the quotation returned' }
  // The status is named only when it is one plain word (it goes into cites[].quotationCheck).
  if (!['verbatim', 'normalized'].includes(rc.status)) return { ok: false, why: `the quotation check reported ${!rc.status ? 'no status' : /^[a-z_]{1,24}$/.test(rc.status) ? rc.status : 'a status it does not use'}` }
  if (!fold(rc.match_excerpt).includes(fold(quote))) return { ok: false, why: 'the quotation is not inside the matched source passage' }
  return { ok: true, why: `confirmed by verify_quotes.py (${rc.status})` }
}

const firstPageOf = (v) => {
  const m = String(v.kind === 'case' ? v.reporterCite || '' : v.firstPage || '').match(/(\d+)\s*$/)
  return m ? Number(m[1]) : null
}

function renderCitation(v, pin) {
  const k = v.kind
  const pinPart = pin ? `, ${pin}` : ''
  if (k === 'case') {
    let s = `*${v.caseName.trim()}*, ${v.reporterCite.trim()}${pinPart} (${v.courtYear.trim()})`
    const part = v.opinionPart
    if (part === 'plurality') s += ' (plurality opinion)'
    else if ((part === 'concurrence' || part === 'dissent') && (v.opinionAuthor || '').trim())
      s += ` (${v.opinionAuthor.trim()}, J., ${part === 'dissent' ? 'dissenting' : 'concurring'})`
    if ((v.subsequentHistory || '').trim()) s += `, ${v.subsequentHistory.trim().replace(/[.,;]+$/, '')}`
    return s
  }
  if (k === 'article' || k === 'note') {
    const au = (v.authors || '').trim()
    const lead = k === 'note' && !/\bNote\b|\bComment\b/.test(au) ? `${au ? au + ', ' : ''}Note` : au
    return `${lead}, *${v.title.trim()}*, ${v.volume.trim()} ${v.journal.trim()} ${v.firstPage.trim()}${pinPart} (${v.year.trim()})`
  }
  if (k === 'book') return `${v.authors.trim()}, *${v.title.trim()}*${pin ? ' ' + pin : ''} (${(v.edition || '').trim() ? v.edition.trim() + ' ' : ''}${v.year.trim()})`
  return (v.citationText || '').trim()
}
const missingFields = (v) => {
  const need = v.kind === 'case' ? ['caseName', 'reporterCite', 'courtYear']
    : (v.kind === 'article' || v.kind === 'note') ? ['title', 'volume', 'journal', 'firstPage', 'year'].concat(v.kind === 'article' ? ['authors'] : [])
      : v.kind === 'book' ? ['authors', 'title', 'year'] : ['citationText']
  return need.filter((f) => !String(v[f] || '').trim())
}

const CITATION_FIELDS = ['caseName', 'reporterCite', 'courtYear', 'subsequentHistory', 'authors', 'title', 'volume', 'journal',
  'firstPage', 'year', 'edition', 'citationText', 'opinionAuthor']
const LINE_START_FIELDS = ['authors', 'citationText']

export { chooseLink, firstPageOf, checkQuote, citationString, renderCitation, missingFields, CITATION_FIELDS, ownCitation, scrub, oneLine, stripAddresses }

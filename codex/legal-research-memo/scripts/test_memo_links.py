"""Exercise the finishing and recount entry points with an offline source ledger."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from run_settings import freeze_settings
from utf8_stdio import use_utf8

HERE = Path(__file__).resolve().parent
CITE = "Alder v. Quay, 411 F.3d 40 (2005)"
URL = "https://archive.example/quay.pdf#page=5"


DASH_ROWS = (
    ("https://rules.example/bulletins/2020--17 now", "X now", "https://rules.example/bulletins/2020", "https://rules.example/bulletins/2020--17", True),
    ("https://rules.example/v10--a1b2 now", "X now", "https://rules.example/v10", "https://rules.example/v10--a1b2", True),
    ("https://rules.example/v10--draft now", "X--draft now", "https://rules.example/v10", "https://rules.example/v10--draft", True),
    ("https://rules.example/bulletins/draft--final now", "X--final now", "https://rules.example/bulletins/draft", "https://rules.example/bulletins/draft--final", True),
    ("https://court.example--only the dissent relied on it", "X--only the dissent relied on it", "https://court.example", "https://court.example--only", True),
    ("https://court.example/brief--especially the dissent", "X--especially the dissent", "https://court.example/brief", "https://court.example/brief--especially", True),
    ("https://court.example/brief-- the dissent", "X-- the dissent", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://court.example/brief--, the dissent", "X--, the dissent", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://court.example/brief--.", "X--.", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://xn--bcher-kva.example/brief now", "X now", None, "https://xn--bcher-kva.example/brief", True),
    ("https://xn--bcher-kva.example--only the dissent", "X--only the dissent", "https://xn--bcher-kva.example", "https://xn--bcher-kva.example--only", True),
    ("https://--harbor.example/x now", "X now", None, "https://--harbor.example/x", False),
    ("https://court.example/brief---only the dissent", "X---only the dissent", "https://court.example/brief", "https://court.example/brief---only", True),
    ("https://rules.example/2020---17 now", "X now", "https://rules.example/2020", "https://rules.example/2020---17", True),
    ("https://court.example/brief--Especially the dissent", "X--Especially the dissent", "https://court.example/brief", "https://court.example/brief--Especially", True),
    ("(https://rules.example/v10--draft) here", "(X--draft) here", "https://rules.example/v10", "https://rules.example/v10--draft", True),
    ("(https://rules.example/v10--17) here", "(X) here", "https://rules.example/v10", "https://rules.example/v10--17", True),
    ("www.court.example--only the dissent", "X--only the dissent", "http://www.court.example", "http://www.court.example--only", True),
    ("www.rules.example/2020--17 now", "X now", "http://www.rules.example/2020", "http://www.rules.example/2020--17", True),
    ("https://court.example/brief--élan of the dissent", "X--élan of the dissent", "https://court.example/brief", "https://court.example/brief--élan", True),
    ("https://rules.example/2020--١٧ now", "X now", "https://rules.example/2020", "https://rules.example/2020--١٧", True),
    ("https://rules.example/2020--17--only the dissent", "X--only the dissent", "https://rules.example/2020", "https://rules.example/2020--17", False),
    ("https://rules.example/a--b/c now", "X now", "https://rules.example/a", "https://rules.example/a--b/c", True),
    ("https://court.example/brief--only—the dissent", "X--only—the dissent", "https://court.example/brief", "https://court.example/brief--only", True),
    ("https://court.example/brief.--only the dissent", "X.--only the dissent", "https://court.example/brief", "https://court.example/brief.--only", True),
    # Sixth review: letters may hold an internal apostrophe, straight or curly (an apostrophe straight
    # after the run is not internal; an address ending before '[^' is checked in (4.3) above).
    ("https://agency.example/tide--don't rely on the dissent", "X--don't rely on the dissent", "https://agency.example/tide", "https://agency.example/tide--don't", True),
    ("https://agency.example/tide--don’t rely on the dissent", "X--don’t rely on the dissent", "https://agency.example/tide", "https://agency.example/tide--don’t", True),
    ("https://agency.example/tide--o'clock now", "X--o'clock now", "https://agency.example/tide", "https://agency.example/tide--o'clock", True),
    ("https://agency.example/tide--don't.", "X--don't.", "https://agency.example/tide", "https://agency.example/tide--don't", True),
    ("https://agency.example/tide--'quoted' now", "X' now", "https://agency.example/tide", "https://agency.example/tide--'quoted'", True),
    ("https://agency.example/tide--isn't settled", "X--isn't settled", "https://agency.example/tide", "https://agency.example/tide--isn't", True),
    ("https://agency.example/tide--won’t settle", "X--won’t settle", "https://agency.example/tide", "https://agency.example/tide--won’t", True),
)
# Sixth review, with Find a Cite: an address never holds '[^' (a footnote marker's start); it ends
# before it, and the marker and the words after it stay. A '[' not followed by '^' is unchanged.
# Each row: what follows 'See ', the text left when the address is not held, the address.
MARK_ROWS = (
    ("https://agency.example/rule[^1] for the text", "X[^1] for the text", "https://agency.example/rule"),
    ("https://agency.example/rule/[^12] for the text", "X[^12] for the text", "https://agency.example/rule/"),
    ("https://agency.example/rule[^note-3].", "X[^note-3].", "https://agency.example/rule"),
    ("https://agency.example/a[1] here", "X here", "https://agency.example/a[1]"),
)

class MemoLinks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run = Path(self.tmp.name).resolve()
        self.memo = self.run / "memo.md"
        (self.run / "manifest.json").write_text(json.dumps({"run_id": "harbor"}), encoding="utf-8")
        self.ledger = self.run / "source-ledger.jsonl"
        self.ledger.write_text(json.dumps({"id": "S", "citation": CITE, "location": URL}), encoding="utf-8")

    def cli(self, *args):
        return subprocess.run([sys.executable, str(HERE / "memo_links.py"), args[0], str(self.run), *map(str, args[1:])],
                              capture_output=True, text=True, encoding="utf-8")

    def finish(self, text):
        self.memo.write_text("# Harbor\n\n## Analysis\n\n"+text+"\n", encoding="utf-8")
        proc = self.cli("finish", self.memo, self.memo)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.memo.write_text(proc.stdout, encoding="utf-8")
        return proc.stdout

    def counts(self, text):
        ref = text.split("Link check reference: ")[-1].split(".")[0]
        return json.loads((self.run/"link-checks"/(ref+".json")).read_text(encoding="utf-8"))["counts"]

    def settings(self, **given):
        manifest = dict(run_id="harbor", **freeze_settings(given))
        (self.run / "manifest.json").write_bytes(json.dumps(manifest).encode("utf-8"))
        return manifest["settings_line"]

    def test_excluded_addresses(self):
        self.settings(excludedSources=["archive.example"])
        for link in (f"[{CITE}]({URL})", "[rule](//sub.archive.example/private)",
                     "[rule](https://a@b@Sub.%61RCHIVE.example...:8080/private)",
                     r"[rule](https:\\archive.example\private)", "[rule](ftp:archive.example/private)",
                     "[rule](https://ａｒｃｈｉｖｅ.example/private)", "[rule][x]\n\n[x]: https://archive.example/private",
                     '<a href="https://archive&#46;example/private">rule</a>',
                     "![image](https://archive.example/private)", "https://archive.example/private",
                     "www.archive.example/private", "WWW.archive.example"):
            with self.subTest(link=link):
                self.memo.write_bytes(("# Analysis\n\n" + link + "\n").encode("utf-8"))
                p = self.cli("finish", self.memo, self.memo)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("settings.excludedSources", p.stderr)
                self.assertIn("line(s) 3", p.stderr)
                self.assertNotIn("archive", p.stderr.lower())
                self.assertNotIn("private", p.stderr)
                self.assertFalse(p.stdout)
                self.assertFalse((self.run / "link-checks").exists())

    def test_excluded_only_keeps_citation_and_recounts(self):
        line = self.settings(excludedSources=["archive.example"], houseNotes="Prefer short sentences.")
        before = self.run / "before.md"
        before.write_bytes(f"[{CITE}]({URL}).".encode("utf-8"))
        self.memo.write_bytes(f"{CITE}.\n\nProduction details: Sample.\n".encode("utf-8"))
        p = self.cli("finish", before, self.memo)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(CITE, p.stdout)
        self.assertIn("the settings exclude", p.stdout)
        self.assertIn("Production details: Sample.\n" + line, p.stdout)
        self.assertNotIn("short sentences", p.stdout)
        self.assertNotIn(URL, p.stdout)
        self.assertEqual(self.counts(p.stdout)["sourcesUnlinked"], 1)
        self.memo.write_bytes(p.stdout.encode("utf-8"))
        recount = self.cli("recount", self.memo, "--edited")
        self.assertEqual(recount.returncode, 0, recount.stderr)
        self.assertNotIn(URL, recount.stdout)
        self.assertEqual(recount.stdout.count(line), 1)
        self.memo.write_bytes((recount.stdout + "\n[bad](" + URL + ")\n").encode("utf-8"))
        for args in (("recount", self.memo, "--edited"), ("check", self.memo)):
            p = self.cli(*args)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("settings.excludedSources", p.stderr)
            self.assertNotIn(URL, p.stderr)
            self.assertFalse(p.stdout)

    def test_allowed_copy_and_host_boundary(self):
        self.settings(excludedSources=["archive.example"])
        other = "https://notarchive.example/decision"
        self.ledger.write_bytes(json.dumps({"citation": CITE, "location": URL, "urls": [other]}).encode("utf-8"))
        output = self.finish(CITE + ".")
        self.assertIn(f"[{CITE}]({other})", output)
        self.assertNotIn(URL, output)
        self.assertEqual(self.counts(output)["sourcesLinked"], 1)
        output = self.finish(f"[{CITE}]({other}).")
        self.assertEqual(self.counts(output)["sourcesLinked"], 1)

    def test_disclose_www_host_without_autolinking(self):
        line = self.settings(excludedSources=["www.archive.example"])
        result = self.finish("Limits. The settings excluded `www.archive.example`.\n\nProduction details: Sample.")
        self.assertIn(f"`{line}`", result)
        self.assertEqual(self.cli("recount", self.memo).stdout, result)

    def test_link_repair_preserves_other_links(self):
        self.settings(excludedSources=["other.example"])
        before = self.run / "before.md"
        before.write_bytes(f"[Copy](https://other.example/rule) and [{CITE}]({URL}).".encode("utf-8"))
        self.memo.write_bytes(f"Copy and {CITE}.".encode("utf-8"))
        self.assertIn("hides a rendered link", self.cli("finish", before, self.memo).stderr)
        self.memo.write_bytes(f"Copy and [{CITE}]({URL}).".encode("utf-8"))
        p = self.cli("finish", before, self.memo)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(URL, p.stdout)

    def test_receipt_binds_notes_without_quoting_them(self):
        line = self.settings(houseNotes="Prefer short sentences.")
        original = self.finish(CITE + ".\n\nProduction details: Sample.")
        self.assertIn(line, original)
        receipt, = (self.run / "link-checks").glob("*.json")
        self.assertNotIn(b"Prefer short sentences.", receipt.read_bytes())
        self.assertEqual(line, self.settings(houseNotes="Prefer long sentences."))
        self.assertNotEqual(self.cli("check", self.memo).returncode, 0)

    @unittest.skipUnless(shutil.which("node"), "Node needed to exercise the legacy writer")
    def test_legacy_writer_directs_settings_runs_to_python(self):
        self.settings(excludedSources=["archive.example"])
        self.memo.write_bytes(CITE.encode("utf-8"))
        p = subprocess.run(["node", str(HERE / "memo_links.mjs"), "finish", self.run, self.memo, self.memo],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("memo_links.py", p.stderr)
        self.assertFalse(p.stdout)

    def test_default_settings_do_not_change_finish(self):
        draft = CITE + ".\n\nProduction details: Sample."
        original = self.finish(draft)
        self.assertEqual(self.settings(), "")
        self.assertEqual(original, self.finish(draft))

    def test_edit_and_recount(self):
        original = self.finish(CITE + " governs.\n\nSee https://unheld.example/quay--don't rely on it.")
        self.assertIn("--don't rely on it.", original)
        self.assertEqual(self.counts(original)["sourcesLinked"], 1)
        for i in (1, 2):
            self.memo.write_text(self.memo.read_text(encoding='utf-8').replace("governs.", f"governs. Added {i}.", 1)
                                 + ("\n## Later section\n\n    Literal text.\n" if i == 1 else ""), encoding="utf-8")
            recount = self.cli("recount", self.memo, "--edited")
            self.assertEqual(recount.returncode, 0, recount.stderr)
            self.assertIn("\n    Literal text.", recount.stdout)
            self.assertIn("Added 1.", recount.stdout)
            self.memo.write_text(recount.stdout, encoding="utf-8")
            self.assertEqual(self.cli("check", self.memo).returncode, 0)
        saved = self.memo.read_text(encoding="utf-8")
        self.memo.write_text(saved.replace("Link check reference:", "My own line.\n\nLink check reference:"), encoding="utf-8")
        self.assertNotEqual(self.cli("recount", self.memo, "--edited").returncode, 0)
        self.assertIn("My own line.", self.memo.read_text(encoding="utf-8"))
        self.memo.write_text(saved, encoding="utf-8")
        (self.run / "manifest.json").write_text('{"run_id":"another-run"}', encoding="utf-8")
        self.assertNotEqual(self.cli("recount", self.memo, "--edited").returncode, 0)

    def test_fragment_and_visibility_guard(self):
        before = self.run / "before.md"
        text = "See [Alder v. Quay][q].\n\n[q]: "+URL+"\n"
        before.write_text(text, encoding="utf-8")
        for proposed in (text.replace("page=5", "page=22"), text.replace("pdf#", "pdf/#"),
                         text.replace("\n\n", "\n"), text.replace("[q]:", "    [q]:"),
                         text.replace("[Alder v. Quay][q]", "\x60[Alder v. Quay][q]\x60")):
            self.memo.write_text(proposed, encoding="utf-8")
            self.assertNotEqual(self.cli("finish", before, self.memo).returncode, 0)

    def test_edit_preserves_anchor_words_and_ledger_owns_addresses(self):
        before = self.run / "before.md"
        text = f'<a href="{URL}">Alder</a> governs.\n'
        before.write_text(text, encoding="utf-8")
        self.memo.write_text(text.replace("Alder", "Birch"), encoding="utf-8")
        self.assertNotEqual(self.cli("finish", before, self.memo).returncode, 0)
        wrong = "https://draft.example/quay"
        final = self.finish(f"[Alder v. Quay]({wrong}), 411 F.3d 40 (2005).")
        self.assertEqual(self.counts(final)["sourcesLinked"], 0)
        self.assertEqual(self.counts(final)["linksRemoved"], 1)

    def test_linked_notes_follow_sentences_and_code_markers_are_literal(self):
        before = self.run / "before.md"
        body = "Small boats use the inlet.[^a] Judges read the statute.[^b]"
        notes = f"\n\n[^a]: [Alder v. Quay]({URL}).\n[^b]: [The record]({URL}).\n"
        before.write_text(body + notes, encoding="utf-8")
        cases = ((body.replace("[^a]", ""), False), (body + "[^a]", False),
                 ("Small boats use the inlet.[^b] Judges read the statute.[^a]", False),
                 ("Judges read the statute.[^b] Small boats use the inlet.[^a]", True),
                 (body + "\n\n> `[^a]`\n\n- `[^b]`", True))
        for candidate, allowed in cases:
            with self.subTest(candidate=candidate):
                self.memo.write_text(candidate + notes, encoding="utf-8")
                changed = self.cli("finish", before, self.memo)
                self.assertEqual(changed.returncode == 0, allowed, changed.stderr)

    def test_pin_edit_keeps_reporter_identity(self):
        before = self.run / "before.md"
        text = f"Alder v. Quay, [411 F.3d 40, 52]({URL}) (2005)."
        before.write_text(text, encoding="utf-8")
        for change, allowed in (("411 F.3d 40, 55", True), ("411 F.3d 41, 52", False),
                                ("412 F.3d 40, 52", False), ("411 F.4th 40, 52", False)):
            self.memo.write_text(text.replace("411 F.3d 40, 52", change), encoding="utf-8")
            self.assertEqual(self.cli("finish", before, self.memo).returncode == 0, allowed)

    def test_numeric_origins_keep_the_full_path_and_fragment(self):
        self.ledger.write_text(json.dumps({"citation": CITE, "location": "http://127.0.0.1/read#5"}), encoding="utf-8")
        for dest, linked in (("http://0177.1:80/read#5", 1), ("http://127.1/read#6", 0),
                             ("http://other.1/read#5", 0)):
            memo = self.finish(f"[{CITE}]({dest}).")
            self.assertEqual(self.counts(memo)["sourcesLinked"], linked)

    def test_recount_validates_row_even_with_the_saved_block(self):
        self.ledger.write_text("\n".join(map(json.dumps, [
            {"citation": CITE}, {"citation": "Harbor Report", "location": URL}])), encoding="utf-8")
        final = self.finish(CITE + " governs. See https://unheld.example/letter.")
        ref = final.split("Link check reference: ")[-1].split(".")[0]
        path = self.run / "link-checks" / (ref + ".json")
        issued = json.loads(path.read_text(encoding="utf-8"))
        for old, new in ((CITE, "A different source"), ("https://unheld.example/letter", URL)):
            with self.subTest(old=old):
                block = issued["block"].replace(old, new)
                self.assertNotEqual(block, issued["block"])
                path.write_text(json.dumps(dict(issued, block=block)), encoding="utf-8")
                self.memo.write_text(final.replace(issued["block"], block), encoding="utf-8")
                proc = self.cli("recount", self.memo, "--edited")
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("row does not belong", proc.stderr)

    def test_author_date_and_format(self):
        self.ledger.write_text(json.dumps({"citation": "Lena Arbor, *The Law of Tides* (2001)", "url": URL}), encoding="utf-8")
        for author, date, expected in (("L. Arbor", "paperback ed. 2001", 1), ("M. Arbor", "2001", 0),
                                       ("Lena Vale", "2001", 0)):
            text = self.finish(f"{author}, [*The Law of Tides*]({URL}) ({date}).")
            self.assertEqual(self.counts(text)["sourcesLinked"], expected)

    def test_book_year_must_belong_to_the_citation(self):
        title = "Soundings at the Quay"
        works = [{"citation": f"Mira Reed, *{title}* ({year})", "location": URL+str(year)} for year in (1992, 2003)]
        self.ledger.write_text("\n".join(map(json.dumps,works)), encoding="utf-8")
        for tail in (" (reviewing harbor records from 1992).", " remained influential in 1992."):
            final = self.finish(f"[*{title}*]({works[0]['location']})"+tail)
            self.assertEqual(self.counts(final)["sourcesLinked"], 0)

    def test_all_address_boundaries(self):
        # The same 5.2t input table used by Find a Cite; compare the rendered body.
        refs = [(r[0], r[1]) for r in DASH_ROWS + MARK_ROWS]
        from memo_authorities import Authorities
        from memo_link_check import check_memo
        rendered = [check_memo("See "+s, Authorities([]), "run")["memo"].split("\n\n")[0] for s, _ in refs]
        removed = "[address removed: not from this run's sources]"
        expected = ["See " + left.replace("X", removed).replace("][", chr(92) + "][") for _, left in refs]
        self.assertEqual(rendered, expected)

    def test_conflicting_year_and_caption(self):
        for label, tail in (("Alder v. Quay", ", 411 F.3d 40 (2006), discussing 2005."),
                            ("Alder v. Moss", ", 411 F.3d 40 (2005)."),
                            ("Alder v. Quay", ", 419 F.3d at 83 (2005).")):
            text = self.finish(f"[{label}]({URL}){tail}")
            self.assertEqual(self.counts(text)["sourcesLinked"], 0)

    def test_escaped_receipt_rows_and_legacy_retry(self):
        from memo_receipt import compact_json

        citation = CITE + " (correspondence of harbor@archive.example)"
        self.ledger.write_text(json.dumps({"citation": citation}), encoding="utf-8")
        before = self.run / "before.md"
        before.write_text(citation + ". Write to x@evil.example or see https://absent.example/rule.", encoding="utf-8")
        completed = self.cli("finish", before, before)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.memo.write_text(completed.stdout, encoding="utf-8")
        path, = (self.run / "link-checks").glob("*.json")
        issued = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn(r"harbor\@archive.example", issued["block"])
        self.assertIn(r"x\@evil.example", issued["block"])
        self.assertIn(issued["block"], completed.stdout)

        old = dict(issued, block=issued["block"].replace(r"\@", "@"))
        path.write_text(compact_json(old), encoding="utf-8")
        self.assertNotEqual(self.cli("check", self.memo).returncode, 0)
        self.assertEqual(self.cli("finish", before, before).stdout, completed.stdout)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), issued)
        self.assertEqual(self.cli("check", self.memo).returncode, 0)
        self.assertEqual(self.cli("recount", self.memo, "--edited").returncode, 0)
        path.write_text(compact_json(dict(old, originalRemovals=99)), encoding="utf-8")
        self.assertNotEqual(self.cli("finish", before, before).returncode, 0)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["originalRemovals"], 99)

    def test_malformed_address_evidence_and_ambiguous_block(self):
        self.memo.write_text(f"[{CITE}]({URL}).", encoding='utf-8')
        self.ledger.write_text(json.dumps({"citation": CITE, "urls": URL}), encoding="utf-8")
        self.assertNotEqual(self.cli("finish", self.memo, self.memo).returncode, 0)
        self.ledger.write_text(json.dumps({"citation": CITE, "urls": [URL]}), encoding="utf-8")
        self.memo.write_text("Link check reference: " + "a"*64 + ".\n", encoding="utf-8")
        self.assertNotEqual(self.cli("finish", self.memo, self.memo).returncode, 0)
        self.assertFalse(list((self.run / "link-checks").glob("*.json")))

    def test_long_paragraph_with_unclosed_destinations(self):
        text = "[order](" * 10000
        self.memo.write_text(text + "\n\nA ruling followed.\n", encoding="utf-8")
        proc = subprocess.run([sys.executable, str(HERE / "memo_links.py"), "finish",
                               self.run, self.memo, self.memo], capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.count(r"[order\]("), 10000)
        self.assertIn("A ruling followed.", proc.stdout)

    @unittest.skipUnless(shutil.which("pandoc"), "Pandoc needed for Word export")
    def test_word_links_and_nested_code(self):
        word = self.run / "memo.docx"
        text = self.finish(f"[Alder v. Quay][q], 411 F.3d 40 (2005).\n\n[q]: {URL}\n\n"
                           f"> ~~~\n> [code]({URL})\n> ~~~\n\n- An item\n\n      [indented]({URL})\n\n"
                           f'<a href="{URL}">anchor</a>\n\n![diagram]({URL})\n\n~~~\nfirst  \n\n    ~~~\nlast\t \n~~~')
        subprocess.run(["pandoc", "--from=gfm", "--preserve-tabs", "--lua-filter", str(HERE / "word_links.lua"), "-t", "docx", "-o", str(word)],
                       input=text, text=True, encoding="utf-8", capture_output=True, check=True)
        with ZipFile(word) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
            rels = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        links = ["".join(node.itertext()) for node in root.iter(ns+"hyperlink")]
        self.assertEqual(links, ["Alder v. Quay"])
        self.assertIn(URL, [r.get("Target") for r in rels])
        code = next(p for p in root.iter(ns+"p") if "first  " in "".join(p.itertext()))
        self.assertIn("    ~~~", "".join(code.itertext()))
        self.assertGreaterEqual(len(list(code.iter(ns+"br"))), 3)
        self.assertTrue(list(code.iter(ns+"tab")) or "\t" in "".join(code.itertext()))
        for words in ("[code]", "[indented]"):
            self.assertIn(words, "".join(root.itertext()))


if __name__ == "__main__":
    use_utf8()
    unittest.main()

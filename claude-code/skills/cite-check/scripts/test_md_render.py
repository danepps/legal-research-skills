#!/usr/bin/env python3
"""md_render.py against Pandoc (seventh review, 2026-12-12).

The cite-check scripts read a Markdown draft as a reader sees it through one shared function,
md_render.render_inline. Each fixture below is rendered by Pandoc (`-f markdown-smart -t html`,
tags then stripped and entities decoded) and by render_inline; the two must give the same
words. Without pandoc the comparison is skipped and only the fixed expectations run.
"""
import html
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import md_render  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


FIXTURES = [
    ("italic supra", "Arbor, *supra* note 2.", "Arbor, supra note 2."),
    ("underscore supra", "Arbor, _supra_ note 2.", "Arbor, supra note 2."),
    ("italic name", "*Arbor*, supra note 2.", "Arbor, supra note 2."),
    ("strong name", "**Arbor**, supra note 2.", "Arbor, supra note 2."),
    ("strong italic", "***Arbor***, supra note 2.", "Arbor, supra note 2."),
    ("link with balanced parentheses", "[Arbor](https://court.example/A_(B)), supra note 3.", "Arbor, supra note 3."),
    ("link with a title", "[Arbor](https://court.example/a \"Arbor\"), supra note 3.", "Arbor, supra note 3."),
    ("link in angle brackets", "[Arbor](<https://court.example/a b>), supra note 3.", "Arbor, supra note 3."),
    ("emphasis inside a link", "[*Arbor*](https://court.example/a), supra note 3.", "Arbor, supra note 3."),
    ("autolink", "See <https://court.example/a>.", "See https://court.example/a."),
    ("entity", "Arbor, supra note&nbsp;3 &amp; more.", "Arbor, supra note 3 & more."),
    ("html tag", "<span class=\"x\">Arbor</span>, supra note 3.", "Arbor, supra note 3."),
    ("html comment", "Arbor<!-- a note to self -->, supra note 3.", "Arbor, supra note 3."),
    ("code span keeps its contents", "Use `*Arbor*` here.", "Use *Arbor* here."),
    ("escaped asterisks", "A \\*literal\\* star.", "A *literal* star."),
    ("intraword underscore", "the snake_case_word stays", "the snake_case_word stays"),
    ("lone asterisk", "a * b", "a * b"),
    ("strikeout", "~~Birch~~ Arbor, supra note 3.", "Birch Arbor, supra note 3."),
    ("reference link", "[Arbor][a], supra note 3.\n\n[a]: https://court.example/a", "Arbor, supra note 3."),
    ("intraword emphasis", "un*frigging*believable", "unfriggingbelievable"),
    ("Id. in italics", "*Id.* at 5.", "Id. at 5."),
]


def pandoc_words(src):
    out = subprocess.run(["pandoc", "-f", "markdown-smart", "-t", "html", "--wrap=none"], input=src,
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    out = re.sub(r"<[^>]+>", "", out)
    return re.sub(r"\s+", " ", html.unescape(out)).strip()


def ours(src):
    return re.sub(r"\s+", " ", md_render.render_document(src)).strip()


print("render_inline: fixed expectations")
for name, src, want in FIXTURES:
    got = ours(src)
    check(got == re.sub(r"\s+", " ", want).strip(), "%s: %r -> %r" % (name, src, got))

if shutil.which("pandoc"):
    print("render_inline agrees with Pandoc")
    for name, src, _ in FIXTURES:
        p, o = pandoc_words(src), ours(src)
        check(p == o, "%s: pandoc %r, ours %r" % (name, p, o))
else:
    print("  (pandoc not found: the comparison with Pandoc was skipped)")

print("render_document")
doc = "Text.[^1]\n\n[^1]: [Arbor](https://court.example/A_(B)), *supra* n. 3.\n\n[a]: https://x.example\n"
got = ours(doc)
check(got == "Text. Arbor, supra n. 3.", "markers, definition labels and reference definitions show nothing (%r)" % got)

print("scaling: one pass per pattern")
import time  # noqa: E402
times = []
for n in (2000, 4000, 8000):
    s = ("[Arbor](https://c.example/A_(B)) *x* _y_ `z` &amp; " * n) + "(" * n + "[" * n + "*" * n
    t = time.perf_counter()
    md_render.render_document(s)
    times.append(time.perf_counter() - t)
check(times[2] < max(0.05, times[0]) * 10, "four times the text takes under ten times as long (linear, not quadratic) (%s)" % ["%.3f" % x for x in times])

print("%d failure(s)" % fails if fails else "all passed")
sys.exit(1 if fails else 0)

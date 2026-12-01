#!/usr/bin/env python3
"""Parse the book's exercises from a PDF page, whatever numbering style it uses.

The extractor that built the app only recognised questions numbered like '1-Text'.
The book also prints '10 -Text', '10- Text', '13.' and '13)'. Every question in
those shapes was silently dropped, which is how page 9 lost seven of its 27 items.

This module returns, per page, the numbered items with the option lines that follow
them, so a page can be compared against the app instead of trusted.

Usage: python3 page_parser.py 9 108 116      (prints a parse for each page)
"""

import re
import subprocess
import sys

PDF = "/home/houssam/deutschly-source/source_textbook.pdf"

# Question starters: 10-Ich, 10 -Ich, 10- Ich, 10. Ich, 10) Ich
# The book also numbers with an en dash or em dash: "7 –  Ein gutes neues Jahr".
QNUM = re.compile(r"^\s*(\d{1,2})\s*[-\u2013\u2014.)]\s*(\S.*)$")
# Option runs on one line: 'a-für   b-durch   c-bei   d-an'
# The book also prints an en dash or em dash as the separator: 'b– Mechaniker'.
OPT_INLINE = re.compile(r"(?<![A-Za-zÄÖÜäöüß])([a-dA-D])\s*[-\u2013\u2014.)]\s*")
# Some pages bracket their labels ('a(mit der Familie'), but a lone bracket letter is
# usually a page number or an Arabic fragment, so it is only trusted when it fires at
# least twice on the same line.
OPT_BRACKET = re.compile(r"(?<![A-Za-zÄÖÜäöüß])([a-dA-D])\s*\(\s*")
# A bare numbered instruction line, e.g. '2-Wählen Sie...' that is not a question.
INSTRUCTION = re.compile(r"^\s*W(ä|ae)hl|^\s*Lies|^\s*Schreib|^\s*Erg(ä|ae)nz|^\s*Bilde|^\s*Was passt", re.I)


def page_text(page):
    return subprocess.run(
        ["pdftotext", "-layout", "-f", str(page), "-l", str(page), PDF, "-"],
        capture_output=True, text=True, timeout=120).stdout or ""


def split_options(line):
    """Split 'a-für   b-durch   c-bei   d-an' into {a: für, b: durch, ...}."""
    marks = list(OPT_INLINE.finditer(line))
    if len(marks) < 2:
        bracketed = list(OPT_BRACKET.finditer(line))
        if len(bracketed) >= 2:
            marks = bracketed
    if not marks:
        return {}
    out = {}
    for i, m in enumerate(marks):
        start = m.end()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(line)
        text = line[start:end].strip(" .\t")
        label = m.group(1).lower()
        if not text:
            continue
        if label in out:
            # The book sometimes prints the same label twice, e.g. 'c-wirst  c-werden'.
            # Keep the text by moving it to the next unused label.
            for spare in "abcd":
                if spare not in out:
                    label = spare
                    break
            else:
                continue
        out[label] = text
    return out


def parse_page(page):
    """Return a list of items: {num, text, options:{}, raw_option_lines:[]}"""
    lines = page_text(page).splitlines()
    items = []
    current = None
    for line in lines:
        if not line.strip():
            continue
        m = QNUM.match(line)
        # A numbered line only starts a question if it carries real sentence text.
        if m and len(m.group(2).strip()) > 12 and not INSTRUCTION.match(m.group(2)):
            current = {"num": int(m.group(1)), "text": m.group(2).strip(), "options": {}, "raw": []}
            items.append(current)
            continue
        if current is not None:
            opts = split_options(line)
            if opts:
                current["options"].update(opts)
                current["raw"].append(line.rstrip())
            elif not current["options"]:
                # Continuation of the question sentence before any option appears.
                current["text"] += " " + line.strip()
    return items


def report(page):
    items = parse_page(page)
    print(f"===== page {page}: {len(items)} numbered item(s) =====")
    for it in items:
        opts = it["options"]
        shape = "".join(sorted(opts)) if opts else "NO OPTIONS FOUND"
        print(f"  {it['num']:>2}. [{shape}] {it['text'][:74]}")
        for lab in sorted(opts):
            print(f"        {lab}) {opts[lab][:60]}")
    return items


if __name__ == "__main__":
    pages = [int(a) for a in sys.argv[1:]] or [9]
    for p in pages:
        print()
        report(p)

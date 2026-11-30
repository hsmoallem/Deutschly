#!/usr/bin/env python3
"""Check the app's stored answer options against the options the book prints.

Anchors on each question's own text inside the page, then reads the A/B/C/D
options that follow it, so the result does not depend on how the book numbers
its questions. The book prints two options per line, so a line based split must
scan every following line until the next question begins.

Usage:
  realign_options.py                 report only
  realign_options.py --apply         write the book's option text into the app
  realign_options.py --page 108      restrict to one book page
  realign_options.py --show 20       how many mismatches to print
"""

import re
import sqlite3
import subprocess
import sys
import unicodedata

PDF = "/home/houssam/deutschly-source/source_textbook.pdf"
DB = "/var/www/deutschly/code/prisma/dev.db"

GLYPHS = {"ű": "ü", "ӧ": "ö", "ӑ": "ä", "β": "ß", "ẞ": "ß"}
OPT = re.compile(r"(?<![A-Za-zÄÖÜäöüß])([A-D])\s*[).\-]\s*(.+?)(?=\s+[A-D]\s*[).\-]\s|$)")


def norm(s):
    s = s or ""
    for bad, good in GLYPHS.items():
        s = s.replace(bad, good)
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s)
    return re.sub(r"[^a-z0-9]", "", s.lower())


def page_lines(page):
    out = subprocess.run(
        ["pdftotext", "-layout", "-f", str(page), "-l", str(page), PDF, "-"],
        capture_output=True, text=True, check=True,
    )
    return [ln for ln in out.stdout.split("\n")]


def options_after(lines, start, stop_norms):
    """Collect A/B/C/D options on the lines following `start`."""
    opts = {}
    for ln in lines[start:start + 6]:
        n = norm(ln)
        if any(s and s in n for s in stop_norms):
            break
        for label, raw in OPT.findall(ln):
            key = label.lower()
            text = " ".join(raw.split())
            if text and key not in opts:
                opts[key] = text
    return opts


def main():
    apply = "--apply" in sys.argv
    only_page = int(sys.argv[sys.argv.index("--page") + 1]) if "--page" in sys.argv else None
    show = int(sys.argv[sys.argv.index("--show") + 1]) if "--show" in sys.argv else 10

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    pages = [only_page] if only_page else [
        r[0] for r in cur.execute(
            "SELECT DISTINCT pdfPageRef FROM Question WHERE pdfPageRef IS NOT NULL ORDER BY pdfPageRef")
    ]

    examined = matched = 0
    mismatched_q = mismatched_opt = unparsed = 0
    report = []
    line_cache = {}

    for page in pages:
        lines = line_cache.setdefault(page, page_lines(page))
        line_norms = [norm(ln) for ln in lines]
        qs = list(cur.execute(
            "SELECT id, questionNumber, questionText, correctChoiceLabel FROM Question "
            "WHERE pdfPageRef=? ORDER BY questionNumber, sequenceOrder", (page,)))

        # Every question's normalised text on this page, used as stop markers.
        stops = [norm(q[2])[:45] for q in qs if q[2] and len(norm(q[2])) > 12]

        for qid, qnum, qtext, key in qs:
            examined += 1
            target = norm(qtext or "")[:45]
            if not target:
                continue
            hit = next((i for i, ln in enumerate(line_norms) if target in ln), None)
            if hit is None:
                unparsed += 1
                continue

            others = [s for s in stops if s != target]
            book = options_after(lines, hit + 1, others)
            if not book:
                unparsed += 1
                continue

            stored = {r[0].lower(): " ".join((r[1] or "").split()) for r in cur.execute(
                "SELECT choiceLabel, choiceText FROM Choice WHERE questionId=?", (qid,))}

            diffs = []
            for label in sorted(set(book) | set(stored)):
                if norm(book.get(label)) != norm(stored.get(label)):
                    diffs.append((label, book.get(label), stored.get(label)))

            if not diffs:
                matched += 1
                continue

            mismatched_q += 1
            mismatched_opt += len(diffs)
            report.append((page, qnum, qtext, key, book, stored, diffs))
            if apply:
                for label, book_text, _ in diffs:
                    if book_text is None:
                        cur.execute("DELETE FROM Choice WHERE questionId=? AND choiceLabel=?",
                                    (qid, label))
                    elif label in stored:
                        cur.execute("UPDATE Choice SET choiceText=? WHERE questionId=? AND choiceLabel=?",
                                    (book_text, qid, label))
                    else:
                        cur.execute(
                            "INSERT INTO Choice (id,questionId,choiceLabel,choiceText) VALUES (?,?,?,?)",
                            (f"{qid}-{label}", qid, label, book_text))

    print(f"questions examined                : {examined}")
    print(f"options match the book exactly    : {matched}")
    print(f"questions with mismatched options : {mismatched_q}")
    print(f"individual option mismatches      : {mismatched_opt}")
    print(f"question text not found on page   : {unparsed}")
    print()

    for page, qnum, qtext, key, book, stored, diffs in report[:show]:
        print(f"  p{page} Q{qnum}  {qtext[:64]}   (stored key={key})")
        for label, b, s in diffs:
            print(f"     {label}) book: {(b or '(none)')[:64]}")
            print(f"        app : {(s or '(none)')[:64]}")
        print()

    if apply:
        conn.commit()
        print("changes written to the database")
    conn.close()


if __name__ == "__main__":
    main()

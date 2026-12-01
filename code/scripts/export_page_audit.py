#!/usr/bin/env python3
"""Write one file per book page holding the PDF text and the app's data for it.

Purpose: let a reviewer compare a single book page against what the app stored for
that page, without holding the whole book in memory or in a chat context.

Output: <outdir>/page_NNN.txt for every page, each containing
  - the book's own text for that page (pdftotext -layout)
  - every exercise on that page, its questions, choices and current answer key
  - vocabulary rows attributed to that page
  - the grammar text of the lesson that page belongs to

Usage: export_page_audit.py [--from N] [--to N] [--out DIR]
"""

import argparse
import os
import sqlite3
import subprocess

DB = "/var/www/deutschly/code/prisma/dev.db"
PDF = "/home/houssam/deutschly-source/source_textbook.pdf"
DEFAULT_OUT = "/home/houssam/.hermes/cache/scratch/audit/pages"


def page_text(pdf, page):
    out = subprocess.run(
        ["pdftotext", "-layout", "-f", str(page), "-l", str(page), pdf, "-"],
        capture_output=True, text=True, timeout=120)
    text = out.stdout or ""
    lines = [ln.rstrip() for ln in text.splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", type=int, default=1)
    ap.add_argument("--to", dest="end", type=int, default=152)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    lessons = {}
    for lid, num, title, start, end, grammar in cur.execute(
            "SELECT id, lessonNumber, title, pdfStartPage, pdfEndPage, grammarContent FROM Lesson"):
        lessons[lid] = dict(num=num, title=title, start=start, end=end, grammar=grammar)

    written = 0
    for page in range(args.start, args.end + 1):
        chunks = []

        book = page_text(PDF, page)
        chunks.append(f"BOOK PAGE {page} (verbatim text extracted from the PDF)")
        chunks.append("=" * 78)
        chunks.append(book if book.strip() else "(no extractable text on this page, it is probably an image)")
        chunks.append("")

        # Which lesson does this page belong to?
        lesson_here = None
        for lid, info in lessons.items():
            if info["start"] and info["end"] and info["start"] <= page <= info["end"]:
                lesson_here = (lid, info)
                break
        if lesson_here:
            chunks.append(f"LESSON: {lesson_here[1]['title']} (Lektion {lesson_here[1]['num']}), "
                          f"book pages {lesson_here[1]['start']} to {lesson_here[1]['end']}")
            chunks.append("")

        exercises = list(cur.execute(
            "SELECT id, exerciseType, title, instructions, pdfPageRef FROM Exercise WHERE pdfPageRef=? "
            "ORDER BY sequenceOrder", (page,)))
        chunks.append(f"APP DATA FOR THIS PAGE: {len(exercises)} exercise(s)")
        chunks.append("=" * 78)

        for ex_id, etype, etitle, einstr, _pr in exercises:
            chunks.append(f"EXERCISE [{etype}] {etitle!r}")
            if einstr:
                chunks.append(f"  instructions: {einstr}")
            qs = list(cur.execute(
                "SELECT id, questionNumber, questionText, correctChoiceLabel FROM Question "
                "WHERE exerciseId=? ORDER BY questionNumber", (ex_id,)))
            chunks.append(f"  {len(qs)} question(s) stored")
            for qid, qnum, qtext, key in qs:
                chunks.append(f"  Q{qnum}   [current key: {key}]")
                chunks.append(f"    text: {qtext}")
                for label, ctext in cur.execute(
                        "SELECT choiceLabel, choiceText FROM Choice WHERE questionId=? "
                        "ORDER BY choiceLabel", (qid,)):
                    mark = "  <-- key" if (label or "").lower() == (key or "").lower() else ""
                    chunks.append(f"      {label}) {ctext}{mark}")
            chunks.append("")

        vocab = list(cur.execute(
            "SELECT germanWord, article, pluralForm, meaningAr, wordType FROM VocabularyItem "
            "WHERE pdfPageRef=? ORDER BY germanWord", (page,)))
        if vocab:
            chunks.append(f"VOCABULARY STORED FOR THIS PAGE: {len(vocab)} row(s)")
            chunks.append("=" * 78)
            for w, art, pl, ar, wt in vocab:
                chunks.append(f"  {w}   [art={art}] [plural={pl}] [type={wt}] [ar={ar}]")
            chunks.append("")

        path = os.path.join(args.out, f"page_{page:03d}.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(chunks))
        written += 1

    # A reference the reviewer can consult for grammar, one file per lesson.
    gdir = os.path.join(args.out, "grammar")
    os.makedirs(gdir, exist_ok=True)
    for lid, info in lessons.items():
        if not info["grammar"]:
            continue
        with open(os.path.join(gdir, f"lesson_{info['num']}.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"STORED GRAMMAR for {info['title']} (Lektion {info['num']}, "
                     f"book pages {info['start']} to {info['end']})\n")
            fh.write("=" * 78 + "\n")
            fh.write(info["grammar"])

    print(f"  wrote {written} page files to {args.out}")
    print(f"  wrote grammar files to {gdir}")
    conn.close()


if __name__ == "__main__":
    main()

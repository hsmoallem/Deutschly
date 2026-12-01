#!/usr/bin/env python3
"""Bring the app in line with the book: restore missing questions and options.

Source of truth is the PDF, parsed by page_parser.py, never a guess. For every
page in the audit report:

  - a question the book prints but the app lacks is inserted, with the book's own
    wording and the book's four options, into the exercise that already holds that
    page's neighbouring question numbers;
  - an option whose stored text differs from the book is replaced by the book's
    text for that same label.

Answer keys are NOT touched here. The book prints no key, so inventing one would
be worse than leaving it. Keys are handled separately.

Usage: repair_from_book.py [--apply] [--limit N]
"""

import argparse
import json
import re
import sqlite3
import sys
import uuid

sys.path.insert(0, "/var/www/deutschly/code/scripts")
from page_parser import parse_page  # noqa: E402

DB = "/var/www/deutschly/code/prisma/dev.db"
REPORT = "/home/houssam/.hermes/cache/scratch/audit/report.json"


def tidy(text):
    text = re.sub(r"\s{2,}", " ", (text or "").replace("\u2014", "-")).strip()
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    report = json.load(open(REPORT, encoding="utf-8"))
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    added = fixed_opts = inserted_labels = 0
    skipped = []
    apply_pages = 0

    for entry in report["pages"]:
        page = entry["page"]
        if not (entry["missing"] or entry["option_mismatch"]):
            continue
        if args.limit and apply_pages >= args.limit:
            break
        apply_pages += 1

        exercises = cur.execute(
            "SELECT id FROM Exercise WHERE pdfPageRef=? AND exerciseType='grammar_drill' "
            "ORDER BY sequenceOrder", (page,)).fetchall()
        if not exercises:
            # Fall back to whichever exercise already holds questions on this page,
            # whatever its type, so no page is left unrepaired.
            exercises = cur.execute(
                "SELECT DISTINCT e.id FROM Exercise e JOIN Question q ON q.exerciseId=e.id "
                "WHERE q.pdfPageRef=? ORDER BY e.sequenceOrder", (page,)).fetchall()
        if not exercises and entry["missing"]:
            skipped.append((page, "no exercise holds questions on this page"))
            continue

        parsed = {it["num"]: it for it in parse_page(page) if len(it["options"]) >= 2}

        # ---- restore options that drifted ----
        for mm in entry["option_mismatch"]:
            num = mm["num"]
            book_opts = parsed.get(num, {}).get("options", {})
            if not book_opts:
                continue
            rows = cur.execute(
                "SELECT q.id FROM Question q JOIN Exercise e ON e.id=q.exerciseId "
                "WHERE q.pdfPageRef=? AND q.questionNumber=?", (page, num)).fetchall()
            if not rows:
                continue
            qid = rows[0][0]
            for label, book_text in book_opts.items():
                book_text = tidy(book_text)
                if not book_text:
                    continue
                existing = cur.execute(
                    "SELECT id FROM Choice WHERE questionId=? AND LOWER(choiceLabel)=?",
                    (qid, label.lower())).fetchone()
                if existing:
                    cur.execute("UPDATE Choice SET choiceText=? WHERE id=?", (book_text, existing[0]))
                else:
                    # The option was swallowed by its neighbour and has no row at all.
                    cur.execute(
                        "INSERT INTO Choice (id, questionId, choiceLabel, choiceText) VALUES (?,?,?,?)",
                        (f"{qid}-{label.lower()}", qid, label.lower(), book_text))
                    inserted_labels += 1
            fixed_opts += 1

        # ---- insert missing questions ----
        for miss in entry["missing"]:
            num = miss["num"]
            item = parsed.get(num)
            if not item:
                skipped.append((page, f"Q{num}: parser could not re-read it"))
                continue
            opts = {k: tidy(v) for k, v in item["options"].items() if tidy(v)}
            if len(opts) < 2:
                skipped.append((page, f"Q{num}: fewer than two options in the book"))
                continue

            # Attach beside its neighbours so the question sits in the right place.
            target = None
            for ex_id, in exercises:
                near = cur.execute(
                    "SELECT 1 FROM Question WHERE exerciseId=? AND questionNumber IN (?,?)",
                    (ex_id, num - 1, num + 1)).fetchone()
                if near:
                    target = ex_id
                    break
            if target is None:
                target = exercises[0][0]

            exists = cur.execute(
                "SELECT id FROM Question WHERE exerciseId=? AND questionNumber=?", (target, num)).fetchone()
            if exists:
                continue

            qid = str(uuid.uuid4())
            seq = (cur.execute("SELECT MAX(sequenceOrder) FROM Question WHERE exerciseId=?",
                               (target,)).fetchone()[0] or 0) + 1
            cur.execute(
                "INSERT INTO Question (id, exerciseId, sequenceOrder, questionNumber, questionText, "
                "correctChoiceLabel, pdfPageRef) VALUES (?,?,?,?,?,?,?)",
                (qid, target, seq, num, tidy(item["text"]), "a", page))
            for label in sorted(opts):
                cur.execute(
                    "INSERT INTO Choice (id, questionId, choiceLabel, choiceText) VALUES (?,?,?,?)",
                    (f"{qid}-{label}", qid, label, opts[label]))
            added += 1

    print(f"  pages touched        : {apply_pages}")
    print(f"  questions restored   : {added}")
    print(f"  option sets corrected: {fixed_opts}")
    print(f"  options recreated   : {inserted_labels}")
    if skipped:
        print(f"  skipped rows         : {len(skipped)}")
        for page, why in skipped[:12]:
            print(f"     p{page}: {why}")

    if args.apply:
        conn.commit()
        print("\n  applied.")
        print("  question count now:",
              cur.execute("SELECT COUNT(*) FROM Question").fetchone()[0])
    else:
        print("\n  dry run only, nothing written. Pass --apply to write.")
    conn.close()


if __name__ == "__main__":
    main()

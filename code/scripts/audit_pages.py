#!/usr/bin/env python3
"""Compare every book page against what the app stored for it, and write a report.

A numbered line counts as a question when at least two options follow it. That
separates real drills from the book's numbered expression lists, which have no
options and are not questions.

Reports, per page: questions the book prints, questions the app holds, which ones
are missing or extra, option sets that differ, and questions whose text differs.

Usage: audit_pages.py [--from N] [--to N] [--json PATH]
"""

import argparse
import difflib
import json
import re
import sqlite3
import sys

sys.path.insert(0, "/var/www/deutschly/code/scripts")
from page_parser import parse_page  # noqa: E402

DB = "/var/www/deutschly/code/prisma/dev.db"


def norm(s):
    s = (s or "").lower()
    s = re.sub(r"[^a-zäöüß0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", type=int, default=1)
    ap.add_argument("--to", dest="end", type=int, default=152)
    ap.add_argument("--json", default="/home/houssam/.hermes/cache/scratch/audit/report.json")
    args = ap.parse_args()

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    report = []
    totals = {"pages_with_questions": 0, "missing": 0, "extra": 0,
              "option_mismatch": 0, "text_mismatch": 0, "clean_pages": 0}

    for page in range(args.start, args.end + 1):
        book_items = [it for it in parse_page(page) if len(it["options"]) >= 2]
        stored = []
        question_rows = cur.execute(
            "SELECT q.id, q.questionNumber, q.questionText, q.correctChoiceLabel, e.exerciseType "
            "FROM Question q JOIN Exercise e ON e.id=q.exerciseId "
            "WHERE q.pdfPageRef=? ORDER BY q.questionNumber", (page,)).fetchall()
        for qid, qnum, qtext, key, extype in question_rows:
            # Note: exercise type is recorded but not used to skip rows. Some pages
            # file their numbered drills under 'situations', so filtering on it hides
            # real questions.
            # A separate cursor: reusing this one would reset the outer iteration.
            choices = {lab.lower(): txt for lab, txt in conn.execute(
                "SELECT choiceLabel, choiceText FROM Choice WHERE questionId=?", (qid,))}
            stored.append({"num": qnum, "text": qtext, "key": key, "choices": choices,
                           "type": extype})

        if not book_items and not stored:
            continue

        entry = {"page": page, "book_count": len(book_items), "app_count": len(stored),
                 "missing": [], "extra": [], "option_mismatch": [], "text_mismatch": []}

        from collections import defaultdict
        book_by_num = defaultdict(list)
        for it in book_items:
            book_by_num[it["num"]].append(it)
        app_by_num = defaultdict(list)
        for s in stored:
            app_by_num[s["num"]].append(s)

        for num in sorted(book_by_num):
            book_list = book_by_num[num]
            app_list = app_by_num.get(num, [])
            # A page can print two questions with the same number, one in each block.
            for idx in range(len(book_list)):
                if idx >= len(app_list):
                    it = book_list[idx]
                    entry["missing"].append({"num": num, "text": it["text"][:90],
                                             "book_options": it["options"]})
                    totals["missing"] += 1

        for num in sorted(app_by_num):
            book_list = book_by_num.get(num, [])
            app_list = app_by_num[num]
            for idx in range(len(app_list)):
                if idx >= len(book_list):
                    entry["extra"].append({"num": num, "text": app_list[idx]["text"][:90]})
                    totals["extra"] += 1

        for num in sorted(set(book_by_num) & set(app_by_num)):
            # Two questions can share a number on one page, so pair by wording
            # rather than by position, otherwise correct rows look swapped.
            pairs = []
            for bi, bit in enumerate(book_by_num[num]):
                for ai, sit in enumerate(app_by_num[num]):
                    score = difflib.SequenceMatcher(None, norm(bit["text"]), norm(sit["text"])).ratio()
                    pairs.append((score, bi, ai))
            pairs.sort(reverse=True)
            used_b, used_a = set(), set()
            for score, bi, ai in pairs:
                if bi in used_b or ai in used_a:
                    continue
                used_b.add(bi)
                used_a.add(ai)
                bit, sit = book_by_num[num][bi], app_by_num[num][ai]
                book_opts = {k.lower(): norm(v) for k, v in bit["options"].items()}
                app_opts = {k.lower(): norm(v) for k, v in sit["choices"].items()}
                shared = set(book_opts) & set(app_opts)
                differing = sorted(k for k in shared if book_opts[k] != app_opts[k])
                missing_labels = sorted(set(book_opts) - set(app_opts))
                if differing or missing_labels:
                    entry["option_mismatch"].append({
                        "num": num,
                        "differing_labels": differing,
                        "missing_labels": missing_labels,
                        "book": {k: bit["options"].get(k) for k in differing or missing_labels},
                        "app": {k: sit["choices"].get(k) for k in differing or missing_labels},
                    })
                    totals["option_mismatch"] += 1
                if norm(bit["text"])[:60] != norm(sit["text"])[:60]:
                    entry["text_mismatch"].append({"num": num, "book": bit["text"][:70],
                                                   "app": sit["text"][:70]})
                    totals["text_mismatch"] += 1

        if book_items:
            totals["pages_with_questions"] += 1
        if not (entry["missing"] or entry["extra"] or entry["option_mismatch"] or entry["text_mismatch"]):
            totals["clean_pages"] += 1
            entry["clean"] = True

        report.append(entry)

    with open(args.json, "w", encoding="utf-8") as fh:
        json.dump({"totals": totals, "pages": report}, fh, ensure_ascii=False, indent=1)

    print(f"  pages examined           : {len(report)}")
    print(f"  pages the book has work on: {totals['pages_with_questions']}")
    print(f"  pages that match exactly  : {totals['clean_pages']}")
    print(f"  questions missing from app: {totals['missing']}")
    print(f"  questions not in the book : {totals['extra']}")
    print(f"  questions with wrong options: {totals['option_mismatch']}")
    print(f"  questions with differing text: {totals['text_mismatch']}")
    print(f"\n  report written to {args.json}")

    worst = sorted(report, key=lambda e: -(len(e["missing"]) * 5 + len(e["option_mismatch"]) + len(e["extra"]) * 3))[:15]
    print("\n  worst pages:")
    for e in worst:
        if not (e["missing"] or e["extra"] or e["option_mismatch"] or e["text_mismatch"]):
            continue
        print(f"     p{e['page']:<4} book={e['book_count']:<3} app={e['app_count']:<3} "
              f"missing={len(e['missing']):<3} extra={len(e['extra']):<2} "
              f"options={len(e['option_mismatch']):<3} text={len(e['text_mismatch'])}")

    conn.close()


if __name__ == "__main__":
    main()

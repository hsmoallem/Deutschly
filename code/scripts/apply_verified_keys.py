#!/usr/bin/env python3
"""Apply the hand derived answer keys in keys/verified/.

These files are written by reading each question against the rule printed in the
book, not by asking a model. Each answer carries the rule or sentence that proves it.

File shape:
    {"lesson": 10, "page": 9, "exercise": "...", "rule": "...",
     "keys": {"1": {"label": "a", "why": "..."}, ...}}

The script refuses an answer whose label is not a to d, or whose justification is
shorter than ten characters, so nothing lands in the database unexplained.

Usage: apply_verified_keys.py [--apply] [--page 9]
"""

import argparse
import glob
import json
import os
import sqlite3

DB = "/var/www/deutschly/code/prisma/dev.db"
VERIFIED = "/home/houssam/.hermes/cache/scratch/audit/keys/verified"
REPORT = "/home/houssam/.hermes/cache/scratch/audit/keys/VERIFIED_REPORT.md"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--page", type=int)
    args = ap.parse_args()

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    files = sorted(glob.glob(os.path.join(VERIFIED, "*.json")))
    if not files:
        raise SystemExit(f"no verified files in {VERIFIED}")

    total_applied = total_refused = 0
    report = ["# Hand derived answer keys", "",
              "Each answer below was derived from the rule printed in the book, not from a model.", ""]

    for path in files:
        data = json.load(open(path, encoding="utf-8"))
        page = data["page"]
        if args.page and page != args.page:
            continue

        rows = []
        applied = refused = 0
        for num, spec in data["keys"].items():
            label = (spec.get("label") or "").strip().lower()
            why = (spec.get("why") or "").strip()
            if label not in ("a", "b", "c", "d") or len(why) < 10:
                refused += 1
                rows.append((num, "REFUSED", why or "(no justification)"))
                continue
            q = cur.execute("SELECT id, questionText, correctChoiceLabel FROM Question "
                            "WHERE pdfPageRef=? AND questionNumber=?", (page, int(num))).fetchone()
            if not q:
                refused += 1
                rows.append((num, "REFUSED", "no such question on this page"))
                continue
            chosen = cur.execute("SELECT choiceText FROM Choice WHERE questionId=? AND LOWER(choiceLabel)=?",
                                 (q[0], label)).fetchone()
            if not chosen:
                refused += 1
                rows.append((num, "REFUSED", f"option {label} does not exist"))
                continue
            if args.apply:
                cur.execute("UPDATE Question SET correctChoiceLabel=? WHERE id=?", (label, q[0]))
            applied += 1
            rows.append((num, f"{label}) {chosen[0][:44]}", why))

        total_applied += applied
        total_refused += refused
        report.append(f"\n## Lektion {data['lesson']}, page {page}: {data.get('exercise')}\n")
        report.append(f"Rule used: {data.get('rule','')}\n")
        report.append("| Q | answer | why |")
        report.append("|---|---|---|")
        for num, ans, why in rows:
            report.append(f"| {num} | {ans} | {why} |")

    if args.apply:
        conn.commit()

    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(report) + "\n")

    print(f"  files read    : {len(files)}")
    print(f"  answers {'applied ' if args.apply else 'ready   '}: {total_applied}")
    print(f"  refused       : {total_refused}")
    print(f"  report        : {REPORT}")
    if args.apply:
        print("\n  key distribution now:",
              dict(cur.execute("SELECT LOWER(correctChoiceLabel), COUNT(*) FROM Question GROUP BY 1").fetchall()))
        print("  questions still default 'a':",
              cur.execute("SELECT COUNT(*) FROM Question WHERE LOWER(correctChoiceLabel)='a'").fetchone()[0],
              "of", cur.execute("SELECT COUNT(*) FROM Question").fetchone()[0])
    else:
        print("\n  dry run only. Pass --apply to write.")
    conn.close()


if __name__ == "__main__":
    main()

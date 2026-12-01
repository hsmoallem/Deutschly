#!/usr/bin/env python3
"""Apply derived answer keys, and refuse any answer without a justification.

Reads the per exercise files written by derive_keys.py and sets
Question.correctChoiceLabel. Only entries with a real option letter AND a non empty
"why" are applied: an answer that cannot point at the book's rule or passage is left
alone rather than guessed.

Every applied answer is written to a readable report so a human can check a whole
exercise in a minute:
    /home/houssam/.hermes/cache/scratch/audit/keys/REPORT.md

Usage: apply_derived_keys.py [--apply] [--lesson 10]
"""

import argparse
import glob
import json
import os
import sqlite3

DB = "/var/www/deutschly/code/prisma/dev.db"
KEYS_DIR = "/home/houssam/.hermes/cache/scratch/audit/keys"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--lesson")
    args = ap.parse_args()

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    files = sorted(glob.glob(os.path.join(KEYS_DIR, "*.json")))
    applied = skipped = 0
    report = ["# Derived answer keys\n",
              "Each answer below is justified by the book's own rule or passage, quoted in the last column.\n"]

    for path in files:
        data = json.load(open(path, encoding="utf-8"))
        if args.lesson:
            wanted = str(args.lesson)
            if not str(data.get("lesson", "")).endswith(wanted):
                continue

        rows = []
        for ans in data.get("answers", []):
            num = ans.get("n")
            label = (ans.get("label") or "").strip().lower()
            why = (ans.get("why") or "").strip()
            if not num or label not in ("a", "b", "c", "d") or len(why) < 8:
                skipped += 1
                rows.append((num, "left alone", why or "(no justification given)"))
                continue

            q = cur.execute(
                "SELECT id, questionText, correctChoiceLabel FROM Question "
                "WHERE exerciseId=? AND questionNumber=?", (data["exerciseId"], num)).fetchone()
            if not q:
                skipped += 1
                continue
            chosen = cur.execute(
                "SELECT choiceText FROM Choice WHERE questionId=? AND LOWER(choiceLabel)=?",
                (q[0], label)).fetchone()
            if not chosen:
                skipped += 1
                continue

            if args.apply:
                cur.execute("UPDATE Question SET correctChoiceLabel=? WHERE id=?", (label, q[0]))
            applied += 1
            rows.append((num, f"{label}) {chosen[0][:40]}", why[:150]))

        report.append(f"\n## Lektion {data.get('lesson')}, page {data.get('page')}: {data.get('title')}\n")
        report.append("| Q | answer | justification from the book |")
        report.append("|---|---|---|")
        for num, ans, why in rows:
            report.append(f"| {num} | {ans} | {why} |")

    if args.apply:
        conn.commit()

    with open(os.path.join(KEYS_DIR, "REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(report) + "\n")

    print(f"  exercise files read : {len(files)}")
    print(f"  answers applied     : {applied}" if args.apply else f"  answers ready to apply: {applied}")
    print(f"  left alone          : {skipped}")
    print(f"  report              : {os.path.join(KEYS_DIR, 'REPORT.md')}")

    if args.apply:
        print("\n  key distribution now:",
              dict(cur.execute("SELECT LOWER(correctChoiceLabel), COUNT(*) FROM Question GROUP BY 1").fetchall()))
    else:
        print("\n  dry run only. Pass --apply to write.")
    conn.close()


if __name__ == "__main__":
    main()

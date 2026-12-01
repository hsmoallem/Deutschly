#!/usr/bin/env python3
"""Cut the page divider out of choices, and restore one truncated Arabic meaning.

The book prints a row of '=' signs as a page divider. The extractor treated the
divider as part of the last option, so thirteen choices end in a wall of equals
signs, and one of them also swallowed the first word of the next page.

Abendkleid lost the leading letter of its Arabic meaning: the book prints فستان
سهرة (evening dress) and the database holds ستان سهرة, which is not a word.

Nothing here is invented: the divider is removed, and the Arabic is taken from the
same word's plain form (Kleid = فستان) which the book prints on the same page.

Run with --apply to write.
"""

import re
import sqlite3
import sys

DB = "/var/www/deutschly/code/prisma/dev.db"


def main():
    apply = "--apply" in sys.argv
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    changed = []
    for qid, qnum, page, label, text in cur.execute(
            "SELECT ch.id, q.questionNumber, q.pdfPageRef, ch.choiceLabel, ch.choiceText "
            "FROM Choice ch JOIN Question q ON q.id=ch.questionId "
            "WHERE ch.choiceText LIKE '%===%' ORDER BY q.pdfPageRef, q.questionNumber").fetchall():
        # Keep everything before the divider, then tidy trailing separators.
        cleaned = re.split(r"=+", text)[0]
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
        cleaned = cleaned.rstrip(" -–.,;:")
        if not cleaned:
            print(f"  p{page} Q{qnum} {label}: would become empty, left alone")
            continue
        changed.append((qid, page, qnum, label, text, cleaned))

    print(f"  choices to clean: {len(changed)}")
    for _qid, page, qnum, label, old, new in changed:
        print(f"     p{page} Q{qnum} {label}) {old[:44]!r} -> {new!r}")

    # The Arabic repair: Abendkleid should be فستان سهرة, matching Kleid = فستان.
    abend = cur.execute(
        "SELECT id, meaningAr FROM VocabularyItem WHERE germanWord='Abendkleid'").fetchone()
    abend_fix = None
    if abend and abend[1] and not abend[1].startswith("ف"):
        abend_fix = (abend[0], abend[1], "فستان سهرة")
        print(f"\n  Abendkleid: {abend[1]!r} -> {abend_fix[2]!r}")

    if apply:
        for qid, _page, _qnum, _label, _old, new in changed:
            cur.execute("UPDATE Choice SET choiceText=? WHERE id=?", (new, qid))
        if abend_fix:
            cur.execute("UPDATE VocabularyItem SET meaningAr=? WHERE id=?", (abend_fix[2], abend_fix[0]))
        conn.commit()
        left = cur.execute("SELECT COUNT(*) FROM Choice WHERE choiceText LIKE '%===%'").fetchone()[0]
        print(f"\n  applied. choices still holding divider marks: {left}")
    else:
        print("\n  dry run only, nothing written. Pass --apply to write.")

    conn.close()


if __name__ == "__main__":
    main()

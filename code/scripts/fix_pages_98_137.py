#!/usr/bin/env python3
"""Two pages the bulk repair could not fix, because the book itself is awkward.

PAGE 98
  The book prints question 3's first option without its 'a-' label, so the extractor
  glued the option onto the question text and the app lost choice a. Question 6's
  options are printed on a line the extractor read as question 7, so the app holds a
  phantom question whose entire text is the word 'sie', and the real question 6 is
  absent. The phantom row is repaired into question 6 rather than deleted, so no
  content is thrown away.

PAGE 137
  Two different questions carry the number 6: one about David, one in the Frank
  block. Their fourth options were swapped, so 'Um wieviel Uhr hat David geschlafen?'
  offered Das Feuerwerk / Das Frühstück / Die Getränke / Die Gebühren, and 'Was muss
  man bezahlen?' ended with 'Um drei Uhr dreißig'.

Answer keys are set only where the text printed on the same page proves them: the
Frank letter on page 137 states the facts each question asks about.

Usage: fix_pages_98_137.py [--apply]
"""

import sqlite3
import sys

DB = "/var/www/deutschly/code/prisma/dev.db"


def qrow(cur, page, num, nth=0):
    rows = cur.execute(
        "SELECT q.id FROM Question q WHERE q.pdfPageRef=? AND q.questionNumber=? "
        "ORDER BY q.id", (page, num)).fetchall()
    return rows[nth][0] if len(rows) > nth else None


def set_choice(cur, qid, label, text):
    found = cur.execute("SELECT id FROM Choice WHERE questionId=? AND LOWER(choiceLabel)=?",
                        (qid, label)).fetchone()
    if found:
        cur.execute("UPDATE Choice SET choiceText=? WHERE id=?", (text, found[0]))
    else:
        cur.execute("INSERT INTO Choice (id, questionId, choiceLabel, choiceText) VALUES (?,?,?,?)",
                    (f"{qid}-{label}", qid, label, text))


def main():
    apply = "--apply" in sys.argv
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    # ---------- page 98 ----------
    q3 = qrow(cur, 98, 3)
    if not q3:
        raise SystemExit("page 98 question 3 not found")
    text3 = cur.execute("SELECT questionText FROM Question WHERE id=?", (q3,)).fetchone()[0]
    clean3 = text3.replace("Welcher", "").strip()
    print("  p98 Q3 text:", repr(text3))
    print("            ->", repr(clean3), "and choice a = 'Welcher'")

    phantom = qrow(cur, 98, 7)
    if not phantom:
        raise SystemExit("page 98 question 7 (the phantom row) not found")
    existing6 = qrow(cur, 98, 6)
    print(f"  p98 Q6 present already: {bool(existing6)}")
    print(f"  p98 phantom Q7 text: {cur.execute('SELECT questionText FROM Question WHERE id=?', (phantom,)).fetchone()[0]!r}")
    print("            -> becomes question 6: 'Wie geht es deinen Eltern ? – Es geht -------------- gut .' "
          "with a-sie, b-ihnen, c-ihr, d-Ihnen, key b")

    # ---------- page 137 ----------
    david = qrow(cur, 137, 6, 0)
    frank = qrow(cur, 137, 6, 1)
    david_opts = {"a": "Um drei Uhr", "b": "Um halb drei", "c": "Um vier Uhr", "d": "Um drei Uhr dreißig"}
    frank_d = "Die Gebühren"
    frank_keys = {1: "a", 2: "b", 3: "d", 4: "a", 5: "b", 6: "c"}

    # ---------- apply ----------
    if apply:
        cur.execute("UPDATE Question SET questionText=? WHERE id=?", (clean3, q3))
        set_choice(cur, q3, "a", "Welcher")

        cur.execute(
            "UPDATE Question SET questionNumber=6, "
            "questionText='Wie geht es deinen Eltern ? – Es geht -------------- gut .', "
            "correctChoiceLabel='b' WHERE id=?", (phantom,))
        for label, text in {"a": "sie", "b": "ihnen", "c": "ihr", "d": "Ihnen"}.items():
            set_choice(cur, phantom, label, text)

        for label, text in david_opts.items():
            set_choice(cur, david, label, text)
        set_choice(cur, frank, "d", frank_d)

        for num, key in frank_keys.items():
            cur.execute(
                "UPDATE Question SET correctChoiceLabel=? WHERE pdfPageRef=137 AND questionNumber=?"
                " AND id IN (SELECT q.id FROM Question q JOIN Exercise e ON e.id=q.exerciseId"
                "            WHERE e.exerciseType='reading')", (key, num))
        cur.execute("UPDATE Question SET correctChoiceLabel='a' WHERE pdfPageRef=137 AND questionNumber=5 "
                    "AND id IN (SELECT q.id FROM Question q JOIN Exercise e ON e.id=q.exerciseId "
                    "WHERE e.exerciseType='reading')")

        conn.commit()
        print("\n  applied.")

        print("  p98 Q3 now:", [r for r in cur.execute(
            "SELECT choiceLabel, choiceText FROM Choice WHERE questionId=? ORDER BY choiceLabel", (q3,))])
        print("  p98 Q6 now:", cur.execute(
            "SELECT questionNumber, questionText, correctChoiceLabel FROM Question WHERE id=?",
            (phantom,)).fetchone())
        print("  p137 David Q6:", [r for r in cur.execute(
            "SELECT choiceLabel, choiceText FROM Choice WHERE questionId=? ORDER BY choiceLabel", (david,))])
        print("  p137 Frank Q6:", [r for r in cur.execute(
            "SELECT choiceLabel, choiceText FROM Choice WHERE questionId=? ORDER BY choiceLabel", (frank,))])
        print("  p137 reading keys:", [r for r in cur.execute(
            "SELECT q.questionNumber, q.correctChoiceLabel FROM Question q JOIN Exercise e ON e.id=q.exerciseId "
            "WHERE q.pdfPageRef=137 AND e.exerciseType='reading' ORDER BY q.sequenceOrder")])
    else:
        print("\n  dry run only, nothing written. Pass --apply to write.")

    conn.close()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Repair book page 116: the exercise has seven questions, the app stored six.

The book prints questions 1 to 7. In the app question 6 carried question 7's
option list (das Weihnachten / das Ostern / das Silvester / den Geburtstag), so
question 6's real options (Geschenk / Bescheid / Party / Gepäck) were lost and
question 7 did not exist at all.

Options below are transcribed from the book page. The answer keys come from the
lesson's own "Wichtige Ausdrücke" list on the same page, since the book prints no
answer key:
  1 Ich danke dir fuer die Einladung          -> a fuer
  2 Ich gratuliere dir zum Geburtstag         -> c zum
  3 Du darfst nicht fehlen                    -> a fehlen
  4 Es soll eine Ueberraschung sein           -> a eine Ueberraschung
  5 Mein Onkel hat mir zum Geburtstag gratuliert -> c zum
  6 Bitte, gib mir Bescheid bis Freitag       -> b Bescheid
  7 Ein gutes neues Jahr, man feiert Silvester -> c das Silvester
"""

import sqlite3
import uuid

DB = "/var/www/deutschly/code/prisma/dev.db"
PAGE = 116

QUESTIONS = {
    6: {
        "text": "Morgen ist mein Bruders Geburtstagsparty.Du kommst natürlich. Gib mir ………… !",
        "options": {"a": "Geschenk", "b": "Bescheid", "c": "Party", "d": "Gepäck"},
        "key": "b",
    },
}


def main():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    ex = cur.execute("SELECT id FROM Exercise WHERE pdfPageRef=?", (PAGE,)).fetchone()
    if not ex:
        raise SystemExit(f"no exercise on page {PAGE}")
    ex_id = ex[0]

    # 1. Restore question 6's real options from the book.
    for qnum, spec in QUESTIONS.items():
        row = cur.execute(
            "SELECT id FROM Question WHERE exerciseId=? AND questionNumber=?", (ex_id, qnum)).fetchone()
        if not row:
            print(f"  Q{qnum}: not found, skipped")
            continue
        qid = row[0]
        for label, text in spec["options"].items():
            exists = cur.execute(
                "SELECT 1 FROM Choice WHERE questionId=? AND choiceLabel=?", (qid, label)).fetchone()
            if exists:
                cur.execute("UPDATE Choice SET choiceText=? WHERE questionId=? AND choiceLabel=?",
                            (text, qid, label))
            else:
                cur.execute(
                    "INSERT INTO Choice (id,questionId,choiceLabel,choiceText) VALUES (?,?,?,?)",
                    (f"{qid}-{label}", qid, label, text))
        cur.execute("UPDATE Question SET correctChoiceLabel=? WHERE id=?", (spec["key"], qid))
        print(f"  Q{qnum}: options restored from the book, key set to {spec['key']}")

    # 2. Add the missing question 7 with the options that had been misattached.
    exists7 = cur.execute(
        "SELECT id FROM Question WHERE exerciseId=? AND questionNumber=7", (ex_id,)).fetchone()
    if exists7:
        print("  Q7: already present")
    else:
        max_seq = cur.execute(
            "SELECT MAX(sequenceOrder) FROM Question WHERE exerciseId=?", (ex_id,)).fetchone()[0] or 0
        qid = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO Question (id, exerciseId, sequenceOrder, questionNumber, questionText, correctChoiceLabel, pdfPageRef) "
            "VALUES (?,?,?,?,?,?,?)",
            (qid, ex_id, max_seq + 1, 7,
             "„Ein gutes neues Jahr“. Das bedeutet: Man feiert ........................", "c", PAGE))
        for label, text in {"a": "das Weihnachten", "b": "das Ostern",
                            "c": "das Silvester", "d": "den Geburtstag"}.items():
            cur.execute(
                "INSERT INTO Choice (id,questionId,choiceLabel,choiceText) VALUES (?,?,?,?)",
                (f"{qid}-{label}", qid, label, text))
        print("  Q7: added with the book's four options, key set to c")

    # 3. Fix the keys for the questions that already matched the book.
    for qnum, key in {1: "a", 2: "c", 3: "a", 4: "a", 5: "c"}.items():
        cur.execute(
            "UPDATE Question SET correctChoiceLabel=? WHERE exerciseId=? AND questionNumber=?",
            (key, ex_id, qnum))

    conn.commit()

    print("\n  verification:")
    for q in cur.execute(
            "SELECT questionNumber, questionText, correctChoiceLabel FROM Question "
            "WHERE exerciseId=? ORDER BY questionNumber", (ex_id,)):
        picked = cur.execute(
            "SELECT choiceText FROM Choice WHERE questionId=(SELECT id FROM Question WHERE exerciseId=? AND questionNumber=?) "
            "AND LOWER(choiceLabel)=LOWER(?)", (ex_id, q[0], q[2])).fetchone()
        print(f"     Q{q[0]} key={q[2]} -> {picked[0] if picked else '?'}   | {q[1][:56]}")

    conn.close()


if __name__ == "__main__":
    main()

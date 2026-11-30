#!/usr/bin/env python3
"""Repair book page 108: realign the shifted option D and set the answer keys.

The book prints four options per question in two columns. The seed put question
N's D option under question N+1, so Q1 had no D and Q2 to Q5 each held the wrong
one. Options are restored from the book page; the answer keys are then set from
the reading passage, since the book prints no answer key.

Correct answers read from the passage "Anja fährt heute in Urlaub":
  Q1 favourite dress    -> "das rote Kleid ... Das ist ihr Lieblingskleid"  -> D
  Q2 what she packs     -> "packt ihren Koffer ein"                       -> C
  Q3 how many stockings -> "Fünf Paar Strümpfe reichen gut"               -> C
  Q4 which pullover     -> "zieht sie ihren gelben Pullover an"           -> D
  Q5 which skirt fits   -> "Der grüne Rock passt noch in den Koffer"      -> B
  Q6 why the pullover   -> "Denn es ist kalt, zieht sie ... an"           -> C
"""

import sqlite3

DB = "/var/www/deutschly/code/prisma/dev.db"
PAGE = 108

# label -> text, exactly as printed on book page 108
BOOK_OPTIONS = {
    1: {"a": "Ihr Kleid ist blau und weiß.",
        "b": "Ihr Kleid ist sehr teuer.",
        "c": "Sie hat kein rote Kleid.",
        "d": "Ihr Kleid ist modern und rot."},
    2: {"a": "Sie packt seinen Koffer.",
        "b": "Sie verkauft ihre Tasche.",
        "c": "Sie packt ihr Gepäck.",
        "d": "Sie packt nie ihren Koffer."},
    3: {"a": "Sie braucht keine Strümpfe.",
        "b": "Zwei paar Strümpfe.",
        "c": "Sie nimmt fünf Paar Strümpfe.",
        "d": "Sie kauft fünf Paar Strümpfe."},
    4: {"a": "Sie zieht ihren gelben Pullover aus",
        "b": "Der Pullover ist rosa.",
        "c": "Sie hat keinen Pullover.",
        "d": "Sie trägt ihren gelben Pulli."},
    5: {"a": "Die grüne Bluse passt noch in den Koffer.",
        "b": "Sie nimmt den grünen Rock.",
        "c": "Der grüne Rock passt ihr nicht.",
        "d": "Sie hat keinen Rock ."},
    6: {"a": "Denn er ist modern.",
        "b": "Denn sie ist modern.",
        "c": "Denn es ist kalt.",
        "d": "Denn sie fährt nach Deutschland."},
}

CORRECT = {1: "d", 2: "c", 3: "c", 4: "d", 5: "b", 6: "c"}

conn = sqlite3.connect(DB)
cur = conn.cursor()

ex = cur.execute(
    "SELECT id FROM Exercise WHERE pdfPageRef=? AND exerciseType='reading'", (PAGE,)).fetchone()
if not ex:
    raise SystemExit("page 108 reading exercise not found")
ex_id = ex[0]

for qnum, opts in BOOK_OPTIONS.items():
    row = cur.execute(
        "SELECT id, correctChoiceLabel FROM Question WHERE exerciseId=? AND questionNumber=?",
        (ex_id, qnum)).fetchone()
    if not row:
        print(f"  Q{qnum}: not found, skipped")
        continue
    qid, old_key = row

    for label, text in opts.items():
        exists = cur.execute(
            "SELECT 1 FROM Choice WHERE questionId=? AND choiceLabel=?", (qid, label)).fetchone()
        if exists:
            cur.execute("UPDATE Choice SET choiceText=? WHERE questionId=? AND choiceLabel=?",
                        (text, qid, label))
        else:
            cur.execute(
                "INSERT INTO Choice (id,questionId,choiceLabel,choiceText) VALUES (?,?,?,?)",
                (f"{qid}-{label}", qid, label, text))

    new_key = CORRECT[qnum]
    cur.execute("UPDATE Question SET correctChoiceLabel=? WHERE id=?", (new_key, qid))
    print(f"  Q{qnum}: 4 options set from the book, key {old_key} -> {new_key}")

conn.commit()

print("\nverification:")
for row in cur.execute(
        "SELECT q.questionNumber, q.questionText, q.correctChoiceLabel, c.choiceLabel, c.choiceText "
        "FROM Question q JOIN Choice c ON c.questionId=q.id "
        "WHERE q.exerciseId=? AND LOWER(c.choiceLabel)=LOWER(q.correctChoiceLabel) "
        "ORDER BY q.questionNumber", (ex_id,)):
    print(f"  Q{row[0]} key={row[2]}  {row[4][:60]}")

conn.close()

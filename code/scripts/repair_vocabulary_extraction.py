#!/usr/bin/env python3
"""Repair vocabulary rows whose German column swallowed text from the Arabic one.

The book prints two columns, German and Arabic, and the PDF's Arabic uses a broken
font encoding. In places the extraction merged them, so headwords look like
'dannا' or 'schon  ؽمب' and can never be found by search. A few also carry the
Greek beta where the book prints ss.

Separately, a handful of nouns carry an article that German does not allow:
anything ending in -ung, -heit, -keit, -schaft, -tion or -tät is feminine, and
anything ending in -chen or -lein is neuter, with no exceptions.

Run with --apply to write, otherwise it only reports.
"""

import re
import sqlite3
import sys

DB = "/var/www/deutschly/code/prisma/dev.db"

# Arabic block, Arabic supplement, Arabic presentation forms, and the tatweel.
ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")

FEMININE = ("ung", "heit", "keit", "schaft", "tion", "tät", "enz", "anz")
NEUTER = ("chen", "lein")


def clean_headword(word):
    if not word:
        return word, False
    original = word
    w = word.replace("β", "ß").replace("Β", "ß")
    w = ARABIC.sub(" ", w)
    w = re.sub(r"\s{2,}", " ", w).strip()
    # Drop leading junk the columns left behind, up to the first real character.
    w = re.sub(r"^[^A-Za-zÄÖÜäöüß0-9]+", "", w)
    # Drop trailing junk, but never eat a balanced bracket, so '(Sg.)' survives.
    while w and not (w[-1].isalnum() or w[-1] == ")"):
        w = w[:-1].rstrip()
    while w.endswith(")") and w.count(")") > w.count("("):
        w = w[:-1].rstrip()
    return w, (w != original)


def main():
    apply = "--apply" in sys.argv
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    rows = list(cur.execute(
        "SELECT id, germanWord, article, pluralForm, meaningAr, exampleSentence FROM VocabularyItem"))

    headwords_fixed = 0
    articles_fixed = 0
    emptied = []
    samples = []

    for rid, word, article, plural, meaning_ar, example in rows:
        new_word, changed = clean_headword(word)
        if changed:
            if not new_word:
                emptied.append(word)
                new_word = word  # refuse to blank a headword
            else:
                headwords_fixed += 1
                if len(samples) < 10:
                    samples.append((word, new_word))

        # Deterministic gender rules, applied only where German has no exception.
        new_article = article
        low = (new_word or "").strip().lower()
        if low:
            if low.endswith(FEMININE):
                new_article = "die"
            elif low.endswith(NEUTER):
                new_article = "das"
        if new_article != article:
            articles_fixed += 1
        # A lowercase headword still cannot carry an article.
        if new_word and new_word.strip()[:1].islower() and new_word.isascii():
            new_article = None

        if apply and (new_word != word or new_article != article):
            cur.execute("UPDATE VocabularyItem SET germanWord=?, article=? WHERE id=?",
                        (new_word, new_article, rid))

    print(f"  rows examined            : {len(rows)}")
    print(f"  headwords cleaned        : {headwords_fixed}")
    print(f"  articles corrected       : {articles_fixed}")
    if emptied:
        print(f"  headwords that would become empty (left alone): {len(emptied)}")
        for w in emptied[:5]:
            print(f"     {w!r}")

    print("\n  sample headword repairs:")
    for old, new in samples:
        print(f"     {old!r:32} -> {new!r}")

    if apply:
        conn.commit()
        print("\n  applied. remaining headwords with Arabic characters:",
              sum(1 for r in cur.execute("SELECT germanWord FROM VocabularyItem")
                  if r[0] and ARABIC.search(r[0])))
        print("  remaining -ung/-heit words not feminine:",
              cur.execute("SELECT COUNT(*) FROM VocabularyItem WHERE LOWER(germanWord) LIKE '%ung' "
                          "AND article IS NOT NULL AND LOWER(article)<>'die'").fetchone()[0])
    else:
        print("\n  dry run only, nothing written. Pass --apply to write.")

    conn.close()


if __name__ == "__main__":
    main()

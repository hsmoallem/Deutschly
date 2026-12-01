#!/usr/bin/env python3
"""Clean vocabulary fields that were never filled or were filled wrongly.

Three defects, all mechanical and verifiable:

1. `wordType` is NULL on all 1,840 rows, so the popup cannot say whether a word is
   a noun, verb or adjective and falls back to a vague label.
2. 236 rows carry an article on a lowercase headword. Every German noun is
   capitalised, so an article on `abgeben`, `atmen` or `brauchen` is impossible.
   Those articles were assigned by a suffix heuristic at seed time.
3. 50 example sentences contain doubled spaces from the PDF extraction.

Run with --apply to write. Without it, the script only reports.
"""

import re
import sqlite3
import sys

DB = "/var/www/deutschly/code/prisma/dev.db"

NUMERALS = {
    "null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht",
    "neun", "zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn",
    "sechzehn", "siebzehn", "achtzehn", "neunzehn", "zwanzig", "dreißig",
    "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig", "hundert",
    "tausend", "erste", "zweite", "dritte", "vierte", "fünfte", "zehnte",
}
ADVERBS = {"nie", "immer", "oft", "sehr", "gern", "heute", "morgen", "gestern",
           "hier", "dort", "jetzt", "dann", "auch", "schon", "noch", "nur"}


def word_type(word, article):
    if not word:
        return "word"
    low = word.strip().lower()
    if low.startswith("ein ") or low.startswith("eine ") or low.startswith("der "):
        low = low.split(" ", 1)[1]
    if low in NUMERALS:
        return "numeral"
    if low in ADVERBS:
        return "adverb"
    # Every German noun is capitalised. A capitalised headword is a noun.
    if word.strip()[:1].isupper() and article:
        return "noun"
    if word.strip()[:1].isupper():
        return "noun"
    if low.endswith(("ig", "lich", "isch", "bar", "sam", "los")):
        return "adjective"
    if low.endswith("en"):
        return "verb"
    if low.endswith("e") and article:
        return "noun"
    return "word"


def tidy(text):
    if not text:
        return text
    return re.sub(r"\s{2,}", " ", text).strip()


def main():
    apply = "--apply" in sys.argv
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    rows = list(cur.execute(
        "SELECT id, germanWord, article, pluralForm, meaningAr, exampleSentence, wordType "
        "FROM VocabularyItem"))

    articles_cleared = 0
    types_set = 0
    texts_tidied = 0

    for rid, word, article, plural, meaning_ar, example, wtype in rows:
        new_article = article
        # 1. An article on a lowercase headword cannot be right.
        if article and word and word.strip()[:1].islower():
            new_article = None
            articles_cleared += 1

        # 2. Fill wordType from the headword's shape.
        new_type = word_type(word, new_article)
        if wtype != new_type:
            types_set += 1

        # 3. Collapse doubled spaces from the extraction.
        new_ar = tidy(meaning_ar)
        new_ex = tidy(example)
        if new_ar != meaning_ar or new_ex != example:
            texts_tidied += 1

        if apply and (new_article != article or new_type != wtype
                      or new_ar != meaning_ar or new_ex != example):
            cur.execute(
                "UPDATE VocabularyItem SET article=?, wordType=?, meaningAr=?, exampleSentence=? WHERE id=?",
                (new_article, new_type, new_ar, new_ex, rid))

    print(f"  rows examined          : {len(rows)}")
    print(f"  wrong articles to clear: {articles_cleared}")
    print(f"  wordType values to set : {types_set}")
    print(f"  rows with text to tidy : {texts_tidied}")

    if apply:
        conn.commit()
        print("\n  applied. distribution after:")
        for r in cur.execute("SELECT wordType, COUNT(*) FROM VocabularyItem GROUP BY 1 ORDER BY 2 DESC"):
            print(f"     {r[0]:10} {r[1]}")
        print("  rows still carrying an article with a lowercase headword:",
              cur.execute("SELECT COUNT(*) FROM VocabularyItem WHERE article IS NOT NULL "
                          "AND article<>'' AND SUBSTR(germanWord,1,1)=LOWER(SUBSTR(germanWord,1,1))").fetchone()[0])
    else:
        print("\n  dry run only, nothing written. Pass --apply to write.")

    conn.close()


if __name__ == "__main__":
    main()

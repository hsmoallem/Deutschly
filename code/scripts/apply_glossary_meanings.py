#!/usr/bin/env python3
"""Replace garbled Arabic meanings with the book's own glossary entries.

The per-lesson word lists early in the book lose Arabic characters during
extraction, so meanings come out as fragments like 'خًوك' for Wasser or 'آ ا'
for Freundin. Book pages 139 onwards hold the glossary (قاموس الكلمات), and that
part extracts cleanly, so it can serve as the reference for any headword that
appears in both places.

Only meanings that disagree are touched, and only where the glossary has a value.
Nothing is invented: every replacement is what the book itself prints for that word.

Run with --apply to write, otherwise it only reports.
"""

import re
import sqlite3
import sys

DB = "/var/www/deutschly/code/prisma/dev.db"
GLOSSARY_FROM = 139

ARABIC_LETTER = re.compile(r"[\u0621-\u064A]")
# A usable glossary value holds Arabic letters plus ordinary separators only.
# Rows where the three column glossary merged neighbours contain Latin words or
# stray German and must not be used as a reference.
CLEAN = re.compile(r"^[\u0600-\u06FF\u0750-\u077F\s\-/()]+$")


def arabic_length(text):
    return len(ARABIC_LETTER.findall(text or ""))


def is_clean(text):
    return bool(text) and bool(CLEAN.match(text.strip())) and arabic_length(text) >= 2


def main():
    apply = "--apply" in sys.argv
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    rows = list(cur.execute(
        "SELECT id, germanWord, meaningAr, pdfPageRef FROM VocabularyItem "
        "WHERE meaningAr IS NOT NULL AND meaningAr<>''"))

    # Reference values taken from the glossary pages.
    reference = {}
    for _rid, word, meaning, page in rows:
        if page and page >= GLOSSARY_FROM and word:
            key = word.strip().lower()
            # Keep the longest clean value if a headword repeats in the glossary.
            if is_clean(meaning):
                if key not in reference or arabic_length(meaning) > arabic_length(reference[key]):
                    reference[key] = meaning

    print(f"  glossary headwords available : {len(reference)}")

    fixes = []
    for rid, word, meaning, page in rows:
        if not word or (page and page >= GLOSSARY_FROM):
            continue
        key = word.strip().lower()
        good = reference.get(key)
        if not good:
            continue
        if good.strip() == meaning.strip():
            continue
        fixes.append((rid, word, meaning, good, page))

    print(f"  early rows with a differing glossary value : {len(fixes)}")

    # Bucket by how damaged the stored value looks, so the report is honest.
    clearly_bad = [f for f in fixes if arabic_length(f[2]) < 2 or re.search(r"[A-Za-z0-9;\"+]", f[2] or "")]
    shorter = [f for f in fixes if f not in clearly_bad and arabic_length(f[2]) < arabic_length(f[3])]
    other = [f for f in fixes if f not in clearly_bad and f not in shorter]
    print(f"     obviously garbled (too short or contains junk) : {len(clearly_bad)}")
    print(f"     shorter than the glossary value                : {len(shorter)}")
    print(f"     different wording                              : {len(other)}")

    print("\n  samples:")
    for rid, word, old, new, page in (clearly_bad + shorter + other)[:12]:
        print(f"     {word:16} p{page:<4} {old!r:18} -> {new!r}")

    if apply:
        for rid, _word, _old, new, _page in fixes:
            cur.execute("UPDATE VocabularyItem SET meaningAr=? WHERE id=?", (new, rid))
        conn.commit()
        print(f"\n  applied: {len(fixes)} meanings set from the glossary")
        left = 0
        for rid, word, meaning, page in cur.execute(
                "SELECT id, germanWord, meaningAr, pdfPageRef FROM VocabularyItem "
                "WHERE meaningAr IS NOT NULL AND meaningAr<>''"):
            if page and page < GLOSSARY_FROM and arabic_length(meaning) < 2:
                left += 1
        print(f"  early rows still holding a meaning shorter than two Arabic letters: {left}")
    else:
        print("\n  dry run only, nothing written. Pass --apply to write.")

    conn.close()


if __name__ == "__main__":
    main()

import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request

import simplemma

# The book is authoritative. When a word was never printed in one of the book's
# word lists there is no meaning to show, so fall back to the DeepSeek proxy.
# Anything that comes back from the proxy is labelled source="ai" so the learner
# is never told the book said something it did not say.
PROXY_URL = "http://127.0.0.1:9000/translate"
PROXY_ENV = "/etc/deepseek-proxy.env"

NUMERALS = {
    "null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht",
    "neun", "zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn",
    "sechzehn", "siebzehn", "achtzehn", "neunzehn", "zwanzig", "dreißig",
    "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig",
    "hundert", "tausend", "million", "milliarde", "erste", "zweite", "dritte",
    "vierte", "fünfte", "zehnte", "letzte", "beide", "viele", "wenige",
}


def _app_token():
    try:
        with open(PROXY_ENV, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("APP_TOKEN="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return None


def _cache_get(conn, word):
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS DictionaryFallback ("
            "word TEXT PRIMARY KEY, meaningAr TEXT, meaningEn TEXT, article TEXT, "
            "wordType TEXT, exampleSentence TEXT, createdAt TEXT)"
        )
        return conn.execute(
            "SELECT meaningAr, meaningEn, article, wordType, exampleSentence "
            "FROM DictionaryFallback WHERE LOWER(word)=LOWER(?)", (word,)
        ).fetchone()
    except Exception:
        return None


def _cache_put(conn, word, meaning_ar, meaning_en, article, word_type, example):
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS DictionaryFallback ("
            "word TEXT PRIMARY KEY, meaningAr TEXT, meaningEn TEXT, article TEXT, "
            "wordType TEXT, exampleSentence TEXT, createdAt TEXT)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO DictionaryFallback "
            "(word, meaningAr, meaningEn, article, wordType, exampleSentence, createdAt) "
            "VALUES (?,?,?,?,?,?,datetime('now'))",
            (word, meaning_ar, meaning_en, article, word_type, example),
        )
        conn.commit()
    except Exception:
        pass


def _deepseek_credentials():
    key = model = None
    try:
        with open(PROXY_ENV, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("DEEPSEEK_KEY="):
                    key = line.split("=", 1)[1].strip().strip('"').strip("'")
                elif line.startswith("DEEPSEEK_MODEL="):
                    model = line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return key, (model or "deepseek-chat")


def translate_with_deepseek(word):
    """Direct fallback when the proxy cannot answer.

    The proxy tries DeepSeek and then a Google key that is currently invalid, so a
    single DeepSeek hiccup turns into a hard failure. Calling the API directly with
    a strict prompt keeps the lookup working. The key still never leaves the server.
    """
    key, model = _deepseek_credentials()
    if not key:
        return None

    prompt = (
        f'German word: "{word}"\n'
        "Give its Arabic meaning as a learner of German would need it.\n"
        "Reply with JSON only, no other text:\n"
        '{"meaning":"the Arabic meaning, one to three words",'
        '"article":"der, die or das for nouns, otherwise null",'
        '"wordType":"noun, verb, adjective, numeral, adverb or other",'
        '"example":"a short German example sentence"}'
    )
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a precise German to Arabic dictionary. Reply with JSON only."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 300,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.deepseek.com/v1/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
    except Exception:
        return None

    content = content.strip()
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.lstrip().startswith("json"):
            content = content.lstrip()[4:]
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(content[start:end + 1])
    except Exception:
        return None

    meaning = (parsed.get("meaning") or "").strip()
    if not meaning:
        return None
    article = parsed.get("article")
    if isinstance(article, str) and article.strip().lower() in ("null", "none", ""):
        article = None
    return {
        "meaningAr": meaning,
        "article": article,
        "wordType": parsed.get("wordType"),
        "exampleSentence": parsed.get("example"),
        "allMeanings": [meaning],
    }


def translate_with_proxy(word):
    """Ask the DeepSeek proxy for a German to Arabic meaning. Returns a dict or None."""
    token = _app_token()
    if not token:
        return None
    payload = json.dumps({
        "mode": "translate",
        "word": word,
        "sourceLang": "de",
        "targetLang": "ar",
    }).encode("utf-8")
    req = urllib.request.Request(
        PROXY_URL, data=payload,
        headers={"Content-Type": "application/json", "X-App-Token": token},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    meanings = data.get("meanings") or []
    if not meanings:
        return None
    first = meanings[0] if isinstance(meanings[0], dict) else {"meaning": str(meanings[0])}
    return {
        "meaningAr": first.get("meaning") or first.get("meaningAr"),
        "article": first.get("article"),
        "wordType": first.get("wordType") or first.get("type"),
        "exampleSentence": first.get("example") or first.get("exampleSentence"),
        "allMeanings": [m.get("meaning") for m in meanings if isinstance(m, dict) and m.get("meaning")],
    }


def lookup(word, db_path="prisma/dev.db"):
    word_clean = word.strip(".,;:!?\"'()[]{}«»„“")
    if not word_clean:
        return {"error": "Empty word"}

    lemma = simplemma.lemmatize(word_clean, lang="de")

    result = {
        "originalWord": word_clean,
        "lemma": lemma,
        "article": None,
        "pluralForm": None,
        "meaningAr": None,
        "meaningEn": None,
        "wordType": "word",
        "exampleSentence": None,
        "source": None,
    }

    conn = None
    # 1. The book's own word lists come first and always win.
    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(db_path)
            rows = conn.execute(
                """
                SELECT germanWord, baseForm, article, pluralForm, meaningAr, meaningEn, wordType, exampleSentence, pdfPageRef
                FROM VocabularyItem
                WHERE LOWER(germanWord) = LOWER(?) OR LOWER(baseForm) = LOWER(?) OR LOWER(germanWord) LIKE ?
                ORDER BY pdfPageRef
                """,
                (word_clean, lemma, f"%{lemma}%"),
            ).fetchall()
            row = rows[0] if rows else None
            # A headword can exist as both a masculine and a feminine noun, as
            # Bekannte does. Report every variant so the popup can show both
            # instead of silently presenting the masculine one as the answer.
            if rows:
                seen = set()
                variants = []
                for r in rows:
                    key = (r[2] or "").lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    variants.append({
                        "article": r[2],
                        "meaningAr": r[4],
                        "pluralForm": r[3],
                        "wordType": r[6],
                        "exampleSentence": r[7],
                        "pdfPageRef": r[8],
                    })
                    if len(variants) >= 4:
                        break
                if len(variants) > 1:
                    result["variants"] = variants
            if row and row[4]:
                result["germanWord"] = row[0]
                result["baseForm"] = row[1] or lemma
                result["article"] = row[2]
                result["pluralForm"] = row[3]
                result["meaningAr"] = row[4]
                result["meaningEn"] = row[5]
                result["wordType"] = row[6] or "word"
                result["exampleSentence"] = row[7]
                result["source"] = "book"
            elif row:
                # Row exists but carries no Arabic meaning; remember what it had.
                result["germanWord"] = row[0]
                result["article"] = row[2] or None
                result["wordType"] = row[6] or "word"
        except Exception as e:
            result["db_error"] = str(e)

    # 2. Cached proxy answer, then a live proxy call.
    if not result["meaningAr"] and conn is not None:
        cached = _cache_get(conn, lemma) or _cache_get(conn, word_clean)
        if cached and cached[0]:
            result["meaningAr"] = cached[0]
            result["meaningEn"] = cached[1]
            result["article"] = result["article"] or cached[2]
            result["wordType"] = cached[3] or result["wordType"]
            result["exampleSentence"] = result["exampleSentence"] or cached[4]
            result["source"] = "ai-cached"
            result["notFromBook"] = True

    if not result["meaningAr"]:
        ai = translate_with_proxy(lemma)
        if not ai and lemma != word_clean:
            ai = translate_with_proxy(word_clean)
        if not ai:
            # Proxy unavailable or refused; ask DeepSeek directly.
            ai = translate_with_deepseek(lemma)
            if not ai and lemma != word_clean:
                ai = translate_with_deepseek(word_clean)
        if ai and ai.get("meaningAr"):
            result["meaningAr"] = ai["meaningAr"]
            result["article"] = result["article"] or ai.get("article")
            result["wordType"] = ai.get("wordType") or result["wordType"]
            result["exampleSentence"] = result["exampleSentence"] or ai.get("exampleSentence")
            result["source"] = "ai"
            result["notFromBook"] = True
            if ai.get("allMeanings"):
                result["allMeanings"] = ai["allMeanings"]
            if conn is not None:
                _cache_put(conn, lemma, ai["meaningAr"], None, ai.get("article"),
                           ai.get("wordType"), ai.get("exampleSentence"))

    # 3. Grammar hints only when nothing authoritative exists.
    if not result["article"]:
        low = lemma.lower()
        if low in NUMERALS:
            result["wordType"] = "numeral"
        elif word_clean[0].isupper():
            result["wordType"] = "noun"
            if low.endswith(("ung", "heit", "keit", "schaft", "tät", "tion", "ie")):
                result["article"] = "die"
            elif low.endswith(("chen", "lein", "ment", "um")):
                result["article"] = "das"
            elif low.endswith(("er", "ist", "or", "ismus")):
                result["article"] = "der"
        elif result["wordType"] in (None, "word"):
            if low.endswith("en"):
                result["wordType"] = "verb"
            elif low.endswith(("ig", "lich", "isch", "bar", "sam")):
                result["wordType"] = "adjective"

    if conn is not None:
        conn.close()

    return result


if __name__ == "__main__":
    if len(sys.argv) > 1:
        res = lookup(sys.argv[1])
        print(json.dumps(res, ensure_ascii=False))

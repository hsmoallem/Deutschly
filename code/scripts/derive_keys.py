#!/usr/bin/env python3
"""Derive the answer key for every exercise from the book's own rule or passage.

The book prints no answer key: pages 149 to 152 are blank writing space. So every
answer has to be worked out from something the book does print, either the grammar
rule for that lesson or the passage the questions ask about.

This script gives the model exactly that material and nothing else: the lesson's
grammar text, the exercise's passage, and the questions with their four options. It
asks for one option letter per question plus the sentence that proves it, so each
answer can be checked against the book rather than believed.

Results are written per exercise to a directory and are NOT applied here.
Apply them with apply_derived_keys.py after reading a sample.

Usage: derive_keys.py [--lesson N] [--limit N] [--workers N]
"""

import argparse
import concurrent.futures
import json
import os
import re
import sqlite3
import urllib.request

DB = "/var/www/deutschly/code/prisma/dev.db"
OUT = "/home/houssam/.hermes/cache/scratch/audit/keys"
ENV_FILE = "/etc/deepseek-proxy.env"
API = "https://api.deepseek.com/chat/completions"

PROMPT = """Du bist ein deutscher Grammatikpruefer fuer ein aegyptisches Lehrbuch.

Du bekommst:
1. Die Grammatikregel aus dem Buch (falls vorhanden).
2. Den Lesetext, auf den sich die Fragen beziehen (falls vorhanden).
3. Multiple-Choice-Fragen mit den vier Optionen, genau wie im Buch gedruckt.

Aufgabe: Bestimme fuer JEDE Frage die richtige Option.

Regeln:
- Antworte NUR mit einem JSON-Array, ohne Erklaerung davor oder danach.
- Ein Eintrag pro Frage, Form: {{"n": <Fragenummer>, "label": "a", "why": "<kurzer Beleg>"}}
- "label" ist genau ein Buchstabe: a, b, c oder d.
- "why" ist EIN kurzer deutscher Satz, der die Antwort aus der Regel oder aus dem
  Text belegt. Zitiere wenn moeglich die entscheidende Stelle.
- Wenn die Regel und der Text die Antwort NICHT belegen, setze "label" auf null und
  schreibe in "why", was fehlt. Rate nicht.

GRAMMATIKREGEL AUS DEM BUCH:
{grammar}

LESETEXT AUS DEM BUCH:
{passage}

FRAGEN:
{questions}
"""


def credentials():
    env = {}
    for line in open(ENV_FILE):
        line = line.strip()
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env.get("DEEPSEEK_KEY") or env.get("DEEPSEEK_API_KEY"), env.get("DEEPSEEK_MODEL") or "deepseek-chat"


def build_payloads(lesson=None, limit=None):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    sql = ("SELECT e.id, e.title, e.exerciseType, e.lessonId, l.grammarContent, "
           "COALESCE(e.passageText,''), l.lessonNumber, e.pdfPageRef "
           "FROM Exercise e JOIN Lesson l ON l.id=e.lessonId "
           "JOIN Question q ON q.exerciseId=e.id GROUP BY e.id ORDER BY l.lessonNumber, e.sequenceOrder")
    rows = cur.execute(sql).fetchall()
    if lesson:
        wanted = lesson if str(lesson).lower().startswith("lektion") else f"Lektion {lesson}"
        rows = [r for r in rows if str(r[6]).strip().lower() == wanted.strip().lower()]
    if limit:
        rows = rows[:limit]

    payloads = []
    for ex_id, title, etype, lesson_id, grammar, passage, lnum, page in rows:
        qs = cur.execute(
            "SELECT q.questionNumber, q.questionText FROM Question q WHERE q.exerciseId=? "
            "ORDER BY q.questionNumber", (ex_id,)).fetchall()
        lines = []
        for num, text in qs:
            opts = cur.execute(
                "SELECT choiceLabel, choiceText FROM Choice WHERE questionId=("
                "SELECT id FROM Question WHERE exerciseId=? AND questionNumber=?) "
                "ORDER BY choiceLabel", (ex_id, num)).fetchall()
            opt_txt = "   ".join(f"{lab}) {txt}" for lab, txt in opts)
            lines.append(f"{num}. {text}\n   {opt_txt}")
        payloads.append({
            "exerciseId": ex_id, "title": title, "type": etype, "lesson": lnum, "page": page,
            "grammar": (grammar or "")[:6000], "passage": (passage or "")[:8000],
            "questions": "\n".join(lines), "count": len(qs),
        })
    conn.close()
    return payloads


def ask(payload, key, model):
    prompt = PROMPT.format(grammar=payload["grammar"] or "(keine Regel im Buch)",
                           passage=payload["passage"] or "(kein Lesetext)",
                           questions=payload["questions"])
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": 4000,
    }).encode()
    req = urllib.request.Request(API, data=body, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    raw = json.loads(urllib.request.urlopen(req, timeout=240).read())
    text = raw["choices"][0]["message"]["content"]
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        return payload, None, text[:200]
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        return payload, None, f"json error: {exc}"
    return payload, parsed, None


def main():
    ap = argparse.ArgumentParser()
    # lessonNumber is text in the database, e.g. "Lektion 10"
    ap.add_argument("--lesson")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    key, model = credentials()
    if not key:
        raise SystemExit("no DeepSeek key")

    payloads = build_payloads(args.lesson, args.limit)
    print(f"  exercises to derive: {len(payloads)}  ({sum(p['count'] for p in payloads)} questions)")

    done = 0
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(ask, p, key, model): p for p in payloads}
        for fut in concurrent.futures.as_completed(futures):
            payload, parsed, err = fut.result()
            done += 1
            if err or parsed is None:
                failures.append((payload["lesson"], payload["page"], payload["title"], err))
                print(f"  [{done}/{len(payloads)}] FAILED p{payload['page']} {payload['title'][:34]}: {err}")
                continue
            path = os.path.join(OUT, f"{payload['exerciseId']}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"exerciseId": payload["exerciseId"], "title": payload["title"],
                           "lesson": payload["lesson"], "page": payload["page"],
                           "count": payload["count"], "answers": parsed}, fh,
                          ensure_ascii=False, indent=1)
            answered = sum(1 for a in parsed if a.get("label"))
            print(f"  [{done}/{len(payloads)}] p{payload['page']:<4} {answered}/{payload['count']} answered  {payload['title'][:38]}")

    print(f"\n  written to {OUT}")
    if failures:
        print(f"  failures: {len(failures)}")
        for f in failures[:8]:
            print(f"     L{f[0]} p{f[1]}: {f[3]}")


if __name__ == "__main__":
    main()

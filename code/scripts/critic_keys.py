#!/usr/bin/env python3
"""Second opinion on every derived answer. Disagreements are never applied.

The first pass reads the question and picks an option. This pass does the opposite:
it is handed a question, its options and a proposed answer, and asked to find the
error, paying attention to the things a first read gets wrong, such as a collective
noun like 'Familie Mueller' taking a singular verb.

Answers that survive both passes are applied. Answers where the two passes disagree
go into a review file with both opinions, so nothing is silently guessed.

Usage: critic_keys.py [--lesson 10] [--workers 3]
"""

import argparse
import concurrent.futures
import glob
import json
import os
import re
import sqlite3
import urllib.request

DB = "/var/www/deutschly/code/prisma/dev.db"
KEYS_DIR = "/home/houssam/.hermes/cache/scratch/audit/keys"
REVIEW = os.path.join(KEYS_DIR, "NEEDS_REVIEW.md")
ENV_FILE = "/etc/deepseek-proxy.env"
API = "https://api.deepseek.com/chat/completions"

PROMPT = """Pruefe eine Antwort auf eine deutsche Grammatikfrage. Sei streng.

Achte besonders auf:
- Subjekt-Verb-Kongruenz, auch bei Sammelbegriffen ("Familie Mueller" ist Singular)
- Kasus nach Praepositionen und Verben
- Singular und Plural der Optionen selbst (eine falsche Endung kann eine Option
  unmoeglich machen, auch wenn die Bedeutung passt)
- Tempus und Modus

Antworte NUR mit JSON, ohne Text davor oder danach:
{{"verdict": "ok"}} wenn die vorgeschlagene Antwort richtig ist,
{{"verdict": "wrong", "label": "b", "why": "<kurzer Grund>"}} wenn sie falsch ist,
{{"verdict": "unsure", "why": "<was fehlt>"}} wenn du es nicht sicher entscheiden kannst.

FRAGE: {question}
OPTIONEN: {options}
VORGESCHLAGENE ANTWORT: {label}

REGEL AUS DEM BUCH (falls vorhanden):
{grammar}
"""


def credentials():
    env = {}
    for line in open(ENV_FILE):
        line = line.strip()
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env.get("DEEPSEEK_KEY") or env.get("DEEPSEEK_API_KEY"), env.get("DEEPSEEK_MODEL") or "deepseek-chat"


def ask(key, model, question, options, label, grammar):
    prompt = PROMPT.format(question=question, options=options, label=label, grammar=grammar or "(keine)")
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}],
                       "temperature": 0, "max_tokens": 300}).encode()
    req = urllib.request.Request(API, data=body, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    text = json.loads(urllib.request.urlopen(req, timeout=180).read())["choices"][0]["message"]["content"]
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return {"verdict": "unsure", "why": "no json"}
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return {"verdict": "unsure", "why": "bad json"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lesson")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()

    key, model = credentials()
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    jobs = []
    for path in sorted(glob.glob(os.path.join(KEYS_DIR, "*.json"))):
        data = json.load(open(path, encoding="utf-8"))
        if args.lesson and not str(data.get("lesson", "")).endswith(str(args.lesson)):
            continue
        grammar = cur.execute("SELECT grammarContent FROM Lesson WHERE id=("
                              "SELECT lessonId FROM Exercise WHERE id=?)",
                              (data["exerciseId"],)).fetchone()
        grammar = (grammar[0] if grammar else "")[:3000]
        for ans in data.get("answers", []):
            label = (ans.get("label") or "").strip().lower()
            if label not in ("a", "b", "c", "d"):
                continue
            row = cur.execute("SELECT id, questionText FROM Question WHERE exerciseId=? AND questionNumber=?",
                              (data["exerciseId"], ans["n"])).fetchone()
            if not row:
                continue
            opts = cur.execute("SELECT choiceLabel, choiceText FROM Choice WHERE questionId=? "
                               "ORDER BY choiceLabel", (row[0],)).fetchall()
            jobs.append({"path": path, "exerciseId": data["exerciseId"], "page": data.get("page"),
                         "title": data.get("title"), "num": ans["n"], "label": label,
                         "why_first": ans.get("why", ""), "qid": row[0], "question": row[1],
                         "options": "   ".join(f"{l}) {t}" for l, t in opts), "grammar": grammar})

    print(f"  answers to check: {len(jobs)}")
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(ask, key, model, j["question"], j["options"], j["label"], j["grammar"]): j
                   for j in jobs}
        for i, fut in enumerate(concurrent.futures.as_completed(futures), 1):
            job = futures[fut]
            try:
                verdict = fut.result()
            except Exception as exc:
                verdict = {"verdict": "unsure", "why": str(exc)[:80]}
            results[(job["exerciseId"], job["num"])] = (job, verdict)
            if i % 40 == 0:
                print(f"     checked {i}/{len(jobs)}")

    confirmed, wrong, unsure = [], [], []
    for (ex_id, num), (job, verdict) in results.items():
        v = (verdict.get("verdict") or "").lower()
        if v == "ok":
            confirmed.append(job | {"label": job["label"]})
        elif v == "wrong" and (verdict.get("label") or "").lower() in ("a", "b", "c", "d"):
            wrong.append(job | {"correct": verdict["label"].lower(), "why": verdict.get("why", "")})
        else:
            unsure.append(job | {"why": verdict.get("why", "")})

    with open(os.path.join(KEYS_DIR, "CRITIC.json"), "w", encoding="utf-8") as fh:
        json.dump({"confirmed": [{"exerciseId": j["exerciseId"], "num": j["num"], "label": j["label"]} for j in confirmed],
                   "corrected": [{"exerciseId": j["exerciseId"], "num": j["num"], "label": j["correct"],
                                  "why": j["why"]} for j in wrong],
                   "unsure": [{"exerciseId": j["exerciseId"], "num": j["num"],
                               "label": j["label"], "why": j["why"]} for j in unsure]}, fh, indent=1)

    lines = ["# Answers that need a human eye\n"]
    for j in wrong:
        lines.append(f"- Lektion, page {j['page']}, Q{j['num']}: first pass said **{j['label']}**, "
                     f"second pass says **{j['correct']}** ({j['why']}). Question: {j['question'][:90]}")
    for j in unsure:
        lines.append(f"- page {j['page']}, Q{j['num']}: undecided, first pass said {j['label']} "
                     f"({j['why']}). Question: {j['question'][:90]}")
    with open(REVIEW, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(f"\n  confirmed by both passes : {len(confirmed)}")
    print(f"  corrected by second pass : {len(wrong)}")
    print(f"  undecided                : {len(unsure)}")
    print(f"  review file              : {REVIEW}")
    conn.close()


if __name__ == "__main__":
    main()

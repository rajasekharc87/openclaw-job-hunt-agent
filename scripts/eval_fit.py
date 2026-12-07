"""Evaluate how well the LLM labels job fit (Strong / Possible / Stretch) against YOUR labels.

Workflow:
  1. python eval_fit.py collect --n 60      -> data/eval/eval_set.csv (real jobs, empty my_label column)
  2. Open the CSV in Excel / VS Code and fill my_label for each row: S, P or X  (Strong / Possible / Stretch)
  3. python eval_fit.py run                 -> asks Gemini with prompts/fit_v1.txt, prints accuracy + confusion matrix
  4. Copy fit_v1.txt to fit_v2.txt, improve the rules, then: python eval_fit.py run --prompt fit_v2
  5. python eval_fit.py history             -> compare all runs

Options for run: --model google model id (default gemini-2.5-flash), --limit N (test on fewer rows), --mock (offline test)
"""
import argparse
import csv
import json
import random
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from common import CONFIG_DIR, DATA_DIR, ROOT, load_secrets

EVAL_DIR = DATA_DIR / "eval"
EVAL_SET = EVAL_DIR / "eval_set.csv"
HISTORY = EVAL_DIR / "history.csv"
PROMPTS = ROOT / "prompts"
LABELS = ["Strong", "Possible", "Stretch"]
SHORT = {"s": "Strong", "strong": "Strong", "p": "Possible", "possible": "Possible", "x": "Stretch", "stretch": "Stretch"}
FIELDS = ["id", "source", "title", "company", "location", "url", "description", "my_label", "my_note"]


def read_rows(path):
    """Read the eval CSV however Excel saved it: comma / semicolon / tab, UTF-8 or Windows encoding."""
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    header = text.splitlines()[0] if text else ""
    delim = max([",", ";", "\t"], key=header.count)
    import io
    rows = list(csv.DictReader(io.StringIO(text), delimiter=delim))
    return [{(k or "").strip(): (v or "") for k, v in r.items()} for r in rows]


def run_json(script):
    r = subprocess.run([sys.executable, str(Path(__file__).parent / script), "--json", "--all"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    try:
        data = json.loads(r.stdout)
        return data.get("all") or data.get("top", [])
    except Exception:
        print(f"[warn] {script} gave no JSON: {(r.stderr or r.stdout)[-200:]}")
        return []


def collect(n):
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    existing = {}
    if EVAL_SET.exists():
        existing = {r["id"]: r for r in read_rows(EVAL_SET)}
    rows = []
    for j in run_json("job_search.py"):
        rows.append(dict(id=f"adz:{j['id']}", source="adzuna", title=j["title"], company=j["company"],
                         location=j["location"], url=j["url"], description=j.get("snippet", "")))
    for j in run_json("ats_search.py"):
        rows.append(dict(id=j["id"], source=j["ats"], title=j["title"], company=j["company"],
                         location=j["location"], url=j["url"], description=""))
    new = [r for r in rows if r["id"] not in existing]
    random.shuffle(new)
    merged = list(existing.values()) + [dict(r, my_label="", my_note="") for r in new[: max(0, n - len(existing))]]
    with open(EVAL_SET, "w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig = opens cleanly in Excel
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in merged)
    print(f"{len(merged)} jobs in {EVAL_SET}  ({len(merged) - len(existing)} new).")
    print("Now fill the my_label column: S = Strong, P = Possible, X = Stretch. Save the file, then run: eval_fit.py run")


def ask_gemini(prompt, model, key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}).encode()
    for attempt in range(4):
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                text = json.load(r)["candidates"][0]["content"]["parts"][0]["text"]
            out = json.loads(text)
            label = SHORT.get(str(out.get("label", "")).strip().lower())
            return label or "Invalid", out.get("reason", "")
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            return "Error", f"HTTP {e.code}"
        except Exception as e:
            return "Error", str(e)[:120]
    return "Error", "retries exhausted"


def run(prompt_name, model, limit, mock):
    if not EVAL_SET.exists():
        sys.exit("No eval set yet. Run: eval_fit.py collect")
    rows = [r for r in read_rows(EVAL_SET) if SHORT.get(r.get("my_label", "").strip().lower())]
    if not rows:
        sys.exit("No labelled rows. Fill my_label with S / P / X and save the CSV.")
    if limit:
        rows = rows[:limit]
    template = (PROMPTS / f"{prompt_name}.txt").read_text(encoding="utf-8")
    resume_path = CONFIG_DIR / "resume.md"
    resume = resume_path.read_text(encoding="utf-8")[:4000] if resume_path.exists() else "(resume.md missing)"
    key = load_secrets().get("GEMINI_API_KEY", "")
    if not key and not mock:
        sys.exit("Missing GEMINI_API_KEY in config/secrets.env")

    preds = []
    for i, r in enumerate(rows, 1):
        truth = SHORT[r["my_label"].strip().lower()]
        if mock:
            pred, reason = random.choice(LABELS + [truth] * 3), "mock"
        else:
            prompt = template.format(resume=resume, title=r["title"], company=r["company"],
                                     location=r["location"], description=r["description"] or "(not available)")
            pred, reason = ask_gemini(prompt, model, key)
            time.sleep(0.3)
        preds.append(dict(id=r["id"], title=r["title"], company=r["company"], truth=truth, pred=pred, reason=reason))
        print(f"\r{i}/{len(rows)} evaluated", end="", flush=True)
    print()

    scored = [p for p in preds if p["pred"] in LABELS]
    correct = sum(p["pred"] == p["truth"] for p in scored)
    acc = correct / len(scored) if scored else 0
    print(f"\n=== {prompt_name} on {model}: accuracy {acc:.0%}  ({correct}/{len(scored)} correct, "
          f"{len(preds) - len(scored)} errors/invalid) ===\n")

    # confusion matrix: rows = your label, columns = model label
    header = "you / model"
    print(f"{header:14}" + "".join(f"{l:>10}" for l in LABELS))
    for t in LABELS:
        print(f"{t:14}" + "".join(f"{sum(1 for p in scored if p['truth'] == t and p['pred'] == m):>10}" for m in LABELS))
    print()
    for l in LABELS:
        tp = sum(1 for p in scored if p["truth"] == l and p["pred"] == l)
        pp = sum(1 for p in scored if p["pred"] == l)
        ap = sum(1 for p in scored if p["truth"] == l)
        prec = tp / pp if pp else 0
        rec = tp / ap if ap else 0
        print(f"{l:9} precision {prec:.0%}  recall {rec:.0%}  (you labelled {ap})")

    wrong = [p for p in scored if p["pred"] != p["truth"]]
    if wrong:
        print(f"\nMismatches ({len(wrong)}) - read these to improve the prompt:")
        for p in wrong[:20]:
            print(f"- {p['title']} - {p['company']}: you={p['truth']}, model={p['pred']} | {p['reason']}")

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    out = EVAL_DIR / f"predictions_{prompt_name}_{datetime.now():%Y%m%d_%H%M}.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(preds[0].keys()))
        w.writeheader(); w.writerows(preds)
    new_file = not HISTORY.exists()
    with open(HISTORY, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["when", "prompt", "model", "n", "accuracy", "mock"])
        w.writerow([stamp, prompt_name, model, len(scored), f"{acc:.3f}", int(mock)])
    print(f"\nSaved predictions: {out.name}. Run history: {HISTORY.name}")


def history():
    if not HISTORY.exists():
        sys.exit("No runs yet.")
    with open(HISTORY, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            tag = " (mock)" if r.get("mock") == "1" else ""
            print(f"{r['when']}  {r['prompt']:10} {r['model']:22} n={r['n']:>3}  accuracy={float(r['accuracy']):.0%}{tag}")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("collect"); p.add_argument("--n", type=int, default=60)
    p = sp.add_parser("run")
    p.add_argument("--prompt", default="fit_v1"); p.add_argument("--model", default="gemini-2.5-flash")
    p.add_argument("--limit", type=int, default=0); p.add_argument("--mock", action="store_true")
    sp.add_parser("history")
    a = ap.parse_args()
    if a.cmd == "collect":
        collect(a.n)
    elif a.cmd == "run":
        run(a.prompt, a.model, a.limit, a.mock)
    else:
        history()


if __name__ == "__main__":
    main()

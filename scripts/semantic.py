"""Semantic fit score: compare your resume with job descriptions by MEANING (embeddings), not keywords.
This is the "retrieval" half of RAG: chunk -> embed -> cosine similarity -> best matching chunks.

Usage:
  python semantic.py models               # list embedding models your Gemini key can use
  python semantic.py resume               # chunk + embed config/resume.md (cached)
  python semantic.py eval                 # score the 60 labelled jobs and test against YOUR labels
  python semantic.py top --n 10           # most / least similar labelled jobs + which resume chunk matched
Options: --model gemini-embedding-001 (default)   --mock (offline test, fake vectors)
"""
import argparse
import hashlib
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request

from common import CONFIG_DIR, DATA_DIR, load_secrets
from eval_fit import EVAL_SET, SHORT, read_rows

EMB_DIR = DATA_DIR / "embeddings"
API = "https://generativelanguage.googleapis.com/v1beta"
LABELS = ["Strong", "Possible", "Stretch"]


# ---------- embeddings ----------
def mock_vec(text, dim=64):
    """Offline fake embedding: bag of hashed words (lets the code run without the API)."""
    v = [0.0] * dim
    for w in re.findall(r"[a-z]+", text.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % dim] += 1
    return v


def embed_batch(texts, model, key, task, mock=False):
    if mock:
        return [mock_vec(t) for t in texts]
    out = []
    for i in range(0, len(texts), 50):  # API batch limit safety
        chunk = texts[i:i + 50]
        body = json.dumps({"requests": [{"model": f"models/{model}", "content": {"parts": [{"text": t[:8000]}]},
                                         "taskType": task} for t in chunk]}).encode()
        req = urllib.request.Request(f"{API}/models/{model}:batchEmbedContents", data=body,
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    out += [e["values"] for e in json.load(r)["embeddings"]]
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 503) and attempt < 3:
                    time.sleep(5 * (attempt + 1)); continue
                sys.exit(f"Embedding API error {e.code}: {e.read()[:300]!r}\nTry: python semantic.py models")
    return out


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


# ---------- resume chunks ----------
HEADING = re.compile(r"^(#+\s|[A-Z][A-Z &/,\-]{3,}:?$|[A-Za-z][A-Za-z &/\-]{2,40}:$)")


def chunk_resume(text, target=500):
    """Split into chunks at section headings (ALL CAPS lines, '# ...', 'Something:'), max ~500 chars each.
    Works for resumes pasted from PDF, which usually have single line breaks and no blank lines."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    chunks, cur, section = [], [], ""
    for line in lines:
        if HEADING.match(line):
            if cur:
                chunks.append(" ".join(cur)); cur = []
            section = line.strip("#: ").strip()
            cur = [f"[{section}]"]
            continue
        if sum(len(x) for x in cur) + len(line) > target and len(cur) > 1:
            chunks.append(" ".join(cur))
            cur = [f"[{section}]"] if section else []
        cur.append(line)
    if cur:
        chunks.append(" ".join(cur))
    return [c for c in chunks if len(c) > 40]


def resume_vectors(model, key, mock, rebuild=False):
    EMB_DIR.mkdir(parents=True, exist_ok=True)
    text = (CONFIG_DIR / "resume.md").read_text(encoding="utf-8")
    digest = hashlib.md5((text + model + str(mock) + "chunker-v2").encode()).hexdigest()
    cache = EMB_DIR / "resume.json"
    if cache.exists() and not rebuild:
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("digest") == digest:
            return data["chunks"], data["vectors"]
    chunks = chunk_resume(text)
    vecs = embed_batch(chunks, model, key, "RETRIEVAL_DOCUMENT", mock)
    cache.write_text(json.dumps({"digest": digest, "chunks": chunks, "vectors": vecs}), encoding="utf-8")
    return chunks, vecs


def job_vectors(rows, model, key, mock):
    cache_f = EMB_DIR / f"jobs_{model}{'_mock' if mock else ''}.json"
    cache = json.loads(cache_f.read_text(encoding="utf-8")) if cache_f.exists() else {}
    todo = [r for r in rows if r["id"] not in cache]
    texts = [f"{r['title']} at {r['company']}. {r.get('description', '')}" for r in todo]
    if todo:
        for r, v in zip(todo, embed_batch(texts, model, key, "RETRIEVAL_QUERY", mock)):
            cache[r["id"]] = v
        cache_f.write_text(json.dumps(cache), encoding="utf-8")
    return cache


def score(job_vec, res_vecs):
    sims = sorted((cosine(job_vec, rv), i) for i, rv in enumerate(res_vecs))[::-1]
    top3 = [s for s, _ in sims[:3]]
    return sum(top3) / len(top3), sims[0][1]  # mean of 3 best chunks, index of best chunk


# ---------- commands ----------
def cmd_models(key):
    req = urllib.request.Request(f"{API}/models?pageSize=200", headers={"x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=30) as r:
        for m in json.load(r).get("models", []):
            if "embedContent" in m.get("supportedGenerationMethods", []):
                print(m["name"].replace("models/", ""))


def labelled_scores(model, key, mock):
    rows = [r for r in read_rows(EVAL_SET) if SHORT.get(r.get("my_label", "").strip().lower())]
    if not rows:
        sys.exit("No labelled rows in data/eval/eval_set.csv")
    chunks, rvecs = resume_vectors(model, key, mock)
    jv = job_vectors(rows, model, key, mock)
    out = []
    for r in rows:
        s, best = score(jv[r["id"]], rvecs)
        out.append(dict(title=r["title"], company=r["company"], truth=SHORT[r["my_label"].strip().lower()],
                        score=s, best_chunk=chunks[best], has_desc=bool(r.get("description"))))
    return out


def cmd_eval(model, key, mock):
    res = labelled_scores(model, key, mock)
    print(f"\nSemantic similarity (resume vs job) on {len(res)} labelled jobs - model {model}{' (MOCK)' if mock else ''}\n")
    for l in LABELS:
        s = [x["score"] for x in res if x["truth"] == l]
        if s:
            print(f"  {l:9} n={len(s):>2}  mean={sum(s)/len(s):.3f}  min={min(s):.3f}  max={max(s):.3f}")
    # pairwise ranking: how often does a higher-labelled job score higher than a lower-labelled one?
    rank = {"Strong": 2, "Possible": 1, "Stretch": 0}
    pairs = good = 0
    for a in res:
        for b in res:
            if rank[a["truth"]] > rank[b["truth"]]:
                pairs += 1; good += (a["score"] > b["score"]) + 0.5 * (a["score"] == b["score"])
    print(f"\n  Ranking quality: {good/pairs:.0%} of (better-fit, worse-fit) job pairs are ordered correctly"
          f"  (50% = random, 100% = perfect)")
    # best two thresholds -> 3 labels
    scores = sorted({round(x["score"], 4) for x in res})
    best = (0, None, None)
    for i, lo in enumerate(scores):
        for hi in scores[i:]:
            acc = sum((("Strong" if x["score"] >= hi else "Possible" if x["score"] >= lo else "Stretch") == x["truth"])
                      for x in res) / len(res)
            if acc > best[0]:
                best = (acc, lo, hi)
    print(f"  Best thresholds: Stretch < {best[1]:.3f} <= Possible < {best[2]:.3f} <= Strong  ->  accuracy {best[0]:.0%}")
    print("  (Thresholds are fitted on these same labelled jobs, so this is optimistic - compare with fit_v2's 92%.)")
    no_desc = sum(not x["has_desc"] for x in res)
    if no_desc:
        print(f"  Note: {no_desc} jobs have no description (career-board titles only) - their scores are less reliable.")


def cmd_top(model, key, mock, n):
    res = sorted(labelled_scores(model, key, mock), key=lambda x: x["score"], reverse=True)
    for title, part in (("MOST similar to your resume", res[:n]), ("LEAST similar", res[-n:])):
        print(f"\n{title}:")
        for x in part:
            chunk = x["best_chunk"].replace("\n", " ")[:90]
            print(f"  {x['score']:.3f}  [{x['truth']:8}] {x['title'][:55]} - {x['company']}\n         matched: \"{chunk}...\"")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["models", "resume", "eval", "top"])
    ap.add_argument("--model", default="gemini-embedding-001")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    a = ap.parse_args()
    key = load_secrets().get("GEMINI_API_KEY", "")
    if not key and not a.mock:
        sys.exit("Missing GEMINI_API_KEY in config/secrets.env")
    if a.cmd == "models":
        cmd_models(key)
    elif a.cmd == "resume":
        chunks, vecs = resume_vectors(a.model, key, a.mock, a.rebuild)
        print(f"Resume split into {len(chunks)} chunks, each embedded into {len(vecs[0])} numbers.\n")
        for i, c in enumerate(chunks, 1):
            print(f"[{i}] {c[:110].replace(chr(10), ' ')}...")
    elif a.cmd == "eval":
        cmd_eval(a.model, key, a.mock)
    else:
        cmd_top(a.model, key, a.mock, a.n)


if __name__ == "__main__":
    main()

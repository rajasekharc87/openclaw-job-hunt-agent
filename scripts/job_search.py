"""Find new jobs from the free Adzuna API, score them against profile.json, skip ones already sent.

Usage:
  python3 job_search.py              # new jobs only, Markdown digest
  python3 job_search.py --all        # include jobs already seen
  python3 job_search.py --json       # machine-readable output
  python3 job_search.py --mock       # offline test with sample data (no key needed)
"""
import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from common import db, load_profile, load_secrets

API = "https://api.adzuna.com/v1/api/jobs/{country}/search/1"

MOCK = [
    {"id": "m1", "title": "GenAI Engineer - RAG & Agents", "company": {"display_name": "Acme AI"},
     "location": {"display_name": "Hyderabad"}, "description": "Build LLM agents with n8n, RAG, Python.",
     "redirect_url": "https://example.com/1", "created": "2026-12-04T10:00:00Z"},
    {"id": "m2", "title": "AI Automation Specialist", "company": {"display_name": "OpsCo"},
     "location": {"display_name": "Remote"}, "description": "Automation with n8n and chatbots for operations teams.",
     "redirect_url": "https://example.com/2", "created": "2026-12-04T09:00:00Z"},
    {"id": "m3", "title": "Principal Scientist, LLM", "company": {"display_name": "BigLab"},
     "location": {"display_name": "Bangalore"}, "description": "PhD required.",
     "redirect_url": "https://example.com/3", "created": "2026-12-04T08:00:00Z"},
]


def fetch(profile, secrets):
    app_id, app_key = secrets.get("ADZUNA_APP_ID"), secrets.get("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        sys.exit("Missing ADZUNA_APP_ID / ADZUNA_APP_KEY in config/secrets.env (free at developer.adzuna.com)")
    def one(role, where):
        params = {
            "app_id": app_id, "app_key": app_key, "what": role,
            "results_per_page": profile.get("results_per_query", 20),
            "max_days_old": profile.get("max_days_old", 2),
            "sort_by": "date", "content-type": "application/json",
        }
        if where.lower() != "remote":
            params["where"] = where
        else:
            params["what"] = f"{role} remote"
        url = API.format(country=profile["country"]) + "?" + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                return json.load(r).get("results", [])
        except Exception as e:  # keep going if one query fails
            print(f"<!-- query failed: {role} / {where}: {e} -->", file=sys.stderr)
            return []
    pairs = [(r, w) for r in profile["target_roles"] for w in profile["locations"]]
    jobs = {}
    with ThreadPoolExecutor(max_workers=8) as ex:  # all queries at once = fast
        for batch in ex.map(lambda p: one(*p), pairs):
            for j in batch:
                jobs[str(j["id"])] = j
    return list(jobs.values())


def score(job, profile):
    text = f"{job.get('title', '')} {job.get('description', '')}".lower()
    if any(k.lower() in text for k in profile["exclude_keywords"]):
        return None
    if not any(re.search(r"\b" + re.escape(k.lower()) + r"\b", text) for k in profile["must_have_any"]):
        return None
    s = sum(w for k, w in profile["boost_keywords"].items() if k.lower() in text)
    title = job.get("title", "").lower()
    s += sum(2 for r in profile["target_roles"] if r.lower() in title)  # title match counts extra
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--mock", action="store_true")
    a = ap.parse_args()

    profile = load_profile()
    raw = MOCK if a.mock else fetch(profile, load_secrets())
    conn = db()

    picked = []
    for j in raw:
        s = score(j, profile)
        if s is None:
            continue
        jid = str(j["id"])
        seen = conn.execute("SELECT 1 FROM seen_jobs WHERE job_id=?", (jid,)).fetchone()
        if seen and not a.all:
            continue
        picked.append({
            "id": jid, "score": s, "title": j.get("title", "").strip(),
            "company": j.get("company", {}).get("display_name", "?"),
            "location": j.get("location", {}).get("display_name", "?"),
            "url": j.get("redirect_url", ""), "posted": j.get("created", "")[:10],
            "snippet": re.sub(r"\s+", " ", j.get("description", ""))[:220],
        })

    picked.sort(key=lambda x: x["score"], reverse=True)
    top = picked[: profile.get("top_n_in_digest", 7)]
    for p in top:  # only mark what we actually show, so nothing is lost
        conn.execute("INSERT OR IGNORE INTO seen_jobs(job_id,title,company,location,url,score) VALUES(?,?,?,?,?,?)",
                     (p["id"], p["title"], p["company"], p["location"], p["url"], p["score"]))
    conn.commit()

    if a.json:
        print(json.dumps({"found": len(picked), "top": top, "all": picked}, indent=2))
        return
    if not top:
        print("No new matching jobs today.")
        return
    print(f"Top {len(top)} new jobs (out of {len(picked)} matches):\n")
    for i, p in enumerate(top, 1):
        print(f"{i}. {p['title']} - {p['company']} ({p['location']}) | score {p['score']} | posted {p['posted']}")
        print(f"   {p['url']}")
        print(f"   {p['snippet']}...\n")


if __name__ == "__main__":
    main()

"""Find REAL jobs on company career boards (Greenhouse, Lever, Ashby) via their free public APIs.
Every link comes straight from the company's own job board - nothing is guessed by the AI.
These boards usually allow applying without creating an account.

Usage:
  python ats_search.py              # new matching jobs (India / remote), Markdown
  python ats_search.py --all        # include jobs already shown
  python ats_search.py --json
  python ats_search.py --check      # which company boards exist (prune config/ats_companies.json)
  python ats_search.py --mock       # offline test
"""
import argparse
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from common import CONFIG_DIR, db, load_profile

APIS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{c}/jobs",
    "lever": "https://api.lever.co/v0/postings/{c}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{c}",
}
INDIA = re.compile(r"india|hyderabad|bengaluru|bangalore|chennai|pune|mumbai|gurgaon|gurugram|noida|delhi", re.I)
# "Remote" only counts when it is worldwide / APAC - not "Remote - Chicago" (US-only remote)
GLOBAL_REMOTE = re.compile(r"^\W*(remote|anywhere|worldwide|global)(\W+(worldwide|global|anywhere|apac|asia|asia[- ]pacific))?\W*$", re.I)
NON_TECH = re.compile(r"\b(seller|sales|account executive|account manager|recruiter|marketing|counsel|legal|business development)\b", re.I)
SENIOR = re.compile(r"\b(staff|principal|director|architect|distinguished|vp)\b", re.I)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "job-agent/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def fetch_board(ats, company):
    """Return (status, [normalised jobs])."""
    try:
        data = get(APIS[ats].format(c=company))
    except Exception as e:
        return ("NOT FOUND" if "404" in str(e) else f"ERROR {e}"), []
    jobs = []
    if ats == "greenhouse":
        for j in data.get("jobs", []):
            jobs.append((f"gh:{company}:{j['id']}", j.get("title", ""), (j.get("location") or {}).get("name", ""),
                         j.get("absolute_url", ""), j.get("updated_at", "")[:10]))
    elif ats == "lever":
        for j in data if isinstance(data, list) else []:
            cat = j.get("categories") or {}
            loc = cat.get("location") or ", ".join(cat.get("allLocations") or [])
            jobs.append((f"lv:{company}:{j['id']}", j.get("text", ""), loc, j.get("hostedUrl", ""), ""))
    elif ats == "ashby":
        for j in data.get("jobs", []):
            if j.get("isListed") is False:
                continue
            loc = j.get("location", "") + (" Remote" if j.get("isRemote") else "")
            jobs.append((f"as:{company}:{j['id']}", j.get("title", ""), loc, j.get("jobUrl", ""),
                         (j.get("publishedAt") or "")[:10]))
    return "OK", [dict(id=i, company=company, title=t, location=l, url=u, posted=p, ats=ats) for i, t, l, u, p in jobs]


def matches(job, profile):
    title = job["title"].lower()
    loc = job["location"] or ""
    if not (INDIA.search(loc) or GLOBAL_REMOTE.match(loc)):
        return False
    if NON_TECH.search(title):
        return False
    if any(k.lower() in title for k in profile["exclude_keywords"]):
        return False
    words = [r.lower() for r in profile["target_roles"]] + [k.lower() for k in profile["must_have_any"]]
    return any(re.search(r"\b" + re.escape(w) + r"\b", title) for w in words)


def fit(job):
    return "Stretch" if SENIOR.search(job["title"]) else "Possible"


MOCK = {("greenhouse", "demo"): ("OK", [
    dict(id="gh:demo:1", company="demo", title="AI Automation Engineer", location="Bengaluru, India",
         url="https://boards.greenhouse.io/demo/jobs/1", posted="2026-12-05", ats="greenhouse"),
    dict(id="gh:demo:2", company="demo", title="Senior Staff ML Engineer", location="Hyderabad",
         url="https://boards.greenhouse.io/demo/jobs/2", posted="2026-12-05", ats="greenhouse"),
    dict(id="gh:demo:3", company="demo", title="GenAI Engineer", location="San Francisco",
         url="https://boards.greenhouse.io/demo/jobs/3", posted="2026-12-05", ats="greenhouse")])}


def main():
    ap = argparse.ArgumentParser()
    for f in ("all", "json", "check", "mock"):
        ap.add_argument(f"--{f}", action="store_true")
    a = ap.parse_args()
    profile = load_profile()

    if a.mock:
        boards = [("greenhouse", "demo")]
        results = [MOCK[b] for b in boards]
    else:
        cfg = json.loads((CONFIG_DIR / "ats_companies.json").read_text(encoding="utf-8"))
        boards = [(ats, c) for ats in APIS for c in cfg.get(ats, [])]
        with ThreadPoolExecutor(max_workers=12) as ex:  # parallel = fast
            results = list(ex.map(lambda b: fetch_board(*b), boards))

    if a.check:
        for (ats, c), (status, jobs) in zip(boards, results):
            print(f"{status:10} {ats:10} {c:35} {len(jobs)} jobs")
        return

    conn = db()
    picked = []
    for status, jobs in results:
        for j in jobs:
            if not matches(j, profile):
                continue
            if not a.all and conn.execute("SELECT 1 FROM seen_jobs WHERE job_id=?", (j["id"],)).fetchone():
                continue
            j["fit_hint"] = fit(j)
            picked.append(j)
    picked.sort(key=lambda j: j["posted"], reverse=True)          # newest first
    picked.sort(key=lambda j: j["fit_hint"] != "Possible")        # then Possible before Stretch
    top = picked[: profile.get("top_n_in_digest", 7)]
    for j in top:
        conn.execute("INSERT OR IGNORE INTO seen_jobs(job_id,title,company,location,url,score) VALUES(?,?,?,?,?,?)",
                     (j["id"], j["title"], j["company"], j["location"], j["url"], 0))
    conn.commit()

    if a.json:
        print(json.dumps({"found": len(picked), "top": top, "all": picked}, indent=2))
        return
    if not top:
        print("No new matching jobs on company career boards.")
        return
    print(f"Company career-board jobs (easy apply, no login usually) - {len(top)} of {len(picked)}:\n")
    for i, j in enumerate(top, 1):
        print(f"{i}. {j['title']} - {j['company']} ({j['location']}) | {j['ats']} | fit hint: {j['fit_hint']}")
        print(f"   {j['url']}\n")


if __name__ == "__main__":
    main()

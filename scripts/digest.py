"""One command for the whole job digest: Gmail + company career boards + Adzuna.
The agent runs ONLY this for "any new jobs?" and the daily schedule, so it can't skip a source
or replace real results with web-search guesses.

Usage:
  python digest.py            # new items only
  python digest.py --all      # include items already shown
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = [
    ("APPLICATIONS YOU SENT FROM GMAIL DRAFTS (tracker sync)", "send_email.py sync"),
    ("REPLY DRAFTS SAVED IN YOUR GMAIL (recruiter / interview emails - edit if needed, tap Send)", "reply_drafter.py --days 3"),
    ("FROM YOUR GMAIL (job alerts, recruiters, interviews)", "gmail_jobs.py"),
    ("COMPANY CAREER BOARDS (Greenhouse / Lever / Ashby - usually no login)", "ats_search.py"),
    ("JOB MARKET (Adzuna)", "job_search.py"),
]


def main():
    extra = ["--all"] if "--all" in sys.argv else []
    for title, cmd in SOURCES:
        script, *args = cmd.split()
        print(f"\n===== {title} =====")
        try:
            r = subprocess.run([sys.executable, str(HERE / script), *(args or extra)], capture_output=True,
                               text=True, timeout=180, cwd=HERE, encoding="utf-8", errors="replace")
            out = (r.stdout or "").strip()
            print(out if out else "(no output)")
            if r.returncode != 0:
                print(f"[SOURCE FAILED: {script}] {(r.stderr or '').strip().splitlines()[-1:]}")
        except subprocess.TimeoutExpired:
            print(f"[SOURCE FAILED: {script}] timed out")
    print("\n===== END OF DIGEST - every job and link above came from these scripts =====")


if __name__ == "__main__":
    main()

"""Read job-related emails from Gmail (READ-ONLY) and summarise them for the digest:
job alerts (Naukri, LinkedIn, Indeed...), recruiter outreach, interview invites,
application confirmations and rejections.

Read-only: the mailbox is opened with readonly=True - nothing is deleted, moved or marked as read.

Needs in config/secrets.env (an App Password for the mailbox that receives job emails):
  JOBMAIL_ADDRESS=you@gmail.com
  JOBMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx

Usage:
  python gmail_jobs.py              # new job emails from the last 2 days
  python gmail_jobs.py --days 7     # look further back
  python gmail_jobs.py --all        # include emails already shown
  python gmail_jobs.py --json
  python gmail_jobs.py --mock       # offline test
"""
import argparse
import email
import html
import imaplib
import json
import re
import sys
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

from common import db, load_secrets

JOB_SITES = r"naukri|linkedin|indeed|foundit|monster|instahyre|iimjobs|hirist|cutshort|wellfound|glassdoor|apna|shine|timesjobs|adzuna|greenhouse|lever|ashby|workday|smartrecruiters"
GMAIL_QUERY = ('newer_than:{d}d (job OR jobs OR opening OR opportunity OR interview OR hiring OR application '
               'OR position OR recruiter OR resume OR profile OR ' + " OR ".join(JOB_SITES.split("|")) + ")")
CATEGORIES = [  # first match wins
    ("Interview", r"interview|assessment|schedule a call|shortlisted|next round|coding test|hackerrank invite|"
                  r"technical discussion|technical round|\bl[123]\b|scheduled (for|on)|teams meeting|zoom|google meet|meeting invit"),
    ("Rejection", r"regret|not moving forward|unfortunately|not been selected|other candidates|position has been filled"),
    ("Application update", r"application (received|submitted|status)|thank you for applying|thanks for applying|we received your application"),
    ("Recruiter", r"opportunity|opening|requirement|position|role|jd|job description|are you interested|your profile"),
    ("Job alert", r"job alert|jobs for you|recommended jobs|new jobs|jobs matching|apply now|jobs you may"),
]
SKIP = r"newsletter|webinar|course|certification offer|discount|% off|sale|unsubscribe from marketing|otp|verification code|password reset|bank|statement"
URL = re.compile(r"https?://[^\s\"'<>)\]]+")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def dec(s):
    try:
        return str(make_header(decode_header(s or "")))
    except Exception:
        return s or ""


def body_text(msg):
    plain, htm = "", ""
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        ct = part.get_content_type()
        if part.get_filename():
            continue
        try:
            payload = part.get_payload(decode=True)
            text = payload.decode(part.get_content_charset() or "utf-8", "replace") if payload else ""
        except Exception:
            continue
        if ct == "text/plain" and not plain:
            plain = text
        elif ct == "text/html" and not htm:
            htm = text
    if not plain and htm:
        hrefs = re.findall(r'href=["\'](https?://[^"\']+)', htm, re.I)
        plain = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", htm)))
        plain += "\n" + "\n".join(hrefs)
    return re.sub(r"[ \t\r\f\v]+", " ", plain)


def classify(sender, subject, text):
    blob = f"{subject} {text[:2000]}".lower()
    if re.search(SKIP, subject.lower()):
        return None
    for name, pat in CATEGORIES:
        if re.search(pat, blob):
            if name == "Recruiter" and re.search(JOB_SITES, sender.lower()):
                return "Job alert"
            return name
    return "Job alert" if re.search(JOB_SITES, sender.lower()) else None


def job_links(text, limit=5):
    out = []
    for u in URL.findall(text):
        u = u.rstrip(".,;")
        if re.search(r"unsubscribe|privacy|settings|preferences|help|facebook|twitter|instagram|youtube|linkedin\.com/(comm/)?(feed|in/)|"
                     r"fonts\.|gstatic|googleapis|\.css|\.woff|\.png|\.jpg|\.gif|\.svg|tracking|pixel|w3\.org|schemas", u, re.I):
            continue
        if u not in out:
            out.append(u)
        if len(out) >= limit:
            break
    return out


def fetch(secrets, days):
    user, pwd = secrets.get("JOBMAIL_ADDRESS"), secrets.get("JOBMAIL_APP_PASSWORD")
    if not user or not pwd:
        sys.exit("Missing JOBMAIL_ADDRESS / JOBMAIL_APP_PASSWORD in config/secrets.env")
    m = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    m.login(user, pwd)
    m.select("INBOX", readonly=True)  # READ-ONLY: nothing is changed in the mailbox
    typ, data = m.search(None, "X-GM-RAW", f'"{GMAIL_QUERY.format(d=days)}"')
    ids = data[0].split()[-60:] if typ == "OK" else []
    msgs = []
    for i in reversed(ids):
        typ, d = m.fetch(i, "(BODY.PEEK[])")  # PEEK = does not mark as read
        if typ == "OK" and d and isinstance(d[0], tuple):
            msgs.append(email.message_from_bytes(d[0][1]))
    m.logout()
    return msgs


MOCK = [
    "From: Naukri <jobs@naukri.com>\nSubject: 12 new jobs matching AI Engineer\nMessage-ID: <a1@x>\nDate: Sat, 05 Dec 2026 09:00:00 +0530\n\nRecommended jobs. Apply now: https://www.naukri.com/job-listings-ai-engineer-123 https://www.naukri.com/unsubscribe",
    "From: Priya HR <priya@techcorp.in>\nSubject: Opportunity: GenAI Engineer - Hyderabad\nMessage-ID: <a2@x>\nDate: Sat, 05 Dec 2026 10:00:00 +0530\n\nHi, we have an opening for GenAI Engineer. Are you interested? Please share your updated resume to priya@techcorp.in",
    "From: Infosys Careers <careers@infosys.com>\nSubject: Interview schedule - L2\nMessage-ID: <a3@x>\nDate: Sat, 05 Dec 2026 11:00:00 +0530\n\nYour interview is scheduled for Monday 10 AM.",
    "From: Coursera <no-reply@coursera.org>\nSubject: 50% off certification offer\nMessage-ID: <a4@x>\nDate: Sat, 05 Dec 2026 12:00:00 +0530\n\nAI course sale",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=2)
    for f in ("all", "json", "mock"):
        ap.add_argument(f"--{f}", action="store_true")
    a = ap.parse_args()

    msgs = [email.message_from_string(m) for m in MOCK] if a.mock else fetch(load_secrets(), a.days)
    conn = db()
    conn.execute("CREATE TABLE IF NOT EXISTS seen_emails (msg_id TEXT PRIMARY KEY, seen_on TEXT DEFAULT (date('now','localtime')))")
    me = (load_secrets().get("JOBMAIL_ADDRESS") or "").lower()
    items = []
    for msg in msgs:
        mid = msg.get("Message-ID") or f"{msg.get('Date')}|{msg.get('Subject')}"
        if not a.all and conn.execute("SELECT 1 FROM seen_emails WHERE msg_id=?", (mid,)).fetchone():
            continue
        name, sender = parseaddr(dec(msg.get("From")))
        subject = dec(msg.get("Subject")).strip()
        text = body_text(msg)
        cat = classify(sender, subject, text)
        if not cat:
            continue
        try:
            when = parsedate_to_datetime(msg.get("Date")).strftime("%d %b %H:%M")
        except Exception:
            when = ""
        contacts = sorted({e for e in EMAIL.findall(text + " " + sender)
                           if not re.search(r"no-?reply|donotreply|notification|alerts?@|jobs@|mailer|compliance@|support@|"
                                            r"@naukri\.com|@linkedin\.com|@indeed\.com|@foundit|@instahyre", e, re.I)
                           and e.lower() != me})
        items.append(dict(msg_id=mid, category=cat, sender=f"{name} <{sender}>".strip(), subject=subject,
                          date=when, snippet=re.sub(r"\s+", " ", text)[:280].strip(),
                          links=job_links(text), contact_emails=contacts[:3]))
        conn.execute("INSERT OR IGNORE INTO seen_emails(msg_id) VALUES(?)", (mid,))
    conn.commit()

    order = [c for c, _ in CATEGORIES]
    items.sort(key=lambda x: order.index(x["category"]))
    if a.json:
        print(json.dumps({"count": len(items), "emails": items}, indent=2))
        return
    if not items:
        print("No new job-related emails.")
        return
    print(f"Job-related emails ({len(items)} new):")
    current = None
    for it in items:
        if it["category"] != current:
            current = it["category"]
            print(f"\n## {current}")
        print(f"- {it['date']} | {it['sender']} | {it['subject']}")
        print(f"  {it['snippet'][:180]}")
        if it["contact_emails"]:
            print(f"  Reply-to contacts: {', '.join(it['contact_emails'])}")
        for u in it["links"][:3]:
            print(f"  {u}")


if __name__ == "__main__":
    main()

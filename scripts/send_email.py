"""Email job applications through your own Gmail (free).

DEFAULT FLOW (Gmail-draft mode): the agent only creates the email as a real draft in your
Gmail Drafts folder (resume attached). YOU open Gmail and press Send. `sync` then finds the
sent email in Gmail's Sent folder and marks the tracker "Applied" with the Message-ID as proof,
so the AI can never send an email or claim "Applied" by itself.

Needs in config/secrets.env:
  GMAIL_ADDRESS=you@gmail.com
  GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx   (Google Account > Security > App passwords)

Usage:
  python send_email.py sync                     # mark Applied for drafts you sent from Gmail
  python send_email.py draft --company "Acme" --role "GenAI Engineer" --to hr@acme.com --subject "..." --body "..." [--ps] [--details]
  python send_email.py show <draft_id>
  python send_email.py send <draft_id>          # only after the user said "yes"
  python send_email.py send <draft_id> --dry-run
  python send_email.py list
"""
import argparse
import imaplib
import json
import mimetypes
import re
import sys
import time
import uuid
from datetime import date
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from common import CONFIG_DIR, DATA_DIR, db, load_secrets

OUTBOX = DATA_DIR / "outbox"


def signature(with_ps):
    """Signature comes from applicant.md word for word - the LLM never writes it."""
    lines = (CONFIG_DIR / "applicant.md").read_text(encoding="utf-8").splitlines()
    sig, ps, grab = [], "", False
    for line in lines:
        low = line.lower()
        if low.startswith("email signature"):
            grab = True
            continue
        if grab:
            if not line.strip() or (":" in line and not line.startswith(("+", "http")) and "|" not in line
                                     and not low.startswith(("best", "regards", "thanks", "warm"))):
                grab = False
            else:
                sig.append(line.rstrip())
        if low.startswith("signature p.s."):
            ps = line.split(":", 1)[1].strip()
    if not sig:
        sys.exit('applicant.md has no "Email signature (use exactly):" block. Add it first.')
    if any("<" in x and ">" in x for x in sig):
        sys.exit("The email signature in applicant.md still has <placeholders>. Fill them first.")
    out = "\n".join(sig)
    if with_ps and ps:
        out += "\n\n" + ps
    return out


def strip_llm_signoff(body):
    """Drop any sign-off the LLM added, so the real signature is not duplicated."""
    body = body.replace("\\r\\n", "\n").replace("\\n", "\n")  # FIX_LITERAL_NEWLINES
    cut = re.split(r"\n\s*(best regards|kind regards|regards|warm regards|thanks and regards|sincerely)[,!]?\s*\n",
                   body, maxsplit=1, flags=re.I)
    return cut[0].rstrip()


# Pay / notice numbers are facts: they come from applicant.md via --details, never from the LLM.
PAY_WORDS = re.compile(r"\b(ctc|lpa|lakhs?|lacs?|salary|compensation|package|notice\s+period|inr)\b"
                       r"|₹|\brs\.?\s*\d|\b\d+(\.\d+)?\s*l\b", re.I)


def candidate_details():
    """'Candidate details (use exactly):' block from applicant.md, word for word."""
    lines = (CONFIG_DIR / "applicant.md").read_text(encoding="utf-8").splitlines()
    out, grab = [], False
    for line in lines:
        if line.lower().startswith("candidate details"):
            grab = True
            continue
        if grab:
            if not line.strip():
                if out:
                    break
                continue
            out.append(line.rstrip())
    if not out:
        sys.exit('applicant.md has no "Candidate details (use exactly):" block. Add it first.')
    if any("<" in x and ">" in x for x in out):
        sys.exit("Candidate details in applicant.md still have <placeholders>. Fill them first.")
    return "\n".join(out)


def check_no_pay_numbers(body):
    m = PAY_WORDS.search(body)
    if m:
        sys.exit(f'BLOCKED: the body mentions "{m.group(0)}". CTC, salary and notice period must not be written '
                 "by the AI. Remove them from --body and add --details instead (the script inserts them from "
                 "applicant.md). Nothing was drafted.")


# ID / HR documents live in config/documents/ (git-ignored). Attached ONLY when the user asks.
DOCS_DIR = CONFIG_DIR / "documents"
DOC_KEYS = {"relieving": ("reliev",), "pan": ("pan",), "aadhaar": ("aadhaar", "aadhar")}
PERSONAL_DOMAINS = ("gmail.com", "yahoo.", "outlook.", "hotmail.", "rediffmail.", "live.", "icloud.", "proton")


def find_docs(keys, to, allow_personal):
    """Map --docs keys (relieving,pan,aadhaar) to exactly one file each in config/documents/."""
    domain = to.split("@")[-1].lower()
    if any(domain.startswith(x) or domain == x for x in PERSONAL_DOMAINS) and not allow_personal:
        sys.exit(f"BLOCKED: ID documents go only to a company email address, not {domain}. "
                 "Fake recruiters often ask for Aadhaar/PAN from personal mail IDs. Nothing was drafted.")
    files = [f for f in DOCS_DIR.glob("*") if f.is_file()] if DOCS_DIR.exists() else []
    out = []
    for key in [k.strip().lower() for k in keys.split(",") if k.strip()]:
        if key not in DOC_KEYS:
            sys.exit(f"Unknown document '{key}'. Use: {', '.join(DOC_KEYS)}")
        hits = [f for f in files if any(w in f.name.lower() for w in DOC_KEYS[key])]
        if len(hits) != 1:
            sys.exit(f"Need exactly one file for '{key}' in config/documents/, found {len(hits)}: "
                     f"{[h.name for h in hits]}")
        out.append(str(hits[0]))
    return out


def notify_telegram(text):
    """Post text to the user's Telegram straight from code (exact, not retyped by the LLM).
    Needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in config/secrets.env; silently skipped if missing."""
    s = load_secrets()
    token, chat = s.get("TELEGRAM_BOT_TOKEN"), s.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    import urllib.parse, urllib.request
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=20):
            return True
    except Exception as e:
        print(f"(Telegram preview not sent: {e})")
        return False


def preview_text(d):
    docs = d.get("docs", [])
    att = ", ".join((["resume.pdf"] if d.get("attach") else []) + [Path(x).name for x in docs]) or "(none)"
    warn = (f"\n⚠ CONTAINS ID / HR DOCUMENTS: {', '.join(Path(x).name for x in docs)}" if docs else "")
    if d.get("status") == "gmail_draft":
        top = f"✉️ SAVED IN YOUR GMAIL DRAFTS ({d['id']}) - nothing has been sent"
        end = ("Open the Gmail app -> Drafts -> check it -> tap Send.\n"
               "The tracker is marked Applied automatically after you send it (next digest, or say \"sync\").")
    else:
        top = f"EMAIL DRAFT {d['id']} (saved on the laptop only - NOT in Gmail)"
        end = "Gmail draft could not be created. Nothing was sent."
    return (f"{top}\nTo: {d['to']}\nSubject: {d['subject']}\nAttachments: {att}{warn}\n"
            f"----------------------------------------\n{d['body']}\n"
            f"----------------------------------------\n{end}")


def draft_path(did):
    return OUTBOX / f"{did}.json"


def show(d):
    print(f"Draft {d['id']}  |  {d['company']} - {d['role']}  |  {d.get('status')}")
    print(f"To: {d['to']}\nSubject: {d['subject']}\nAttachment: {d.get('attach') or '(none)'}")
    for x in d.get("docs", []):
        print(f"Attachment (ID/HR document): {x}")
    print()
    print(d["body"])


def build_message(d, user):
    one = lambda v: " ".join(str(v or "").split())  # long headers arrive folded over lines; Gmail rejects that
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = user, one(d["to"]), one(d["subject"])
    msg["Message-ID"] = d.get("message_id") or make_msgid(domain="gmail.com")
    if d.get("in_reply_to"):  # keeps a reply inside the recruiter's Gmail thread
        msg["In-Reply-To"] = one(d["in_reply_to"])
        msg["References"] = one(d.get("references", "") + " " + d["in_reply_to"])
    msg.set_content(d["body"])
    if d.get("attach"):
        att = Path(d["attach"])
        if not att.exists():
            sys.exit(f"Attachment not found: {att}")
        name = "Rajasekhar_Resume.pdf" if att.name == "resume.pdf" else att.name
        msg.add_attachment(att.read_bytes(), maintype="application", subtype="pdf", filename=name)
    for x in d.get("docs", []):
        f = Path(x)
        if not f.exists():
            sys.exit(f"Document not found: {f}")
        mt = (mimetypes.guess_type(f.name)[0] or "application/octet-stream").split("/")
        msg.add_attachment(f.read_bytes(), maintype=mt[0], subtype=mt[1], filename=f.name)
    return msg


def gmail_login():
    s = load_secrets()
    user, pwd = s.get("GMAIL_ADDRESS"), s.get("GMAIL_APP_PASSWORD")
    if not user or not pwd:
        sys.exit("Missing GMAIL_ADDRESS / GMAIL_APP_PASSWORD in config/secrets.env")
    return user, pwd


def special_folder(imap, flag):
    """Find Gmail's Drafts / Sent folder by its IMAP flag (works in any Gmail language)."""
    typ, data = imap.list()
    for raw in data or []:
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        if flag in line:
            return line.rsplit(' "/" ', 1)[-1].strip()
    return {"\\Drafts": '"[Gmail]/Drafts"', "\\Sent": '"[Gmail]/Sent Mail"'}[flag]


def save_gmail_draft(msg, user, pwd):
    imap = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    try:
        imap.login(user, pwd)
        folder = special_folder(imap, "\\Drafts")
        typ, resp = imap.append(folder, r"(\Draft)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
        if typ != "OK":
            raise RuntimeError(f"Gmail refused the draft: {resp}")
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def mark_applied(conn, d, note):
    row = conn.execute("SELECT id FROM applications WHERE lower(company)=lower(?) AND lower(role)=lower(?) "
                       "ORDER BY id DESC LIMIT 1", (d["company"], d["role"])).fetchone()
    if row:
        conn.execute("UPDATE applications SET status='Applied', updated_on=date('now','localtime'), "
                     "notes=COALESCE(notes||' | ','')||? WHERE id=?", (note, row["id"]))
    else:
        conn.execute("INSERT INTO applications(company,role,status,source,notes) VALUES(?,?,'Applied','Email',?)",
                     (d["company"], d["role"], note))
    conn.commit()


def already_applied(conn, d):
    return conn.execute("SELECT 1 FROM applications WHERE lower(company)=lower(?) AND lower(role)=lower(?) "
                        "AND status!='Shortlisted'", (d["company"], d["role"])).fetchone()


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def find_sent(imap, d):
    """Return the Message-ID of the sent email in Gmail's Sent folder, or None.
    Gmail may give a sent draft a new Message-ID, so also match recipient + date since the draft."""
    typ, data = imap.search(None, "HEADER", "Message-ID", d["message_id"])
    ids = data[0].split() if typ == "OK" and data and data[0] else []
    if not ids:
        y, m, dd = (int(x) for x in d.get("created_on", str(date.today())).split("-"))
        since = f"{dd:02d}-{MONTHS[m - 1]}-{y}"
        typ, data = imap.search(None, "TO", d["to"], "SINCE", since)
        ids = data[0].split() if typ == "OK" and data and data[0] else []
    if not ids:
        return None
    typ, msg = imap.fetch(ids[-1], "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
    try:
        raw = msg[0][1].decode("utf-8", "replace")
        return raw.split(":", 1)[1].strip() or d["message_id"]
    except Exception:
        return d["message_id"]


def sync():
    """Mark Applied for Gmail drafts the user has sent (found in Gmail's Sent folder by Message-ID)."""
    pending = []
    for f in sorted(OUTBOX.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("status") == "gmail_draft" and d.get("message_id"):
            pending.append((f, d))
    if not pending:
        print("No Gmail drafts waiting to be sent.")
        return
    user, pwd = gmail_login()
    imap = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    imap.login(user, pwd)
    imap.select(special_folder(imap, "\\Sent"), readonly=True)
    conn, done = db(), 0
    for f, d in pending:
        proof = find_sent(imap, d)
        if proof:
            d["status"], d["sent_on"], d["sent_message_id"] = "sent", str(date.today()), proof
            f.write_text(json.dumps(d, indent=2), encoding="utf-8")
            if d.get("mark_applied", True):
                mark_applied(conn, d, f"sent by user from Gmail to {d['to']} | {proof}")
                print(f"SENT BY YOU: {d['company']} - {d['role']} to {d['to']} -> tracker Applied")
                notify_telegram(f"✅ You sent: {d['company']} - {d['role']} to {d['to']}\nTracker: Applied")
            else:
                print(f"SENT BY YOU (reply): {d['subject']} to {d['to']}")
                notify_telegram(f"✅ You sent the reply: {d['subject']} to {d['to']}")
            done += 1
    imap.logout()
    waiting = len(pending) - done
    print(f"{done} marked Applied. {waiting} draft(s) still waiting in Gmail Drafts.")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("draft")
    for f in ("company", "role", "to", "subject"):
        p.add_argument(f"--{f}", required=True)
    p.add_argument("--body"); p.add_argument("--body-file")
    p.add_argument("--attach", default=str(CONFIG_DIR / "resume.pdf"))
    p.add_argument("--ps", action="store_true", help="(default now) the Signature P.S. is always added")
    p.add_argument("--no-ps", action="store_true", help="leave out the P.S. - only if the user asks")
    p.add_argument("--details", action="store_true",
                   help="add the 'Candidate details' block (CTC, notice period, location) from applicant.md")
    p.add_argument("--docs", help="ONLY when the user asks: comma list of relieving,pan,aadhaar from config/documents/")
    p.add_argument("--allow-personal-email", action="store_true",
                   help="allow --docs to a gmail/yahoo/... address (only if the user explicitly says so)")
    p.add_argument("--local-only", action="store_true", help="save on the laptop only, not in Gmail (testing)")
    p = sp.add_parser("show"); p.add_argument("id")
    sp.add_parser("list")
    sp.add_parser("sync")
    p = sp.add_parser("send", help="disabled: the user sends from Gmail")
    p.add_argument("id")
    a = ap.parse_args()
    OUTBOX.mkdir(parents=True, exist_ok=True)

    if a.cmd == "draft":
        body = a.body if a.body else open(a.body_file, encoding="utf-8").read() if a.body_file else None
        if not body:
            sys.exit("Give --body or --body-file")
        body = strip_llm_signoff(body)
        check_no_pay_numbers(body)
        if re.search(r"\[[^\]]*(your|name|number|link|url|company)[^\]]*\]", body, re.I):
            sys.exit("BLOCKED: the body has [placeholders]. Ask the user for the missing details instead. "
                     "Nothing was drafted.")
        if a.details:
            body += "\n\nMy details:\n" + candidate_details()
        body += "\n\n" + signature(not a.no_ps)
        docs = find_docs(a.docs, a.to, a.allow_personal_email) if a.docs else []
        d = dict(id=uuid.uuid4().hex[:6], company=a.company, role=a.role, to=a.to, subject=a.subject,
                 body=body, attach=a.attach, docs=docs, status="draft",
                 message_id=make_msgid(domain="gmail.com"), created_on=str(date.today()))
        if already_applied(db(), d):
            sys.exit(f"Already applied to {d['company']} - {d['role']}. No draft created.")
        if not a.local_only:
            user, pwd = gmail_login()
            try:
                save_gmail_draft(build_message(d, user), user, pwd)
                d["status"] = "gmail_draft"
            except Exception as e:
                print(f"(Could not save to Gmail Drafts: {e})")
        draft_path(d["id"]).write_text(json.dumps(d, indent=2), encoding="utf-8")
        show(d)
        sent_preview = notify_telegram(preview_text(d))
        if d["status"] == "gmail_draft":
            print(f"\nSAVED IN GMAIL DRAFTS. Nothing sent. The user sends it himself from Gmail. "
                  f"Tracker becomes Applied after 'send_email.py sync' finds it in Sent.")
        else:
            print("\nNOT saved in Gmail (see error above). Nothing sent.")
        if sent_preview:
            print("EXACT PREVIEW POSTED TO TELEGRAM BY THE SCRIPT. Do not retype or summarise the draft; "
                  "just tell the user: 'It's in your Gmail Drafts - check it and tap Send in Gmail.'")

    elif a.cmd == "show":
        show(json.loads(draft_path(a.id).read_text(encoding="utf-8")))

    elif a.cmd == "list":
        for f in sorted(OUTBOX.glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            print(f"{d['id']} | {d['status']} | {d['company']} - {d['role']} | {d['to']}")

    elif a.cmd == "sync":
        sync()

    elif a.cmd == "send":
        sys.exit("Sending from the agent is turned off. Open Gmail -> Drafts and tap Send yourself; "
                 "then run 'send_email.py sync' to mark it Applied.")


if __name__ == "__main__":
    main()

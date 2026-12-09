"""Email job applications through your own Gmail (free), with a draft -> approve -> send flow.
"Applied" is written to the tracker BY THIS SCRIPT only after Gmail accepts the email,
so the AI can never mark an email application as Applied without real proof.

Needs in config/secrets.env:
  GMAIL_ADDRESS=you@gmail.com
  GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx   (Google Account > Security > App passwords)

Usage:
  python send_email.py draft --company "Acme" --role "GenAI Engineer" --to hr@acme.com --subject "..." --body "..." [--ps] [--details]
  python send_email.py show <draft_id>
  python send_email.py send <draft_id>          # only after the user said "yes"
  python send_email.py send <draft_id> --dry-run
  python send_email.py list
"""
import argparse
import json
import re
import smtplib
import sys
import uuid
from datetime import date
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from common import CONFIG_DIR, DATA_DIR, db, load_secrets

OUTBOX = DATA_DIR / "outbox"
MAX_PER_DAY = 5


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
    return (f"EMAIL DRAFT {d['id']} (exact text that will be sent)\n"
            f"To: {d['to']}\nSubject: {d['subject']}\nAttachment: resume.pdf\n"
            f"----------------------------------------\n{d['body']}\n"
            f"----------------------------------------\nReply \"yes {d['id']}\" to send, or \"no\" to cancel.")


def draft_path(did):
    return OUTBOX / f"{did}.json"


def show(d):
    print(f"Draft {d['id']}  |  {d['company']} - {d['role']}")
    print(f"To: {d['to']}\nSubject: {d['subject']}\nAttachment: {d['attach']}\n")
    print(d["body"])


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("draft")
    for f in ("company", "role", "to", "subject"):
        p.add_argument(f"--{f}", required=True)
    p.add_argument("--body"); p.add_argument("--body-file")
    p.add_argument("--attach", default=str(CONFIG_DIR / "resume.pdf"))
    p.add_argument("--ps", action="store_true", help="add the Signature P.S. (AI / agent / automation roles)")
    p.add_argument("--details", action="store_true",
                   help="add the 'Candidate details' block (CTC, notice period, location) from applicant.md")
    p = sp.add_parser("show"); p.add_argument("id")
    p = sp.add_parser("send"); p.add_argument("id"); p.add_argument("--dry-run", action="store_true")
    sp.add_parser("list")
    a = ap.parse_args()
    OUTBOX.mkdir(parents=True, exist_ok=True)

    if a.cmd == "draft":
        body = a.body if a.body else open(a.body_file, encoding="utf-8").read() if a.body_file else None
        if not body:
            sys.exit("Give --body or --body-file")
        body = strip_llm_signoff(body)
        check_no_pay_numbers(body)
        if a.details:
            body += "\n\nMy details:\n" + candidate_details()
        body += "\n\n" + signature(a.ps)
        d = dict(id=uuid.uuid4().hex[:6], company=a.company, role=a.role, to=a.to,
                 subject=a.subject, body=body, attach=a.attach, status="draft")
        draft_path(d["id"]).write_text(json.dumps(d, indent=2), encoding="utf-8")
        show(d)
        sent_preview = notify_telegram(preview_text(d))
        print(f"\nDRAFT SAVED. Nothing sent. To send after user approval: send_email.py send {d['id']}")
        if sent_preview:
            print("EXACT PREVIEW POSTED TO TELEGRAM BY THE SCRIPT. Do not retype or summarise the draft; "
                  f"just tell the user: 'Draft {d['id']} is above - reply yes {d['id']} to send.'")

    elif a.cmd == "show":
        show(json.loads(draft_path(a.id).read_text(encoding="utf-8")))

    elif a.cmd == "list":
        for f in sorted(OUTBOX.glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            print(f"{d['id']} | {d['status']} | {d['company']} - {d['role']} | {d['to']}")

    elif a.cmd == "send":
        path = draft_path(a.id)
        if not path.exists():
            sys.exit(f"No draft {a.id}")
        d = json.loads(path.read_text(encoding="utf-8"))
        if d["status"] == "sent":
            sys.exit("Already sent - not sending twice.")
        conn = db()
        dup = conn.execute("SELECT 1 FROM applications WHERE lower(company)=lower(?) AND lower(role)=lower(?) "
                           "AND status!='Shortlisted'", (d["company"], d["role"])).fetchone()
        if dup:
            sys.exit(f"Already applied to {d['company']} - {d['role']}. Not sending.")
        today = conn.execute("SELECT COUNT(*) c FROM applications WHERE notes LIKE '%email sent%' "
                             "AND updated_on=date('now','localtime')").fetchone()["c"]
        if today >= MAX_PER_DAY:
            sys.exit(f"Daily limit of {MAX_PER_DAY} email applications reached.")

        s = load_secrets()
        user, pwd = s.get("GMAIL_ADDRESS"), s.get("GMAIL_APP_PASSWORD")
        if not user or not pwd:
            sys.exit("Missing GMAIL_ADDRESS / GMAIL_APP_PASSWORD in config/secrets.env")
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = user, d["to"], d["subject"]
        msg["Message-ID"] = make_msgid(domain="gmail.com")
        msg.set_content(d["body"])
        att = Path(d["attach"])
        if not att.exists():
            sys.exit(f"Attachment not found: {att}")
        name = "Rajasekhar_Resume.pdf" if att.name == "resume.pdf" else att.name
        msg.add_attachment(att.read_bytes(), maintype="application", subtype="pdf", filename=name)
        if a.dry_run:
            print(f"DRY RUN OK - would send to {d['to']} with attachment. Nothing sent.")
            return
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
            smtp.login(user, pwd)
            smtp.send_message(msg)

        d["status"], d["sent_on"], d["message_id"] = "sent", str(date.today()), msg["Message-ID"]
        path.write_text(json.dumps(d, indent=2), encoding="utf-8")
        note = f"email sent to {d['to']} | {msg['Message-ID']}"
        row = conn.execute("SELECT id FROM applications WHERE lower(company)=lower(?) AND lower(role)=lower(?) "
                           "ORDER BY id DESC LIMIT 1", (d["company"], d["role"])).fetchone()
        if row:
            conn.execute("UPDATE applications SET status='Applied', updated_on=date('now','localtime'), "
                         "notes=COALESCE(notes||' | ','')||? WHERE id=?", (note, row["id"]))
        else:
            conn.execute("INSERT INTO applications(company,role,status,source,notes) VALUES(?,?,'Applied','Email',?)",
                         (d["company"], d["role"], note))
        conn.commit()
        print(f"SENT. Proof: {msg['Message-ID']} (also in your Gmail 'Sent' folder). Tracker updated to Applied.")
        notify_telegram(f"SENT: {d['company']} - {d['role']} to {d['to']}\nProof: {msg['Message-ID']}\nTracker: Applied")


if __name__ == "__main__":
    main()

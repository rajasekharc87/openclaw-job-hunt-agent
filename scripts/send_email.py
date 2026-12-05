"""Email job applications through your own Gmail (free), with a draft -> approve -> send flow.
"Applied" is written to the tracker BY THIS SCRIPT only after Gmail accepts the email,
so the AI can never mark an email application as Applied without real proof.

Needs in config/secrets.env:
  GMAIL_ADDRESS=you@gmail.com
  GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx   (Google Account > Security > App passwords)

Usage:
  python send_email.py draft --company "Acme" --role "GenAI Engineer" --to hr@acme.com --subject "..." --body "..."
  python send_email.py show <draft_id>
  python send_email.py send <draft_id>          # only after the user said "yes"
  python send_email.py send <draft_id> --dry-run
  python send_email.py list
"""
import argparse
import json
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
    p = sp.add_parser("show"); p.add_argument("id")
    p = sp.add_parser("send"); p.add_argument("id"); p.add_argument("--dry-run", action="store_true")
    sp.add_parser("list")
    a = ap.parse_args()
    OUTBOX.mkdir(parents=True, exist_ok=True)

    if a.cmd == "draft":
        body = a.body if a.body else open(a.body_file, encoding="utf-8").read() if a.body_file else None
        if not body:
            sys.exit("Give --body or --body-file")
        d = dict(id=uuid.uuid4().hex[:6], company=a.company, role=a.role, to=a.to,
                 subject=a.subject, body=body, attach=a.attach, status="draft")
        draft_path(d["id"]).write_text(json.dumps(d, indent=2), encoding="utf-8")
        show(d)
        print(f"\nDRAFT SAVED. Nothing sent. To send after user approval: send_email.py send {d['id']}")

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


if __name__ == "__main__":
    main()

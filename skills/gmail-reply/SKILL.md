---
name: gmail-reply
description: Reply to an email in the user's Gmail. Use whenever the user asks to reply to / answer / respond to / create or draft a reply for an email or a person ("create a reply for Navyasree in gmail", "reply to the HR mail from Infosys", "answer Priya's email"), or asks "check my emails" / "any emails to reply?".
---

# Gmail reply (drafts only - the user sends)

YOU DO HAVE GMAIL ACCESS through the script below. Never say you cannot access Gmail, and never write the reply in the chat yourself.
The script reads the inbox (read-only), writes the reply, and saves it as a DRAFT inside the same Gmail thread, with the real signature. It posts the exact draft to Telegram itself. The user edits it in Gmail if needed and taps Send. Nothing is ever sent by you.

## Reply to a specific person or company
Run:
`python3 ~/job-agent/scripts/reply_drafter.py --from "<name or email address>"`
- Use the name exactly as the user wrote it (e.g. `--from "Navyasree Devandla"`). A company name or email address also works.
- If the user says what the reply should say, add `--note "<what he wants>"` (e.g. `--note "I am available Monday 11 AM"`).
- Then report the script's output word for word. Do NOT retype or summarise the draft - it is already on Telegram.
- If it prints "NO EMAIL FOUND", tell the user exactly that and ask for the sender's email address or another spelling.

## Check all recent recruiter / interview emails
`python3 ~/job-agent/scripts/reply_drafter.py --days 3` - report the output word for word.

## Rules
- After the script finishes, say only: "It's in your Gmail Drafts, inside the same thread - edit if needed and tap Send."
- If the user wants changes ("shorter", "mention X"), run the script again with `--from` and a new `--note`, and tell him to delete the older draft in Gmail.
- Never write CTC, salary or notice period yourself; never attach ID documents here (use apply-assist with --docs only if he asks).

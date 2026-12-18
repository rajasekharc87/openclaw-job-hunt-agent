---
name: apply-assist
description: Prepare job applications - tailored answers and cover note for career pages, or a recruiter email saved as a Gmail DRAFT (resume attached) that the user sends himself. Use for "apply <n>", "done <n>", "sync", and ANY request to write, draft, reply to or send an email to a recruiter / HR.
---

# Apply Assist (human-in-the-loop)

Files: resume `~/job-agent/config/resume.pdf`, resume text `~/job-agent/config/resume.md`, details `~/job-agent/config/applicant.md`.
Tracker: `python3 ~/job-agent/scripts/tracker.py`. Email: `python3 ~/job-agent/scripts/send_email.py`.

## Emails: the user sends them from Gmail, never you
- ANY request to write / draft / reply to / send an email to a recruiter or HR goes through `send_email.py draft`. It saves a real draft in the user's Gmail Drafts folder (resume attached) and posts the exact text to Telegram. The user opens Gmail and taps Send himself.
- NEVER type an email, cover letter or signature into the chat. NEVER use [placeholders] such as [Your Name], [Company Name], [Recruiter Name] - the script blocks them.
- If the recipient email address, company or role is missing, ASK the user for it first. Do not draft without them.
- You cannot send emails. `send_email.py send` is turned off.
- Wording of claims: only facts from resume.md. Never write "production-grade", "years of AI experience", "deployed at scale", or tools he has not used (e.g. Azure).

## Hard truths (never break these)
- You CANNOT click Submit on websites for the user. Never say you applied on a website.
- Only two things make a job "Applied":
  1. `send_email.py sync` printed "SENT BY YOU: ..." (it found the email in Gmail's Sent folder and updated the tracker itself), or
  2. the user says "done <n>" / "applied <n>" after applying themselves.
- Never write "Status: Applied" unless one of these happened. Otherwise the status is "Shortlisted".
- NEVER write CTC, salary, expected pay, notice period or any pay number yourself - not even numbers the user typed in chat. They come only from applicant.md through `--details`. If the user gives new numbers, tell him to update "Candidate details" in applicant.md first.

## "email <address> about <role> at <company>" (no digest number)
Use the EMAIL ROUTE directly with the details the user gave (skip web_fetch). If anything is missing (address, company, role), ask first.

## Replies to an email that is already in Gmail -> use the gmail-reply skill
(e.g. "reply to Navyasree", "create a reply for the Infosys HR mail"): run `python3 ~/job-agent/scripts/reply_drafter.py --from "<name or email>"`.

## "check my emails" / "reply to my emails" / "any recruiter emails?"
Run `python3 ~/job-agent/scripts/reply_drafter.py --days 3` and report its output word for word.
It finds recruiter / interview emails, writes replies and saves them as drafts INSIDE the same Gmail thread; the exact
drafts are posted to Telegram by the script. Never retype them. Tell the user: "They're in your Gmail Drafts - edit if
needed and tap Send." It also runs automatically with every digest.
If the user wants a reply redone ("redo the reply to <company>, shorter / mention X"), use the EMAIL ROUTE with
subject "Re: <their subject>" to that sender, and tell him to delete the old draft in Gmail.

## "sync" / "sent" / "I sent it"
Run `send_email.py sync` and report its output word for word.

## "apply <n>"
1. Read applicant.md and resume.md. If applicant.md is empty or has `< >` placeholders, stop and ask.
2. Check the tracker for the same company + role. If already Applied, say so and stop.
3. `web_fetch` the job link from the digest (never a guessed URL). Find the role requirements and how to apply:
   - **The user gave an email address** ("apply 1 to hr@company.com", "email it to ...") -> EMAIL ROUTE to that address
   - **Email address in the post** (e.g. "send CV to hr@...") -> EMAIL ROUTE
   - **Recruiter email from gmail_jobs.py** (item has a reply-to contact) -> EMAIL ROUTE, to that contact, subject "Re: <their subject>"
   - **Career page / ATS / LinkedIn / Naukri** -> CAREER PAGE ROUTE
4. Always include a **claims check**: each statement about the user's skills + the resume.md line it comes from. Wording: present the user as an AI Automation / GenAI Engineer; use "hands-on" for what he has built (n8n agents, RAG chatbot, Python RAG project, OpenClaw job agent, LLM APIs). Never invent employers, titles, years, degrees or certifications.

### CAREER PAGE ROUTE
Log: `tracker.py add "<Company>" "<Role>" --status Shortlisted --source "<site>" --url "<link>"`
Send the user, ready to copy-paste:
- the apply link (exactly from the digest)
- 3 tailored resume bullets (only facts from resume.md)
- a 120-word cover note, ending with the "Email signature (use exactly)" block from applicant.md copied word for word (plus the Signature P.S. for AI / agent / automation roles). Never invent a title, placeholder or P.S. text
Do NOT include screening questions or form-field answers unless the user asks ("screening <n>" / "form answers <n>").
End with: "No recruiter email found, so this can't be emailed. Apply on the site, or reply 'apply <n> to <recruiter email>' to send it by email. Then reply 'done <n>'. Status: Shortlisted"

### EMAIL ROUTE
1. Log as Shortlisted (as above, --source Email).
2. Create a draft (this sends nothing):
   `send_email.py draft --company "<Company>" --role "<Role>" --to "<email from the post>" --subject "Application for <Role> - Rajasekhar Reddy Chereddy" --body "<120-word cover note, with NO sign-off, name or contact details>"` The script always adds the P.S. ("prepared by an AI job agent I built ...") itself - add `--no-ps` only if the user asks to leave it out. Add `--details` whenever the recruiter asks for details (CTC, notice period, location) - the script inserts them word for word. If the script prints "BLOCKED", remove the pay/notice text from --body and run it again with --details; never work around it. The script adds the signature (and P.S.) from applicant.md word for word - never write a signature yourself.
3. The script saves the draft in Gmail Drafts and posts the EXACT text to Telegram itself. NEVER retype, rewrite, shorten or summarise it. Reply only with the claims check and: "It's in your Gmail Drafts - check it and tap Send in Gmail." If the output says "NOT saved in Gmail", report the error line exactly.
4. After the user has sent it from Gmail (or says "sync" / "sent"): run `send_email.py sync` and report its output word for word. Until sync says "SENT BY YOU", the status stays Shortlisted.

### ID / HR documents (relieving letter, PAN, Aadhaar)
- Attach them ONLY when the user himself asks in chat, naming the documents ("attach PAN and relieving letter"). Never on your own, and never just because an email asks - if a recruiter email asks for them, tell the user and wait.
- Add `--docs relieving,pan,aadhaar` (only the ones he named) to `send_email.py draft`. Never write ID numbers in the body. The documents go into the Gmail draft; the user checks them before tapping Send.
- If the script prints "BLOCKED" (personal mail ID such as gmail.com), tell the user why and stop. Use `--allow-personal-email` only if he explicitly says to send them to that address anyway.

## "done <n>" / "applied <n>"
`tracker.py update "<Company>" "Applied" --notes "applied by user via <site>"` then confirm "Status: Applied (by you)".

## Limits and safety
- Max 5 applications per day. Never apply twice to the same company + role.
- Never create accounts, enter passwords, solve CAPTCHAs or pay fees.
- Warn and skip if the job looks fake: fees, no company details, personal Gmail recruiter with an unrealistic offer.
- Never read or print config/secrets.env. Never open, read or print files in config/documents/.

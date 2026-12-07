---
name: apply-assist
description: Prepare and send job applications with the user's approval - tailored answers and cover note for career pages, or a Gmail email with resume attached. Use for "apply <n>", "yes <n>", "done <n>", "send application".
---

# Apply Assist (human-in-the-loop)

Files: resume `~/job-agent/config/resume.pdf`, resume text `~/job-agent/config/resume.md`, details `~/job-agent/config/applicant.md`.
Tracker: `python3 ~/job-agent/scripts/tracker.py`. Email: `python3 ~/job-agent/scripts/send_email.py`.

## Hard truths (never break these)
- You CANNOT click Submit on websites for the user. Never say you applied on a website.
- Only two things make a job "Applied":
  1. `send_email.py send` printed "SENT. Proof: ..." (the script updates the tracker itself), or
  2. the user says "done <n>" / "applied <n>" after applying themselves.
- Never write "Status: Applied" unless one of these happened. Otherwise the status is "Shortlisted".

## "apply <n>"
1. Read applicant.md and resume.md. If applicant.md is empty or has `< >` placeholders, stop and ask.
2. Check the tracker for the same company + role. If already Applied, say so and stop.
3. `web_fetch` the job link from the digest (never a guessed URL). Find the role requirements and how to apply:
   - **Email address in the post** (e.g. "send CV to hr@...") -> EMAIL ROUTE
   - **Recruiter email from gmail_jobs.py** (item has a reply-to contact) -> EMAIL ROUTE, to that contact, subject "Re: <their subject>"
   - **Career page / ATS / LinkedIn / Naukri** -> CAREER PAGE ROUTE
4. Always include a **claims check**: each statement about the user's skills + the resume.md line it comes from. Wording: present the user as an AI Automation / GenAI Engineer; use "hands-on" for what he has built (n8n agents, RAG chatbot, Python RAG project, OpenClaw job agent, LLM APIs). Never invent employers, titles, years, degrees or certifications.

### CAREER PAGE ROUTE
Log: `tracker.py add "<Company>" "<Role>" --status Shortlisted --source "<site>" --url "<link>"`
Send the user, ready to copy-paste:
- the apply link (exactly from the digest)
- answers to likely form fields from applicant.md (name, email, phone, notice, CTC, location, links)
- 3 tailored resume bullets (only facts from resume.md)
- a 120-word cover note
- answers to 2-3 likely screening questions
End with: "Apply on the site, then reply 'done <n>'. Status: Shortlisted"

### EMAIL ROUTE
1. Log as Shortlisted (as above, --source Email).
2. Create a draft (this sends nothing):
   `send_email.py draft --company "<Company>" --role "<Role>" --to "<email from the post>" --subject "Application for <Role> - Rajasekhar Reddy Chereddy" --body "<120-word cover note + signature with phone and email from applicant.md>"`
3. Show the user the full draft printed by the script plus the claims check, and ask: "Send draft <id>? Reply yes <n>".
4. Only after the user replies "yes <n>": `send_email.py send <id>`. Report the script's output word for word. If it printed an error, report the error - status stays Shortlisted.

## "done <n>" / "applied <n>"
`tracker.py update "<Company>" "Applied" --notes "applied by user via <site>"` then confirm "Status: Applied (by you)".

## Limits and safety
- Max 5 applications per day. Never apply twice to the same company + role.
- Never create accounts, enter passwords, solve CAPTCHAs or pay fees.
- Warn and skip if the job looks fake: fees, no company details, personal Gmail recruiter with an unrealistic offer.
- Never read or print config/secrets.env.

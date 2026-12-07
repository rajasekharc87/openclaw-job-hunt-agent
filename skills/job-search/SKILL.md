---
name: job-search
description: Find new AI / GenAI / automation job openings (India and remote) from two verified sources and send a ranked digest. Use for "jobs", "new jobs", "any jobs?", "openings", the daily digest, or company research.
---

# Job Search

## Golden rule: never invent jobs or links
Every job and link you show MUST come from the output of the two scripts below (or a real web_search result the user asked for). Never type, build, shorten or guess a URL. If a script fails, say so and show the error - do not fill the gap yourself.

## Daily digest / "any new jobs?" / scheduled digest
1. Run exactly ONE command: `python3 ~/job-agent/scripts/digest.py`
   It prints three sections: FROM YOUR GMAIL, COMPANY CAREER BOARDS, JOB MARKET. Do NOT use web_search for the digest.
2. Reply with the same three sections, in that order:
   - **From your Gmail**: interviews and recruiter emails first (sender, role, reply-to contact), then job alerts (subject + link). If it says "No new job-related emails", write that.
   - **Jobs**: one numbered list across career boards + Adzuna, max 8, career-board jobs first:
     `<n>. <Title> - <Company> (<Location>) - Fit: Strong/Possible/Stretch - <one-line reason> - <link exactly as printed>`
   - If a section shows "[SOURCE FAILED: ...]", say which source failed. Never fill the gap with other results.
3. Fit labels: read `~/job-agent/prompts/fit_v2.txt` and apply its CANDIDATE FACTS and "DECIDE IN THIS ORDER" rules exactly to every job (this prompt matched the user's own judgement on 92% of a 60-job evaluation set). Never label from the job title alone.
4. Number Gmail recruiter emails too (continue the numbering) so "apply <n>" works for them.
5. End with: "Reply 'match <n>' to check fit or 'apply <n>' to prepare the application."

## Gmail only ("check my mail", "any recruiter emails?")
Run `python3 ~/job-agent/scripts/gmail_jobs.py --days 7` and summarise by category. Interview invites first, with date/time if present.

## Company research ("tell me about <company>")
Use web_search (max 3). Give: what they do, their AI work, recent news, 3 smart questions to ask. Under 200 words. Only cite links that the search actually returned.

## Settings
Roles/cities/keywords: `~/job-agent/config/profile.json`. Company boards: `~/job-agent/config/ats_companies.json`. Edit these when the user asks to add or remove roles, cities or companies, and confirm.
Never log in to LinkedIn, Naukri or any job site.

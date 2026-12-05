---
name: job-search
description: Find new AI / GenAI / automation job openings (India and remote) from two verified sources and send a ranked digest. Use for "jobs", "new jobs", "any jobs?", "openings", the daily digest, or company research.
---

# Job Search

## Golden rule: never invent jobs or links
Every job and link you show MUST come from the output of the two scripts below (or a real web_search result the user asked for). Never type, build, shorten or guess a URL. If a script fails, say so and show the error - do not fill the gap yourself.

## Daily digest / "any new jobs?"
1. Run both:
   - `python3 ~/job-agent/scripts/job_search.py` (Adzuna - broad job market)
   - `python3 ~/job-agent/scripts/ats_search.py` (company career boards - Greenhouse/Lever/Ashby, usually apply without login)
2. Merge into ONE numbered list, max 8, career-board jobs first. For each:
   `<n>. <Title> - <Company> (<Location>) - Fit: Strong/Possible/Stretch - <one-line reason> - <link exactly as printed by the script>`
3. Fit labels: Senior/Staff/Lead/Principal/Architect titles or 3+ years production coding = Stretch. AI automation, AI ops, GenAI implementation, n8n/workflow, junior/mid AI roles = Strong or Possible.
4. End with: "Reply 'match <n>' to check fit or 'apply <n>' to prepare the application."
5. Remember the numbering - "apply 3" refers to item 3 of the latest digest.

## Company research ("tell me about <company>")
Use web_search (max 3). Give: what they do, their AI work, recent news, 3 smart questions to ask. Under 200 words. Only cite links that the search actually returned.

## Settings
Roles/cities/keywords: `~/job-agent/config/profile.json`. Company boards: `~/job-agent/config/ats_companies.json`. Edit these when the user asks to add or remove roles, cities or companies, and confirm.
Never log in to LinkedIn, Naukri or any job site.

---
name: job-search
description: Find new AI / GenAI / automation job openings in India and remote, rank them, and send a short digest. Use for "find jobs", "any new jobs?", the daily job digest, or company research before applying.
---

# Job Search

## Daily digest / "find jobs"
1. Run: `C:\Users\rajas\anaconda3\envs\job-agent\python.exe C:\Users\rajas\job-agent\scripts\job_search.py`
2. Reply in this format, max 7 jobs, highest score first:
   `1. <Title> - <Company> (<Location>) - <one-line why it fits> - <link>`
3. End with one line: "Reply 'applied <n>' to log it, or 'match <n>' to check fit."
4. If the script says "No new matching jobs today", say so in one line. Do not invent jobs.

## Wider search (only when the user asks, or the API returns nothing)
- Use `web_search` for: `"<role>" jobs Hyderabad OR Bangalore OR remote posted this week`.
- Only list results that have a real link. Mark them "(web)".
- Never log in to LinkedIn, Naukri or any job site, and never scrape pages that need a login.

## "applied <n>" after a digest
Run `C:\Users\rajas\anaconda3\envs\job-agent\python.exe C:\Users\rajas\job-agent\scripts\tracker.py add "<Company>" "<Title>" --source Adzuna --url "<link>"` using job number n from the last digest.

## Company research ("tell me about <company>")
Use `web_search` (max 3 searches). Give: what they do, AI/GenAI work they are known for, recent news (last 6 months), and 3 smart questions to ask the interviewer. Keep it under 200 words.

## Settings
Roles, cities, keywords and exclusions live in `C:\Users\rajas\job-agent\config\profile.json`. If the user says "also search for X roles" or "stop showing Y", edit that file and confirm the change.

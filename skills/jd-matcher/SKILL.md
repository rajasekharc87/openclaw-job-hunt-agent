---
name: jd-matcher
description: Compare a job description with the user's resume - fit score, matching and missing skills, tailored resume bullets, and a short cover note. Use for "match <n>", "check this JD", or "tailor my resume for this job".
---

# JD Matcher

Resume file: `C:\Users\rajas\job-agent\config\resume.md` (the user pastes their resume text here once).
If it is missing, ask the user to paste their resume once and save it to that file.

## Steps
1. Get the job description: from the pasted text, from the link (`web_fetch`), or from job number n of the last digest.
2. Read `resume.md`.
3. Reply with:
   - **Fit score /100** and one-line verdict (Strong / Possible / Stretch)
   - **Matching skills** (max 6)
   - **Missing skills** (max 5), each with a free way to learn it in under a week
   - **3 tailored resume bullets** for this job, using only facts already in resume.md
   - **4-line cover note / recruiter message**
   - **Keywords** to add for ATS, only if truthful
4. Ask: "Log this as applied?" If yes, use the job-tracker skill.

## Rules
- Never add skills, tools, numbers or titles that are not in resume.md. Suggest learning them instead.
- Keep the whole reply under 300 words.

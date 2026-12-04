# Job Hunt Agent (OpenClaw) - zero-cost personal AI job assistant

A personal AI agent that runs on my laptop and talks to me on Telegram. It finds AI / GenAI / automation jobs every morning, tracks my applications, reminds me to follow up, checks how well a job fits my resume, and runs mock interviews.

**Running cost today: ₹0.** Every part uses a free tier or runs locally. Paid upgrades are optional and listed in the roadmap.

---

## 1. Architecture

```
 Phone (Telegram)
        │  messages / daily digests
        ▼
 OpenClaw gateway (my laptop)  ── brain: Gemini (free API tier)
        │
        ├── Skills (SKILL.md instructions)
        │     ├── job-search       → finds + ranks jobs
        │     ├── job-tracker      → applications, follow-ups, stats
        │     ├── interview-coach  → mock interviews, revision, debriefs
        │     └── jd-matcher       → JD vs resume fit, tailored bullets
        │
        ├── Python scripts (standard library only, nothing to install)
        │     ├── job_search.py    → Adzuna jobs API (free) + scoring + de-duplication
        │     └── tracker.py       → SQLite database (local file)
        │
        ├── Web search: DuckDuckGo (key-free)
        └── Scheduled jobs: 8 AM digest, 6 PM follow-ups, Sunday summary
```

**Design choices**
- **Scripts do the facts, the AI does the language.** Job data and the tracker come from code and a database, so the AI cannot invent jobs or lose records.
- **Config, not code.** Roles, cities and keywords are in `config/profile.json`.
- **Safe by default.** No logins to job sites, no auto-apply, no sending emails. Telegram pairing means only my phone can use the bot.
- **Swappable brain.** The model is one line of config, so it can be upgraded later without changing anything else.

## 2. Zero-cost stack

| Part | Choice | Cost | Limit to watch |
|---|---|---|---|
| Agent | OpenClaw | Free, open source | - |
| AI model | Gemini API key (Google AI Studio) | Free tier | Daily request limits on the free tier |
| Jobs data | Adzuna API (India: `in`) | Free tier | About 1,000 calls/month |
| Web search | DuckDuckGo plugin | Free, no key | Unofficial and can break sometimes |
| Database | SQLite (built into Python) | Free | - |
| Chat | Telegram bot | Free | - |

**Staying at ₹0**
- 5 roles × 3 locations = 15 Adzuna calls per digest → about 450 per month, under the free limit. If you add roles, remove some elsewhere.
- Use only the scheduled jobs below. Keep OpenClaw's heartbeat off or set to a long interval.
- Don't add a credit card anywhere. Without billing, the free tiers simply stop at the limit instead of charging you.

## 3. Setup (about 1 hour)

**Step 1: Copy the project**
Put this folder at `~/job-agent` (Windows: `C:\Users\<you>\job-agent`).

**Step 2: Free keys**
1. Gemini: https://aistudio.google.com/apikey → Create API key.
2. Adzuna: https://developer.adzuna.com → register → copy App ID and App Key.
3. Copy `config/secrets.example.env` to `config/secrets.env` and paste the Adzuna keys.

**Step 3: Connect OpenClaw**
```bash
openclaw onboard --auth-choice gemini-api-key        # paste Gemini key
openclaw models set google/gemini-4-argon
openclaw plugins install @openclaw/duckduckgo-plugin
openclaw configure --section web                      # choose DuckDuckGo
```

**Step 4: Telegram**
```bash
# In Telegram: @BotFather → /newbot → copy token
openclaw channels add --channel telegram --token <BOT_TOKEN>
openclaw channels status --probe
# Send "hi" to your bot, then:
openclaw pairing list telegram
openclaw pairing approve telegram <CODE>
```

**Step 5: Install the skills**
Copy the 4 folders in `skills/` into `~/.openclaw/skills/`, then check:
```bash
openclaw skills list
```

**Step 6: Test the scripts on their own**
```bash
cd ~/job-agent/scripts
python3 job_search.py --mock      # offline test, no key needed
python3 job_search.py             # real jobs from Adzuna
python3 tracker.py stats
```
On Windows use `python` instead of `python3`. After `--mock`, delete `data/job_agent.db` so test data doesn't mix with real data.

**Step 7: Add your resume**
Paste your resume text into `config/resume.md` (used by jd-matcher).

**Step 8: Create the scheduled jobs**
Send these to your bot on Telegram (OpenClaw creates its own scheduled jobs from chat):
1. "Create a scheduled job every day at 8:00 AM Asia/Kolkata: use the job-search skill and send me the digest here."
2. "Create a scheduled job every day at 6:00 PM Asia/Kolkata: run tracker followups; only message me if something is due."
3. "Create a scheduled job every Sunday at 7:00 PM Asia/Kolkata: send my weekly job-hunt summary using the job-tracker skill."

Check them with `openclaw cron list` (newer versions may call this `openclaw automations list`).

## 4. Daily use (from Telegram)

| You send | What happens |
|---|---|
| `any new jobs?` | Fresh ranked list |
| `match 2` | Fit score + missing skills + tailored bullets for job 2 |
| `applied 2` / `applied to HCL, GenAI Engineer (Naukri)` | Saved to tracker |
| `HCL update: interview R1 Monday` | Status updated |
| `tell me about Mouritech` | Short company brief + questions to ask |
| `prep me for Infosys` | 5-question mock interview with scores |
| `quiz me on RAG` | Quick revision |
| `debrief Infosys` | Saves interview questions + lessons |
| `weekly summary` | Stats + follow-ups |
| `also search for "AI Product Analyst" roles` | Updates profile.json |

## 5. Roadmap (room to grow)

**Phase 2: still ₹0**
- Read job-alert emails (Naukri / LinkedIn / Indeed alerts) from Gmail through an email skill, so those jobs come in without scraping.
- n8n webhook: each new application also goes to a Google Sheet (n8n self-hosted is free).
- Add more free job sources (for example Remotive or Arbeitnow for remote roles) as extra functions in `job_search.py`.
- Voice notes: answer mock-interview questions by voice on Telegram.
- Backup model: a second free key (for example Groq with a Llama model) as fallback when Gemini's daily limit is reached.

**Phase 3: optional paid upgrades (only if needed)**
- Stronger model (Claude / OpenAI API, pay-as-you-go with a monthly cap) for deeper mock interviews and resume writing. Gemini stays as a cheap fallback.
- Run 24×7 on a small cloud server instead of the laptop.
- Multi-agent setup: separate "Scout" (jobs), "Coach" (interviews) and "Writer" (resume/cover notes) agents.
- Dashboard web page for the tracker.

## 6. Interview pitch (30 seconds)

"I built a personal AI job-hunt agent on OpenClaw. It runs on a schedule, pulls jobs from a jobs API, scores them against a configurable profile, removes duplicates in SQLite, and sends a digest to Telegram. I wrote four custom skills: job search, application tracking, JD-to-resume matching and interview coaching. A key design choice was letting scripts handle the facts and the LLM handle the language, so it can't hallucinate job listings. It runs at zero cost on free tiers, and the model is swappable through config."

## 7. Folder structure
```
job-agent/
├── README.md
├── config/
│   ├── profile.json              # what to search for (edit freely)
│   ├── secrets.example.env       # copy to secrets.env (never commit)
│   ├── openclaw-settings.json5   # reference settings
│   └── resume.md                 # you create this
├── scripts/
│   ├── common.py
│   ├── job_search.py
│   └── tracker.py
├── skills/
│   ├── job-search/SKILL.md
│   ├── job-tracker/SKILL.md
│   ├── interview-coach/SKILL.md
│   └── jd-matcher/SKILL.md
└── data/                         # SQLite database (created automatically, not committed)
```

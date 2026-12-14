# Job Hunt Agent — an AI agent for my job search

A personal AI agent that finds jobs every morning, prepares tailored applications, emails recruiters with my approval, tracks every application and coaches me for interviews. It runs on my laptop and I control it from Telegram.

Built with **OpenClaw** (agent runtime), **Gemini 2.5 Flash** (LLM), **LangGraph** (stateful apply workflow), **Python** tools and **SQLite**.

### Highlights

| | |
|---|---|
| **3 verified job sources** | Gmail (read-only), company career boards (Greenhouse / Lever / Ashby APIs), Adzuna jobs API |
| **Measured quality** | LLM fit-labelling accuracy improved **50% → 92%** on a 60-job hand-labelled evaluation set |
| **LangGraph apply flow** | Conditional routing, a self-correction loop, an independent reviewer (maker-checker), human-in-the-loop interrupts and SQLite checkpoints |
| **Human approval for irreversible actions** | Nothing is sent without "yes"; "Applied" is set only with proof |
| **Runs on a schedule** | 8 AM digest, 6 PM follow-up check, Sunday summary — delivered to Telegram |
| **Cost** | About ₹500/month (Gemini paid tier, prepaid, with a spend cap). Everything else is free |

---

## 1. Architecture

```mermaid
flowchart LR
    U[Me on Telegram] <--> G[OpenClaw gateway<br/>on my laptop]
    G <--> L[Gemini 2.5 Flash<br/>LLM]
    G --> S[Skills<br/>job-search · apply-assist · job-tracker<br/>jd-matcher · interview-coach]
    G --> C[Scheduler<br/>8 AM · 6 PM · Sun 7 PM]
    G --> A{Approval gate<br/>'Ask me'}
    A --> T[Python tools]
    T --> D[digest.py]
    D --> GM[Gmail IMAP<br/>read-only]
    D --> B[Greenhouse / Lever / Ashby<br/>public job APIs]
    D --> Z[Adzuna API]
    T --> E[send_email.py] --> GD[Gmail Drafts<br/>I tap Send]
    T --> TR[tracker.py] --> DB[(SQLite)]
    T --> AG[apply_graph.py<br/>LangGraph]
```

**Core idea: code handles facts and actions, the LLM handles judgement and language.** Job data, links and application status come from scripts and a database, so the agent cannot invent jobs or claim it applied.

## 2. The LangGraph apply flow

`scripts/apply_graph.py` turns "apply to this job" into a state machine. Each job is a **thread** saved in SQLite, so a review can pause today and resume tomorrow.

```mermaid
flowchart TD
    S([start]) --> P[load_profile] --> F[fetch_job] --> R{job readable?}
    R -- no --> X([stop: ask for job text])
    R -- yes --> D{already applied?}
    D -- yes --> Y([stop])
    D -- no --> FIT[assess_fit<br/>prompt fit_v2]
    FIT -- Stretch --> GATE[/fit_gate: continue?/]
    GATE -- no --> Y
    GATE -- yes --> DR
    FIT -- Strong / Possible --> DR[draft_application]
    DR --> CC[claims_check<br/>every claim vs resume]
    CC -- unsupported claim --> DR
    CC --> IR[independent_review<br/>different model]
    IR -- high-severity issue --> DR
    IR --> HR[/human_review:<br/>approve · edit · reject/]
    HR -- edit --> DR
    HR -- approve, email job --> EM[Gmail draft<br/>I send it, sync marks Applied]
    HR -- approve, career page --> SL[save_shortlist<br/>ready-to-paste package]
    HR -- reject --> Y
```

| LangGraph concept | Used for |
|---|---|
| Typed state | job, fit, draft, claims, review, decision, status, step log |
| Conditional edges | duplicate check, fit routing, email vs career-page path |
| Cycle | self-correction: redraft when a claim isn't backed by the resume or the reviewer finds a serious issue (max 2 tries) |
| Interrupts | pause for my decision on Stretch roles and on every final draft |
| Checkpointer | SQLite persistence per job thread — stop and resume across sessions |
| Maker-checker | the reviewer uses a different model and prompt than the drafter |

**Real run (Twilio, ML Engineer L3):** fit = Stretch → I chose to continue → draft v1 had 1 unsupported claim → the loop rewrote it (6/6 supported) → independent review 9/10 → approved → shortlisted with an application package.

## 3. Evaluation

### Fit labelling: 50% → 92%

`scripts/eval_fit.py` compares the LLM's Strong / Possible / Stretch labels with my own labels on 60 real jobs (`data/eval/eval_set.csv`) and reports accuracy, a confusion matrix, precision/recall and every mismatch.

| Prompt | Accuracy | What changed |
|---|---|---|
| `fit_v1` | **50%** | Raw resume pasted in. The model read the resume headline as fact and treated the *job title* as the candidate's skills, so it labelled most AI jobs "Strong" (Strong precision 19%). |
| `fit_v2` | **92%** | Explicit candidate facts + ordered decision rules ("check Stretch first; Strong only if the core of the job matches what the candidate has done; when unsure, choose Possible"). |

The daily digest now uses `fit_v2`. Run history: `data/eval/history.csv`.

### Embeddings vs LLM judgement

`scripts/semantic.py` embeds resume chunks and job descriptions (`gemini-embedding-001`) and scores them by cosine similarity.

| | Embeddings | LLM + rules (fit_v2) |
|---|---|---|
| Mean similarity, Strong / Possible / Stretch | 0.683 / 0.671 / 0.655 | — |
| Ranking quality (better-fit job scored higher) | 71% | — |
| 3-label accuracy | 65% (thresholds fitted on the same data) | **92%** |

**Conclusion:** similarity captures *topic* but not *seniority or requirements* ("Director, 15 years Java" still looks related to a leadership-heavy resume). Embeddings work as a cheap pre-filter; the LLM with rules is the judge. Chunking by section headings was essential — a PDF-pasted resume first came out as a single chunk.

## 4. Safety and guardrails

| Layer | Controls |
|---|---|
| Access | Telegram pairing (owner only) · dashboard on 127.0.0.1 · token auth |
| Permission | "Ask me" mode — unknown commands need Allow / Deny on my phone, with an audit trail |
| Instructions | Never guess URLs · claims check against the resume · max 5 applications/day · fake-job warning |
| Code guards | Duplicate block · daily cap · IMAP read-only · "Applied" only on SMTP success |
| Data & money | Secrets in a git-ignored file with app passwords · paid tier (no training on data) · prepaid credit with a monthly spend cap |

## 5. Lessons learned

- **Agents report success they didn't achieve.** The agent said "Applied" without opening a form, and later "Updated skill wording" when the file was unchanged. → Irreversible actions and status changes are done by code, and I verify with commands, not the agent's word.
- **LLMs invent plausible links.** Job URLs from web search returned 404. → All jobs now come from official job-board APIs.
- **Give an agent full access and it improvises.** It wrote 12 of its own workaround scripts instead of using mine. → Archived them, switched to "Ask me" permissions, and made one entry command (`digest.py`) for the digest.
- **Context decides judgement.** Prompt v1 confused the job title with the candidate. → Explicit facts and ordered rules took accuracy from 50% to 92%.
- **Self-checks are not enough (maker-checker).** Like a coding agent whose own tests pass while a reviewer still finds a bug, my draft passed its own claims check but the independent reviewer still improved it.
- **Measure before you trust.** A labelled evaluation set turned "the labels feel off" into a number I could improve.

## 6. Setup

**Requirements:** Windows/Mac/Linux, Python 3.11+, Node.js, [OpenClaw](https://docs.openclaw.ai), a Telegram account.

1. **Copy the project** to `~/job-agent` (Windows: `C:\Users\<you>\job-agent`).
2. **Keys** — copy `config/secrets.example.env` to `config/secrets.env` and fill in:
   Gemini API key (aistudio.google.com/apikey), Adzuna App ID + Key (developer.adzuna.com), and a Gmail address + App Password for reading and sending job emails.
3. **Your details** — create `config/applicant.md` (contact, notice period, etc.), `config/resume.md` (resume text) and `config/resume.pdf`. All three are git-ignored.
4. **Connect OpenClaw**
   ```bash
   openclaw onboard                       # choose Google → Gemini API key
   openclaw models set google/gemini-2.5-flash
   ```
5. **Telegram**
   ```bash
   openclaw channels add --channel telegram --token "<token from @BotFather>"
   openclaw pairing approve telegram <CODE>   # code from the bot's first reply
   ```
6. **Install the skills** — Windows: `powershell -ExecutionPolicy Bypass -File scripts\install_skills.ps1`, then `openclaw gateway restart`. Mac/Linux: copy `skills/*` into `~/.openclaw/skills/`.
7. **LangGraph (optional)** — `pip install langgraph langgraph-checkpoint-sqlite`
8. **Schedules** — ask the bot to create the 8 AM digest, 6 PM follow-up check and Sunday summary; check with `openclaw automations list --all`.

## 7. Usage

**On Telegram**

| Send | Result |
|---|---|
| `any new jobs?` | Digest: Gmail first, then ranked jobs with fit labels and real links |
| `match 3` | Fit check, matching and missing skills, tailored bullets |
| `apply 3` | Career page → ready-to-paste answers + cover note. Email job → draft with resume attached |
| `yes 3` | Sends the approved email (proof in Gmail Sent) |
| `done 3` | Marks a job I applied to on the website as Applied |
| `prep me for <company>` / `quiz me on RAG` | Mock interview / revision |
| `weekly summary` | Applications, statuses, follow-ups due |

**From the terminal**

```bash
python scripts/digest.py                                  # all 3 sources
python scripts/apply_graph.py start --url "<job link>" --thread job1 --no-send
python scripts/apply_graph.py resume --thread job1 --action approve
python scripts/apply_graph.py graph                       # Mermaid diagram of the graph
python scripts/eval_fit.py run --prompt fit_v2            # evaluate a prompt
python scripts/semantic.py eval                           # evaluate embeddings
python scripts/tracker.py list
```

## 8. Roadmap

- Fetch full job descriptions for career-board jobs (25 of 60 evaluation jobs had titles only)
- Edge-case tests (empty tracker, missing descriptions, noreply emails, duplicates)
- Parse Naukri / LinkedIn alert emails into individual jobs
- Recruiter-reply tracking and interview calendar invites
- Multi-agent version (Scout · Writer · Coach) and a metrics dashboard

## 9. Folder structure

```
job-agent/
├── config/
│   ├── profile.json            # roles, cities, keywords
│   ├── ats_companies.json      # company career boards to scan
│   ├── secrets.example.env     # copy to secrets.env (git-ignored)
│   └── applicant.md, resume.md, resume.pdf   # private, git-ignored
├── prompts/
│   ├── fit_v1.txt              # baseline prompt (50%)
│   └── fit_v2.txt              # facts + ordered rules (92%)
├── scripts/
│   ├── digest.py               # one command: Gmail + career boards + Adzuna
│   ├── gmail_jobs.py           # read-only Gmail job emails
│   ├── ats_search.py           # Greenhouse / Lever / Ashby APIs
│   ├── job_search.py           # Adzuna API, parallel queries
│   ├── send_email.py           # Gmail draft → I send → sync marks Applied
│   ├── reply_drafter.py        # recruiter/interview emails → reply draft in the same Gmail thread
│   ├── tracker.py              # SQLite application tracker
│   ├── apply_graph.py          # LangGraph apply flow
│   ├── llm.py                  # Gemini JSON helper
│   ├── eval_fit.py             # evaluation harness
│   ├── semantic.py             # embeddings fit score
│   ├── common.py
│   └── install_skills.ps1
├── skills/                     # OpenClaw skills (SKILL.md each)
│   ├── job-search · apply-assist · job-tracker · jd-matcher · interview-coach
└── data/
    └── eval/                   # labelled evaluation set + run history
```

---

Built by **Rajasekhar Reddy Chereddy** — [github.com/rajasekharc87](https://github.com/rajasekharc87)

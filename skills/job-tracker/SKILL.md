---
name: job-tracker
description: Log job applications, update their status, list them, find follow-ups due, and give weekly stats. Use when the user says "applied to", "<company> update", "my applications", "follow-ups", or "weekly summary".
---

# Job Tracker

All data is in a local SQLite file. Always use the script; never keep application data only in chat.
Script: `C:\Users\rajas\anaconda3\envs\job-agent\python.exe C:\Users\rajas\job-agent\scripts\tracker.py <command>`

| User says | Run |
|---|---|
| "applied to HCL, GenAI Engineer (Naukri)" | `add "HCL" "GenAI Engineer" --source Naukri` |
| "HCL update: interview R1 on Monday" | `update "HCL" "Interview R1" --notes "Monday"` |
| "HCL rejected" | `update "HCL" "Rejected"` |
| "my applications" / "show interviews" | `list` / `list --status "Interview R1"` |
| "any follow-ups?" | `followups` |
| "weekly summary" | `stats` then `followups` |
| "export my tracker" | `export` and send the CSV text |

Allowed statuses: Applied, Screening, Interview R1, Interview R2, HR Round, Offer, Rejected, Withdrawn.

## Rules
- Confirm each change in one short line, e.g. "Logged: HCL - GenAI Engineer (Applied)".
- For follow-ups, offer a short, polite follow-up message draft. Never send emails or messages yourself.
- If a company name is ambiguous, ask once before writing.

## Weekly summary format
- Applications this week / total
- Status breakdown
- Follow-ups due
- One practical suggestion for next week (e.g. "3 applications pending 10+ days, follow up on Monday").

"""LangGraph version of the apply flow: a state machine with conditional edges, a self-correction loop,
human-in-the-loop interrupts and SQLite persistence (stop at a review, resume later).

Install once (in the job-agent env):  pip install langgraph langgraph-checkpoint-sqlite

Usage:
  python apply_graph.py start --url <job link> [--thread myjob1] [--email hr@co.com] [--text-file jd.txt] [--no-send]
  python apply_graph.py resume --thread myjob1 --action approve
  python apply_graph.py resume --thread myjob1 --action edit --feedback "shorter, mention the evaluation result"
  python apply_graph.py resume --thread myjob1 --action reject
  python apply_graph.py resume --thread myjob1 --action yes        # answer to the Stretch-fit question
  python apply_graph.py status --thread myjob1
  python apply_graph.py graph                                      # prints a Mermaid diagram of the graph
Offline test: set JOBAGENT_MOCK=1 (PowerShell: $env:JOBAGENT_MOCK="1")
"""
import argparse
import html
import json
import re
import sqlite3
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import List, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from common import CONFIG_DIR, DATA_DIR, ROOT, db
from llm import REVIEW_MODEL, ask_json

HERE = Path(__file__).resolve().parent
MAX_REVISIONS = 2
NOT_RECRUITER = re.compile(r"no-?reply|donotreply|notification|alerts?@|jobs@|mailer|privacy|support@|example\.com", re.I)


# ---------------------------------------------------------------- state
class ApplyState(TypedDict, total=False):
    url: str
    job_text: str
    company: str
    role: str
    recruiter_email: Optional[str]
    route: str                    # "email" | "career"
    applicant: str
    resume: str
    fit_label: str
    fit_reason: str
    draft: dict                   # subject, cover_note, bullets, screening_answers
    claims: List[dict]            # [{claim, source, supported}]
    review: dict                  # independent reviewer: score, verdict, issues
    revisions: int
    feedback: str
    decision: str                 # approve | edit | reject
    no_send: bool
    status: str                   # final outcome
    log: List[str]


def add_log(state, msg):
    return (state.get("log") or []) + [msg]


# ---------------------------------------------------------------- nodes
def load_profile(state: ApplyState):
    applicant = (CONFIG_DIR / "applicant.md").read_text(encoding="utf-8")
    resume = (CONFIG_DIR / "resume.md").read_text(encoding="utf-8")
    if "<" in applicant and ">" in applicant:
        raise RuntimeError("applicant.md still has <placeholders>. Fill it first.")
    return {"applicant": applicant, "resume": resume[:6000], "revisions": 0,
            "log": add_log(state, "Loaded applicant.md and resume.md")}


def fetch_job(state: ApplyState):
    text = state.get("job_text") or ""
    if not text and state.get("url"):
        try:
            req = urllib.request.Request(state["url"], headers={"User-Agent": "Mozilla/5.0 job-agent"})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read().decode("utf-8", "replace")
            raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
            text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
            text = re.sub(r"\s+", " ", text)[:9000]
        except Exception as e:
            text = f"(could not fetch the page: {e})"
    info = ask_json(
        "From this job posting, extract JSON {\"company\": str, \"role\": str, \"recruiter_email\": str|null}. "
        "recruiter_email only if the post explicitly asks candidates to email an application or CV to that address.\n\n"
        f"POSTING:\n{text[:9000]}",
        mock_answer={"company": "MockCo", "role": "GenAI Engineer", "recruiter_email": "hr@mockco.example"})
    email = state.get("recruiter_email") or info.get("recruiter_email")
    if email and NOT_RECRUITER.search(email):
        email = None
    route = "email" if email else "career"
    return {"job_text": text, "company": info.get("company") or "Unknown", "role": info.get("role") or "Unknown",
            "recruiter_email": email, "route": route,
            "log": add_log(state, f"Fetched job: {info.get('role')} at {info.get('company')} -> route={route}")}


def job_readable(state):
    """Stop early if the job page could not be read - judging an empty page wastes calls and gives fake labels."""
    text = state.get("job_text") or ""
    if text.startswith("(could not fetch") or len(text) < 200:
        return {"status": "Could not read the job description. Copy the job text into a file and use --text-file jd.txt",
                "log": add_log(state, "Job text missing or too short - stopped")}
    return {}


def check_duplicate(state: ApplyState):
    row = db().execute("SELECT status FROM applications WHERE lower(company)=lower(?) AND lower(role)=lower(?)",
                       (state["company"], state["role"])).fetchone()
    if row and row["status"] != "Shortlisted":
        return {"status": f"Already in tracker as {row['status']} - stopped", "log": add_log(state, "Duplicate found")}
    return {"log": add_log(state, "No duplicate in tracker")}


def assess_fit(state: ApplyState):
    template = (ROOT / "prompts" / "fit_v2.txt").read_text(encoding="utf-8")
    prompt = template.format(resume="", title=state["role"], company=state["company"], location="",
                             description=state["job_text"][:4000])
    out = ask_json(prompt, mock_answer={"label": "Possible", "reason": "mock"})
    return {"fit_label": out.get("label", "Possible"), "fit_reason": out.get("reason", ""),
            "log": add_log(state, f"Fit: {out.get('label')} - {out.get('reason')}")}


def fit_gate(state: ApplyState):
    answer = interrupt({"question": f"Fit is STRETCH ({state.get('fit_reason')}). Continue anyway? (yes/no)"})
    if str(answer).strip().lower() not in ("yes", "y", "approve", "continue"):
        return {"status": "Stopped by you at the fit check", "log": add_log(state, "Stopped at fit gate")}
    return {"log": add_log(state, "You chose to continue despite Stretch fit")}


def draft_application(state: ApplyState):
    fb = state.get("feedback") or ""
    prompt = f"""Write a job application for this candidate.
POSITIONING: present him as an AI Automation / GenAI Engineer. Lead with what he has built (n8n AI agents, RAG chatbot,
Python RAG project, OpenClaw job agent with tool calling, guardrails and evaluation 50%->92%). Use "hands-on" for these.
Mention 14+ years of enterprise delivery as a strength, not his main identity.
NEVER invent employers, job titles, years, degrees, certifications or skills not in the resume.

APPLICANT DETAILS:\n{state['applicant']}\n\nRESUME:\n{state['resume']}\n
JOB ({state['role']} at {state['company']}):\n{state['job_text'][:5000]}\n
{('REVISION FEEDBACK - fix these: ' + fb) if fb else ''}
Reply JSON: {{"subject": str, "cover_note": "120-160 words, ending BEFORE any sign-off (no 'Best regards', no name, no contact details - the signature is added by code)",
"bullets": [3 tailored resume bullets], "screening_answers": {{"question": "answer", ...}} (2-3 likely questions)}}"""
    draft = ask_json(prompt, mock_answer={"subject": "Application - GenAI Engineer - Mock", "cover_note": "Dear team, ...",
                                          "bullets": ["Built n8n agents", "Built RAG chatbot", "Built job agent"],
                                          "screening_answers": {"Notice period?": "Immediate"}})
    return {"draft": draft, "feedback": "", "revisions": state.get("revisions", 0) + 1,
            "log": add_log(state, f"Draft v{state.get('revisions', 0) + 1} written")}


def claims_check(state: ApplyState):
    d = state["draft"]
    prompt = f"""Check every claim about the candidate in this application against his resume and applicant details.
RESUME:\n{state['resume']}\n\nAPPLICANT DETAILS:\n{state['applicant']}\n
APPLICATION:\n{json.dumps(d, ensure_ascii=False)}\n
Reply JSON: {{"claims": [{{"claim": str, "source": "short quote from resume/applicant or empty", "supported": true|false}}]}}"""
    out = ask_json(prompt, mock_answer={"claims": [{"claim": "Built n8n agents", "source": "n8n", "supported": True}]})
    claims = out.get("claims", [])
    bad = [c for c in claims if not c.get("supported")]
    upd = {"claims": claims, "log": add_log(state, f"Claims check: {len(claims) - len(bad)} supported, {len(bad)} unsupported")}
    if bad:
        upd["feedback"] = "Remove or correct these unsupported claims: " + "; ".join(c["claim"] for c in bad)
    return upd


def independent_review(state: ApplyState):
    """Maker-checker: a different prompt AND a different model review the draft before a human sees it."""
    d = state["draft"]
    prompt = f"""You are an independent reviewer. You did NOT write this application. Review it strictly, as both
(1) a senior technical recruiter for this role and (2) a compliance checker.
Check: relevance to the job's top requirements; specific evidence instead of buzzwords; length and clarity;
contact details present; nothing invented beyond the resume and applicant details; tone; typos.

JOB ({state['role']} at {state['company']}):\n{state['job_text'][:4000]}\n
RESUME:\n{state['resume'][:4000]}\n\nAPPLICANT DETAILS:\n{state['applicant']}\n
APPLICATION:\n{json.dumps(d, ensure_ascii=False)}\n
Reply JSON: {{"score": 1-10, "verdict": "pass" | "revise",
"issues": [{{"severity": "high" | "medium" | "low", "issue": str, "fix": str}}]}}
Use "revise" only if there is at least one high-severity issue."""
    rv = ask_json(prompt, mock_answer={"score": 8, "verdict": "pass", "issues": []}, temperature=0, model=REVIEW_MODEL)
    high = [i for i in rv.get("issues", []) if i.get("severity") == "high"]
    upd = {"review": rv, "log": add_log(state, f"Independent review ({REVIEW_MODEL}): score {rv.get('score')}/10, "
                                           f"{len(high)} high-severity issue(s)")}
    if high:
        upd["feedback"] = "Independent reviewer found: " + "; ".join(f"{i['issue']} -> {i.get('fix', '')}" for i in high)
    return upd


def human_review(state: ApplyState):
    d = state["draft"]
    decision = interrupt({
        "review": "Approve, edit or reject this application",
        "route": state["route"] + (f" -> {state['recruiter_email']}" if state["route"] == "email" else ""),
        "fit": f"{state.get('fit_label')} - {state.get('fit_reason')}",
        "subject": d.get("subject"), "cover_note": d.get("cover_note"),
        "bullets": d.get("bullets"), "screening_answers": d.get("screening_answers"),
        "claims": state.get("claims"),
        "independent_review": state.get("review"),
    })
    action = (decision or {}).get("action", "reject")
    upd = {"decision": action, "log": add_log(state, f"You chose: {action}")}
    if action == "edit":
        upd["feedback"] = decision.get("feedback", "")
        upd["revisions"] = 0          # a human edit gets a fresh self-correction budget
    if action == "reject":
        upd["status"] = "Rejected by you - nothing sent"
    return upd


def send_email_node(state: ApplyState):
    d = state["draft"]
    py = sys.executable
    out = subprocess.run([py, str(HERE / "send_email.py"), "draft", "--company", state["company"], "--role", state["role"],
                          "--to", state["recruiter_email"], "--subject", d["subject"], "--body", d["cover_note"]]
                         + (["--ps"] if re.search(r"\b(ai|genai|gen ai|agent|agentic|automation|llm|ml|machine learning)\b",
                                                  state["role"], re.I) else []),
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"send_email\.py send (\w+)", out.stdout)
    if not m:
        return {"status": f"Draft failed: {out.stderr.strip()[-200:] or out.stdout[-200:]}", "log": add_log(state, "Draft failed")}
    did = m.group(1)
    if state.get("no_send"):
        return {"status": f"Email draft {did} saved, NOT sent (--no-send). Send later: send_email.py send {did}",
                "log": add_log(state, "Draft saved, not sent")}
    sent = subprocess.run([py, str(HERE / "send_email.py"), "send", did], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    ok = "SENT" in sent.stdout
    return {"status": sent.stdout.strip() if ok else f"Send failed: {(sent.stderr or sent.stdout).strip()[-200:]}",
            "log": add_log(state, "Email sent (proof from Gmail)" if ok else "Email send failed")}


def save_shortlist(state: ApplyState):
    d = state["draft"]
    subprocess.run([sys.executable, str(HERE / "tracker.py"), "add", state["company"], state["role"],
                    "--status", "Shortlisted", "--source", "career page", "--url", state.get("url") or ""],
                   capture_output=True, text=True)
    pkg_dir = DATA_DIR / "applications"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w-]+", "_", f"{state['company']}_{state['role']}")[:60]
    pkg = pkg_dir / f"{safe}.md"
    answers = "\n".join(f"- **{q}** {a}" for q, a in (d.get("screening_answers") or {}).items())
    pkg.write_text(f"# {state['role']} - {state['company']}\n\nApply here: {state.get('url')}\n\n## Cover note\n{d.get('cover_note')}\n\n"
                   f"## Resume bullets\n" + "\n".join(f"- {b}" for b in d.get("bullets", [])) +
                   f"\n\n## Screening answers\n{answers}\n", encoding="utf-8")
    return {"status": f"Shortlisted. Application package: {pkg}. Apply on the site, then: tracker.py update \"{state['company']}\" Applied",
            "log": add_log(state, "Shortlisted + package saved")}


# ---------------------------------------------------------------- routing (conditional edges)
def after_duplicate(state):  return END if state.get("status") else "assess_fit"
def after_fit(state):        return "fit_gate" if state.get("fit_label") == "Stretch" else "draft_application"
def after_gate(state):       return END if state.get("status") else "draft_application"
def after_claims(state):
    if state.get("feedback") and state.get("revisions", 0) < MAX_REVISIONS:
        return "draft_application"            # self-correction loop (unsupported claims)
    return "independent_review"
def after_review_check(state):
    if state.get("feedback") and state.get("revisions", 0) < MAX_REVISIONS:
        return "draft_application"            # reviewer found a high-severity issue
    return "human_review"
def after_review(state):
    return {"approve": "send_email" if state["route"] == "email" else "save_shortlist",
            "edit": "draft_application"}.get(state.get("decision"), END)


def build(checkpointer=None):
    g = StateGraph(ApplyState)
    for name, fn in [("load_profile", load_profile), ("fetch_job", fetch_job), ("job_readable", job_readable), ("check_duplicate", check_duplicate),
                     ("assess_fit", assess_fit), ("fit_gate", fit_gate), ("draft_application", draft_application),
                     ("claims_check", claims_check), ("independent_review", independent_review), ("human_review", human_review),
                     ("send_email", send_email_node), ("save_shortlist", save_shortlist)]:
        g.add_node(name, fn)
    g.add_edge(START, "load_profile")
    g.add_edge("load_profile", "fetch_job")
    g.add_edge("fetch_job", "job_readable")
    g.add_conditional_edges("job_readable", lambda s: END if s.get("status") else "check_duplicate", ["check_duplicate", END])
    g.add_conditional_edges("check_duplicate", after_duplicate, ["assess_fit", END])
    g.add_conditional_edges("assess_fit", after_fit, ["fit_gate", "draft_application"])
    g.add_conditional_edges("fit_gate", after_gate, ["draft_application", END])
    g.add_edge("draft_application", "claims_check")
    g.add_conditional_edges("claims_check", after_claims, ["draft_application", "independent_review"])
    g.add_conditional_edges("independent_review", after_review_check, ["draft_application", "human_review"])
    g.add_conditional_edges("human_review", after_review, ["send_email", "save_shortlist", "draft_application", END])
    g.add_edge("send_email", END)
    g.add_edge("save_shortlist", END)
    return g.compile(checkpointer=checkpointer)


# ---------------------------------------------------------------- CLI
def checkpointer():
    from langgraph.checkpoint.sqlite import SqliteSaver
    DATA_DIR.mkdir(exist_ok=True)
    return SqliteSaver(sqlite3.connect(DATA_DIR / "langgraph.db", check_same_thread=False))


def show(result, app, config):
    pending = result.get("__interrupt__") if isinstance(result, dict) else None
    if not pending:  # older LangGraph versions: read the interrupt from the saved state
        snap = app.get_state(config)
        pending = [i for t in (snap.tasks or []) for i in (getattr(t, "interrupts", None) or [])] if snap.next else None
    if pending:
        value = pending[0].value
        print("\n=== PAUSED - waiting for you ===")
        print(json.dumps(value, indent=2, ensure_ascii=False))
        tid = config["configurable"]["thread_id"]
        if "question" in value:
            print(f"\nAnswer with: python apply_graph.py resume --thread {tid} --action yes   (or no)")
        else:
            print(f"\nNext: python apply_graph.py resume --thread {tid} --action approve | edit --feedback \"...\" | reject")
        return
    state = app.get_state(config).values
    print("\n=== FINISHED ===")
    print("Status:", state.get("status"))
    print("Steps:\n  " + "\n  ".join(state.get("log", [])))


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("start")
    p.add_argument("--url", default=""); p.add_argument("--thread"); p.add_argument("--email")
    p.add_argument("--text-file"); p.add_argument("--no-send", action="store_true")
    p = sp.add_parser("resume")
    p.add_argument("--thread", required=True); p.add_argument("--action", required=True)
    p.add_argument("--feedback", default="")
    p = sp.add_parser("status"); p.add_argument("--thread", required=True)
    sp.add_parser("graph")
    a = ap.parse_args()

    if a.cmd == "graph":
        print(build().get_graph().draw_mermaid())
        return
    app = build(checkpointer())
    if a.cmd == "start":
        tid = a.thread or re.sub(r"\W+", "", (a.url or "job")[-20:]) or "job"
        config = {"configurable": {"thread_id": tid}}
        if app.get_state(config).values:
            sys.exit(f"Thread '{tid}' already exists. Use: status --thread {tid}, or start with a new --thread name.")
        init = {"url": a.url, "no_send": a.no_send, "log": []}
        if a.email:
            init["recruiter_email"] = a.email
        if a.text_file:
            init["job_text"] = Path(a.text_file).read_text(encoding="utf-8")
        print(f"Thread: {tid}")
        show(app.invoke(init, config), app, config)
    elif a.cmd == "resume":
        config = {"configurable": {"thread_id": a.thread}}
        snap = app.get_state(config)
        if not snap.next:
            sys.exit("Nothing is waiting on this thread.")
        waiting_for = snap.next[0]
        value = a.action if waiting_for == "fit_gate" else {"action": a.action, "feedback": a.feedback}
        show(app.invoke(Command(resume=value), config), app, config)
    else:
        config = {"configurable": {"thread_id": a.thread}}
        snap = app.get_state(config)
        print("Waiting at:", snap.next or "nothing (finished)")
        print("Status:", snap.values.get("status"))
        print("Steps:\n  " + "\n  ".join(snap.values.get("log", [])))


if __name__ == "__main__":
    main()

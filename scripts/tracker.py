"""Application tracker + interview log (SQLite, free, local).

Usage:
  python3 tracker.py add "HCL" "GenAI Engineer" [--status Shortlisted|Applied] [--source Naukri] [--url URL]
  python3 tracker.py remove 3                            # delete row #3 (e.g. a duplicate)
  python3 tracker.py update "HCL" "Interview R1"        # updates latest application at that company
  python3 tracker.py list [--status Applied]
  python3 tracker.py followups                           # Applied with no update for N days
  python3 tracker.py stats                               # weekly / overall summary
  python3 tracker.py debrief "Infosys" "R1 technical" --questions "..." --well "..." --improve "..."
  python3 tracker.py debriefs [--company Infosys]
  python3 tracker.py export                              # CSV to stdout (for Sheets/Excel)

Statuses: Shortlisted (not applied yet), Applied, Screening, Interview R1, Interview R2, HR Round, Offer, Rejected, Withdrawn
"""
import argparse
import csv
import sys

from common import db, load_profile


def out(rows, cols):
    if not rows:
        print("(nothing)")
        return
    for r in rows:
        print(" | ".join(str(r[c]) if r[c] is not None else "-" for c in cols))


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("add"); p.add_argument("company"); p.add_argument("role")
    p.add_argument("--source"); p.add_argument("--url"); p.add_argument("--notes")
    p.add_argument("--status", default="Shortlisted")
    p = sp.add_parser("remove"); p.add_argument("id", type=int)
    p = sp.add_parser("update"); p.add_argument("company"); p.add_argument("status"); p.add_argument("--notes")
    p = sp.add_parser("list"); p.add_argument("--status")
    sp.add_parser("followups"); sp.add_parser("stats"); sp.add_parser("export")
    p = sp.add_parser("debrief"); p.add_argument("company"); p.add_argument("round")
    p.add_argument("--questions", default=""); p.add_argument("--well", default=""); p.add_argument("--improve", default="")
    p = sp.add_parser("debriefs"); p.add_argument("--company")
    a = ap.parse_args()
    conn = db()

    if a.cmd == "add":
        dup = conn.execute("SELECT id, status FROM applications WHERE lower(company)=lower(?) AND lower(role)=lower(?)",
                           (a.company, a.role)).fetchone()
        if dup:
            sys.exit(f"Already in tracker: #{dup['id']} {a.company} - {a.role} ({dup['status']}). Use update instead.")
        conn.execute("INSERT INTO applications(company,role,status,source,url,notes) VALUES(?,?,?,?,?,?)",
                     (a.company, a.role, a.status, a.source, a.url, a.notes))
        conn.commit(); print(f"Saved: {a.company} - {a.role} ({a.status})")

    elif a.cmd == "remove":
        conn.execute("DELETE FROM applications WHERE id=?", (a.id,))
        conn.commit(); print(f"Removed #{a.id}")

    elif a.cmd == "update":
        row = conn.execute("SELECT id FROM applications WHERE lower(company)=lower(?) ORDER BY id DESC LIMIT 1",
                           (a.company,)).fetchone()
        if not row:
            sys.exit(f"No application found for {a.company}. Add it first.")
        conn.execute("UPDATE applications SET status=?, updated_on=date('now','localtime'), "
                     "notes=COALESCE(notes||' | ','')||COALESCE(?,'') WHERE id=?", (a.status, a.notes, row["id"]))
        conn.commit(); print(f"Updated {a.company} -> {a.status}")

    elif a.cmd == "list":
        q, args = "SELECT * FROM applications", ()
        if a.status:
            q, args = q + " WHERE lower(status)=lower(?)", (a.status,)
        out(conn.execute(q + " ORDER BY updated_on DESC", args).fetchall(),
            ["id", "company", "role", "status", "applied_on", "updated_on", "source"])

    elif a.cmd == "followups":
        days = load_profile().get("followup_after_days", 7)
        rows = conn.execute("SELECT * FROM applications WHERE status IN ('Applied','Screening') "
                            "AND julianday('now','localtime')-julianday(updated_on) >= ? ORDER BY updated_on", (days,)).fetchall()
        print(f"No update for {days}+ days:")
        out(rows, ["company", "role", "status", "updated_on"])

    elif a.cmd == "stats":
        tot = conn.execute("SELECT COUNT(*) c FROM applications").fetchone()["c"]
        wk = conn.execute("SELECT COUNT(*) c FROM applications WHERE applied_on >= date('now','localtime','-7 day')").fetchone()["c"]
        print(f"Total applications: {tot} | This week: {wk}")
        for r in conn.execute("SELECT status, COUNT(*) c FROM applications GROUP BY status ORDER BY c DESC"):
            print(f"  {r['status']}: {r['c']}")
        nj = conn.execute("SELECT COUNT(*) c FROM seen_jobs WHERE first_seen >= date('now','localtime','-7 day')").fetchone()["c"]
        print(f"New jobs shown this week: {nj}")

    elif a.cmd == "debrief":
        conn.execute("INSERT INTO interview_log(company,round,questions,went_well,to_improve) VALUES(?,?,?,?,?)",
                     (a.company, a.round, a.questions, a.well, a.improve))
        conn.commit(); print(f"Debrief saved for {a.company} ({a.round})")

    elif a.cmd == "debriefs":
        q, args = "SELECT * FROM interview_log", ()
        if a.company:
            q, args = q + " WHERE lower(company)=lower(?)", (a.company,)
        for r in conn.execute(q + " ORDER BY id DESC", args):
            print(f"[{r['logged_on']}] {r['company']} - {r['round']}\n  Q: {r['questions']}\n"
                  f"  Well: {r['went_well']}\n  Improve: {r['to_improve']}\n")

    elif a.cmd == "export":
        rows = conn.execute("SELECT * FROM applications ORDER BY id").fetchall()
        w = csv.writer(sys.stdout)
        if rows:
            w.writerow(rows[0].keys()); w.writerows([tuple(r) for r in rows])


if __name__ == "__main__":
    main()

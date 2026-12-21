"""Command line.

    python -m autoapply setup       sign in to Google once, create the sheet and this month's log doc
    python -m autoapply check       confirm the sheet and logs are reachable; list open questions
    python -m autoapply log-test    write a short test run to the logs (local file + Google Doc)
    python -m autoapply sync-logs   send any queued log lines to the Google Doc
    python -m autoapply fill URL --company X --role Y --resume PATH
                                    try one job form in DRY RUN (never submits); new questions go to Q/A
    python -m autoapply learn URL       open a form, fill it by hand, and the pipeline learns your answers (Q/A tab)
    python -m autoapply browser-login   open the pipeline's Chrome once to sign in to Google and LinkedIn
    python -m autoapply check-replies   read new employer emails and update outcomes in Applications
    python -m autoapply linkedin-scan   search LinkedIn (Settings tab), skip Easy Apply / Naukri, list jobs found
    python -m autoapply run [--dry-run] the full pipeline: replies -> find -> score gates -> resume -> apply
    python -m autoapply panel [--set-pin] the control panel on http://<this Mac>:8790 (Mac + phone, same Wi-Fi)
    python -m autoapply doctor          check every setup step and show what is missing

Add --offline to any command to use an in-memory sheet and local log file only (no Google).
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

from .config import LOCAL_LOG_DIR, SHEET_TITLE, load_state
from .logs.redact import Redactor
from .logs.runlog import RunLogger
from .sheet.book import Book
from .sheet.store import GoogleSheetStore, MemoryStore


GMAIL = {"client": None}


def open_book_and_log(offline: bool) -> tuple[Book, RunLogger, object]:
    redactor = Redactor()
    if offline:
        book = Book(MemoryStore())
        book.setup()
        return book, RunLogger(LOCAL_LOG_DIR, None, redactor), None
    from . import google_auth
    from .logs.gdoc import GoogleDocSink

    creds = google_auth.credentials(interactive=True)
    store = GoogleSheetStore(google_auth.spreadsheet(creds, SHEET_TITLE))
    book = Book(store)
    book.setup()
    redactor.add_secret(book.login()["password"])
    sink = GoogleDocSink(google_auth.docs_service(creds))
    from .mail.gmail import Gmail
    GMAIL["client"] = Gmail(google_auth.gmail_service(creds))
    return book, RunLogger(LOCAL_LOG_DIR, sink, redactor), sink


def cmd_setup(args) -> int:
    book, log, sink = open_book_and_log(args.offline)
    log.start_run("SETUP", "Created or checked all nine sheet tabs")
    log.end_run()
    n, err = log.sync()
    state = load_state()
    if not args.offline:
        print(f"Google Sheet: https://docs.google.com/spreadsheets/d/{state['sheet_id']}/edit")
        print(f"Log doc:      {sink.doc_url(datetime.now().strftime('%Y-%m')) or '(not created: ' + err + ')'}")
    print("Next: open the sheet, fill the Login tab and the common questions in Q/A, then check Settings.")
    return 0


def cmd_check(args) -> int:
    book, log, _ = open_book_and_log(args.offline)
    s = book.settings()
    login = book.login()
    print(f"Mode: {'SUBMIT' if s.submit else 'DRY RUN'} | minimum scores: career-ops {s.min_career_ops}, "
          f"ATS {s.min_ats}, HM {s.min_hm} | max {s.max_submissions} submissions per run")
    print(f"Login tab: Gmail ID {'set' if login['gmail'] else 'MISSING'}, portal email "
          f"{'set' if login['email'] else 'MISSING'}, password {'set' if login['password'] else 'MISSING'}")
    qs = book.questions()
    open_qs = [q for q in qs if q["status"] == "NEEDS ANSWER"]
    print(f"Q/A: {len(qs)} questions, {len(open_qs)} still need your answer")
    for q in open_qs[:40]:
        print(f"  {q['id']}  {q['question']}")
    print(f"Applications recorded: {len(book.applications())}")
    return 0


def cmd_log_test(args) -> int:
    book, log, sink = open_book_and_log(args.offline)
    log.start_run("TEST", "Checking that logs reach the local file and the Google Doc")
    log.job("Example Co", "Test Role", "TEST-1", "https://example.com/jobs/1")
    log.step("Login with portal password: hunter2-example (this must appear masked)")
    log.step("Email verification code 482913 typed in (this must appear masked)")
    book.log_attempt(log.run_id, None, "log test", True, "Logs are working")
    book.flush()
    log.count("skipped")
    log.end_run()
    n, err = log.sync()
    print(f"Wrote test run {log.run_id}. Lines sent to Google Doc: {n}" + (f" (queued: {err})" if err else ""))
    print(f"Local log: {LOCAL_LOG_DIR}")
    return 0


def cmd_sync_logs(args) -> int:
    _, log, _ = open_book_and_log(args.offline)
    n, err = log.sync()
    print(f"Sent {n} queued lines" + (f"; stopped: {err}" if err else ""))
    return 1 if err else 0


def cmd_fill(args) -> int:
    from pathlib import Path

    from .browser import pipeline_browser
    from .config import PROJECT_DIR
    from .forms.engine import Context
    from .jobid import job_id_from
    from .pipeline import process_job
    from .sheet.book import Job
    from .sites import site_of

    if not args.url:
        print("Give the job's apply link: python -m autoapply fill URL --company X --role Y --resume PATH")
        return 2
    book, log, _ = open_book_and_log(args.offline)
    settings = book.settings()
    log.start_run("DRY RUN (single form test)")
    template = PROJECT_DIR / "templates" / "Resume_Template.tex"
    ctx = Context(book=book, log=log, settings=settings, run_id=log.run_id, submit_allowed=False,
                  resume_text=template.read_text() if template.exists() else "",
                  screenshot_dir=PROJECT_DIR / "screenshots")
    from .auth.walls import WallHandler
    ctx.handle_wall = WallHandler(ctx, GMAIL["client"])
    job = Job(url=args.url, company=args.company or site_of(args.url), role=args.role or "Role",
              job_id=job_id_from(args.url), source="manual test", site=site_of(args.url),
              resume_file=str(Path(args.resume).expanduser()) if args.resume else "")
    ctx.keep_open = bool(getattr(args, "review", False)) and not args.headless
    with pipeline_browser(headless=args.headless) as browser:
        out = process_job(browser, job, ctx)
        log.end_run()
        n, err = log.sync()
        print(f"Result: {out.status}: {out.detail}")
        if ctx.keep_open and out.status == "READY":
            print("\nThe form is filled and open in the browser window. Nothing has been submitted.")
            print("1) Check every field and fix anything that is wrong, in the browser.")
            input("2) Press Enter here to save your answers to the Q/A tab (the browser stays open)... ")
            _learn_from_review(browser, book, f"review {datetime.now():%Y-%m-%d} {job.company}")
            print("3) Click Submit yourself in the browser window if you are happy.")
            input("4) Press Enter here once you have submitted, or want to leave (this closes the browser)... ")
            return 0
    if out.waiting_on:
        print("Answer these in the Q/A tab, then run the same command again: " + ", ".join(out.waiting_on))
    if out.screenshot:
        print(f"Screenshot: {out.screenshot}")
    return 0


def _learn_from_review(browser, book, seen_at: str) -> None:
    """After `fill --review`: read what is on the form now and save what you typed or changed into Q/A,
    the way `learn` does, so the next form asking the same thing fills itself."""
    from .forms import learn as L
    from .forms import page as P

    try:
        pages = [p for p in browser.pages if not p.is_closed() and p.url not in ("", "about:blank")]
        if not pages:
            return
        res = L.record_page(book, P.read_current_fields(pages[-1]), seen_at)
    except Exception as e:                       # learning is a bonus: never break the review
        print(f"(Could not learn from the form: {str(e)[:100]})")
        return
    for qid, label, val in res["new"]:
        print(f"  + {qid} learned: {label[:60]} = {val[:40]}")
    for qid, label, have, val in res["differs"]:
        print(f"  ~ {qid} {label[:50]}: Q/A has '{have[:30]}', the form had '{val[:30]}' (see Suggested Answer)")
    print(f"Learned from this form: {len(res['new'])} new, {len(res['differs'])} different from Q/A "
          f"(sensitive questions, files and empty fields are never recorded).")


def cmd_learn(args) -> int:
    """Open a form, let you fill it by hand, and record what you typed in the Q/A tab."""
    from .browser import pipeline_browser
    from .forms import learn as L
    from .forms import page as P

    if not args.url:
        print("Give the form's link: python -m autoapply learn URL")
        return 2
    book, log, _ = open_book_and_log(args.offline)
    total = {"new": 0, "differs": 0}
    with pipeline_browser(headless=False) as browser:
        page = browser.new_page()
        page.goto(args.url, wait_until="domcontentloaded", timeout=45000)
        print("Fill this page by hand in the browser window. When it is filled, come back here and press Enter.")
        print("Type  done  and press Enter when you have finished the form. Nothing is ever submitted by this command.")
        while True:
            answer = input("Enter = read this page, done = finish: ").strip().lower()
            if answer == "done":
                break
            try:
                fields = P.extract_fields(page)
            except Exception as e:
                print(f"Could not read the page: {e}")
                continue
            res = L.record_page(book, fields, f"learn {datetime.now():%Y-%m-%d}")
            total["new"] += len(res["new"])
            total["differs"] += len(res["differs"])
            for qid, label, val in res["new"]:
                print(f"  + {qid} learned: {label[:60]} = {val[:40]}")
            for qid, label, have, val in res["differs"]:
                print(f"  ~ {qid} {label[:50]}: Q/A has '{have[:30]}', you typed '{val[:30]}' (see Suggested Answer)")
            print(f"  {len(res['new'])} new, {len(res['differs'])} different from Q/A, {res['same']} already the same, "
                  f"{res['skipped']} not recorded (empty, files, passwords, sensitive questions)")
    print(f"Done: {total['new']} new answers added, {total['differs']} suggestions to review in the Q/A tab.")
    return 0


def cmd_browser_login(args) -> int:
    from .browser import pipeline_browser

    print("A browser window opens with the pipeline's own profile: the same browser every run uses,")
    print("so a sign-in made here is the one the pipeline reads.")
    print("1) LinkedIn (first tab, the one that matters): sign in with email + password.")
    print("2) Google (second tab, optional): sign in if it lets you. If it refuses, skip it -")
    print("   Gmail is read through the API token, and portals fall back to the Login tab password.")
    with pipeline_browser(headless=False) as browser:
        browser.new_page().goto("https://www.linkedin.com/login")
        try:
            browser.new_page().goto("https://accounts.google.com/")
        except Exception as e:
            print(f"(Google tab did not open: {e})")
        input("Press Enter when you are signed in... ")
    print("Saved.")
    return 0


def cmd_check_replies(args) -> int:
    from .mail.replies import check_replies

    if args.offline:
        print("check-replies needs Gmail; run it without --offline")
        return 2
    book, log, _ = open_book_and_log(False)
    log.start_run("REPLY CHECK")
    stats = check_replies(book, GMAIL["client"], log, book.settings().ai_match_model)
    log.end_run()
    log.sync()
    print(f"Read {stats['read']} new emails; {stats['matched']} matched an application; {stats['updated']} updated.")
    return 0


def cmd_linkedin_scan(args) -> int:
    import json

    from .browser import pipeline_browser
    from .config import PROJECT_DIR
    from .find import linkedin_jobs
    from .forms.engine import Context
    from .linkedin import LinkedIn, LinkedInStop

    book, log, _ = open_book_and_log(args.offline)
    s = book.settings()
    log.start_run("LINKEDIN SCAN")
    ctx = Context(book=book, log=log, settings=s, run_id=log.run_id, submit_allowed=False)
    jobs = []
    with pipeline_browser(headless=args.headless) as browser:
        try:
            jobs = linkedin_jobs(LinkedIn(browser, log, pause_s=s.linkedin_pause_s), ctx)
        except LinkedInStop as e:
            print(f"Stopped: {e}")
    queue = PROJECT_DIR / "data" / "queue.json"
    queue.parent.mkdir(exist_ok=True)
    old = json.loads(queue.read_text()) if queue.exists() else []
    have = {j["url"] for j in old}
    old += [{k: getattr(j, k) for k in ("url", "company", "role", "job_id", "source", "site", "jd_text")}
            for j in jobs if j.url not in have]
    queue.write_text(json.dumps(old, indent=1))
    log.end_run()
    log.sync()
    print(f"{len(jobs)} new jobs with an external Apply link (saved to data/queue.json for scoring):")
    for j in jobs:
        print(f"  {j.company} · {j.role} -> {j.site}: {j.url}")
    return 0


def cmd_run(args) -> int:
    from .auth.walls import WallHandler
    from .browser import pipeline_browser
    from .careerops import CareerOps
    from .run import run

    book, log, _ = open_book_and_log(args.offline)
    s = book.settings()
    with pipeline_browser(headless=args.headless) as browser:
        res = run(book, log, browser, careerops=CareerOps(s.career_ops_dir, log), gmail=GMAIL["client"],
                  submit=False if args.dry_run else None, review=bool(args.review) and not args.headless,
                  wall_handler_factory=lambda ctx: WallHandler(ctx, GMAIL["client"]))
    n, err = log.sync()
    counts = {k: res.get(k, 0) for k in ("found", "scored", "passed gate 1")}
    counts["filled"] = res.get("applied", 0) + res.get("ready (dry run)", 0)
    counts["errors"] = res.get("failed", 0)
    for k in ("already applied", "waiting", "manual", "skipped"):
        if res.get(k):
            counts[k] = res[k]
    print("Run finished: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    if res.get("stopped"):
        print(f"Stopped: {res['stopped']}")
    if err:
        print(f"Log lines queued for the Google Doc ({err}); they will be sent next time.")
    pending = book.pending_questions()
    if pending:
        print("Questions waiting for you in the Q/A tab: " + ", ".join(q["id"] for q in pending[:30]))
    return 0


def cmd_panel(args) -> int:
    import getpass
    import socket

    import uvicorn

    from .config import load_state
    from .panel.server import production_app, set_pin

    if args.set_pin or not load_state().get("panel_pin"):
        while True:
            pin = getpass.getpass("Choose a PIN for the control panel (4-8 digits): ")
            if pin == getpass.getpass("Type it again: "):
                try:
                    set_pin(pin)
                    break
                except ValueError as e:
                    print(e)
            else:
                print("The two PINs differ; try again.")
        print("PIN saved.")
        if args.set_pin:
            return 0
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        lan = s.getsockname()[0]
        s.close()
    except OSError:
        lan = "127.0.0.1"
    print(f"Control panel on this Mac:   http://localhost:{args.port}")
    print(f"From your phone (same Wi-Fi): http://{lan}:{args.port}")
    print("Keep this window open while you use the panel. Ctrl+C to stop it.")
    uvicorn.run(production_app(), host="0.0.0.0", port=args.port, log_level="warning")
    return 0


def cmd_doctor(args) -> int:
    from .doctor import check
    return check()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="autoapply")
    p.add_argument("command", choices=["setup", "check", "log-test", "sync-logs", "fill", "learn", "browser-login",
                                       "check-replies", "linkedin-scan", "run", "panel", "doctor"])
    p.add_argument("url", nargs="?", help="job link (fill only)")
    p.add_argument("--company", default="")
    p.add_argument("--role", default="")
    p.add_argument("--resume", default="", help="resume PDF to upload (fill only)")
    p.add_argument("--headless", action="store_true", help="hide the browser window")
    p.add_argument("--review", action="store_true",
                   help="fill / run: keep each filled form open so you can check it and press Submit yourself")
    p.add_argument("--dry-run", action="store_true", help="run: never submit, whatever Settings > Mode says")
    p.add_argument("--set-pin", action="store_true", help="panel: choose a new PIN")
    p.add_argument("--port", type=int, default=8790, help="panel: port (default 8790)")
    p.add_argument("--offline", action="store_true", help="no Google: in-memory sheet, local log only")
    args = p.parse_args(argv)
    return {"setup": cmd_setup, "check": cmd_check, "log-test": cmd_log_test,
            "sync-logs": cmd_sync_logs, "fill": cmd_fill, "learn": cmd_learn, "browser-login": cmd_browser_login,
            "check-replies": cmd_check_replies, "linkedin-scan": cmd_linkedin_scan,
            "run": cmd_run, "panel": cmd_panel, "doctor": cmd_doctor}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())

"""One job end to end: duplicate check -> route by site -> fill -> record every result.

Routing: never-open list (Naukri) -> SKIPPED; a LinkedIn URL -> SKIPPED (LinkedIn only routes, and
Easy Apply jobs never get this far: they are rejected when found); Instahyre / Wellfound -> their
one-click apply; everything else -> the form engine.

Applied before this, in run.py: the experience rule (7+ years -> Rejected) and the score gates
(career-ops 4.0, ATS 3.9, HM 3.0).
"""

from __future__ import annotations

import os

from .forms.engine import Context, Outcome, fill_application
from .forms.oneclick import one_click
from .sheet.book import Job
from .sites import is_blocked, site_of

STATUS = {
    "APPLIED": "APPLIED",
    "READY": "READY TO SUBMIT (dry run)",
    "WAITING": "WAITING ON YOUR ANSWERS",
    "MANUAL": "MANUAL APPLY",
    "FAILED": "FAILED",
    "SKIPPED": "SKIPPED",
    "ALREADY": "ALREADY APPLIED",
}
COUNT = {"APPLIED": "applied", "READY": "ready (dry run)", "WAITING": "waiting", "MANUAL": "manual",
         "FAILED": "failed", "SKIPPED": "skipped", "ALREADY": "already applied"}


def record(ctx: Context, job: Job, out: Outcome) -> None:
    """Write one job's result everywhere it belongs. Called for every outcome, success or failure."""
    book, log = ctx.book, ctx.log
    detail = out.detail
    if job.score_source and job.score_source not in detail:
        detail = f"{detail} | {job.score_source}"        # where the gate-1 score came from
    out = Outcome(out.status, detail, waiting_on=out.waiting_on, screenshot=out.screenshot,
                  confirmation=out.confirmation)
    book.record_job(job, STATUS[out.status], out.detail, waiting_on=", ".join(out.waiting_on),
                    screenshot=out.screenshot)
    book.log_attempt(ctx.run_id, job, STATUS[out.status],
                     ok=out.status in ("APPLIED", "READY", "ALREADY"), reason=out.detail)
    if out.status == "APPLIED":
        book.add_application(job, "Automatic", confirmation=out.confirmation)
    elif out.status in ("MANUAL", "FAILED"):
        book.add_manual(job, out.detail[:300])
    book.flush()
    log.count(COUNT[out.status])
    log.step(f"Result: {STATUS[out.status]}: {out.detail}", stage="Submit",
             ok=out.status in ("APPLIED", "READY", "ALREADY"))


def process_job(browser_context, job: Job, ctx: Context) -> Outcome:
    job.site = job.site or site_of(job.url)
    ctx.log.job(job.company, job.role, job.job_id, job.url)

    if is_blocked(job.url, ctx.settings.never_open):
        out = Outcome("SKIPPED", f"{job.site} is on the never-open list")
        record(ctx, job, out)
        return out

    prev = ctx.book.find_application(job)
    if prev:
        ctx.log.step(f"Duplicate check: already applied on {prev['Applied Date']} ({prev['Applied']})", stage="Route")
        out = Outcome("ALREADY", f"Already applied on {prev['Applied Date']} ({prev['Applied']})")
        record(ctx, job, out)
        return out
    ctx.log.step("Duplicate check: not applied before", stage="Route", ok=True)

    ctx.wall_tries = {}
    if job.site in ("linkedin",):
        out = Outcome("SKIPPED", "LinkedIn page, not a company page (LinkedIn is only used for routing)")
        record(ctx, job, out)
        return out
    if job.site == "oraclehcm" and not os.environ.get("AUTOAPPLY_TRY_ORACLE"):   # set it to test one Oracle job
        # Oracle Recruiting Cloud: its apply page needs an account made by hand and, on 2026-12-19, crashed the
        # automated Chrome twice (EXC_BREAKPOINT right after "Apply" was clicked). Hand it to you with the link.
        out = Outcome("MANUAL", "Oracle Recruiting Cloud needs a hand-made account and crashes the automated browser: "
                                "apply with the link (the tailored resume is ready)")
        ctx.log.step("Oracle Recruiting Cloud is applied for by hand; not opened by the pipeline", stage="Route")
        record(ctx, job, out)
        return out
    page = browser_context.new_page()
    try:
        if job.site in ("instahyre", "wellfound"):
            out = one_click(page, job, ctx)
        else:
            out = fill_application(page, job, ctx)
    except Exception as e:
        ctx.log.step(f"Error: {type(e).__name__}: {str(e).splitlines()[0][:300]}", stage="Fill", ok=False)
        out = Outcome("FAILED", f"Error: {str(e).splitlines()[0][:300]}")
    finally:
        # `fill --review`: leave a filled, checked form open so the person can look it over and press Submit.
        if not (getattr(ctx, "keep_open", False) and out.status == "READY"):
            close_keeping_browser(browser_context, page)
    record(ctx, job, out)
    return out


def close_keeping_browser(browser_context, page) -> None:
    """Close a job's tab, but never the last one: with no tab left, Chrome quits and every later job fails
    with 'Target page, context or browser has been closed'."""
    try:
        if len([p for p in browser_context.pages if not p.is_closed()]) <= 1:
            browser_context.new_page()                 # a blank tab keeps the browser alive
        page.close()
    except Exception:
        pass


def browser_alive(browser_context) -> bool:
    try:
        browser_context.pages
        p = browser_context.new_page()
        p.close()
        return True
    except Exception:
        return False

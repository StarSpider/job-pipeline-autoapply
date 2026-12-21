"""One-click apply for Instahyre and Wellfound.

Log in (Google) if asked, press the site's own apply button ("Apply", "I'm Interested", ...).
If a small dialog opens with questions (e.g. Wellfound's note to the company), those are
answered from the Q/A tab like any form. Dry run stops before the final click.
"""

from __future__ import annotations

import re

from . import page as P
from .engine import Context, Outcome, _handle_wall, _resolve_ai, _shot
from .plan import build_plan
from ..sheet.book import Job

APPLY_BTN = ('button:has-text("I\'m Interested"), button:has-text("I am interested"), button:has-text("Interested"), '
             'button:has-text("Apply now"), button:has-text("Easy apply"), button:has-text("Apply")')
SEND_BTN = ('[role="dialog"] button:has-text("Send application"), [role="dialog"] button:has-text("Submit application"), '
            '[role="dialog"] button:has-text("Send"), [role="dialog"] button:has-text("Submit"), '
            '[role="dialog"] button:has-text("Apply"), button:has-text("Send application")')
DONE = re.compile(r"(?i)\bapplied\b|application (sent|submitted)|interest (has been )?(shared|sent)|you.ve shown interest")


def _visible(loc):
    for i in range(loc.count()):
        if loc.nth(i).is_visible():
            return loc.nth(i)
    return None


def one_click(page, job: Job, ctx: Context) -> Outcome:
    log = ctx.log
    page.set_default_timeout(10000)
    log.step(f"Opening {job.url} ({job.site} one-click apply)", stage="Log in")
    page.goto(job.url, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(2000)
    for _ in range(3):
        wall = P.detect_wall(page)
        if not wall:
            break
        stop = _handle_wall(page, ctx, job, wall)
        if stop:
            stop.screenshot = _shot(page, ctx, job, "wall")
            return stop
        page.goto(job.url, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)

    body = page.evaluate("() => document.body.innerText")
    if re.search(r"(?i)\byou applied\b|\balready applied\b|application sent\b", body):
        return Outcome("ALREADY", f"{job.site} shows this job as already applied")
    btn = _visible(page.locator(APPLY_BTN))
    if not btn:
        return Outcome("MANUAL", f"No apply button found on {job.site}", screenshot=_shot(page, ctx, job, "nobutton"))
    label = btn.inner_text().strip()

    dialog_first = re.search(r"(?i)^apply", label) is not None     # Wellfound opens a dialog; Instahyre applies at once
    if not dialog_first and not ctx.submit_allowed:
        log.step(f'Dry run: would press "{label}"', stage="Submit", ok=True)
        return Outcome("READY", f'Dry run: one-click "{label}" found; not pressed', screenshot=_shot(page, ctx, job, "ready"))

    log.step(f'Pressing "{label}"', stage="Fill")
    btn.click()
    page.wait_for_timeout(1500)

    send = _visible(page.locator(SEND_BTN))
    if send:                                                       # a dialog with questions
        fields = P.extract_fields(page)
        if fields:
            plan = build_plan(ctx.book, fields, job, model=ctx.settings.ai_match_model)
            if not plan.ready:
                ctx.book.flush()
                return Outcome("WAITING", " ; ".join(plan.problems)[:1500], plan.waiting_on, _shot(page, ctx, job, "waiting"))
            _resolve_ai(plan, job, ctx)
            for it in plan.items:
                P.fill_field(page, it)
                log.step(f'"{it.field.label}" = {", ".join(it.picks) if it.picks else str(it.value)[:120]}  [{it.qa_id}]', stage="Fill")
            bad = [it.field.label for it in plan.items if not P.read_back_ok(it, P.read_back(page, it))]
            if bad:
                return Outcome("FAILED", "Fill check failed: " + ", ".join(bad), screenshot=_shot(page, ctx, job, "bad"))
        shot = _shot(page, ctx, job, "dialog")
        if not ctx.submit_allowed:
            log.step("Dry run: stopped before sending", stage="Submit", ok=True)
            return Outcome("READY", "Dry run: one-click dialog filled and checked; not sent", screenshot=shot)
        send.click()
        page.wait_for_timeout(2500)

    body = page.evaluate("() => document.body.innerText")
    after = _shot(page, ctx, job, "sent")
    if DONE.search(body):
        log.step("Site confirms the application", stage="Submit", ok=True)
        return Outcome("APPLIED", f"Applied with {job.site} one-click", screenshot=after, confirmation=True)
    return Outcome("FAILED", f"No confirmation from {job.site} after pressing apply", screenshot=after)

"""Fills one application, page by page, and decides what happened.

Outcomes:
  APPLIED        submitted and a confirmation was seen
  READY          dry run: every page filled and checked, stopped before Submit
  WAITING        a question needs your answer in the Q/A tab
  PAUSED         (internal) CAPTCHA wait in progress
  MANUAL         phone OTP, CAPTCHA not solved in time, no form found, unsupported wall
  FAILED         a field could not be filled correctly, or the portal rejected the submit
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import ai
from ..logs.runlog import RunLogger
from ..notify import notify
from ..sheet.book import Book, Job, Settings
from ..sites import MANUAL_ONLY, apply_url, is_ignored, site_of
from ..text import ai_slots, fill_ai_slots
from . import page as P
from . import rescue, snapshot
from .plan import Plan, build_plan

MAX_PAGES = 12


@dataclass
class Outcome:
    status: str
    detail: str
    waiting_on: list[str] = field(default_factory=list)
    screenshot: str = ""
    confirmation: bool = False


@dataclass
class Context:
    book: Book
    log: RunLogger
    settings: Settings
    run_id: str
    submit_allowed: bool
    resume_text: str = ""
    screenshot_dir: Path = Path("screenshots")
    should_stop: Callable[[], bool] = lambda: False
    captcha_continue: Callable[[], bool] = lambda: False       # control panel "Continue" button
    # Login / account creation / email codes (auth.walls.WallHandler).
    # Returns True (cleared), an Outcome (stop with it) or False (cannot clear -> Manual Apply).
    handle_wall: Callable[[object, P.Wall, Job], object] | None = None
    template: Path | None = None            # master resume, used to correct Workday's autofill
    workday_rules: bool = False             # tests: treat any site as Workday
    wall_tries: dict = field(default_factory=dict)
    trace: dict = field(default_factory=dict)             # what the filler saw on the current page (for failure snapshots)


def _shot(page, ctx: Context, job: Job, tag: str) -> str:
    ctx.screenshot_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() else "-" for c in f"{job.company}-{job.job_id}-{tag}")[:90]
    path = ctx.screenshot_dir / f"{safe}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        return str(path)
    except Exception:
        return ""


def _wait_for_captcha(page, ctx: Context, job: Job) -> bool:
    """Pause until you solve the puzzle (or press Continue). False if it times out."""
    minutes = ctx.settings.captcha_wait_min
    ctx.log.alert("captcha", f"CAPTCHA at {job.company}: solve it in the pipeline's browser on your Mac, "
                             f"then press Continue (waiting up to {minutes:g} min)")
    notify("CAPTCHA needs you", f"{job.company}: solve the puzzle in the pipeline's browser window")
    deadline = time.time() + minutes * 60
    while time.time() < deadline:
        if ctx.should_stop():
            return False
        w = P.detect_wall(page)
        if not w or w.kind != "CAPTCHA" or ctx.captcha_continue():
            ctx.log.alert("", "CAPTCHA cleared, carrying on")
            return True
        page.wait_for_timeout(3000)
    ctx.log.alert("", "CAPTCHA not solved in time; job moved to Manual Apply")
    return False


def _wait_for_signin(page, ctx: Context, job: Job, minutes: float = 30) -> bool:
    """Review mode: you make the account / sign in by hand in the open browser; carry on when the page moves on."""
    ctx.log.alert("review", f"{job.company}: this site needs an account. Create it or sign in yourself in the pipeline's "
                            f"browser window; the form is filled automatically afterwards (or press Continue). "
                            f"Waiting up to {minutes:g} min")
    notify("Account needed", f"{job.company}: sign in or create the account in the pipeline's browser window")
    deadline = time.time() + minutes * 60
    while time.time() < deadline:
        if ctx.should_stop():
            return False
        try:
            w = P.detect_wall(page)
        except Exception:
            w = None                                            # the page is changing under us: look again
        if (not w) or w.kind not in ("LOGIN", "EMAIL_OTP") or ctx.captcha_continue():
            ctx.log.alert("", "Signed in, carrying on")
            page.wait_for_timeout(1500)
            return True
        page.wait_for_timeout(3000)
    ctx.log.alert("", "Not signed in in time; job moved to Manual Apply")
    return False


def _handle_wall(page, ctx: Context, job: Job, wall: P.Wall) -> Outcome | None:
    """None = wall cleared, keep going. Otherwise the Outcome to stop with."""
    if wall.kind == "CAPTCHA":
        return None if _wait_for_captcha(page, ctx, job) else Outcome(
            "MANUAL", f"CAPTCHA not solved within {ctx.settings.captcha_wait_min:g} min")
    if wall.kind == "PHONE_OTP":
        ctx.log.step("Phone (SMS) code requested: moving to Manual Apply", stage="Log in", ok=False)
        return Outcome("MANUAL", wall.detail)
    if wall.kind == "LOGIN" and getattr(ctx, "keep_open", False):      # review mode: you make the account
        if _wait_for_signin(page, ctx, job):
            return None
        return Outcome("MANUAL", "Waited for you to sign in or create the account, but it did not happen")
    tries = ctx.wall_tries.get(wall.kind, 0)
    if ctx.handle_wall and tries < 2:
        ctx.wall_tries[wall.kind] = tries + 1
        res = ctx.handle_wall(page, wall, job)
        if res is True:
            return None
        if isinstance(res, Outcome):
            return res
    ctx.log.step(f"{wall.detail}: cannot clear it automatically", stage="Log in", ok=False)
    return Outcome("MANUAL", wall.detail)


def _resolve_ai(plan: Plan, job: Job, ctx: Context) -> None:
    slots = [{"key": f"s{i}", "item": it, "question": it.field.label, "template": it.template,
              "instructions": ai_slots(it.template)} for i, it in enumerate(plan.items) if it.template]
    if not slots:
        return
    if not ai.available():
        raise RuntimeError("Answers use [[AI: ...]] but ANTHROPIC_API_KEY is not set")
    fills = ai.fill_slots(ctx.settings.ai_model, job.company, job.role, job.jd_text, ctx.resume_text,
                          [{k: v for k, v in s.items() if k != "item"} for s in slots])
    for s in slots:
        it = s["item"]
        it.value = " ".join(fill_ai_slots(it.template, fills[s["key"]]).split())
        ctx.log.step(f'Claude wrote the [[AI]] part of "{it.field.label}"', stage="Fill")
        if it.field.max_length and len(it.value) > it.field.max_length:
            raise ValueError(f'"{it.field.label}" answer is {len(it.value)} characters; the form allows {it.field.max_length}')


def _suggest(plan: Plan, ctx: Context) -> None:
    if not plan.new_questions or not ai.available():
        return
    try:
        known = [{"question": q["question"], "answer": q["answer"]} for q in ctx.book.questions()
                 if q["status"] == "READY" and q["answer"]]
        for qid, text in ai.suggest_answers(ctx.settings.ai_match_model, ctx.resume_text, known, plan.new_questions).items():
            ctx.book.suggest(qid, f"{text}   (Claude, from your resume)")
    except Exception as e:
        ctx.log.step(f"Could not draft suggested answers: {e}", stage="Fill")


def fill_application(page, job: Job, ctx: Context) -> Outcome:
    """Fills the application; when it ends badly, saves what the page looked like (failures/ folder)."""
    ctx.trace = {}
    try:
        out = _fill_application(page, job, ctx)
    except Exception as e:
        path = snapshot.save(page, ctx.screenshot_dir.parent / "failures", job, "FAILED", f"{type(e).__name__}: {e}", ctx.trace)
        if path:
            ctx.log.step(f"Saved what the page looked like for fixing: {path}", stage="Check", ok=False)
        raise
    if snapshot.worth_saving(out.status, out.detail):
        path = snapshot.save(page, ctx.screenshot_dir.parent / "failures", job, out.status, out.detail, ctx.trace)
        if path:
            ctx.log.step(f"Saved what the page looked like for fixing: {path}", stage="Check", ok=False)
    return out


def _fill_application(page, job: Job, ctx: Context) -> Outcome:
    log = ctx.log
    url = apply_url(job.url, job.site)
    page.set_default_timeout(10000)
    log.step(f"Opening {url}", stage="Log in")
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    for state, ms in (("load", 45000), ("networkidle", 30000)):   # let the page finish opening; slow pages are fine
        try:
            page.wait_for_load_state(state, timeout=ms)
        except Exception:
            pass
    page.wait_for_timeout(3000)
    if is_ignored(page.url):                       # the link redirected to Hirist / Indeed
        return Outcome("SKIPPED", "The link leads to Hirist/Indeed, which are ignored")
    landed = site_of(page.url)
    if landed in MANUAL_ONLY and landed != job.site:   # e.g. a company link that redirects to Oracle Recruiting Cloud
        log.step(f"The link redirected to {landed}; handing it to you without touching the page", stage="Route")
        return Outcome("MANUAL", MANUAL_ONLY[landed] + " (the tailored resume is ready)")
    if "oraclecloud.com" in page.url:
        try:                                   # Oracle draws its Apply button with JavaScript, a few seconds after load
            page.wait_for_selector('.apply-now-button, button:has-text("Apply"), a:has-text("Apply")',
                                   state="visible", timeout=60000)
        except Exception:
            pass
    if job.site == "workday" or "myworkdayjobs.com" in url:
        try:                                   # Workday draws the page with JavaScript after load
            page.wait_for_selector('[data-automation-id]', timeout=20000)
        except Exception:
            pass
    P.dismiss_cookies(page)
    if P.unwrap_embedded_form(page):
        log.step("Form is embedded from the ATS; opened it directly", stage="Log in")
    cv_fill = None
    if job.site == "workday" or ctx.workday_rules:
        from . import workday as WD
        exps, edus = WD.history(ctx.template) if ctx.template and ctx.template.exists() else ([], [])
        cv_fill = lambda f: WD.cv_item(f, exps, edus, log)

    for page_no in range(1, MAX_PAGES + 1):
        if ctx.should_stop():
            return Outcome("FAILED", "Stopped by you before finishing this form")
        wall = P.detect_wall(page)
        if wall:
            log.step(f"Page {page_no}: {wall.detail}", stage="Log in")
            stop = _handle_wall(page, ctx, job, wall)
            if stop:
                stop.screenshot = _shot(page, ctx, job, f"p{page_no}-wall")
                return stop
            continue                                             # re-read the page after the wall

        if cv_fill and WD.autofill_with_resume(page, job.resume_file, log):
            continue
        if cv_fill:
            try:
                WD.ensure_sections(page, exps, edus, log)       # open one Work Experience / Education box per entry
            except Exception as e:
                log.step(f"Workday: could not add résumé entries ({type(e).__name__})", stage="Fill", ok=False)
        fields = P.extract_fields(page)
        if sum(bool(re.search(r"code digit \d+ of|digit \d+ of (six|\d)", f.label, re.I)) for f in fields) >= 4:
            # a code split over single-character boxes that appeared a moment after the wall check: it is the
            # email-code step, not six questions to answer
            log.step(f"Page {page_no}: Portal asks for a code sent by email", stage="Log in")
            stop = _handle_wall(page, ctx, job, P.Wall("EMAIL_OTP", "Portal asks for a code sent by email"))
            if stop:
                stop.screenshot = _shot(page, ctx, job, f"p{page_no}-wall")
                return stop
            continue
        back_on_job_page = page_no > 1 and len(fields) < 3 and not P.find_next(page) and not P.find_submit(page)
        if (page_no == 1 or back_on_job_page) and len(fields) < 3 and P.open_apply_if_needed(page):
            log.step("Clicked the job page's Apply button", stage="Log in")
            P.unwrap_embedded_form(page)
            continue
        if not fields and not P.find_next(page) and not P.find_submit(page):
            for _ in range(20):                 # the form may still be drawing itself: give it up to ~40 s
                page.wait_for_timeout(2000)
                if ctx.should_stop():
                    return Outcome("FAILED", "Stopped by you before finishing this form")
                fields = P.extract_fields(page)
                if fields or P.find_next(page) or P.find_submit(page) or P.detect_wall(page):
                    log.step(f"Page {page_no}: the form finished drawing", stage="Log in")
                    break
        if not fields and not P.find_next(page) and not P.find_submit(page):
            if P.detect_wall(page):
                continue                         # a CAPTCHA or sign-in wall appeared: handle it on the next pass
            return Outcome("MANUAL", "No application form found on the page", screenshot=_shot(page, ctx, job, "noform"))

        ctx.trace = {"page_no": page_no, "fields": fields}
        log.step(f"Page {page_no}: {len(fields)} fields found", stage="Fill")
        plan = build_plan(ctx.book, fields, job, cv_fill, model=ctx.settings.ai_match_model)
        for n in plan.notes:
            log.step(n, stage="Fill")
        if plan.left_blank:
            log.step(f"Left blank (optional, no saved answer): {', '.join(plan.left_blank)[:600]}", stage="Fill")
        for q in plan.new_questions:
            log.step(f'New question {q["id"]} added to Q/A: "{q["question"]}"', stage="Fill")
        _suggest(plan, ctx)
        assist = bool(getattr(ctx, "keep_open", False))       # `fill --review`: never give up, hand over instead
        needs_you: list[str] = []
        if not plan.ready and assist:
            ctx.book.flush()
            for p in plan.problems:
                needs_you.append(f"no saved answer yet: {p}")
                log.step(f"Left for you (no saved answer): {p}", stage="Fill", ok=False)
        elif not plan.ready:
            ctx.book.flush()
            log.step(f"Waiting on your answers: {', '.join(plan.waiting_on)}", stage="Fill", ok=False)
            return Outcome("WAITING", " ; ".join(plan.problems)[:1500], plan.waiting_on,
                           _shot(page, ctx, job, f"p{page_no}-waiting"))

        _resolve_ai(plan, job, ctx)
        bad = []
        rescued: set[str] = set()
        ctx.trace["plan_items"] = plan.items
        ctx.trace["bad"] = bad
        for it in plan.items:
            try:
                P.fill_field(page, it)
                shown = it.value if it.field.type != "file" else Path(it.value).name
                log.step(f'"{it.field.label}" = {", ".join(it.picks) if it.picks else shown[:120]}  [{it.qa_id}]',
                         stage="Fill")
            except Exception as e:
                why = str(e).splitlines()[0][:150]
                if ctx.settings.ai_rescue and ai.available() and not ctx.workday_rules:
                    try:                            # Claude only points at the element; the answer is still yours
                        if rescue.fill_via_rescue(page, ctx.settings.ai_match_model, it):
                            rescued.add(it.field.uid)
                            log.step(f'"{it.field.label}": the normal filler could not reach it; Claude found the field '
                                     f'on the page and your answer was typed in  [{it.qa_id}]', stage="Fill")
                            continue
                    except Exception as e2:
                        why += f" (AI helper also failed: {str(e2).splitlines()[0][:80]})"
                bad.append(f'"{it.field.label}": {why}')
        page.wait_for_timeout(1500)                 # Workday redraws fields after a country/phone-code pick
        mism = []
        for it in plan.items:
            if it.field.uid in rescued:
                continue
            got = P.read_back(page, it)
            if got is None:                         # the field was redrawn: give it a moment and look again
                page.wait_for_timeout(1500)
                got = P.read_back(page, it)
            if not P.read_back_ok(it, got):
                mism.append((it, got))
        if mism:                                   # one more try before calling it a failure
            page.wait_for_timeout(500)
            again = []
            for it, _ in mism:
                try:
                    P.fill_field(page, it)
                    page.wait_for_timeout(400)
                except Exception:
                    pass
                got = P.read_back(page, it)
                if P.read_back_ok(it, got):
                    log.step(f'"{it.field.label}" did not take the first time; filled again and it is right', stage="Fill")
                else:
                    again.append((it, got))
            mism = again
        for it, got in mism:
            bad.append(f'"{it.field.label}" shows "{str(got)[:60]}" instead of the intended answer')
        shot = _shot(page, ctx, job, f"p{page_no}")
        if bad:
            for b in bad:
                log.step(f"Check failed: {b}", stage="Check", ok=False)
            if not assist:
                return Outcome("FAILED", "Fill check failed: " + " ; ".join(bad)[:1400], screenshot=shot)
            needs_you.extend(f"check by hand: {b}" for b in bad)
        errs = P.visible_errors(page)
        if errs["invalid"]:
            log.step(f"Form shows errors: {' ; '.join(errs['msgs'])}", stage="Check", ok=False)
            if not assist:
                return Outcome("FAILED", "Form shows errors after filling: " + " ; ".join(errs["msgs"]), screenshot=shot)
            needs_you.append("form shows errors: " + " ; ".join(errs["msgs"]))
        if needs_you:
            log.step(f"Page {page_no}: filled what it could; {len(needs_you)} thing(s) are left for you", stage="Check", ok=False)
            return Outcome("READY", f"Page {page_no} filled as far as possible, not submitted. For you to do or check: "
                                    + " ; ".join(needs_you)[:1400], screenshot=shot)
        log.step(f"Page {page_no}: every field read back correctly", stage="Check", ok=True)

        submit = P.find_submit(page)
        if submit:
            if not ctx.submit_allowed:
                log.step("Dry run: stopped before Submit", stage="Submit", ok=True)
                return Outcome("READY", f"Dry run: all {page_no} page(s) filled and checked; not submitted", screenshot=shot)
            log.step("Clicking Submit", stage="Submit")
            submit.click()
            result = P.wait_for_outcome(page)
            if not result["ok"] and result.get("wall"):
                if _wait_for_captcha(page, ctx, job):
                    result = P.wait_for_outcome(page)
                else:
                    return Outcome("MANUAL", "CAPTCHA on Submit was not solved in time", screenshot=_shot(page, ctx, job, "captcha"))
            after = _shot(page, ctx, job, "submitted")
            if result["ok"]:
                log.step("Confirmation shown: application submitted", stage="Submit", ok=True)
                return Outcome("APPLIED", "Submitted; confirmation page seen", screenshot=after, confirmation=True)
            msgs = (result.get("errors") or {}).get("msgs") or []
            why = ("Portal rejected the submit: " + " ; ".join(msgs)) if msgs else "No confirmation seen after Submit"
            log.step(why, stage="Submit", ok=False)
            return Outcome("FAILED", why, screenshot=after)

        nxt = P.find_next(page)
        if not nxt and ctx.settings.ai_rescue and ai.available():
            try:
                nxt = rescue.find_next_button(page, ctx.settings.ai_match_model)
                if nxt:
                    log.step("Next button not recognised by the normal filler; Claude pointed at one "
                             "(only Continue/Next-type buttons are allowed)", stage="Fill")
            except Exception as e:
                log.step(f"AI helper could not find a Next button: {str(e).splitlines()[0][:100]}", stage="Fill", ok=False)
        if not nxt:
            return Outcome("MANUAL", "No Next or Submit button found", screenshot=shot)
        log.step(f"Page {page_no} done: clicking Next", stage="Fill")
        before = P.page_signature(page)
        nxt.click()
        page.wait_for_timeout(1500)
        if P.page_signature(page) == before:
            page.wait_for_timeout(2500)              # a slow page: give it one more moment
            if P.page_signature(page) == before:
                return Outcome("MANUAL", f'"{(nxt.inner_text() or "Next").strip()[:40]}" did not open the next page '
                                         "(not an application form, or it needs something the pipeline cannot do)",
                               screenshot=_shot(page, ctx, job, "stuck"))
        errs = P.visible_errors(page)
        if errs["invalid"]:
            return Outcome("FAILED", "Next was blocked: " + " ; ".join(errs["msgs"]), screenshot=_shot(page, ctx, job, "blocked"))

    return Outcome("FAILED", f"Form has more than {MAX_PAGES} pages")

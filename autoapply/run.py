"""The full run, in order:

 1. Manual Apply rows marked DONE -> Applications (Manual); check Gmail for employer replies.
 2. Find jobs: LinkedIn's own job lists (routing only; stops the whole run on any LinkedIn warning),
    career-ops portal scan, jobs left in data/queue.json, Jobs-tab rows that were WAITING (answers now
    READY) or set to RETRY, and rows left with no career-ops score for which a report now exists.
 3. Duplicate check: already applied -> ALREADY APPLIED; already rejected -> not opened again.
 4. career-ops scores the company page. The JD is the report's archived JD section; if career-ops
    could not read the page, the pipeline reads it in its own browser and has career-ops evaluate
    that JD text. Neither works -> Manual Apply.
    Experience gate: an overall requirement of 7+ years -> Rejected, before any resume work.
    Gate 1: career-ops score >= 4.0 (Settings).                  Below -> SKIPPED.
 5. Tailored resume (CompanyName.tex/.pdf) + ATS and HM scores.
    Gate 2: ATS >= 3.9 and HM >= 3.0 (Settings).                 Below -> SKIPPED.
 6. Apply (dry run unless Settings > Mode is SUBMIT; at most 20 submissions per run).
Every result is recorded in the sheet and every step in the log.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from . import rejected
from .careerops import CareerOps, score_reasons
from .config import PROJECT_DIR
from .experience import too_senior
from .find import linkedin_jobs
from .extract import read_jd
from .forms.engine import Context, Outcome
from .jobid import company_key, job_id_from, normalize_url, req_core
from .linkedin import LinkedIn, LinkedInStop
from .notify import notify
from .pipeline import browser_alive, process_job, record
from .resume.tailor import build_resume
from .scoring import score
from .sheet.book import Job
from .sites import MANUAL_ONLY, is_ignored, site_of

QUEUE = PROJECT_DIR / "data" / "queue.json"
RESUMES = PROJECT_DIR / "resumes"
TEMPLATE = PROJECT_DIR / "templates" / "Resume_Template.tex"
KEEP_IN_QUEUE = {"WAITING"}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_queue(path: Path = QUEUE) -> list[Job]:
    if not path.exists():
        return []
    return [Job(**{k: v for k, v in d.items() if k in Job.__dataclass_fields__}) for d in json.loads(path.read_text())]


def save_queue(jobs: list[Job], path: Path = QUEUE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(j) for j in jobs], indent=1))


def jobs_to_retry(book, resumes_dir: Path, submit: bool = False) -> list[Job]:
    """Jobs-tab rows set to RETRY, WAITING whose Q/A answers are now all READY (or LEAVE BLANK),
    and - in SUBMIT mode - jobs that passed a dry run (READY TO SUBMIT)."""
    qs = {q["id"]: q["status"] for q in book.questions(refresh=True)}
    out = []
    for r in book.store.rows("Jobs", refresh=True):
        st = r["Status"].strip().upper()
        if st == "WAITING ON YOUR ANSWERS":
            ids = [x.strip() for x in r["Waiting On"].split(",") if x.strip()]
            if any(qs.get(i, "NEEDS ANSWER") not in ("READY", "LEAVE BLANK") for i in ids):
                continue
        elif st == "READY TO SUBMIT (DRY RUN)":
            if not submit:
                continue
        elif st != "RETRY":
            continue
        resume = resumes_dir / r["Resume File"] if r["Resume File"] else None
        out.append(Job(url=r["Job URL"], company=r["Company"], role=r["Role"], job_id=r["Job ID"], source=r["Source"],
                       site=r["Site"], career_ops_score=_num(r["career-ops Score /5"]), ats_score=_num(r["ATS Score /5"]),
                       hm_score=_num(r["HM Score /5"]), red_flags=r["Red Flags"],
                       resume_file=str(resume) if resume and resume.exists() else ""))
    return out


def _review_hold(browser, ctx, job, out, before, review_wait=None) -> bool:
    """Leave the filled form open and wait for you. Returns True when you say you submitted it."""
    import sys

    from .forms import learn as L
    from .pipeline import close_keeping_browser

    new = [p for p in browser.pages if p not in before and not p.is_closed()]
    submitted = False
    if review_wait and new:                      # started from the control panel: wait for its Continue button
        label = f"{job.company} · {job.role}"
        note = f" Left for you: {out.detail[out.detail.find('For you to do'):][:300]}" if "For you to do" in out.detail else ""
        ctx.log.step(f"Review {label}: the form is open in the pipeline's browser. Link: {job.url}", stage="Submit")
        if review_wait(f"{label}: check the open form and fix anything wrong. Do NOT click Submit yet; "
                       f"press Continue to save your answers.{note}"):
            L.learn_from_open_form(browser, ctx.book, f"review {datetime.now():%Y-%m-%d} {job.company}")
            if review_wait(f"{label}: answers saved. Click Submit in the browser if you are happy, "
                           "then press Continue for the next job."):
                try:
                    body = new[-1].evaluate("document.body ? document.body.innerText : ''")
                except Exception:
                    body = ""
                if re.search(r"thank you for (applying|your application)|application (has been )?(submitted|received)|"
                             r"successfully (submitted|applied)", body or "", re.I):
                    ctx.book.add_application(job, "Manual", confirmation=False)
                    ctx.book.flush()
                    ctx.log.step("Confirmation page seen: application submitted from the open form", stage="Submit", ok=True)
                    ctx.log.count("applied")
                    submitted = True
    elif sys.stdin.isatty() and new:
        print(f"\n=== {job.company} · {job.role} ===")
        print(f"Link: {job.url}")
        print(out.detail)
        print("The form is open in the browser window. Nothing has been submitted.")
        try:
            input("1) Check the form and fix anything wrong, then press Enter here to save your answers... ")
            L.learn_from_open_form(browser, ctx.book, f"review {datetime.now():%Y-%m-%d} {job.company}")
            input("2) Click Submit yourself if you are happy, then press Enter here to continue... ")
            ans = input("   Did you submit this application? (y/n): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ans = "n"
        if ans.startswith("y"):
            ctx.book.add_application(job, "Manual", confirmation=False)
            ctx.book.flush()
            ctx.log.step("You submitted this application from the open form", stage="Submit", ok=True)
            ctx.log.count("applied")
            submitted = True
    for p in new:
        close_keeping_browser(browser, p)
    return submitted


def run(book, log, browser, *, careerops: CareerOps | None, gmail=None, linkedin_base: str = "https://www.linkedin.com",
        sleep=None, submit: bool | None = None, wall_handler_factory=None, template: Path = TEMPLATE,
        resumes_dir: Path = RESUMES, queue_path: Path = QUEUE, should_stop=lambda: False,
        captcha_continue=lambda: False, screenshot_dir: Path = PROJECT_DIR / "screenshots", review: bool = False, review_wait=None) -> dict:
    s = book.settings()
    submit = s.submit if submit is None else submit
    if review:
        submit = False                      # review mode: the pipeline never clicks Submit, you do
    mode = "REVIEW (you click Submit)" if review else ("SUBMIT" if submit else "DRY RUN")
    log.start_run(mode, f"Minimum scores: career-ops {s.min_career_ops}, ATS {s.min_ats}, HM {s.min_hm}; "
                        f"max {s.max_submissions} submissions")
    if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("AUTOAPPLY_FAKE_AI"):
        # Without the key there is no resume tailoring and no AI scoring: ATS/HM come out around
        # 2.5 and every job fails gate 2. Say so once, loudly, instead of once per job.
        msg = ("No ANTHROPIC_API_KEY in this run's environment: resumes are not tailored and ATS/HM "
               "scores are only a keyword estimate, so jobs will fail gate 2. Start the run from a "
               "Terminal where the key is set.")
        log.step(msg, stage="Score", ok=False)
        notify("Job pipeline: no API key", "Resumes are not tailored and ATS/HM scores are estimates.")
    ctx = Context(book=book, log=log, settings=s, run_id=log.run_id, submit_allowed=submit,
                  resume_text=template.read_text() if template.exists() else "", screenshot_dir=screenshot_dir,
                  should_stop=should_stop, captcha_continue=captcha_continue, template=template)
    ctx.keep_open = bool(review)
    if wall_handler_factory:
        ctx.handle_wall = wall_handler_factory(ctx)
    result = {"stopped": ""}
    log.step(f"AI models: {s.ai_model} for resumes and ATS/HM scores; {s.ai_match_model} for form questions "
             f"and email labels", stage="Find jobs")
    if "opus" in s.ai_model.lower() or "opus" in s.ai_match_model.lower():
        log.step("Settings use an Opus model: it costs several times more API credits than Sonnet and is slower. "
                 "Set \"AI model\" to claude-sonnet-5-5 unless you want that.", stage="Find jobs", ok=False)
    try:                                   # Q/A: the "Also Asked As" column and the sensitive questions
        from .sheet import schema as S
        book.store.ensure_tab(S.QA)
        n = book.ensure_sensitive_questions()
        if n:
            log.step(f"{n} sensitive question(s) added to the Q/A tab for you to answer once", stage="Find jobs")
    except Exception as e:
        log.step(f"Could not update the Q/A tab: {str(e)[:150]}", stage="Find jobs", ok=False)

    # 1. housekeeping
    n = book.sync_manual_done()
    if n:
        log.step(f"{n} Manual Apply job(s) marked DONE added to Applications", stage="Find jobs")
    if gmail:
        from .mail.replies import check_replies
        try:
            check_replies(book, gmail, log, s.ai_match_model)
        except Exception as e:
            log.step(f"Gmail reply check failed: {e}", stage="Track replies", ok=False)

    # 2. find jobs: company career pages first (career-ops portal scan, no LinkedIn involved), then LinkedIn
    if careerops:
        careerops.should_stop = should_stop        # Stop ends a running career-ops batch too
    co_ok = bool(careerops and careerops.available())
    if not co_ok:
        log.step(f"career-ops not found at {s.career_ops_dir}: jobs cannot pass the career-ops gate", stage="Score", ok=False)
    elif s.careerops_scan and not should_stop():
        careerops.scan()
    queue = load_queue(queue_path)
    if s.linkedin_on and (s.linkedin_job_lists or s.linkedin_titles or s.linkedin_search_urls) and not should_stop():
        li = LinkedIn(browser, log, pause_s=s.linkedin_pause_s, base=linkedin_base,
                      list_pages=s.linkedin_list_pages, max_age_h=s.linkedin_max_age_h,
                      **({"sleep": sleep} if sleep else {}))
        def queued(job: Job):                       # saved per job: a crash never loses one
            queue.append(job)
            save_queue(queue, queue_path)

        try:
            linkedin_jobs(li, ctx, on_job=queued)
        except LinkedInStop as e:
            result["stopped"] = f"LinkedIn: {e}"
        finally:
            # Closing the last page of a persistent Chrome makes Chrome quit, and every later
            # new_page() fails with "Target page, context or browser has been closed" - which is
            # what killed every JD read in the 2026-12-14 run. Leave one blank page open instead.
            if li.page and not li.page.is_closed():
                if len(browser.pages) > 1:
                    li.page.close()
                else:
                    try:
                        li.page.goto("about:blank", timeout=10000)
                    except Exception:
                        pass
    if result["stopped"]:
        save_queue(queue, queue_path)
        log.step(f"Run stopped: {result['stopped']}", stage="Find jobs", ok=False)
        log.end_run()
        return {**result, **log.counts}


    seen: set[str] = set()
    cands: list[Job] = []
    jobs_tab = {normalize_url(r["Job URL"]) for r in book.store.rows("Jobs", refresh=True) if r["Job URL"]}

    seen_req: set[tuple[str, str]] = set()

    def add(j: Job):
        u = normalize_url(j.url)
        if u in seen:
            return
        if is_ignored(j.url):                       # Hirist / Indeed links are never used
            seen.add(u)
            log.step(f"{j.company} · {j.role}: Hirist/Indeed link, ignored", stage="Find jobs")
            return
        j.site = j.site or site_of(j.url)
        j.job_id = j.job_id or job_id_from(j.url, j.jd_text)
        req = (company_key(j.company), req_core(j.job_id))
        if all(req) and req in seen_req:            # the same posting through another site (Workday + careers site)
            log.step(f"{j.company} · {j.role}: same posting ({req[1]}) already in this run; skipped", stage="Find jobs")
            return
        seen.add(u)
        if all(req):
            seen_req.add(req)
        cands.append(j)

    for j in jobs_to_retry(book, resumes_dir, submit):
        add(j)
    for j in queue:
        add(j)
    if co_ok:
        reports = {normalize_url(r.url): r for r in careerops.reports()}
        for u, r in reports.items():
            if u not in jobs_tab:
                add(Job(url=r.url, company=r.company, role=r.role, source="career-ops scan",
                        career_ops_score=r.score, report_file=str(r.file), jd_text=r.jd))
        # rows skipped for "No career-ops score" whose report exists now: continue them
        for row in book.store.rows("Jobs", refresh=True):
            r = reports.get(normalize_url(row["Job URL"]))
            if r and r.score is not None and "no career-ops score" in row["Detail"].lower():
                log.step(f"{r.company} · {r.role}: career-ops report found ({r.score}); re-queued", stage="Score")
                add(Job(url=r.url, company=r.company, role=r.role, source=row["Source"] or "career-ops scan",
                        career_ops_score=r.score, report_file=str(r.file), jd_text=r.jd))

    result["found"] = len(cands)

    # 3. duplicate check before spending anything on scoring
    todo = []
    for j in cands:
        if rejected.contains(j):
            log.step(f"{j.company} · {j.role}: already rejected, not opened again", stage="Find jobs")
            continue
        prev = book.find_application(j)
        if prev:
            log.job(j.company, j.role, j.job_id, j.url)
            record(ctx, j, Outcome("ALREADY", f"Already applied on {prev['Applied Date']} ({prev['Applied']})"))
        elif j.site in MANUAL_ONLY:                 # needs a hand-made account: no scoring, no resume
            log.job(j.company, j.role, j.job_id, j.url)
            record(ctx, j, Outcome("MANUAL", MANUAL_ONLY[j.site]))
        else:
            todo.append(j)

    # 4. career-ops scores the company page; the JD comes from its report
    def take(j: Job, rep) -> None:
        j.career_ops_score, j.report_file = rep.score, str(rep.file)
        j.jd_text = rep.jd or j.jd_text
        j.company, j.role = j.company or rep.company, j.role or rep.role

    if co_ok:
        need = [j for j in todo if j.career_ops_score is None]
        result["scored"] = len(need)
        if need:
            careerops.score(need)
        for j in need:
            if should_stop():                     # no more page reads or AI calls after Stop
                log.step("Stopped by you", stage="Score")
                result["stopped"] = "by you"
                break
            rep = careerops.score_for(j.url)
            if rep:
                take(j, rep)
                continue
            why, final = careerops.why_no_score(j.url)
            if final:
                # career-ops decided the job is out (closed posting, dealbreaker): reading the page
                # ourselves would change nothing.
                log.job(j.company, j.role, j.job_id, j.url)
                record(ctx, j, Outcome("SKIPPED", f"career-ops: {why}"))
                j.skip_recorded = True
                continue
            # career-ops could not read the page: read it here and let career-ops rate that JD text.
            log.step(f"{j.company or j.url}: career-ops wrote no report ({why or 'not attempted'}); "
                     f"reading the company page here", stage="Score", ok=False)
            jd = read_jd(browser, j.url, log)
            if jd:
                j.jd_text = jd
                rep = careerops.evaluate_jd(j.url, jd, j.company, j.role)
                if rep and rep.score is not None:
                    take(j, rep)
                else:                    # career-ops still gave no score: the pipeline's own scoring
                    sc = score(s.ai_model, j.company, j.role, jd, ctx.resume_text)
                    j.career_ops_score = sc.hm
                    j.report_file = ""
                    j.score_source = "pipeline score (career-ops couldn't read the page)"
                    log.step(f"{j.company}: pipeline score {sc.hm} (career-ops couldn't read the page)",
                             stage="Score")
            else:
                j.no_jd_reason = why or "the page could not be read"
        todo = [j for j in todo if not getattr(j, "skip_recorded", False)]

    # the experience rule runs on the clean JD, before any resume work
    keep: list[Job] = []
    for j in todo:
        skip, why = too_senior(j.jd_text or "", role=j.role or "")
        if skip:
            log.step(f"{j.company} · {j.role}: rejected - {why}", stage="Score")
            rejected.add(j, why, book)
        else:
            keep.append(j)
    todo = keep

    todo.sort(key=lambda j: -(j.career_ops_score or 0))
    remaining = {normalize_url(j.url): j for j in todo}
    submitted = 0
    for j in todo:
        if should_stop():
            log.step("Stopped by you", stage="Submit")
            result["stopped"] = "by you"
            break
        if submit and submitted >= s.max_submissions:
            log.step(f"Reached {s.max_submissions} submissions for this run; the rest wait for the next run", stage="Submit")
            break
        log.job(j.company, j.role, j.job_id, j.url)
        if j.career_ops_score is None:
            # neither career-ops nor the pipeline could read the page: a person has to look
            record(ctx, j, Outcome("MANUAL", f"Could not read the job page: {j.no_jd_reason or 'JD unreadable'}"))
            remaining.pop(normalize_url(j.url), None)
            continue
        why = score_reasons(j.report_file) if j.report_file else []
        if why:
            log.step(f"Why career-ops gave {j.career_ops_score}/5:", stage="Score")
            for w in why:
                log.step(f"  • {w}", stage="Score")
        if j.career_ops_score < s.min_career_ops:
            record(ctx, j, Outcome("SKIPPED", f"{j.score_source or 'career-ops score'} {j.career_ops_score} "
                                              f"below {s.min_career_ops}"
                                              + (". Why: " + " ; ".join(why[:3]) if why else "")))
            remaining.pop(normalize_url(j.url), None)
            continue
        log.step(f"Gate 1 passed: {j.score_source or 'career-ops'} {j.career_ops_score}", stage="Score", ok=True)
        result["passed gate 1"] = result.get("passed gate 1", 0) + 1

        if not (j.resume_file and Path(j.resume_file).exists() and j.ats_score is not None):
            try:
                pdf, visible = build_resume(j, template, resumes_dir, s.ai_model, log)
                j.resume_file = str(pdf)
                sc = score(s.ai_model, j.company, j.role, j.jd_text, visible)
                j.ats_score, j.hm_score, j.red_flags = sc.ats, sc.hm, " | ".join(sc.red_flags)
            except Exception as e:
                record(ctx, j, Outcome("FAILED", f"Resume step failed: {e}"))
                remaining.pop(normalize_url(j.url), None)
                continue
        log.step(f"Scores: ATS {j.ats_score}, HM {j.hm_score}", stage="Score")
        if j.red_flags:
            log.step(f"Why ATS {j.ats_score} / HM {j.hm_score}:", stage="Score")
            for w in j.red_flags.split(" | "):
                log.step(f"  • {w}", stage="Score")
        if j.ats_score < s.min_ats or j.hm_score < s.min_hm:
            record(ctx, j, Outcome("SKIPPED", f"ATS {j.ats_score} (min {s.min_ats}), HM {j.hm_score} (min {s.min_hm})"
                                              + (f". Red flags: {j.red_flags}" if j.red_flags else "")))
            remaining.pop(normalize_url(j.url), None)
            continue
        log.step("Gate 2 passed", stage="Score", ok=True)

        if not browser_alive(browser):
            log.step("The browser was closed (window closed, or Chrome quit). Stopping here; the remaining jobs "
                     "wait in the queue for the next run.", stage="Submit", ok=False)
            result["stopped"] = "browser closed"
            break
        before = list(browser.pages)
        out = process_job(browser, j, ctx)
        if review and out.status == "READY":
            if _review_hold(browser, ctx, j, out, before, review_wait):
                submitted += 1
        if out.status == "APPLIED":
            submitted += 1
        if out.status not in KEEP_IN_QUEUE:
            remaining.pop(normalize_url(j.url), None)

    save_queue(list(remaining.values()), queue_path)          # unfinished and waiting jobs carry over
    log.end_run()
    return {**result, **log.counts}

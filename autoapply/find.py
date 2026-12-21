"""Turn LinkedIn's job lists into jobs to apply to. LinkedIn only routes: nothing is judged here.

- Easy Apply, or no Apply button: Rejected tab + data/rejected.json, never opened again.
- Apply link to a never-open site (Naukri): SKIPPED in the Jobs tab.
- Everything else: a Job pointing at the company's own page. Its JD comes later, from career-ops.
LinkedIn job IDs already opened are remembered in ~/.job_pipeline/state.json, so each job page is
opened only once (every LinkedIn page costs a 30 s pause). Each queued job is saved straight away,
so a crash never loses a job that was already marked seen.
"""

from __future__ import annotations

from datetime import datetime
from itertools import chain

from .config import load_state, save_state
from .jobid import job_id_from
from .linkedin import LinkedIn
from .pipeline import record
from .forms.engine import Outcome
from .sheet.book import Job
from . import rejected
from .sites import is_blocked, site_of


def linkedin_jobs(li: LinkedIn, ctx, on_job=None) -> list[Job]:
    """on_job(job) is called as soon as a job is queued, so the queue can be saved per job."""
    s = ctx.settings
    if not (s.linkedin_titles or s.linkedin_search_urls or s.linkedin_job_lists):
        ctx.log.step("Settings has no LinkedIn job lists or search titles: skipping LinkedIn", stage="Find jobs")
        return []
    ctx.log.step("LinkedIn: started (" + ", ".join(filter(None, [
        f"lists: {', '.join(s.linkedin_job_lists)}" if s.linkedin_job_lists else "",
        f"{len(s.linkedin_search_urls)} search URL(s)" if s.linkedin_search_urls else "",
        f"max {s.max_linkedin_jobs} jobs" if s.max_linkedin_jobs else "",
        f"posted < {s.linkedin_max_age_h:g} h" if getattr(s, "linkedin_max_age_h", 0) else ""])) + ")",
        stage="Find jobs")
    state = load_state()
    seen = state.get("linkedin_seen") or {}
    if not isinstance(seen, dict):            # an old or hand-reset state.json may hold a list
        seen = {str(i): "" for i in seen}
    state["linkedin_seen"] = seen
    out: list[Job] = []
    try:
        known = {f"LI-{k}" for k in seen}
        jobs = (li.scan_lists(s.linkedin_job_lists, known, want=s.max_linkedin_jobs,
                              is_rejected=rejected.has_id)
                if s.linkedin_job_lists else iter(()))
        if s.linkedin_titles or s.linkedin_search_urls:
            jobs = chain(jobs, li.scan(s.linkedin_titles, s.linkedin_locations, s.linkedin_posted,
                                       s.linkedin_level, known, urls=s.linkedin_search_urls))
        done: set[str] = set()
        for lj in jobs:
            if lj.linkedin_id in done:                     # a job can be in a list and in the search
                continue
            done.add(lj.linkedin_id)
            seen[lj.linkedin_id] = datetime.now().strftime("%Y-%m-%d")
            save_state({**load_state(), "linkedin_seen": seen})
            if getattr(lj, "too_old", False):
                continue                                   # older than the age limit: not followed
            if lj.easy_apply or not lj.external_url:
                job = Job(url=lj.linkedin_url, company=lj.company, role="", job_id=f"LI-{lj.linkedin_id}",
                          source="LinkedIn", site="linkedin")
                # Rejected for good: the Rejected tab and data/rejected.json, nothing in Jobs.
                why = "Easy Apply" if lj.easy_apply else "No Apply button on LinkedIn"
                rejected.add(job, why, ctx.book)
                ctx.log.step(f"{job.company} ({job.job_id}): rejected - {why}", stage="Find jobs")
                continue
            job = Job(url=lj.external_url, company=lj.company, role="",
                      job_id=job_id_from(lj.external_url), source="LinkedIn",
                      site=site_of(lj.external_url))
            if is_blocked(job.url, s.never_open):
                ctx.log.job(job.company, job.role, job.job_id, job.url)
                record(ctx, job, Outcome("SKIPPED", f"Apply link goes to {job.site}, which is never opened"))
                continue
            ctx.log.step(f"LinkedIn job {lj.linkedin_id}: {job.company} -> {job.site} ({job.url})", stage="Route")
            out.append(job)
            if on_job:
                on_job(job)                     # saved now: a crash must not lose a job marked seen
            # Checked here, not at the top of the loop: asking the generator for one more job would
            # load the next search page (and pause 30 s) for a job this run can no longer open.
            if s.max_linkedin_jobs and len(done) >= s.max_linkedin_jobs:
                ctx.log.step(f"Opened {len(done)} LinkedIn jobs (Settings cap); the rest wait for the next run",
                             stage="Find jobs")
                break
    finally:
        save_state({**load_state(), "linkedin_seen": seen})
    ctx.log.step(f"LinkedIn: {len(out)} jobs with an external Apply link to consider", stage="Find jobs")
    return out

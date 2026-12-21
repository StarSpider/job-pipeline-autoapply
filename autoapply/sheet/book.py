"""Everything the pipeline reads from or writes to the Google Sheet."""

from __future__ import annotations

import re

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..jobid import normalize_url, company_key, req_core
from ..text import display_label, question_key, similarity, canonical_key
from . import schema as S
from .store import Store


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


@dataclass
class Job:
    """One job posting as it moves through the pipeline."""
    url: str
    company: str = ""
    role: str = ""
    job_id: str = ""
    source: str = ""            # LinkedIn / career-ops scan
    site: str = ""              # greenhouse, workday, ...
    career_ops_score: float | None = None
    ats_score: float | None = None
    hm_score: float | None = None
    red_flags: str = ""
    resume_file: str = ""
    report_file: str = ""
    no_jd_reason: str = ""
    score_source: str = ""      # "pipeline score ..." when career-ops could not read the page
    skip_recorded: bool = False
    jd_text: str = ""


@dataclass
class Settings:
    submit: bool
    min_career_ops: float
    min_ats: float
    min_hm: float
    max_submissions: int
    linkedin_titles: list[str]
    linkedin_locations: list[str]
    linkedin_search_urls: list[str]
    linkedin_job_lists: list[str]
    linkedin_list_pages: int
    max_linkedin_jobs: int
    linkedin_level: str
    linkedin_posted: str
    linkedin_pause_s: float
    captcha_wait_min: float
    never_open: list[str]
    career_ops_dir: Path
    ai_model: str
    careerops_scan: bool = True
    linkedin_on: bool = True                # the "LinkedIn" switch: NO = never search LinkedIn
    raw: dict = field(default_factory=dict)
    linkedin_max_age_h: float = 0          # 0 = no age limit
    ai_match_model: str = "claude-haiku-5-5"
    ai_rescue: bool = True                 # Claude may point at a field/button the normal filler could not find


# Settings whose default must not come back when the cell is cleared: clearing them turns the
# feature off (a seeded default would make that impossible).
BLANK_IS_OFF = {"LinkedIn job lists", "Max LinkedIn job age (hours)"}


def _csv(s: str) -> list[str]:
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def _num(s: str, default: float) -> float:
    try:
        return float(str(s).strip())
    except ValueError:
        return default


class Book:
    def __init__(self, store: Store):
        self.store = store

    # ------------------------------------------------------------------ setup
    def setup(self) -> None:
        """Create all tabs and fill starting rows where a tab is empty. Safe to run again."""
        for tab in S.ALL_TABS:
            self.store.ensure_tab(tab)
        have = {r["Setting"] for r in self.store.rows(S.SETTINGS.name)}
        for k, v, help_ in S.DEFAULT_SETTINGS:
            if k not in have:
                self.store.append(S.SETTINGS.name, {"Setting": k, "Value": v, "What It Does": help_})
        have = {r["Setting"] for r in self.store.rows(S.LOGIN.name)}
        for k, v, note in S.LOGIN_ROWS:
            if k not in have:
                self.store.append(S.LOGIN.name, {"Setting": k, "Value": v, "Notes": note})
        if not self.store.rows(S.QA.name):
            for i, item in enumerate(S.SEED_QUESTIONS, start=1):
                q, ftype, options, answer, notes = (*item, "", "", "")[:5]
                self.store.append(S.QA.name, {
                    "ID": f"Q{i:03d}", "Question": q, "Field Type": ftype, "Options Seen": options,
                    "Your Answer": answer, "Status": "READY" if answer else "NEEDS ANSWER",
                    "Times Seen": 0, "Notes": notes,
                })
        self.store.flush()

    # --------------------------------------------------------------- settings
    def settings(self) -> Settings:
        raw = {r["Setting"]: r["Value"] for r in self.store.rows(S.SETTINGS.name, refresh=True)}
        for k, v, _ in S.DEFAULT_SETTINGS:
            if not str(raw.get(k, "")).strip() and v and k not in BLANK_IS_OFF:
                raw[k] = v
        return Settings(
            submit=raw["Mode"].strip().upper() == "SUBMIT",
            min_career_ops=_num(raw["Min career-ops score (out of 5)"], 4.0),
            min_ats=_num(raw["Min ATS score (out of 5)"], 3.9),
            min_hm=_num(raw["Min hiring-manager score (out of 5)"], 3.0),
            max_submissions=int(_num(raw["Max submissions per run"], 100)),
            linkedin_titles=_csv(raw.get("LinkedIn search titles", "")),
            linkedin_locations=_csv(raw.get("LinkedIn locations", "")),
            linkedin_job_lists=_csv(raw.get("LinkedIn job lists", "")),
            linkedin_list_pages=int(_num(raw.get("LinkedIn list pages per run", "0"), 0)),
            max_linkedin_jobs=int(_num(raw.get("Max LinkedIn jobs to open per run", "25"), 25)),
            linkedin_max_age_h=_num(raw.get("Max LinkedIn job age (hours)", ""), 0),
            linkedin_search_urls=[u.strip() for u in re.split(r"[,\n]", raw.get("LinkedIn search URLs", "")) if u.strip()],
            linkedin_level=raw.get("LinkedIn experience level", ""),
            linkedin_posted=raw.get("LinkedIn posted within", ""),
            linkedin_pause_s=_num(raw["LinkedIn pause between pages (seconds)"], 30),
            captcha_wait_min=_num(raw["CAPTCHA wait (minutes)"], 10),
            never_open=[d.lower() for d in _csv(raw.get("Never open sites", ""))],
            career_ops_dir=Path(raw["career-ops folder"]).expanduser(),
            ai_model=raw["AI model"],
            ai_match_model=raw.get("AI model for form questions", "") or "claude-haiku-5-5",
            careerops_scan=raw.get("career-ops portal scan", "YES").strip().upper() != "NO",
            linkedin_on=raw.get("LinkedIn", "YES").strip().upper() != "NO",
            ai_rescue=raw.get("AI helps with stuck forms", "YES").strip().upper() != "NO",
            raw=raw,
        )

    def login(self) -> dict:
        raw = {r["Setting"]: r["Value"] for r in self.store.rows(S.LOGIN.name, refresh=True)}
        return {
            "gmail": raw.get("Google sign-in Gmail ID", "").strip(),
            "email": raw.get("Portal email", "").strip(),
            "password": raw.get("Portal password", ""),
        }

    # -------------------------------------------------------------------- Q/A
    def questions(self, refresh: bool = False) -> list[dict]:
        out = []
        for r in self.store.rows(S.QA.name, refresh=refresh):
            out.append({
                "row": r["_row"], "id": r["ID"].strip(), "question": r["Question"],
                "key": question_key(r["Question"]), "type": r["Field Type"],
                "options": r["Options Seen"], "answer": r["Your Answer"],
                "status": r["Status"].strip().upper(), "same_as": r["Same As ID"].strip().upper(),
                "times_seen": int(_num(r["Times Seen"], 0)),
                "notes": r.get("Notes", ""),
                "variants": [v.strip() for v in r.get("Also Asked As", "").split("|") if v.strip()],
            })
        return out

    def lookup(self, label: str) -> dict | None:
        """Find the Q/A row for a form label, following Same As links to the row holding the answer."""
        qs = self.questions()
        key = question_key(label)
        entry = (next((q for q in qs if q["key"] == key), None)
                 or next((q for q in qs if key in {question_key(v) for v in q["variants"]}), None))
        settled = entry and (entry["same_as"] or entry["status"] == "LEAVE BLANK"
                             or (entry["status"] == "READY" and entry["answer"].strip()))
        if not settled:                     # the same question worded differently ("Phone Number" ~ "Phone")
            canon = canonical_key(label)
            same = [q for q in qs if q is not entry and canonical_key(q["question"]) == canon]
            ready = next((q for q in same if q["status"] == "READY" and q["answer"].strip()), None)
            entry = ready or entry or (same[0] if same else None)
        if not entry:
            return None
        target, seen = entry, set()
        while target["same_as"] and target["id"] not in seen:
            seen.add(target["id"])
            nxt = next((q for q in qs if q["id"] == target["same_as"]), None)
            if not nxt:
                break
            target = nxt
        status = entry["status"] if entry["status"] == "LEAVE BLANK" or not entry["same_as"] else target["status"]
        return {"entry": entry, "target": target, "status": status, "answer": target["answer"]}

    def _next_qid(self) -> str:
        nums = [int(q["id"][1:]) for q in self.questions() if q["id"][1:].isdigit()]
        return f"Q{max(nums, default=0) + 1:03d}"

    def closest(self, label: str) -> dict | None:
        best = None
        for q in self.questions():
            if not q["answer"]:
                continue
            s = similarity(label, q["question"])
            if s >= 0.5 and (not best or s > best[0]):
                best = (s, q)
        return best[1] if best else None

    def ensure_sensitive_questions(self) -> int:
        """Add the sensitive questions (schema.SENSITIVE_SEEDS) that the Q/A tab does not have yet."""
        qs = self.questions(refresh=True)
        have = {canonical_key(q["question"]) for q in qs}
        added = 0
        for seeds, note in ((S.SENSITIVE_SEEDS, S.SENSITIVE_NOTE), (S.EXTRA_SEEDS, "")):
            for item in seeds:
                q, ftype, options = (*item, "")[:3]
                if canonical_key(q) in have:
                    continue
                have.add(canonical_key(q))
                self.store.append(S.QA.name, {
                    "ID": self._next_qid(), "Question": q, "Field Type": ftype, "Options Seen": options,
                    "Your Answer": "", "Status": "NEEDS ANSWER", "Times Seen": 0, "Notes": note,
                })
                added += 1
        if added:
            self.store.flush()
        return added

    def add_variant(self, entry: dict, label: str) -> None:
        """Remember another wording of a known question, so next time it matches without asking Claude."""
        shown = display_label(label)
        if question_key(shown) in {question_key(v) for v in entry["variants"]} or question_key(shown) == entry["key"]:
            return
        entry["variants"].append(shown)
        self.store.update(S.QA.name, entry["row"], {"Also Asked As": " | ".join(entry["variants"])})

    def add_answered(self, label: str, ftype: str, options: list[str], answer: str, seen_at: str, note: str) -> dict:
        """A question Claude answered from your own facts (e.g. "Given Name" from your Full Name): stored READY
        with a note saying where it came from, so you can see it and correct it in the Q/A tab."""
        qid = self._next_qid()
        row = self.store.append(S.QA.name, {
            "ID": qid, "Question": display_label(label), "Field Type": ftype,
            "Options Seen": " | ".join(options or []), "Your Answer": answer, "Status": "READY",
            "Times Seen": 1, "First Seen At": seen_at, "Last Seen": now(), "Notes": note,
        })
        return {"row": row, "id": qid, "question": display_label(label), "key": question_key(label), "type": ftype,
                "options": " | ".join(options or []), "answer": answer, "status": "READY", "same_as": "",
                "times_seen": 1, "notes": note, "variants": []}

    def add_question(self, label: str, ftype: str, options: list[str], required: bool, seen_at: str) -> str:
        qid = self._next_qid()
        near = self.closest(label)
        self.store.append(S.QA.name, {
            "ID": qid, "Question": display_label(label), "Field Type": ftype,
            "Options Seen": " | ".join(options or []), "Your Answer": "", "Status": "NEEDS ANSWER",
            "Suggested Answer": f'{near["answer"]}   (from {near["id"]}: "{near["question"]}")' if near else "",
            "Times Seen": 1, "First Seen At": seen_at, "Last Seen": now(),
            "Notes": "Required on that form." if required else "Optional on that form.",
        })
        return qid

    def touch(self, entry: dict, ftype: str = "", options: list[str] | None = None, problem: str = "") -> None:
        """Count a use of a known question, merge newly seen options, flag a problem if any."""
        upd = {"Times Seen": entry["times_seen"] + 1, "Last Seen": now()}
        if options:
            have = [o.strip() for o in entry["options"].split("|") if o.strip()]
            merged = have + [o for o in options if o.lower() not in {h.lower() for h in have}]
            if len(merged) != len(have):
                upd["Options Seen"] = " | ".join(merged)
        if ftype and not entry["type"]:
            upd["Field Type"] = ftype
        if problem:
            upd["Status"] = "NEEDS ANSWER"
            upd["Notes"] = problem
        self.store.update(S.QA.name, entry["row"], upd)

    def suggest(self, qid: str, text: str) -> None:
        q = next((x for x in self.questions() if x["id"] == qid), None)
        if not q or not text:
            return
        cur = next(r for r in self.store.rows(S.QA.name) if r["_row"] == q["row"])["Suggested Answer"]
        if not cur:
            self.store.update(S.QA.name, q["row"], {"Suggested Answer": text})
        elif "YOU DECIDE" not in text:
            self.store.update(S.QA.name, q["row"], {"Suggested Answer": f"{cur}  ||  {text}"})

    def pending_questions(self) -> list[dict]:
        return [q for q in self.questions(refresh=True) if q["status"] == "NEEDS ANSWER" and q["times_seen"] > 0]

    # ----------------------------------------------------------- applications
    def find_application(self, job: Job) -> dict | None:
        """Duplicate check: same Job ID, same normalised URL, or same company + role."""
        url = normalize_url(job.url)
        co, role = question_key(job.company), question_key(job.role)
        core, co_key = req_core(job.job_id), company_key(job.company)
        for r in self.store.rows(S.APPLICATIONS.name, refresh=True):
            if job.job_id and r["Job ID"].strip().upper() == job.job_id.upper():
                return r
            if core and co_key and req_core(r["Job ID"]) == core and company_key(r["Company"]) == co_key:
                return r                                  # same posting number at the same company, other site
            if r["Job URL"] and normalize_url(r["Job URL"]) == url:
                return r
            if co and role and question_key(r["Company"]) == co and question_key(r["Role"]) == role:
                return r
        return None

    def add_application(self, job: Job, how: str, confirmation: bool) -> int:
        return self.store.append(S.APPLICATIONS.name, {
            "Job ID": job.job_id, "Company": job.company, "Role": job.role, "Job URL": job.url,
            "Applied": how, "Applied Date": today(),
            "Confirmation Received": "Yes" if confirmation else "No", "Outcome": "Awaiting",
            "career-ops Score /5": job.career_ops_score, "ATS Score /5": job.ats_score,
            "HM Score /5": job.hm_score, "Resume File": Path(job.resume_file).name if job.resume_file else "",
        })

    def update_outcome(self, app_row: int, *, outcome: str | None = None, confirmation: bool | None = None,
                       subject: str = "", when: str = "") -> None:
        upd: dict = {}
        if outcome:
            upd["Outcome"] = outcome
            upd["Outcome Date"] = when or today()
        if confirmation:
            upd["Confirmation Received"] = "Yes"
        if subject:
            upd["Last Email Subject"] = subject
        if upd:
            self.store.update(S.APPLICATIONS.name, app_row, upd)

    def applications(self) -> list[dict]:
        return self.store.rows(S.APPLICATIONS.name, refresh=True)

    # ------------------------------------------------------------------- jobs
    def job_row(self, job: Job) -> dict | None:
        url = normalize_url(job.url)
        for r in self.store.rows(S.JOBS.name):
            if (job.job_id and r["Job ID"] == job.job_id) or normalize_url(r["Job URL"] or "x") == url:
                return r
        return None

    def record_rejected(self, job: Job, reason: str) -> None:
        """One line in the Rejected tab. Rejected jobs go nowhere else."""
        self.store.append(S.REJECTED.name, {"Job ID": job.job_id, "Company": job.company, "Reason": reason})

    def record_job(self, job: Job, status: str, detail: str, *, waiting_on: str = "", screenshot: str = "") -> None:
        data = {
            "Last Run": now(), "Job ID": job.job_id, "Company": job.company, "Role": job.role,
            "Source": job.source, "Site": job.site, "Job URL": job.url, "Status": status,
            "career-ops Score /5": job.career_ops_score, "ATS Score /5": job.ats_score,
            "HM Score /5": job.hm_score, "Red Flags": job.red_flags, "Detail": detail[:1500],
            "Waiting On": waiting_on, "Resume File": Path(job.resume_file).name if job.resume_file else "",
            "Screenshot": screenshot,
        }
        row = self.job_row(job)
        if row:
            self.store.update(S.JOBS.name, row["_row"], data)
        else:
            self.store.append(S.JOBS.name, data)

    # ---------------------------------------------------------------- run log
    def log_attempt(self, run_id: str, job: Job | None, step: str, ok: bool, reason: str = "") -> None:
        self.store.append(S.RUN_LOG.name, {
            "Time": now(), "Run ID": run_id, "Job ID": job.job_id if job else "",
            "Company": job.company if job else "", "Step": step,
            "Result": "Success" if ok else "Failure", "Reason": reason[:1000],
        })

    # ----------------------------------------------------------- manual apply
    def add_manual(self, job: Job, why: str) -> None:
        for r in self.store.rows(S.MANUAL_APPLY.name):
            if normalize_url(r["Apply Link"] or "x") == normalize_url(job.url):
                self.store.update(S.MANUAL_APPLY.name, r["_row"], {"Why Manual": why})
                return
        scores = " / ".join(str(s) for s in (job.career_ops_score, job.ats_score, job.hm_score) if s is not None)
        self.store.append(S.MANUAL_APPLY.name, {
            "Added": now(), "Job ID": job.job_id, "Company": job.company, "Role": job.role,
            "Scores": scores, "Apply Link": job.url, "Why Manual": why,
            "Resume File": Path(job.resume_file).name if job.resume_file else "", "Status": "TO DO",
        })

    def sync_manual_done(self) -> int:
        """Manual Apply rows marked DONE become Manual rows in Applications (once)."""
        added = 0
        for r in self.store.rows(S.MANUAL_APPLY.name, refresh=True):
            if r["Status"].strip().upper() != "DONE":
                continue
            job = Job(url=r["Apply Link"], company=r["Company"], role=r["Role"], job_id=r["Job ID"])
            if not self.find_application(job):
                self.add_application(job, "Manual", confirmation=False)
                added += 1
        return added

    # ---------------------------------------------------------- email updates
    def add_email(self, received: str, sender: str, subject: str, company: str, job_id: str,
                  etype: str, link: str) -> None:
        self.store.append(S.EMAIL_UPDATES.name, {
            "Received": received, "From": sender, "Subject": subject, "Company": company,
            "Matched Job ID": job_id, "Type": etype, "Gmail Link": link,
        })

    def flush(self) -> None:
        self.store.flush()

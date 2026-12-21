"""career-ops connection (career-ops stays Node.js; this only runs its commands and reads its reports).

- scan():   node scan.mjs  -> new postings from the company portals in career-ops' portals.yml
- score():  adds jobs to batch/batch-input.tsv and runs ./batch/batch-runner.sh --mode match
            (a score and a short report per job; no PDF, since resumes come from your LaTeX template)
- reports(): reads every reports/NNN-*.md: URL, company, role, score out of 5, decision, JD text
             (the JD is the report's "## Job Description (archived verbatim)" section only: the rest
             of the report quotes the CV and would confuse the years-of-experience rule)
- state():   reads batch/batch-state.tsv so a job career-ops skipped shows career-ops' own reason
- evaluate_jd(): one offer, from JD text the pipeline read itself, through career-ops' own match
             worker (`claude -p --append-system-prompt-file batch/batch-prompt-match.md`, Pro plan).
             career-ops itself is never modified.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .jobid import normalize_url
from .platform_compat import bash_exe, kill_tree, popen_group_kwargs


# The archived JD is always the last section of a report, and it often contains "##" headings of
# its own ("## About us"), so it runs to the end of the file rather than to the next heading.
JD_SECTION = re.compile(r"^##\s*Job Description.*?$(.*)\Z", re.M | re.S | re.I)


@dataclass
class Report:
    file: Path
    url: str
    company: str
    role: str
    score: float | None
    decision: str
    text: str
    jd: str = ""                     # the archived JD only, never the CV quotes around it


def _field(md: str, name: str) -> str:
    m = re.search(rf"^\*\*{name}:\*\*\s*(.+)$", md, re.M | re.I)
    return m.group(1).strip() if m else ""


def parse_report(path: Path) -> Report | None:
    md = path.read_text(encoding="utf-8", errors="replace")
    url = _field(md, "URL").strip("<>")
    if not url.startswith("http"):
        return None
    title = (re.search(r"^#\s*(?:Evaluation|Evaluación|Evaluacion)?:?\s*(.+)$", md, re.M) or [None, ""])[1]
    parts = re.split(r"\s+[—–-]\s+", title or "", maxsplit=1)
    company, role = (parts + [""])[:2]
    # reports write either "**Score:** 4.1" or "**Score:** 4.1/5" / "4.1 / 5"
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:/\s*5)?", _field(md, "Score"))
    jd = JD_SECTION.search(md)
    return Report(path, url, company.strip(), role.strip(), float(m.group(1)) if m else None,
                  _field(md, "Decision"), md, jd.group(1).strip() if jd else "")


# career-ops' own words for "I could not read the page" versus "this job is out".
FETCH_FAILED = re.compile(r"(?i)jd unavailable|jd_unavailable|could not (be )?(fetch|read)|empty|"
                          r"javascript shell|client-rendered|js-rendered|no job description|timed out")
TERMINAL = re.compile(r"(?i)posting[_ ]closed|closed|expired|no longer accepting|dead|404|410|"
                      r"dealbreaker|blacklist|agency")


def _cut(s: str, n: int) -> str:
    s = re.sub(r"\*\*|`", "", s).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def score_reasons(path, limit: int = 6) -> list[str]:
    """Why career-ops gave its score, from the report: the requirements it found missing or partial
    (most important first), then its main risk. Empty when the report has none of these sections."""
    try:
        md = Path(path).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []
    md = JD_SECTION.sub("", md)                       # never quote the JD itself
    rank = {"high": 0, "medium": 1, "nice-to-have": 2, "low": 2}
    rows = []
    for line in md.splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower() in ("requirement", ""):
            continue
        req, imp, match = cells[0], cells[1] if len(cells) > 3 else "", cells[-2] if len(cells) > 3 else cells[1]
        gap = cells[-1] if len(cells) > 3 else ""
        if "❌" in match or "missing" in match.lower():
            mark = "Missing"
        elif "⚠" in match or "partial" in match.lower():
            mark = "Partial"
        else:
            continue
        rows.append((rank.get(imp.lower(), 1), mark != "Missing", f"{mark} ({imp or 'n/a'}): {_cut(req, 90)}"
                     + (f" - {_cut(gap, 110)}" if gap else "")))
    out = [r[2] for r in sorted(rows)[: max(0, limit - 1)]]
    if m := re.search(r"Risks?(?: & Mitigation)?:\**\s*(.+)", md):
        out.append("Risk: " + _cut(m.group(1), 200))
    return out[:limit]


class CareerOps:
    def __init__(self, folder: Path, log, timeout_s: int = 3 * 3600, should_stop=lambda: False):
        self.dir = Path(folder).expanduser()
        self.log = log
        self.timeout_s = timeout_s
        self.should_stop = should_stop        # Stop in the panel ends the career-ops child too

    def available(self) -> bool:
        return (self.dir / "batch" / "batch-runner.sh").exists()

    @staticmethod
    def _env() -> dict[str, str]:
        """career-ops runs `claude -p`, which prefers ANTHROPIC_API_KEY over the Claude subscription.
        Drop the key so its scoring workers bill the subscription; the pipeline's own calls keep it."""
        env = dict(os.environ)
        env.pop("ANTHROPIC_API_KEY", None)
        return env

    def _run(self, cmd: list[str], what: str, progress=None, every_s: int = 15) -> bool:
        """Run a career-ops command, ending it cleanly if Stop is pressed while it works."""
        self.log.step(f"career-ops: {what}", stage="Score")
        p = subprocess.Popen(cmd, cwd=self.dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             encoding="utf-8", errors="replace", env=self._env(), **popen_group_kwargs())
        waited = 0.0
        while True:
            try:
                out, err = p.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                waited += 1
                if progress and waited % every_s == 0:
                    try:
                        progress()
                    except Exception:
                        pass                       # progress is only shown, never allowed to break a run
                if self.should_stop() or waited >= self.timeout_s:
                    kill_tree(p)   # the whole worker tree, not just bash
                    try:
                        p.communicate(timeout=20)
                    except subprocess.TimeoutExpired:
                        kill_tree(p, force=True)
                        p.communicate()
                    why = "stopped by you" if self.should_stop() else "timed out"
                    self.log.step(f"career-ops: {what} {why}", stage="Score", ok=False)
                    return False
        if p.returncode != 0:
            tail = (err or out or "").strip().splitlines()[-1:] or [""]
            self.log.step(f"career-ops: {what} failed: {tail[0][:200]}", stage="Score", ok=False)
            return False
        return True

    def reports(self) -> list[Report]:
        d = self.dir / "reports"
        out = [parse_report(f) for f in sorted(d.glob("[0-9]*.md"))] if d.exists() else []
        return [r for r in out if r]

    def _batch_rows(self) -> int:
        tsv = self.dir / "batch" / "batch-input.tsv"
        return max(0, len(tsv.read_text(errors="replace").splitlines()) - 1) if tsv.exists() else 0

    # ---- company career pages: what the panel's "Company career pages" box shows
    @staticmethod
    def _board(url: str, entry: dict) -> str:
        u = (url or "").lower()
        for key, name in (("greenhouse", "Greenhouse"), ("lever.co", "Lever"), ("ashbyhq", "Ashby"),
                          ("myworkday", "Workday"), ("smartrecruiters", "SmartRecruiters"), ("workable", "Workable"),
                          ("bamboohr", "BambooHR"), ("recruitee", "Recruitee"), ("icims", "iCIMS"),
                          ("successfactors", "SuccessFactors"), ("oraclecloud", "Oracle"), ("pinpoint", "Pinpoint"),
                          ("zohorecruit", "Zoho"), ("keka", "Keka"), ("eightfold", "Eightfold"),
                          ("hibob", "HiBob"), ("teamtailor", "Teamtailor"), ("comeet", "Comeet")):
            if key in u:
                return name
        return "Websearch" if entry.get("scan_method") == "websearch" else ("Career page" if u else "")

    def _portal_companies(self) -> list[dict]:
        """The companies the next scan will read: every enabled entry of career-ops' portals.yml."""
        try:
            import yaml
            data = yaml.safe_load((self.dir / "portals.yml").read_text(errors="replace")) or {}
        except Exception:
            return []
        out = []
        for e in data.get("tracked_companies") or []:
            if isinstance(e, dict) and e.get("name") and e.get("enabled", True) is not False:
                out.append({"name": str(e["name"]), "board": self._board(str(e.get("careers_url") or ""), e),
                            "status": "waiting", "new": 0})
        return out

    def _tsv_lines(self, rel: str) -> list[str]:
        f = self.dir / rel
        return f.read_text(errors="replace").splitlines() if f.exists() else []

    def scan(self) -> None:
        before = self._batch_rows()
        emit = getattr(self.log, "emit", None)
        companies = self._portal_companies()
        started = datetime.now().isoformat(timespec="seconds")
        health_before = len(self._tsv_lines("data/portal-health.tsv"))
        seen_before = {l.split("\t")[0] for l in self._tsv_lines("data/scan-history.tsv")[1:]}
        if emit:
            emit("portals", state="running", started=started, total=len(companies), companies=companies, new=0)
        ok = self._run(["node", "scan.mjs"], "scanning company portals")
        if emit:                                                    # per-company result, read once scan.mjs has written it
            try:
                health = {}
                for l in self._tsv_lines("data/portal-health.tsv")[health_before:]:
                    c = l.split("\t") + ["", "", ""]
                    health[c[1].strip().lower()] = c[2].strip()
                fresh: dict[str, int] = {}
                for l in self._tsv_lines("data/scan-history.tsv")[1:]:
                    c = l.split("\t") + [""] * 6
                    if c[0] not in seen_before and c[5].strip() == "added":
                        fresh[c[4].strip().lower()] = fresh.get(c[4].strip().lower(), 0) + 1
                for co in companies:
                    k = co["name"].lower()
                    co["status"] = health.get(k, "not read")
                    co["new"] = fresh.get(k, 0)
                emit("portals", state="done" if ok else "failed", started=started, total=len(companies),
                     companies=companies, new=sum(fresh.values()))
            except Exception:
                pass                                                # display only, never allowed to break a run
        ok = self._run(["node", "sync-batch-input.mjs"], "queueing new postings") and ok
        new = self._batch_rows() - before
        self.log.step(f"Company career pages: portal scan {'finished' if ok else 'ended with an error'}, "
                      f"{max(0, new)} new posting(s) queued for scoring", stage="Find jobs", ok=ok)

    def score(self, jobs: list) -> None:
        """Queue jobs that have no career-ops report yet, then run the batch in match mode."""
        known = {normalize_url(r.url) for r in self.reports()}
        tsv = self.dir / "batch" / "batch-input.tsv"
        lines = tsv.read_text().splitlines() if tsv.exists() else ["id\turl\tsource\tnotes"]
        queued = {normalize_url(l.split("\t")[1]) for l in lines[1:] if l.count("\t") >= 2}
        ids = [int(l.split("\t")[0]) for l in lines[1:] if l.split("\t")[0].isdigit()]
        nxt = max(ids, default=0) + 1
        added = 0
        for j in jobs:
            u = normalize_url(j.url)
            if u in known or u in queued:
                continue
            notes = f"{j.company} - {j.role}".replace("\t", " ")
            lines.append(f"{nxt}\t{j.url}\t{j.source or 'pipeline'}\t{notes}")
            nxt += 1
            added += 1
        if added:
            tsv.write_text("\n".join(lines) + "\n")
        self.log.step(f"career-ops: {added} new job(s) queued for scoring", stage="Score")
        cmd = [bash_exe(), "batch/batch-runner.sh", "--mode", "match"]
        if (self.dir / "browser-extract.mjs").exists():
            # JS-rendered portals (Oracle, Workday) return nothing to career-ops' curl prefetch;
            # its own browser extraction reads them. career-ops itself is never modified.
            cmd += ["--thin-action", "browser-extract"]
        tick = self._batch_progress()
        self._run(cmd, "scoring queued jobs (match mode)", progress=tick)
        try:
            tick()                                     # the final state, for the panel
        except Exception:
            pass

    def state(self) -> dict[str, dict]:
        """normalised URL -> what batch/batch-state.tsv records: status, report number, score, error.

        career-ops' own record of the run. Its score column is authoritative even when the report
        file cannot be matched by URL (some reports are written as a plain JD archive with no
        **URL:**/**Score:** header).
        """
        f = self.dir / "batch" / "batch-state.tsv"
        out: dict[str, dict] = {}
        if not f.exists():
            return out
        for line in f.read_text(errors="replace").splitlines()[1:]:
            c = line.split("\t")
            if len(c) >= 8 and c[1].startswith("http"):
                out[normalize_url(c[1])] = {"status": c[2], "report": c[5].strip(), "score": c[6].strip(),
                                            "error": "" if c[7] in ("-", "") else c[7]}
        return out

    def why_no_score(self, url: str) -> tuple[str, bool]:
        """(career-ops' own reason, is it final?) for a job with no report.

        Final means career-ops decided the job is out - a closed or expired posting, a dealbreaker,
        a blacklisted company: reading the page ourselves would change nothing. A fetch failure
        ("JD unavailable": the page is JS-rendered and its fetch returned a shell) is not final,
        and takes the pipeline's own read of the page.
        """
        row = self.state().get(normalize_url(url), {})
        status = row.get("status", "")
        if not status:
            return "", False
        reason = (row.get("error") or status)[:300]
        if FETCH_FAILED.search(reason):
            return reason, False
        return reason, status in ("skipped", "needs_confirmation") or bool(TERMINAL.search(reason))

    # career-ops' own tier -> model table (batch-runner.sh spend_tier_to_model). Without --model, `claude -p`
    # uses Claude Code's default model, which can be Opus: much heavier on your plan than the tier you chose.
    _TIER_MODEL = {"economy": "claude-haiku-5-5", "standard": "claude-sonnet-5-5", "premium": "claude-opus-5-5"}

    def worker_model(self) -> str:
        """The model career-ops' batch workers use: from spend_tier in config/profile.yml (standard if unset)."""
        tier = "standard"
        try:
            m = re.search(r"^\s*spend_tier:\s*([a-z]+)", (self.dir / "config" / "profile.yml").read_text(), re.M)
            if m and m.group(1) in self._TIER_MODEL:
                tier = m.group(1)
        except Exception:
            pass
        return self._TIER_MODEL[tier]

    def evaluate_jd(self, url: str, jd_text: str, company: str = "", role: str = "") -> Report | None:
        """Evaluate one offer from JD text we read ourselves, using career-ops' own match worker.

        Same command shape as batch-runner.sh's worker (same system prompt, same JD-file handover),
        so the report lands in reports/ exactly like a batch one. career-ops is not modified."""
        prompt_file = self.dir / "batch" / "batch-prompt-match.md"
        if not jd_text.strip() or not prompt_file.exists():
            return None
        num = subprocess.run(["node", "reserve-report-num.mjs"], cwd=self.dir, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", env=self._env()).stdout.strip() or "900"
        jd_file = self.dir / "batch" / f".pipeline-jd-{num}.md"
        header = f"# {role or 'Role'}\n**Company:** {company}\n**URL:** {url}\n\n"
        jd_file.write_text(header + jd_text)
        prompt = ("Process this job offer in single-pass CV match mode. Extract CV facts, score the match "
                  "against the JD requirements in a single pass, output the report and tracker addition, and "
                  "output final JSON. Do not generate PDF; write X in the tracker PDF column and set "
                  '"pdf": null in the final JSON. The JD text in the JD file was read from the posting page '
                  "by the candidate's own browser because the fetch returned a shell; apply your usual gates "
                  "to it."
                  f" URL: {url} JD file: {jd_file} Report number: {num} Date: "
                  f"{datetime.now():%Y-%m-%d} Batch ID: pipeline-{num}")
        ok = self._run(["claude", "-p", "--model", self.worker_model(), "--dangerously-skip-permissions",
                        "--strict-mcp-config", "--append-system-prompt-file", str(prompt_file), prompt],
                       f"evaluating {company or url} from the JD the pipeline read")
        jd_file.unlink(missing_ok=True)
        return self.score_for(url) if ok else None

    _FINAL = ("completed", "failed", "skipped", "needs_confirmation")

    def _rows(self) -> dict[str, str]:
        """batch id -> status, from batch/batch-state.tsv."""
        f = self.dir / "batch" / "batch-state.tsv"
        if not f.exists():
            return {}
        out = {}
        for line in f.read_text(errors="replace").splitlines()[1:]:
            c = line.split("\t")
            if len(c) >= 3 and c[0].strip():
                out[c[0].strip()] = c[2].strip()
        return out

    def _state_by_id(self) -> dict[str, tuple[str, str, str]]:
        """batch id -> (status, score, error) from batch/batch-state.tsv."""
        f = self.dir / "batch" / "batch-state.tsv"
        out = {}
        if f.exists():
            for line in f.read_text(errors="replace").splitlines()[1:]:
                c = line.split("\t") + [""] * 8
                if c[0].strip():
                    out[c[0].strip()] = (c[2].strip(), c[6].strip(), "" if c[7].strip() in ("-", "") else c[7].strip())
        return out

    def _batch_progress(self):
        """A callback for _run: every few seconds, log "career-ops: 7 of 15 scored (3 in progress)" when it
        changes, so a long scoring batch never looks stuck in the panel."""
        tsv = self.dir / "batch" / "batch-input.tsv"
        ids = [l.split("\t")[0].strip() for l in (tsv.read_text(errors="replace").splitlines()[1:] if tsv.exists() else [])
               if l.split("\t")[0].strip().isdigit()]
        start = self._rows()
        todo = [i for i in ids if start.get(i, "") not in self._FINAL]
        names = {}
        for l in (tsv.read_text(errors="replace").splitlines()[1:] if tsv.exists() else []):
            c = l.split("\t") + ["", "", "", ""]
            notes = c[3].strip().strip("-").strip()
            host = re.sub(r"^https?://(www\.)?", "", c[1].strip()).split("/")[0]
            names[c[0].strip()] = (notes or host, c[1].strip())
        last_jobs = [None]
        seen_reports = {p.name for p in (self.dir / "reports").glob("[0-9]*.md")} if (self.dir / "reports").exists() else set()
        last = [""]

        def tick() -> None:
            if not todo:
                return
            now = self._rows()
            st = [now.get(i, "") for i in todo]
            done = sum(s in self._FINAL for s in st)
            busy = sum(s == "processing" for s in st)
            failed = sum(s == "failed" for s in st)
            newest = ""
            reps = sorted((p for p in (self.dir / "reports").glob("[0-9]*.md")
                           if p.name not in seen_reports and "RESERVED" not in p.name), key=lambda p: p.stat().st_mtime)
            if reps:
                r = parse_report(reps[-1])
                if r and r.company:
                    newest = f"; latest: {r.company}" + (f" {r.score}/5" if r.score is not None else "")
            msg = (f"career-ops: {done} of {len(todo)} scored ({busy} in progress"
                   + (f", {failed} could not be read" if failed else "") + f"){newest}")
            if msg != last[0]:
                last[0] = msg
                self.log.step(msg, stage="Score")
            # the job-by-job view for the panel (not written to the log file)
            emit = getattr(self.log, "emit", None)
            if emit:
                full = self._state_by_id()
                label = {"processing": "scoring", "completed": "scored", "failed": "unreadable",
                         "skipped": "skipped", "needs_confirmation": "skipped"}
                jobs = []
                for i in todo:
                    status, score, err = full.get(i, ("", "", ""))
                    name, url = names.get(i, (i, ""))
                    jobs.append({"id": i, "name": name[:90], "url": url, "status": label.get(status, "queued"),
                                 "score": score if re.fullmatch(r"\d+(\.\d+)?", score or "") else "",
                                 "note": err[:160]})
                if jobs != last_jobs[0]:
                    last_jobs[0] = jobs
                    emit("scoring", jobs=jobs, done=done, total=len(todo))
        return tick

    def score_for(self, url: str) -> Report | None:
        """The report for a job: matched by its URL, or by career-ops' own batch-state record."""
        u = normalize_url(url)
        hits = [r for r in self.reports() if normalize_url(r.url) == u]
        if hits:
            return hits[-1]
        return self._from_state(u, url)

    def _from_state(self, u: str, url: str) -> Report | None:
        """career-ops finished this job but its report has no matching **URL:** line.

        Happens when the worker writes the report as a plain JD archive, and while a report is
        still being written. The score in batch-state.tsv is career-ops' own, so use it rather
        than paying to evaluate the job a second time.
        """
        row = self.state().get(u, {})
        try:
            score = float(row.get("score", ""))
        except ValueError:
            return None
        files = sorted((self.dir / "reports").glob(f"{row.get('report', '')}-*.md"))
        if not files:
            return None
        md = files[-1].read_text(encoding="utf-8", errors="replace")
        rep = parse_report(files[-1])
        if rep and rep.score is not None:
            return rep
        role = (re.search(r"^#\s*(.+)$", md, re.M) or [None, ""])[1].strip()
        company = _field(md, "Company")
        jd = JD_SECTION.search(md)
        return Report(files[-1], url, company, role, score, "", md, (jd.group(1) if jd else md).strip())

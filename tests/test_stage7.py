"""Experience gate, Rejected tab/file, Apply vs Easy Apply, and LinkedIn URL repair."""

import json
import os

import pytest

os.environ["AUTOAPPLY_FAKE_AI"] = "1"

from autoapply import config, linkedin as L, rejected                  # noqa: E402
from autoapply.careerops import parse_report                           # noqa: E402
from autoapply.jobid import job_id_from, normalize_url                 # noqa: E402
from autoapply.experience import min_years, too_senior                 # noqa: E402
from autoapply.forms.engine import Context, Outcome                     # noqa: E402
from autoapply.logs.runlog import RunLogger                            # noqa: E402
from autoapply.run import save_queue                                   # noqa: E402
from autoapply.sheet.book import Book, Job                             # noqa: E402
from autoapply.sheet.store import MemoryStore                          # noqa: E402
from tests import mock_linkedin, mock_portals                          # noqa: E402

playwright = pytest.importorskip("playwright.sync_api")

SKIP = ["7+ years of experience", "8+ years of experience", "minimum 7 years of experience",
        "at least 7 years of experience", "7–10 years of experience", "7-10 years of experience",
        "7 to 10 years of experience", "7 – 10 yrs experience", "8 plus years of experience",
        # the overall requirement decides; a skill line never lowers it
        "8+ years in software development; 3+ years with AWS"]
KEEP = ["5–8 years of experience", "5 to 8 years of experience", "6 to 9 years of experience",
        "5+ years of experience", "10+ years of experience preferred", "8+ years of Java is a plus",
        "Founded 10 years ago", "10 years of history", "Serving India for 12 years",
        "5-7 years experience; 2+ years Kafka", "Great team, no numbers here", ""]


@pytest.mark.parametrize("jd", SKIP)
def test_experience_rule_skips(jd):
    assert too_senior(jd)[0], f"should skip: {jd!r} (min_years={min_years(jd)})"


@pytest.mark.parametrize("jd", KEEP)
def test_experience_rule_keeps(jd):
    assert not too_senior(jd)[0], f"should keep: {jd!r} (min_years={min_years(jd)})"


def test_range_counts_by_its_lower_number():
    assert min_years("7 to 10 years of experience") == 7
    assert min_years("5–8 years of experience") == 5


def test_the_highest_non_preferred_requirement_wins():
    assert min_years("8+ years in software development; 3+ years with AWS") == 8
    assert min_years("5-7 years experience; 2+ years Kafka") == 5


SCORE_LINES = ["**Score:** 4.1", "**Score:** 4.1/5", "**Score:** 4.1 / 5"]


@pytest.mark.parametrize("line", SCORE_LINES)
def test_report_score_formats(tmp_path, line):
    """Real reports write "**Score:** 4.1"; only "4.1/5" used to parse."""
    f = tmp_path / "012-rippling-2026-12-13.md"
    f.write_text(f"# Evaluation: Rippling — Senior Software Engineer\n\n"
                 f"**URL:** https://rippling.com/jobs/1\n{line}\n**Decision:** Apply\n")
    rep = parse_report(f)
    assert rep.score == 4.1 and rep.company == "Rippling"


def test_jd_is_the_archived_section_not_the_cv_quote(tmp_path):
    """The report quotes the CV ("6+ years") as well as the JD ("8+ years"): only the JD counts."""
    f = tmp_path / "013-bigco-2026-12-14.md"
    f.write_text("# Evaluation: BigCo — Staff Engineer\n\n"
                 "**URL:** https://bigco.test/jobs/5\n**Score:** 4.6\n**Decision:** Apply\n\n"
                 "## Requirements & Evidence Matrix\n\nThe candidate's CV shows 6+ years of experience.\n\n"
                 "## Job Description (archived verbatim)\n\nWe need 8+ years of experience in backend work.\n\n"
                 "## Appendix\n\nnothing\n")
    rep = parse_report(f)
    assert "8+ years" in rep.jd and "CV shows 6+" not in rep.jd
    assert too_senior(rep.jd)[0]                       # judged on the JD: 8 years -> skipped


def test_two_ripplehire_jobs_are_not_the_same_job():
    """The job id lives in the #fragment: dropping it made every UST job look like one job."""
    a = "https://usource.ripplehire.com/candidate/?token=ABC#detail/job/67671"
    b = "https://usource.ripplehire.com/candidate/?token=ABC#detail/job/70012"
    assert normalize_url(a) != normalize_url(b)
    assert job_id_from(a) == "RIPP-67671" and job_id_from(b) == "RIPP-70012"


def test_tests_cannot_write_the_real_rejected_file():
    """conftest redirects it; this proves the redirection is in place."""
    assert "/data/rejected.json" not in str(rejected.REJECTED)


def test_rejected_file_and_tab(tmp_path):
    book = Book(MemoryStore())
    book.setup()
    path = tmp_path / "rejected.json"
    job = Job(url="https://x.test/jobs/1", company="Oracle", role="Senior SWE", job_id="LI-1")
    rejected.add(job, "Requires 8+ years experience", book, path)
    assert book.store.rows("Rejected") == [
        {"Job ID": "LI-1", "Company": "Oracle", "Reason": "Requires 8+ years experience", "_row": 2}]
    assert rejected.contains(job, path)                       # not opened or scored again
    assert not rejected.contains(Job(url="https://x.test/jobs/2", company="Other", role="SWE", job_id="LI-2"), path)
    saved = json.loads(path.read_text())
    assert saved["ids"] == ["LI-1"] and saved["urls"]


def test_url_repair():
    assert L.LinkedIn._abs("linkedin.com/jobs/search/?keywords=x") == "https://www.linkedin.com/jobs/search/?keywords=x"
    assert L.LinkedIn._abs("https://www.linkedin.com/x") == "https://www.linkedin.com/x"
    assert L.LinkedIn.classic_search_url(
        "https://www.linkedin.com/jobs/search-results/?keywords=Senior%20Backend%20Engineer"
        "&origin=QUALIFICATION_LANDING&originToLandingJobPostings=4476604163%2C44&geoId=90009633&f_TPR=r604800"
    ) == "https://www.linkedin.com/jobs/search/?keywords=Senior+Backend+Engineer&geoId=90009633&f_TPR=r604800"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("stage7")
    config.STATE_FILE, config.STATE_DIR = tmp / "state.json", tmp
    srv, gh = mock_portals.start()
    li_base = mock_linkedin.start(gh)
    book = Book(MemoryStore())
    book.setup()
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        log = RunLogger(tmp / "logs")
        log.start_run("DRY RUN")
        yield {"book": book, "li": li_base, "ctx": b.new_context(), "tmp": tmp, "log": log}
        b.close()
    srv.shutdown()


def li(env):
    return L.LinkedIn(env["ctx"], env["log"], pause_s=0, base=env["li"])


def test_easy_apply_is_recognised_by_exact_text(env):
    job = li(env).read_job("101")
    assert job.easy_apply and job.company == "Quick Hire Inc"


def test_apply_opens_a_new_tab_and_the_company_url_is_followed(env):
    job = li(env).read_job("102")
    assert not job.easy_apply and "/greenhouse/acme?gh_jid=5551" in job.external_url


def test_nothing_but_routing_is_taken_from_linkedin(env):
    """No title, no JD text: the JD comes from the company page via career-ops."""
    job = li(env).read_job("102")
    assert not hasattr(job, "description") and not hasattr(job, "title")


def test_apply_on_company_website(env):
    job = li(env).read_job("105")
    assert not job.easy_apply and "/greenhouse/acme" in job.external_url


def test_a_button_merely_containing_apply_is_not_easy_apply_nor_an_apply_button(env):
    job = li(env).read_job("106")
    assert not job.easy_apply and job.external_url == ""                 # no exact "Apply" button


def test_all_five_cards_on_a_search_page_are_opened(env):
    ids = li(env).collect_ids("", "", "", "", url=env["li"] + "/jobs/search/?keywords=Five")
    assert ids == ["201", "202", "203", "204", "205"]





def test_career_ops_is_queued_with_the_company_url(tmp_path):
    """Option 1: career-ops gets the company portal URL (it cannot take JD text), and our JD
    text stays on the job for the experience gate and the resume step."""
    from autoapply.careerops import CareerOps

    (tmp_path / "batch").mkdir()
    (tmp_path / "batch" / "batch-runner.sh").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "reports").mkdir()

    class Log:
        def step(self, *a, **k):
            pass

    co = CareerOps(tmp_path, Log())
    job = Job(url="https://boards.greenhouse.io/acme/jobs/1", company="Acme", role="SWE",
              job_id="REQ-1", source="LinkedIn", jd_text="About the job: 5+ years of experience with Kafka.")
    co.score([job])
    tsv = (tmp_path / "batch" / "batch-input.tsv").read_text()
    assert "https://boards.greenhouse.io/acme/jobs/1" in tsv and "linkedin.com/jobs/view" not in tsv


def test_a_rejected_job_is_not_reopened(tmp_path):
    """The duplicate check consults data/rejected.json, so a rejected job never comes back."""
    book = Book(MemoryStore())
    book.setup()
    path = tmp_path / "rejected.json"
    job = Job(url="https://x.test/jobs/9", company="Big Co", role="Staff SWE", job_id="REQ-9")
    rejected.add(job, "Requires 9+ years experience", book, path)
    same_job_next_run = Job(url="https://x.test/jobs/9?utm_source=li", company="Big Co",
                            role="Staff SWE", job_id="REQ-9")
    assert rejected.contains(same_job_next_run, path)          # normalised URL, so tracking params don't matter


# ---------------------------------------------------------------- second review
def _co(tmp_path, state_rows=(), log=None):
    """A career-ops folder with a batch-state.tsv and no reports."""
    from autoapply.careerops import CareerOps
    (tmp_path / "batch").mkdir(exist_ok=True)
    (tmp_path / "reports").mkdir(exist_ok=True)
    (tmp_path / "batch" / "batch-runner.sh").write_text("#!/bin/sh\nexit 0\n")
    head = "id\turl\tstatus\tstarted\tcompleted\treport\tscore\terror\tretries\n"
    (tmp_path / "batch" / "batch-state.tsv").write_text(
        head + "".join("\t".join(r) + "\n" for r in state_rows))

    class L:
        def step(self, *a, **k):
            pass
    return CareerOps(tmp_path, log or L())


def test_a_closed_posting_is_final_and_a_fetch_failure_is_not(tmp_path):
    closed = "https://x.test/jobs/1"
    unreadable = "https://x.test/jobs/2"
    co = _co(tmp_path, [
        ("1", closed, "skipped", "-", "-", "001", "-", "posting closed (jd-rescue): page text", "0"),
        ("2", unreadable, "failed", "-", "-", "-", "-", "JD unavailable: the JD file was empty", "2"),
    ])
    assert co.why_no_score(closed)[1] is True                 # no point reading it ourselves
    assert co.why_no_score(unreadable)[1] is False            # a fetch failure: read the page here
    assert "posting closed" in co.why_no_score(closed)[0]


def test_a_closed_posting_is_skipped_without_reading_the_page(tmp_path, monkeypatch):
    """The fallback must not run for a job career-ops finished with."""
    from autoapply import run as runmod

    calls = []
    monkeypatch.setattr(runmod, "read_jd", lambda *a, **k: calls.append("read_jd") or "")
    book = Book(MemoryStore())
    book.setup()
    co = _co(tmp_path, [("1", "https://x.test/jobs/1", "skipped", "-", "-", "001", "-",
                         "posting closed (jd-rescue): page text", "0")])
    monkeypatch.setattr(co, "evaluate_jd", lambda *a, **k: calls.append("evaluate_jd"))
    log = RunLogger(tmp_path / "logs")
    log.start_run("DRY RUN")
    save_queue([Job(url="https://x.test/jobs/1", company="Closed Co", role="SDE", source="LinkedIn")],
               tmp_path / "queue.json")
    runmod.run(book, log, None, careerops=co, queue_path=tmp_path / "queue.json",
               resumes_dir=tmp_path / "resumes", screenshot_dir=tmp_path / "shots", submit=False)
    assert calls == []                                        # neither fallback ran
    row = next(r for r in book.store.rows("Jobs") if r["Company"] == "Closed Co")
    assert row["Status"] == "SKIPPED" and "posting closed" in row["Detail"]


def test_the_pipeline_score_fallback_gets_the_master_resume_and_says_so(tmp_path, monkeypatch):
    from autoapply import run as runmod

    seen = []
    monkeypatch.setattr(runmod, "read_jd", lambda *a, **k: "We want 5+ years of experience with Java.")

    def fake_score(model, company, role, jd, resume_text):
        seen.append(resume_text)                              # the gate-1 fallback score
        return type("S", (), {"ats": 3.0, "hm": 3.2, "red_flags": []})()   # below the gate: recorded here

    monkeypatch.setattr(runmod, "score", fake_score)
    template = tmp_path / "master.tex"
    template.write_text("MASTER RESUME TEXT")
    book = Book(MemoryStore())
    book.setup()
    co = _co(tmp_path, [("1", "https://x.test/jobs/3", "failed", "-", "-", "-", "-",
                         "JD unavailable: the JD file was empty", "2")])
    monkeypatch.setattr(co, "evaluate_jd", lambda *a, **k: None)      # career-ops still gives no score
    log = RunLogger(tmp_path / "logs")
    log.start_run("DRY RUN")
    save_queue([Job(url="https://x.test/jobs/3", company="Shell Co", role="SDE", source="LinkedIn")],
               tmp_path / "queue.json")
    runmod.run(book, log, None, careerops=co, queue_path=tmp_path / "queue.json", template=template,
               resumes_dir=tmp_path / "resumes", screenshot_dir=tmp_path / "shots", submit=False)
    assert seen == ["MASTER RESUME TEXT"]                    # the master resume, not an empty string
    row = next(r for r in book.store.rows("Jobs") if r["Company"] == "Shell Co")
    assert "pipeline score" in row["Detail"]                  # the source is visible in the sheet


def test_stop_during_scoring_reads_no_more_pages(tmp_path, monkeypatch):
    from autoapply import run as runmod

    calls = []
    monkeypatch.setattr(runmod, "read_jd", lambda *a, **k: calls.append("read_jd") or "")
    book = Book(MemoryStore())
    book.setup()
    co = _co(tmp_path, [(str(i), f"https://x.test/jobs/1{i}", "failed", "-", "-", "-", "-",
                         "JD unavailable: the JD file was empty", "2") for i in (1, 2, 3)])
    log = RunLogger(tmp_path / "logs")
    log.start_run("DRY RUN")
    save_queue([Job(url=f"https://x.test/jobs/1{i}", company=f"Co {i}", role="SDE", source="LinkedIn")
                for i in (1, 2, 3)], tmp_path / "queue.json")
    runmod.run(book, log, None, careerops=co, queue_path=tmp_path / "queue.json",
               resumes_dir=tmp_path / "resumes", screenshot_dir=tmp_path / "shots", submit=False,
               should_stop=lambda: True)
    assert calls == []                                        # stopped before any page read or AI call


def test_jd_section_keeps_its_own_headings(tmp_path):
    """The archived JD is the last section and often contains "## About us" of its own."""
    f = tmp_path / "014-acme-2026-12-14.md"
    f.write_text("# Evaluation: Acme — SDE\n\n**URL:** https://acme.test/jobs/1\n**Score:** 4.2\n\n"
                 "## Job Description (archived verbatim)\n\nWe need 5+ years of experience.\n\n"
                 "## About us\n\nAcme builds payment rails.\n\n## Benefits\n\nInsurance.\n")
    jd = parse_report(f).jd
    assert "About us" in jd and "payment rails" in jd and "Insurance" in jd


def test_collection_stops_once_enough_new_jobs_are_found(env):
    """With a budget of 2, the first list is enough: the others are left for the next run."""
    pages = []
    scanner = li(env)
    scanner.log = type("L", (), {"step": lambda self, text, **k: pages.append(text),
                            "alert": lambda self, *a, **k: None})()
    jobs = list(scanner.scan_lists(["Jobs based on your preferences",
                                    "Jobs where you're more likely to hear back",
                                    "More jobs for you"], known_ids=set(), want=2))
    assert [j.linkedin_id for j in jobs] == ["101", "102"]          # exactly the budget, first list only
    assert any("left for the next run" in p for p in pages)
    assert any("page(s) read" in p for p in pages)                  # how many pages were read is logged


def test_a_rejected_job_is_not_counted_as_new(env, tmp_path):
    """Rejected ids don't fill the budget, so a run still opens 2 fresh jobs."""
    from autoapply.sheet.book import Job as J
    rejected.add(J(url="https://x/101", company="Quick Hire Inc", job_id="LI-101"), "Easy Apply",
                 None, rejected.REJECTED)
    scanner = li(env)
    jobs = list(scanner.scan_lists(["Jobs based on your preferences",
                                    "Jobs where you're more likely to hear back"], known_ids=set(),
                                   want=2, is_rejected=rejected.has_id))
    assert "101" not in [j.linkedin_id for j in jobs] and len(jobs) == 2


def test_every_card_is_found_when_the_list_re_renders_on_click(env):
    """The live bug: LinkedIn rebuilds its list when a card opens, so handles taken up front go
    stale and only the first job was ever found."""
    scanner = li(env)
    page = scanner._open(env["li"] + "/jobs/collections/rerender/")
    assert scanner._ids_on_page(page) == ["201", "202", "203", "204", "205"]


def test_the_search_is_not_loaded_once_the_linkedin_budget_is_full(tmp_path):
    """Live run: after the lists filled the 15-job budget it still loaded the search page and
    paused 30 s for a job it could never open."""
    from autoapply.find import linkedin_jobs
    from autoapply.logs.runlog import RunLogger

    searched = []

    class FakeLi:
        page = None

        def scan_lists(self, names, known, want=0, is_rejected=None):
            for i in (1, 2):
                yield L.LinkedInJob(str(i), f"Co {i}", f"https://li.test/jobs/view/{i}/", False,
                                    f"https://boards.greenhouse.io/co/jobs/{i}")

        def scan(self, *a, **k):
            searched.append("search ran")
            yield L.LinkedInJob("9", "Late Co", "https://li.test/jobs/view/9/", False,
                                "https://boards.greenhouse.io/late/jobs/9")

    book = Book(MemoryStore())
    book.setup()
    settings = book.settings()
    settings.linkedin_job_lists = ["Jobs based on your preferences"]
    settings.linkedin_search_urls = ["https://www.linkedin.com/jobs/search/?keywords=x"]
    settings.max_linkedin_jobs = 2
    log = RunLogger(tmp_path / "logs")
    log.start_run("DRY RUN")
    ctx = type("C", (), {"settings": settings, "log": log, "book": book})()
    jobs = linkedin_jobs(FakeLi(), ctx)
    assert len(jobs) == 2 and searched == []          # the budget was full: no search page loaded


def test_a_report_without_a_url_header_is_matched_through_batch_state(tmp_path):
    """Live run: career-ops wrote 044-sei as a plain JD archive (no **URL:**/**Score:**), so the
    pipeline said "no career-ops score" and paid to evaluate a job already scored 3.6."""
    url = "https://seic.wd1.myworkdayjobs.com/SEI_Global_Services/job/IND-Hyderabad-GCC/SSE_R0037538?source=LinkedIn"
    co = _co(tmp_path, [("38", url, "completed", "-", "-", "044", "3.6", "-", "0")])
    (tmp_path / "reports" / "044-sei-2026-12-14.md").write_text(
        "# Senior Software Engineer\n**Company:** 302 SEI INDIA LLC\n**Location:** IND-Hyderabad-GCC\n\n"
        "We want 5+ years of experience with Java and Kafka.\n")
    rep = co.score_for(url)
    assert rep is not None and rep.score == 3.6              # career-ops' own score, not a re-evaluation
    assert rep.role == "Senior Software Engineer" and "302 SEI INDIA LLC" in rep.company
    assert "Kafka" in rep.jd                                 # the JD archive is the JD
    assert co.why_no_score(url)[1] is False


def test_a_job_with_no_score_anywhere_still_takes_the_fallback(tmp_path):
    """A real "JD unavailable" row must not be rescued by batch-state (it has no score)."""
    url = "https://careers.db.com/professionals/search-roles/#/professional/job/75918"
    co = _co(tmp_path, [("39", url, "failed", "-", "-", "045", "-", "JD unavailable: the JD file was empty", "2")])
    assert co.score_for(url) is None and co.why_no_score(url)[1] is False


def test_the_browser_is_still_usable_after_the_linkedin_scan(env):
    """Live bug: closing the last page quit Chrome, so every later JD read failed with
    "Target page, context or browser has been closed"."""
    ctx = env["ctx"]
    scanner = li(env)
    scanner._open(env["li"] + "/jobs/")
    assert len(ctx.pages) >= 1
    if len(ctx.pages) > 1:
        scanner.page.close()
    else:
        scanner.page.goto("about:blank")
    page = ctx.new_page()                       # what read_jd does next
    page.close()


def test_a_run_without_the_api_key_says_so_once(tmp_path, monkeypatch):
    """Live run: "No ANTHROPIC_API_KEY" appeared per job, so it was easy to miss that every
    ATS/HM score in the run was a keyword estimate."""
    from autoapply import run as runmod

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("AUTOAPPLY_FAKE_AI", raising=False)
    monkeypatch.setattr(runmod, "notify", lambda *a, **k: None)
    book = Book(MemoryStore())
    book.setup()
    log = RunLogger(tmp_path / "logs")
    runmod.run(book, log, None, careerops=None, queue_path=tmp_path / "queue.json",
               resumes_dir=tmp_path / "resumes", screenshot_dir=tmp_path / "shots", submit=False)
    text = (tmp_path / "logs" / f"{__import__('datetime').date.today():%Y-%m}.log").read_text()
    assert text.count("No ANTHROPIC_API_KEY in this run's environment") == 1

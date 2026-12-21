"""Stage 4 tests: LinkedIn search, Easy Apply skip, external links, Naukri block, pacing,
warning stop, and Instahyre/Wellfound one-click apply."""

import os

import pytest

os.environ["AUTOAPPLY_FAKE_AI"] = "1"

from autoapply import config, linkedin as L                     # noqa: E402
from autoapply.config import load_state                         # noqa: E402
from autoapply.find import linkedin_jobs                        # noqa: E402
from autoapply.forms.engine import Context                      # noqa: E402
from autoapply.logs.runlog import RunLogger                     # noqa: E402
from autoapply.pipeline import process_job                      # noqa: E402
from autoapply.sheet.book import Book, Job                      # noqa: E402
from autoapply.sheet.store import MemoryStore                   # noqa: E402
from tests import mock_linkedin, mock_portals                   # noqa: E402

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("stage4")
    config.STATE_FILE, config.STATE_DIR = tmp / "state.json", tmp
    srv, gh = mock_portals.start()
    li_base = mock_linkedin.start(gh)
    book = Book(MemoryStore())
    book.setup()
    for r in book.store.rows("Settings"):
        v = {"LinkedIn search titles": "Backend Engineer", "LinkedIn locations": "Bengaluru",
             "LinkedIn job lists": ""}.get(r["Setting"])      # search path; lists have their own tests
        if v is not None:
            book.store.update("Settings", r["_row"], {"Value": v})
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield {"book": book, "li": li_base, "gh": gh, "ctx": b.new_context(), "tmp": tmp}
        b.close()
    srv.shutdown()


def mkctx(env, submit=False):
    log = RunLogger(env["tmp"] / "logs")
    log.start_run("SUBMIT" if submit else "DRY RUN")
    return Context(book=env["book"], log=log, settings=env["book"].settings(), run_id=log.run_id,
                   submit_allowed=submit, screenshot_dir=env["tmp"] / "shots")


def test_search_url_uses_settings():
    li = L.LinkedIn(None, None, base="https://www.linkedin.com")
    u = li.search_url("Backend Engineer", "Bengaluru", "Past 24 hours", "Mid-Senior level")
    assert "keywords=Backend+Engineer" in u and "f_TPR=r86400" in u and "f_E=4" in u


def test_scan_routes_every_job_and_paces_30s(env):
    sleeps = []
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=c.settings.linkedin_pause_s, base=env["li"], sleep=sleeps.append)
    jobs = linkedin_jobs(li, c)
    assert [j.company for j in jobs] == ["Acme Labs"]                       # only the external, non-Naukri one
    j = jobs[0]
    # the id comes from the company URL now: no requisition id is read from LinkedIn any more
    assert j.url.endswith("/greenhouse/acme?gh_jid=5551") and j.job_id == "GH-5551" and j.source == "LinkedIn"
    assert j.jd_text == ""                      # the JD comes from the company page, via career-ops
    rows = {r["Company"]: r for r in env["book"].store.rows("Jobs")}
    rej = {r["Company"]: r["Reason"] for r in env["book"].store.rows("Rejected")}
    assert rej.get("Quick Hire Inc") == "Easy Apply" and "Quick Hire Inc" not in rows   # Rejected tab only
    assert "naukri" in rows["Jobsite Corp"]["Detail"] and rows["Jobsite Corp"]["Status"] == "SKIPPED"
    # a company named "Security Verification Systems" must not be mistaken for a LinkedIn warning:
    # the job is read and routed (Easy Apply -> Rejected), not treated as a security check
    assert rej.get("Security Verification Systems") == "Easy Apply"
    assert sleeps and set(sleeps) == {30.0} and len(sleeps) == 5         # 1 search page + 4 job pages


def test_jobs_are_opened_only_once(env):
    sleeps = []
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=30, base=env["li"], sleep=sleeps.append)
    assert linkedin_jobs(li, c) == [] and len(sleeps) == 1                 # search page only


def test_max_linkedin_jobs_per_run_leaves_the_rest(env):
    """The cap stops opening job pages; uncapped ids are not marked seen, so the next run gets them."""
    c = mkctx(env)
    for r in c.book.store.rows("Settings"):
        if r["Setting"] == "Max LinkedIn jobs to open per run":
            c.book.store.update("Settings", r["_row"], {"Value": "2"})
    c.settings = c.book.settings()
    config.STATE_FILE.unlink(missing_ok=True)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    linkedin_jobs(li, c)
    assert len(load_state()["linkedin_seen"]) == 2          # 2 opened, the other 2 left for next time
    for r in c.book.store.rows("Settings"):
        if r["Setting"] == "Max LinkedIn jobs to open per run":
            c.book.store.update("Settings", r["_row"], {"Value": "0"})
    config.STATE_FILE.unlink(missing_ok=True)


def test_pasted_url_without_a_scheme_gets_one():
    """A URL copied from the address bar has no https://, and Page.goto rejects those."""
    assert L.LinkedIn._abs("linkedin.com/jobs/search-results/?geoId=90009633") == \
        "https://www.linkedin.com/jobs/search-results/?geoId=90009633"
    assert L.LinkedIn._abs("https://x/y") == "https://x/y"
    assert L.LinkedIn._abs("") == ""


def test_one_broken_search_does_not_kill_the_run(env):
    """A search that throws is logged and skipped; the other searches still run."""
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    jobs = list(li.scan([], [], "", "", set(), urls=["http://127.0.0.1:1/nope", env["li"] + "/jobs/search/?keywords=Cards"]))
    assert [j.linkedin_id for j in jobs] == ["101", "102"]
    assert "failed" in c.log._file().read_text()


def test_linkedin_warning_stops_the_run(env, monkeypatch):
    sent = []
    monkeypatch.setattr(L, "notify", lambda t, m: sent.append((t, m)))
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    with pytest.raises(L.LinkedInStop):
        li.collect_ids("Trigger", "Bengaluru", "Past 24 hours", "")
    assert sent and "stopped" in sent[0][0]


def test_guest_page_stops_the_run(env, monkeypatch):
    """A signed-out search page must stop the run, not quietly scan a teaser list."""
    sent = []
    monkeypatch.setattr(L, "notify", lambda t, m: sent.append((t, m)))
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    with pytest.raises(L.LinkedInStop, match="not signed in"):
        li.collect_ids("Guest", "Bengaluru", "Past 24 hours", "")
    assert sent and "not signed in" in sent[0][1]


def test_ids_come_from_cards_when_the_dom_has_no_links(env):
    """Current LinkedIn renders cards with no job id in the DOM: open each one and read the URL."""
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    assert li.collect_ids("Cards", "Bengaluru", "Past week", "") == ["101", "102"]


def test_search_urls_setting_replaces_title_x_location(env):
    """A pasted LinkedIn URL (with its geoId) is used as given, instead of title x location."""
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    ids = li.collect_ids("", "", "", "", url=env["li"] + "/jobs/search/?keywords=Cards")
    assert ids == ["101", "102"]


def test_job_list_ids_from_markup(env):
    """A list whose cards carry ids in the DOM."""
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    assert li.collect_list_ids("Jobs based on your preferences") == ["101", "102"]


def test_job_list_ids_by_clicking_cards(env):
    """A list whose cards carry no id: open each one and read currentJobId."""
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    assert li.collect_list_ids("Jobs where you're more likely to hear back") == ["103", "104"]


def test_list_that_lands_on_ai_search_is_skipped(env):
    """A list redirected to the AI-powered search page is logged and skipped, not fatal."""
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    assert li.collect_list_ids("Surprise picks") == []
    assert "AI-powered" in c.log._file().read_text()


def test_unknown_job_list_is_skipped_not_fatal(env):
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    assert li.collect_list_ids("A list that does not exist") == []


def test_linkedin_found_job_goes_through_form_engine(env):
    c = mkctx(env)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    config.save_state({})                                                   # forget seen IDs
    job = linkedin_jobs(li, c)[0]
    out = process_job(env["ctx"], job, c)
    assert out.status == "WAITING"                                          # Q/A unanswered in this test
    row = next(r for r in env["book"].store.rows("Jobs") if r["Company"] == "Acme Labs")
    assert row["Source"] == "LinkedIn" and row["Status"] == "WAITING ON YOUR ANSWERS"


# ------------------------------------------------------------------ one-click
def test_wellfound_dialog_uses_qa_then_sends(env):
    j = lambda: Job(url=env["li"] + "/wf/job/1", company="Hiring Co", role="Backend", job_id="WF-1", site="wellfound")
    out = process_job(env["ctx"], j(), mkctx(env, submit=True))
    assert out.status == "WAITING" and "note to Hiring Co" in out.detail
    q = next(q for q in env["book"].questions() if "note to Hiring Co" in q["question"])
    env["book"].store.update("Q/A", q["row"], {"Your Answer": "Keen on [[AI: one line on the product]].", "Status": "READY"})
    assert process_job(env["ctx"], j(), mkctx(env, submit=False)).status == "READY"
    out = process_job(env["ctx"], j(), mkctx(env, submit=True))
    assert out.status == "APPLIED", out.detail
    assert any(a["Company"] == "Hiring Co" and a["Applied"] == "Automatic" for a in env["book"].applications())


def test_instahyre_one_click(env):
    j = lambda: Job(url=env["li"] + "/ih/job/9", company="Hiring Co", role="SDE", job_id="IH-9", site="instahyre")
    assert process_job(env["ctx"], j(), mkctx(env, submit=False)).status == "READY"
    assert process_job(env["ctx"], j(), mkctx(env, submit=True)).status == "APPLIED"
    assert process_job(env["ctx"], j(), mkctx(env, submit=True)).status == "ALREADY"


def test_naukri_never_opened_even_if_given_directly(env):
    out = process_job(env["ctx"], Job(url="https://www.naukri.com/job-listings-x", company="N", role="R", job_id="NK-1"),
                      mkctx(env, submit=True))
    assert out.status == "SKIPPED"


def test_easy_apply_goes_to_rejected_not_jobs(env):
    """Easy Apply is rejected for good: Rejected tab + data/rejected.json, nothing in Jobs."""
    from autoapply import rejected
    c = mkctx(env)
    config.STATE_FILE.unlink(missing_ok=True)
    rejected.REJECTED = env["tmp"] / "rejected.json"
    rejected.REJECTED.unlink(missing_ok=True)
    li = L.LinkedIn(env["ctx"], c.log, pause_s=0, base=env["li"])
    linkedin_jobs(li, c)
    reasons = {r["Company"]: r["Reason"] for r in env["book"].store.rows("Rejected")}
    assert reasons.get("Quick Hire Inc") == "Easy Apply"
    assert not any(r["Company"] == "Quick Hire Inc" for r in env["book"].store.rows("Jobs"))
    config.STATE_FILE.unlink(missing_ok=True)


def test_more_jobs_for_you_has_no_show_all_and_is_read_on_the_jobs_page(env):
    """The last section of the Jobs page carries no "Show all": its cards are read in place."""
    li = L.LinkedIn(env["ctx"], mkctx(env).log, pause_s=0, base=env["li"])
    assert li.collect_list_ids("More jobs for you") == ["107", "108"]

"""Stage 3 tests: account creation + Gmail verification link, Google sign-in, email codes,
reply tracking. Real browser, local mock sites, fake Gmail."""

import os
import time

import pytest

os.environ["AUTOAPPLY_FAKE_AI"] = "1"

from autoapply import config                                   # noqa: E402
from autoapply.auth.walls import WallHandler                    # noqa: E402
from autoapply.forms.engine import Context                      # noqa: E402
from autoapply.logs.runlog import RunLogger                     # noqa: E402
from autoapply.mail.gmail import Gmail, verification_code, verification_link   # noqa: E402
from autoapply.mail.replies import check_replies, label_by_rules  # noqa: E402
from autoapply.pipeline import process_job                      # noqa: E402
from autoapply.sheet.book import Book, Job                      # noqa: E402
from autoapply.sheet.store import MemoryStore                   # noqa: E402
from tests import mock_accounts as M                            # noqa: E402

playwright = pytest.importorskip("playwright.sync_api")
PASSWORD = "Sh4red!Portal#Pw"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("stage3")
    config.STATE_FILE = tmp / "state.json"
    config.STATE_DIR = tmp
    base = M.start()
    book = Book(MemoryStore())
    book.setup()
    for r in book.store.rows("Login"):
        val = {"Google sign-in Gmail ID": "jane.doe@example.com", "Portal email": "jane.doe@example.com",
               "Portal password": PASSWORD}[r["Setting"]]
        book.store.update("Login", r["_row"], {"Value": val})
    for q in book.questions():
        a = {"First Name": "Jane", "Email": "jane.doe@example.com", "Resume/CV": "TAILORED_CV"}.get(q["question"])
        if a:
            book.store.update("Q/A", q["row"], {"Your Answer": a, "Status": "READY"})
    resume = tmp / "Delta.pdf"
    resume.write_bytes(b"%PDF-1.4")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        yield {"book": book, "base": base, "ctx": browser.new_context(), "tmp": tmp, "resume": str(resume)}
        browser.close()


def make_ctx(env):
    s = env["book"].settings()
    log = RunLogger(env["tmp"] / "logs")
    log.start_run("SUBMIT")
    c = Context(book=env["book"], log=log, settings=s, run_id=log.run_id, submit_allowed=True,
                screenshot_dir=env["tmp"] / "shots")
    c.handle_wall = WallHandler(c, Gmail(M.INBOX), google_hosts=("/google/",), email_wait_s=5)
    return c


def job(env, path, company, jid, role="SDE"):
    return Job(url=env["base"] + path, company=company, role=role, job_id=jid, resume_file=env["resume"])


# --------------------------------------------------------------- gmail parsing
def test_link_and_code_extraction():
    M.INBOX.add("A <a@x.com>", "Verify", html='<a href="https://x.com/unsubscribe">u</a><a href="https://x.com/verify?t=1">v</a>')
    M.INBOX.add("B <b@y.com>", "Your code", text="Use code: 482913 to continue")
    g = Gmail(M.INBOX)
    mails = g.search("after:0")
    assert verification_link(mails[-2]) == "https://x.com/verify?t=1"
    assert verification_code(mails[-1]) == "482913"


# ------------------------------------------------------------ account creation
def test_create_account_verify_and_apply(env):
    c = make_ctx(env)
    out = process_job(env["ctx"], job(env, "/acct/job/1", "Delta Corp", "D-1"), c)
    assert out.status == "WAITING" and "privacy terms" in out.detail          # terms box is a Q/A question
    q = next(q for q in env["book"].questions() if "privacy terms" in q["question"])
    env["book"].store.update("Q/A", q["row"], {"Your Answer": "Yes", "Status": "READY"})
    c = make_ctx(env)
    out = process_job(env["ctx"], job(env, "/acct/job/1", "Delta Corp", "D-1"), c)
    assert out.status == "APPLIED", out.detail
    assert M.ACCOUNTS["jane.doe@example.com"]["verified"]
    log = "\n".join(p.read_text() for p in (env["tmp"] / "logs").glob("*.log"))
    assert "Account created" in log and "Opened the verification link from Gmail" in log
    assert PASSWORD not in log


def test_existing_account_just_logs_in(env):
    env["ctx"].clear_cookies()
    out = process_job(env["ctx"], job(env, "/acct/job/2", "Delta Corp", "D-2", role="Platform Engineer"), make_ctx(env))
    assert out.status == "APPLIED", out.detail
    assert len([k for k in M.ACCOUNTS if "@" in k]) == 1                   # no second account


# ---------------------------------------------------------------- google login
def test_continue_with_google_picks_the_right_account(env):
    env["ctx"].clear_cookies()
    out = process_job(env["ctx"], job(env, "/gsite/job/1", "Echo Labs", "E-1"), make_ctx(env))
    assert out.status == "APPLIED", out.detail
    log = "\n".join(p.read_text() for p in (env["tmp"] / "logs").glob("*.log"))
    assert "Signed in with Google as jane.doe@example.com" in log


# ------------------------------------------------------------------ email code
def test_email_code_is_read_from_gmail_and_masked(env):
    env["ctx"].clear_cookies()
    out = process_job(env["ctx"], job(env, "/otp/job/1", "Foxtrot", "F-1"), make_ctx(env))
    assert out.status == "APPLIED", out.detail
    code = M.ACCOUNTS["otp"]["code"]
    log = "\n".join(p.read_text() for p in (env["tmp"] / "logs").glob("*.log"))
    assert "Typed the email code ****" in log and code not in log


# --------------------------------------------------------------- reply tracking
def test_reply_tracking_updates_outcomes_and_ignores_unmatched(env):
    book = env["book"]
    apps = {a["Company"]: a for a in book.applications() if a["Role"] == "SDE"}
    assert {"Delta Corp", "Echo Labs", "Foxtrot"} <= set(apps)
    t = time.time() + 5
    M.INBOX.add("Echo Labs Recruiting <jobs@echolabs.example>", "Interview invitation: SDE at Echo Labs",
                text="We would like to schedule an interview with you for the SDE role.", when=t)
    M.INBOX.add("Delta Corp <no-reply@myworkday.example>", "Your application to Delta Corp",
                text="Unfortunately, we have decided not to proceed with your application for SDE.", when=t + 1)
    M.INBOX.add("Foxtrot <talent@foxtrot.example>", "Thank you for applying to Foxtrot",
                text="We have received your application for SDE.", when=t + 2)
    M.INBOX.add("Random Co <hr@random.example>", "Interview for Data role", text="Interview with Random Co", when=t + 3)
    M.INBOX.add("Newsletter <news@shop.example>", "50% off shoes", text="Big sale", when=t + 4)
    state = config.load_state()
    state["gmail_last_check"] = t - 1
    config.save_state(state)
    log = RunLogger(env["tmp"] / "logs")
    log.start_run("REPLIES")
    stats = check_replies(book, Gmail(M.INBOX), log, "x", now=t + 10)
    apps = {a["Company"]: a for a in book.applications() if a["Role"] == "SDE"}
    assert apps["Echo Labs"]["Outcome"] == "Interview"
    assert apps["Delta Corp"]["Outcome"] == "Rejected" and apps["Delta Corp"]["Outcome Date"]
    assert apps["Foxtrot"]["Confirmation Received"] == "Yes" and apps["Foxtrot"]["Outcome"] == "Awaiting"
    updates = book.store.rows("Email Updates")
    assert {u["Company"] for u in updates} == {"Echo Labs", "Delta Corp", "Foxtrot"}    # Random Co ignored
    assert stats["matched"] == 3 and stats["recruiting"] == 4
    assert config.load_state()["gmail_last_check"] == t + 10


def test_reply_labels():
    from autoapply.mail.gmail import Mail
    mk = lambda s, b: Mail("1", "x <x@y.z>", "x@y.z", s, 0, b, "", "")
    assert label_by_rules(mk("Offer", "We are pleased to offer you the role")) == "offer"
    assert label_by_rules(mk("Update", "Unfortunately we will not be moving forward")) == "rejection"
    assert label_by_rules(mk("Next steps", "Please complete the HackerRank assessment")) == "assessment"

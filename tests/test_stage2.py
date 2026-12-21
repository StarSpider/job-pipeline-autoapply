"""Stage 2 tests: real browser against local mock portals.

Covers: new questions pause the job, answers are reused next time, Same As links, tick-box lists,
custom dropdowns, radios, multi-page Workday-style forms, dry run stops before Submit, submit +
confirmation, duplicate check, CAPTCHA pause/timeout, phone OTP, and every result recorded in the sheet.
"""

import os

import pytest

os.environ["AUTOAPPLY_FAKE_AI"] = "1"

from autoapply.forms.engine import Context            # noqa: E402
from autoapply.logs.runlog import RunLogger           # noqa: E402
from autoapply.pipeline import process_job            # noqa: E402
from autoapply.sheet.book import Book, Job            # noqa: E402
from autoapply.sheet.store import MemoryStore         # noqa: E402
from tests import mock_portals                        # noqa: E402

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("stage2")
    srv, base = mock_portals.start()
    book = Book(MemoryStore())
    book.setup()
    resume = tmp / "ZenSystems.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    answers = {
        "First Name": "Jane", "Last Name": "Doe", "Full Name": "Jane Doe",
        "Email": "jane.doe@example.com", "Phone": "+91 90000 00000",
        "LinkedIn Profile": "https://linkedin.com/in/example", "Current Company": "Acme Bank",
        "Are you legally authorized to work in India?": "Yes", "Are you willing to relocate?": "Yes",
        "Expected CTC (in LPA)": "45", "Notice period": "30 days", "Gender": "Decline to self identify",
        "Why do you want to work at this company?": "I want to build [[AI: one line about the product]] with you.",
    }
    for q in book.questions():
        if q["question"] in answers:
            book.store.update("Q/A", q["row"], {"Your Answer": answers[q["question"]], "Status": "READY"})
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        yield {"book": book, "base": base, "context": context, "tmp": tmp, "resume": str(resume)}
        browser.close()
    srv.shutdown()


def ctx_for(env, submit: bool, captcha_wait_min: float = 0.05) -> Context:
    s = env["book"].settings()
    s.captcha_wait_min = captcha_wait_min
    log = RunLogger(env["tmp"] / "logs")
    log.start_run("SUBMIT" if submit else "DRY RUN")
    return Context(book=env["book"], log=log, settings=s, run_id=log.run_id, submit_allowed=submit,
                   resume_text="Backend engineer, Kafka, Spring Boot", screenshot_dir=env["tmp"] / "shots")


def job(env, path, company, role, jid):
    return Job(url=env["base"] + path, company=company, role=role, job_id=jid, resume_file=env["resume"],
               jd_text=f"{company} builds payment infrastructure.")


def answer(book, question_contains, value, same_as=""):
    q = next(q for q in book.questions() if question_contains.lower() in q["question"].lower())
    upd = {"Status": "READY"}
    if same_as:
        upd["Same As ID"] = book.lookup(same_as)["entry"]["id"]
    else:
        upd["Your Answer"] = value
    book.store.update("Q/A", q["row"], upd)


def status_of(book, jid):
    return next(r for r in book.store.rows("Jobs") if r["Job ID"] == jid)["Status"]


# --------------------------------------------------------------------- dry run
def test_1_new_questions_pause_the_job(env):
    out = process_job(env["context"], job(env, "/greenhouse/acme", "Acme Labs", "Backend Engineer", "GH-1"), ctx_for(env, False))
    assert out.status == "WAITING"
    asked = [q["question"] for q in env["book"].pending_questions()]
    assert any("production" in q for q in asked) and any("consent" in q.lower() for q in asked)
    tick = next(q for q in env["book"].questions() if "production" in q["question"])
    assert "AWS EKS" in tick["options"] and "Kafka" in tick["options"]
    assert status_of(env["book"], "GH-1") == "WAITING ON YOUR ANSWERS"


def test_2_after_answering_the_form_is_filled_and_checked(env):
    answer(env["book"], "used in production", "Kafka | Kubernetes | AWS EKS")
    answer(env["book"], "I consent to Acme", "Yes")
    out = process_job(env["context"], job(env, "/greenhouse/acme", "Acme Labs", "Backend Engineer", "GH-1"), ctx_for(env, False))
    assert out.status == "READY", out.detail
    assert mock_portals.SUBMISSIONS == []                        # dry run never submits


def test_3_same_as_links_and_custom_dropdown(env):
    out = process_job(env["context"], job(env, "/lever/bolt", "Bolt Pay", "Platform Engineer", "LV-1"), ctx_for(env, False))
    assert out.status == "WAITING"
    # "Current employer" is a known rewording of "Current Company": answered already, never asked
    assert not any("current employer" in q["question"].lower() for q in env["book"].questions())
    answer(env["book"], "Legal full name", "", same_as="Full Name")
    out = process_job(env["context"], job(env, "/lever/bolt", "Bolt Pay", "Platform Engineer", "LV-1"), ctx_for(env, False))
    assert out.status == "READY", out.detail


def test_4_multi_page_form_waits_on_page_three_then_fills_all_pages(env):
    j = lambda: job(env, "/workday/zen", "Zen Systems", "Senior Software Engineer", "WD-R-1")
    out = process_job(env["context"], j(), ctx_for(env, False))
    assert out.status == "WAITING" and "Terms" in out.detail
    answer(env["book"], "Terms and Conditions", "Yes")
    out = process_job(env["context"], j(), ctx_for(env, False))
    assert out.status == "READY" and "3 page" in out.detail, out.detail


# ---------------------------------------------------------------------- submit
def test_5_submit_records_applications(env):
    for path, co, role, jid in [("/greenhouse/acme", "Acme Labs", "Backend Engineer", "GH-1"),
                                ("/lever/bolt", "Bolt Pay", "Platform Engineer", "LV-1"),
                                ("/workday/zen", "Zen Systems", "Senior Software Engineer", "WD-R-1")]:
        out = process_job(env["context"], job(env, path, co, role, jid), ctx_for(env, True))
        assert out.status == "APPLIED", (co, out.detail)
    posts = {s["path"].split("/")[1]: s["body"] for s in mock_portals.SUBMISSIONS}
    gh, lv, wd = posts["greenhouse"], posts["lever"], posts["workday"]
    for v in ["Jane", "45", "Decline to self identify", "ZenSystems.pdf", "<AI wrote: one line about the product>"]:
        assert v in gh
    assert all(t in gh for t in ['"tech"\r\n\r\nkafka', '"tech"\r\n\r\nk8s', '"tech"\r\n\r\neks']) and "rust" not in gh
    assert all(v in lv for v in ["Jane Doe", "Acme Bank", "30 days"]) and '"reloc"\r\n\r\nyes' in lv
    assert all(v in wd for v in ["Doe", "30 days", '"reloc"\r\n\r\nYes', '"terms"\r\n\r\non'])
    apps = env["book"].applications()
    assert len(apps) == 3 and {a["Applied"] for a in apps} == {"Automatic"}
    assert {a["Confirmation Received"] for a in apps} == {"Yes"}


def test_6_duplicate_check_never_applies_twice(env):
    before = len(mock_portals.SUBMISSIONS)
    out = process_job(env["context"], job(env, "/lever/bolt?utm=x", "Bolt Pay", "Platform Engineer", "LV-1"), ctx_for(env, True))
    assert out.status == "ALREADY" and len(mock_portals.SUBMISSIONS) == before
    assert status_of(env["book"], "LV-1") == "ALREADY APPLIED"


# ----------------------------------------------------------------------- walls
def test_7_walls(env):
    c = ctx_for(env, True, captcha_wait_min=0.05)
    assert process_job(env["context"], job(env, "/captcha/z", "Zeta AI", "ML Engineer", "Z-1"), c).status == "MANUAL"
    assert process_job(env["context"], job(env, "/phone-otp/o", "Orbit", "SRE", "O-1"), c).status == "MANUAL"
    em = process_job(env["context"], job(env, "/email-otp/n", "Nimbus", "SDE", "N-1"), c)
    lg = process_job(env["context"], job(env, "/login/m", "MegaCorp", "Engineer", "M-1"), c)
    assert em.status == "MANUAL" and "email" in em.detail.lower()       # stage 3 reads the code from Gmail
    assert lg.status == "MANUAL" and "sign-in" in lg.detail             # stage 3 logs in automatically
    why = {r["Company"]: r["Why Manual"] for r in env["book"].store.rows("Manual Apply")}
    assert "CAPTCHA" in why["Zeta AI"] and "phone" in why["Orbit"].lower()


def test_8_every_result_in_run_log_and_logs(env):
    rows = env["book"].store.rows("Run Log")
    assert len(rows) >= 14 and {"Success", "Failure"} <= {r["Result"] for r in rows}
    text = "\n".join(p.read_text() for p in (env["tmp"] / "logs").glob("*.log"))
    for s in ["Duplicate check: not applied before", "Page 3: every field read back correctly",
              "Dry run: stopped before Submit", "Confirmation shown", "Phone (SMS) code requested",
              'Claude wrote the [[AI]] part']:
        assert s in text, s

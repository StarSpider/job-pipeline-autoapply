"""Stage 8: fixes from the 14 Dec dry run (sign-in pages, apply buttons, form reading, Q/A matching).

- Q/A: the same basic question worded differently reuses your answer ("Phone Number" -> "Phone").
- The resume field always gets the tailored resume, never a Q/A question; autofill uploaders are ignored.
- Sign-in pop-ups ("Sign in using Google", Microsoft Careers) are seen as a sign-in wall.
- Apply buttons like "I'm Interested" are clicked; a form opened in a new tab is followed; cookie banners closed.
- Lever's own page is never "unwrapped" into one of its iframes (that left a blank page).
- An unlabeled tick box takes its own sentence as label, never "on"; "Base"/"RSU" get their question's name.
- A JD listing several levels is judged by the job's own level line (Thermo Fisher "Engineer III": 6+, not 12+).
- Job-ad tracker links are unwrapped to the real posting.
- One retry when Claude's reply is not valid JSON.
"""

import os
from types import SimpleNamespace

import pytest

os.environ["AUTOAPPLY_FAKE_AI"] = "1"

from autoapply import ai                                    # noqa: E402
from autoapply.experience import min_years, too_senior      # noqa: E402
from autoapply.forms import page as P                       # noqa: E402
from autoapply.forms.page import Field                      # noqa: E402
from autoapply.forms.plan import build_plan                 # noqa: E402
from autoapply.linkedin import _unwrap_redirect             # noqa: E402
from autoapply.sheet.book import Book, Job                  # noqa: E402
from autoapply.sheet.store import MemoryStore               # noqa: E402
from autoapply.text import canonical_key                    # noqa: E402

playwright = pytest.importorskip("playwright.sync_api")


# ------------------------------------------------------------------ Q/A matching
def _book(answers: dict) -> Book:
    book = Book(MemoryStore())
    book.setup()
    for q in book.questions():
        if q["question"] in answers:
            book.store.update("Q/A", q["row"], {"Your Answer": answers[q["question"]], "Status": "READY"})
    return book


@pytest.mark.parametrize("label,canon", [
    ("Name", "full name"), ("Phone Number", "phone"), ("Mobile number*", "phone"),
    ("LinkedIn Profile (Strongly Preferred)", "linkedin profile"), ("Location (City)*", "current location"),
    ("Total Years of Work Experience", "total years of experience"),
    ("What is your notice period? (30, 60, 90 day, serving notice period or immediate joiner)", "notice period"),
    ("Will you now or in the future require employment sponsorship?*",
     "will you now or in the future require visa sponsorship"),
    ("How did you learn about this job?", "how did you hear about us"), ("Gender Identity (Select one)*", "gender"),
])
def test_rewordings_share_one_key(label, canon):
    assert canonical_key(label) == canon


@pytest.mark.parametrize("label", ["Name as per Aadhaar card", "Preferred First Name", "Country*",
                                   "Current Compensation Details (include CTC, base, variable, equity compensation)"])
def test_different_questions_stay_different(label):
    assert canonical_key(label) not in {"full name", "phone", "current location", "notice period"}


def test_reworded_question_reuses_the_ready_answer():
    book = _book({"Phone": "+91 90000 00000", "Notice period": "30 days"})
    hit = book.lookup("Phone Number*")
    assert hit and hit["answer"] == "+91 90000 00000" and hit["status"] == "READY"
    # an earlier run added the reworded question as NEEDS ANSWER: the READY sibling still wins
    book.add_question("What is your notice period? (30, 60, 90 day)", "text", [], True, "Tekion")
    hit = book.lookup("What is your notice period? (30, 60, 90 day)")
    assert hit["answer"] == "30 days"


def test_unknown_question_is_still_new():
    assert _book({"Phone": "1"}).lookup("Name as per Aadhaar card") is None


def test_resume_field_is_never_a_question(tmp_path):
    cv = tmp_path / "Acme.pdf"
    cv.write_bytes(b"%PDF-1.4")
    book = _book({})
    job = Job(url="https://x.test/1", company="Acme", role="SWE", job_id="X-1", resume_file=str(cv))
    fields = [Field("a", "Autofill from resume", "file"), Field("b", "Attach", "file"),
              Field("c", "Cover Letter", "file")]
    plan = build_plan(book, fields, job)
    by = {it.field.uid: it for it in plan.items}
    assert by["b"].value == str(cv) and by["b"].qa_id == "TAILORED_CV"
    assert "a" not in by                                   # autofill helper ignored
    assert not any(q["question"] in ("Attach", "Autofill from resume") for q in plan.new_questions)


# ------------------------------------------------------------------ experience levels
THERMO = """What you will do ...
· Staff Engineer : Typically 12+ years of relevant software development experience, depending on Band 7.
· Engineer III : Typically 6+ years of relevant software development experience, depending on Band 7.
· Engineer II : Typically 3+ years of relevant software development experience, depending on Band 7.
Strong Java and Spring Boot experience."""


def test_level_list_uses_the_jobs_own_level():
    assert min_years(THERMO, "Engineer III, Software (Java Engineer)") == 6
    assert not too_senior(THERMO, role="Engineer III, Software (Java Engineer)")[0]
    assert min_years(THERMO, "Staff Engineer, Platform") == 12
    assert min_years(THERMO, "Software Developer") is None              # no level named: unclear -> keep


def test_skill_lines_are_not_levels():
    assert min_years("Requirements:\n- Experience: 8+ years\n- Java: 3+ years experience") == 8


# ------------------------------------------------------------------ redirects + AI retry
def test_tracker_links_are_unwrapped():
    u = ("https://jsv3.recruitics.com/redirect?rx_cid=3436&rx_url=https://jobs.thermofisher.com/global/en/job/"
         "R-01370144/Engineer-III-Software?rx_ch=jobpost&rx_id=bf21")
    assert _unwrap_redirect(u).startswith("https://jobs.thermofisher.com/global/en/job/R-01370144/")
    assert _unwrap_redirect("https://jobs.lever.co/acme/1?lever-source=x") == "https://jobs.lever.co/acme/1?lever-source=x"


def test_one_retry_when_the_reply_is_not_json(monkeypatch):
    replies = iter(["Sure! Here is the score.", '```json\n{"ats": 4.1}\n```'])

    class FakeClient:
        def __init__(self):
            self.messages = SimpleNamespace(create=lambda **k: SimpleNamespace(
                content=[SimpleNamespace(type="text", text=next(replies))]))

    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    assert ai._ask("m", "score it") == {"ats": 4.1}


# ------------------------------------------------------------------ pages (real browser)
@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


def test_sign_in_popup_is_a_login_wall(browser):
    page = browser.new_page()
    page.set_content("""<header>Careers <a href="#">Sign in</a></header>
      <div role="dialog" aria-modal="true" style="width:400px;height:400px">
        <h2>Sign in</h2><p>Select a method below to Sign in.</p>
        <button>Sign in using Microsoft</button><button>Sign in using Google</button>
        <p>First time here? <a href="#">Create an account</a></p></div>""")
    w = P.detect_wall(page)
    assert w and w.kind == "LOGIN"
    page.close()


def test_application_form_with_header_sign_in_is_not_a_wall(browser):
    page = browser.new_page()
    page.set_content("""<header><a href="#">Sign in</a> <button>Continue with Google</button></header>
      <form><label>First name <input name=a></label><label>Last name <input name=b></label>
      <label>Email <input name=c type=email></label><button type=submit>Submit</button></form>""")
    assert P.detect_wall(page) is None
    page.close()


def test_im_interested_button_and_new_tab_form(browser):
    ctx = browser.new_context()
    ctx.route("https://careers.example/apply/1", lambda r: r.fulfill(
        body="<form><label>Email <input name=e></label></form>", content_type="text/html"))
    ctx.route("https://careers.example/job/1", lambda r: r.fulfill(body="""
      <div id="cookie-banner" style="position:fixed;top:0;width:100%;height:80px">
        We use cookies <button onclick="this.parentNode.remove()">Accept all cookies</button>
        <button onclick="this.parentNode.remove()">Decline all cookies</button></div>
      <h1 style="margin-top:100px">Java Backend developer</h1>
      <a href="https://careers.example/apply/1" target="_blank">I'm Interested</a>""", content_type="text/html"))
    page = ctx.new_page()
    page.goto("https://careers.example/job/1")
    assert P.open_apply_if_needed(page)
    assert page.url == "https://careers.example/apply/1" and page.locator("input[name=e]").count() == 1
    assert len(ctx.pages) == 1                         # the extra tab was closed
    ctx.close()


def test_cookie_banner_prefers_decline(browser):
    page = browser.new_page()
    page.set_content("""<div class="cookie-consent"><button id=a onclick="window.x='accept'">Accept all</button>
      <button id=d onclick="window.x='decline'">Decline all</button></div>
      <form><label><input type=checkbox name=t> I agree to the terms</label></form>""")
    assert P.dismiss_cookies(page)
    assert page.evaluate("window.x") == "decline"
    assert not page.locator("input[name=t]").is_checked()      # the form's own consent box is untouched
    page.close()


def test_lever_page_is_not_unwrapped(browser):
    page = browser.new_page()
    page.route("https://jobs.lever.co/**", lambda r: r.fulfill(
        body='<form><input name=n><input name=e><input name=p></form>'
             '<iframe src="https://jobs.lever.co/hcaptcha" width=300 height=300></iframe>', content_type="text/html"))
    page.goto("https://jobs.lever.co/acme/1/apply")
    assert not P.unwrap_embedded_form(page)
    assert page.url == "https://jobs.lever.co/acme/1/apply"
    page.close()


def test_tick_box_label_and_compensation_parts(browser):
    page = browser.new_page()
    page.set_content("""<form>
      <div class="q"><label for=n>Name</label><input id=n></div>
      <div class="q"><div><input type=checkbox value=on name=agree><span>I agree to the privacy policy</span></div></div>
      <div class="q"><p>Current Compensation Details (include CTC, base, variable)</p>
        <div><label for=b>Base</label><input id=b></div>
        <div><label for=v>Variable</label><input id=v></div>
        <div><label for=r>RSU</label><input id=r></div></div>
      </form>""")
    labels = {f.label for f in P.extract_fields(page)}
    assert "I agree to the privacy policy" in labels and "on" not in labels
    assert "Current Compensation Details (include CTC, base, variable) - Base" in labels
    assert "Current Compensation Details (include CTC, base, variable) - RSU" in labels
    assert "Name" in labels
    page.close()


# ------------------------------------------------------------------ career-ops progress lines
def test_batch_progress_is_logged_while_career_ops_scores(tmp_path):
    from autoapply.careerops import CareerOps

    (tmp_path / "batch").mkdir()
    (tmp_path / "reports").mkdir()
    (tmp_path / "batch" / "batch-input.tsv").write_text("id\turl\tsource\tnotes\n1\thttps://a\tx\t\n2\thttps://b\tx\t\n3\thttps://c\tx\t\n")
    state = tmp_path / "batch" / "batch-state.tsv"
    state.write_text("id\turl\tstatus\n1\thttps://a\tprocessing\n")

    class Log:
        lines = []

        def step(self, m, **k):
            self.lines.append(m)

    co = CareerOps(tmp_path, Log())
    tick = co._batch_progress()
    tick()
    state.write_text("id\turl\tstatus\n1\thttps://a\tcompleted\n2\thttps://b\tprocessing\n3\thttps://c\tfailed\n")
    (tmp_path / "reports" / "001-acme.md").write_text("# Evaluation: Acme — SWE\n**URL:** https://a\n**Score:** 4.2\n")
    tick()
    tick()                                             # unchanged: not logged twice
    assert Log.lines == ["career-ops: 0 of 3 scored (1 in progress)",
                         "career-ops: 2 of 3 scored (1 in progress, 1 could not be read); latest: Acme 4.2/5"]


# ------------------------------------------------------------------ meaning-matching (career-ops-extension style)
from autoapply.forms import match as M          # noqa: E402


def _claude(monkeypatch, replies):
    """Fake Claude: each call pops the next reply (a dict); records the prompts it was given."""
    calls = []
    monkeypatch.setattr(ai, "FAKE", False)
    monkeypatch.setattr(ai, "available", lambda: True)

    def ask(model, prompt, max_tokens=2000):
        calls.append(prompt)
        return replies.pop(0)
    monkeypatch.setattr(ai, "_ask", ask)
    return calls


def _job(tmp_path):
    cv = tmp_path / "Acme.pdf"
    cv.write_bytes(b"%PDF-1.4")
    return Job(url="https://x.test/1", company="Acme", role="SWE", job_id="X-1", resume_file=str(cv))


def test_same_question_by_meaning_is_answered_and_remembered(monkeypatch, tmp_path):
    book = _book({"Phone": "+91 90000 00000", "First Name": "Jane"})
    phone = next(q for q in book.questions() if q["question"] == "Phone")
    calls = _claude(monkeypatch, [{"fields": [{"uid": "a", "match_id": phone["id"], "confidence": 0.95}]}])
    plan = build_plan(book, [Field("a", "Contact digits for recruiters*", "text", required=True)], _job(tmp_path))
    assert plan.ready and plan.items[0].value == "+91 90000 00000" and len(calls) == 1
    assert "Contact digits for recruiters" in next(q for q in book.questions() if q["id"] == phone["id"])["variants"]
    # the same wording next time: found from "Also Asked As", no Claude call
    plan = build_plan(book, [Field("a", "Contact digits for recruiters*", "text", required=True)], _job(tmp_path))
    assert plan.ready and plan.items[0].value == "+91 90000 00000" and len(calls) == 1


def test_derived_answer_is_saved_and_visible(monkeypatch, tmp_path):
    book = _book({"Full Name": "Jane Doe", "Phone": "+91 90000 00000"})
    _claude(monkeypatch, [{"fields": [
        {"uid": "g", "derived_value": "Jane", "confidence": 0.93},
        {"uid": "c", "derived_value": "+91", "confidence": 0.97}]}])
    plan = build_plan(book, [Field("g", "Given Name(s)*", "text", required=True),
                             Field("c", "Country Phone Code*", "dropdown", ["+1", "+44", "+91"], required=True)],
                      _job(tmp_path))
    assert plan.ready
    by = {i.field.uid: i for i in plan.items}
    assert by["g"].value == "Jane" and by["c"].picks == ["+91"]
    saved = next(q for q in book.questions() if q["question"].startswith("Given Name(s)"))
    assert saved["status"] == "READY" and "Worked out by Claude" in saved["notes"]


def test_claude_never_answers_a_sensitive_question(monkeypatch, tmp_path):
    book = _book({"Full Name": "Jane Doe"})
    _claude(monkeypatch, [{"fields": [{"uid": "s", "derived_value": "No", "confidence": 0.99}]}])
    plan = build_plan(book, [Field("s", "Will you require visa sponsorship?*", "radio", ["Yes", "No"], required=True)],
                      _job(tmp_path))
    assert not plan.ready and not plan.items                          # it comes to you
    sponsor = next(q for q in book.questions() if "sponsorship" in q["question"])
    assert plan.waiting_on == [sponsor["id"]]                         # your (still empty) sponsorship answer


def test_optional_unknown_fields_are_left_blank(monkeypatch, tmp_path):
    book = _book({"Full Name": "Jane Doe"})
    _claude(monkeypatch, [{"fields": []}])
    plan = build_plan(book, [Field("w", "StackExchange", "text"), Field("p", "Phone Extension", "text"),
                             Field("e", "Gender Identity (voluntary)", "dropdown", ["Male", "Female"]),
                             Field("r", "Why Acme?*", "long text", required=True)], _job(tmp_path))
    assert set(plan.left_blank) == {"StackExchange", "Phone Extension", "Gender Identity (voluntary)"}
    assert [q["question"] for q in plan.new_questions] == ["Why Acme?*"]       # only the required one waits
    qs = [q["question"] for q in book.questions()]
    assert "Gender Identity (voluntary)" in qs or "Gender" in qs              # sensitive ones are kept for you
    assert "StackExchange" not in qs


def test_answer_mapped_to_the_option_that_means_the_same(monkeypatch, tmp_path):
    book = _book({"Current Location": "Bengaluru"})
    _claude(monkeypatch, [{"picks": [{"uid": "l", "option": "Bengaluru, Karnataka, India"}]}])
    plan = build_plan(book, [Field("l", "Location (City)*", "dropdown",
                                   ["Bengaluru, Karnataka, India", "Mumbai, Maharashtra, India"], required=True)],
                      _job(tmp_path))
    assert plan.ready and plan.items[0].picks == ["Bengaluru, Karnataka, India"]


def test_sensitive_questions_are_added_once():
    book = _book({})
    n = book.ensure_sensitive_questions()
    assert n > 10 and book.ensure_sensitive_questions() == 0
    q = next(q for q in book.questions() if q["question"] == "Are you related to anyone who works at this company?")
    assert q["status"] == "NEEDS ANSWER" and "only you answer" in q["notes"]


def test_attach_button_upload_takes_its_group_name(browser):
    page = browser.new_page()
    page.set_content("""<form>
      <div role="group" aria-labelledby="l-res"><div id="l-res">Resume/CV*</div>
        <button type=button>Attach</button><label for=res style="display:none">Attach</label>
        <input id=res type=file style="opacity:0;width:1px;height:1px"></div>
      <div role="group" aria-labelledby="l-cov"><div id="l-cov">Cover Letter</div>
        <button type=button>Attach</button><label for=cov style="display:none">Attach</label>
        <input id=cov type=file style="opacity:0;width:1px;height:1px"></div>
    </form>""")
    labels = [f.label for f in P.extract_fields(page) if f.type == "file"]
    assert labels == ["Resume/CV*", "Cover Letter"], labels
    page.close()


# ------------------------------------------------------------------ 15 Dec run fixes
from autoapply.jobid import company_key, req_core      # noqa: E402


def test_same_posting_through_two_sites_is_one_job():
    assert req_core("WD-179075") == req_core("179075") == "179075"
    assert company_key("Vanguard India") == company_key("Vanguard") == "vanguard"
    assert req_core("X-1234567abc") == ""                   # hashes are not posting numbers


def test_already_applied_through_another_site():
    book = Book(MemoryStore())
    book.setup()
    book.add_application(Job(url="https://vanguard.wd5.myworkdayjobs.com/x_179075", company="Vanguard India",
                             role="Application Engineer II", job_id="WD-179075"), "Automatic", True)
    again = Job(url="https://www.vanguardjobs.com/job/23679420", company="Vanguard", role="Application Engineer - II",
                job_id="179075")
    assert book.find_application(again)


def test_continue_on_a_sign_in_page_is_not_submit(browser):
    page = browser.new_page()
    page.set_content("""<h2>Ready to take the next step?</h2><p>Create an account or sign in.</p>
      <form><label>Email address *<input type=email name=e></label><button type=submit>Continue</button></form>""")
    assert P.find_submit(page) is None
    w = P.detect_wall(page)
    assert w and w.kind == "LOGIN"
    page.set_content('<form><input name=a><button type=submit>Submit application</button></form>')
    assert P.find_submit(page) is not None
    page.close()


def test_question_text_written_inside_the_block(browser):
    page = browser.new_page()
    page.set_content("""<h3>3. Questions</h3>
      <div>Are you at least 18 years old? *<div><label><input type=radio name=a value=y> Yes</label>
        <label><input type=radio name=a value=n> No</label></div></div>
      <div>Have you signed a non-compete? *<div><label><input type=radio name=b value=y> Yes</label>
        <label><input type=radio name=b value=n> No</label></div></div>""")
    labels = [f.label for f in P.extract_fields(page)]
    assert any(l.startswith("Are you at least 18 years old") for l in labels), labels
    assert any(l.startswith("Have you signed a non-compete") for l in labels), labels
    assert not any(l.startswith("3. Questions") for l in labels)
    page.close()


def test_oddly_labelled_upload_still_gets_the_resume(tmp_path):
    book = _book({})
    job = _job(tmp_path)
    plan = build_plan(book, [Field("u", "(File size should be <= 2 MB)", "file", required=True)], job)
    assert plan.ready and plan.items[0].qa_id == "TAILORED_CV"
    plan = build_plan(book, [Field("u", "Résumé / CV *", "file", required=True),
                             Field("c", "Cover letter", "file")], job)
    assert [i.field.uid for i in plan.items] == ["u"]


def test_sign_in_uses_the_returning_user_boxes(browser):
    from autoapply.auth.walls import WallHandler
    page = browser.new_page()
    page.set_content("""<div><h3>New Applicant</h3><label>Email:<input type=email id=new></label>
        <button onclick="window.clicked='create'">Create Profile</button></div>
      <div><h3>Returning User</h3><label>Email:<input type=email id=old></label>
        <label>Password:<input type=password id=pw></label>
        <button onclick="window.clicked='apply'">Apply</button></div>""")
    wh = WallHandler.__new__(WallHandler)
    wh.creds = {"email": "me@example.com", "password": "pw-123"}
    assert wh._fill_credentials(page, confirm=False)
    assert page.input_value("#old") == "me@example.com" and page.input_value("#new") == ""
    wh._submit(page)
    assert page.evaluate("window.clicked") == "apply"
    page.close()


def test_next_that_goes_nowhere_stops_at_once(browser, tmp_path):
    from autoapply.forms.engine import Context, fill_application

    class Log:
        def step(self, *a, **k):
            pass

        def alert(self, *a, **k):
            pass

    book = _book({"First Name": "Jane", "Email": "me@example.com"})
    ctx = Context(book=book, log=Log(), settings=book.settings(), run_id="t", submit_allowed=False,
                  screenshot_dir=tmp_path)
    page = browser.new_page()
    page.route("https://careers.example/job/9", lambda r: r.fulfill(content_type="text/html", body="""
      <h1>Application Engineer</h1><div>Join our Talent Network
      <label>First name*<input name=f required></label><label>Email*<input name=e type=email required></label>
      <button onclick="return false">Continue to application</button></div>"""))
    job = Job(url="https://careers.example/job/9", company="Acme", role="SWE", job_id="X-9")
    out = fill_application(page, job, ctx)
    assert out.status == "MANUAL" and "did not open the next page" in out.detail
    page.close()


# ------------------------------------------------------------------ LinkedIn: last 48 hours only
from autoapply import linkedin as L          # noqa: E402


def test_card_age_and_48_hour_limit(browser):
    card = ('<div role="button" componentkey="job-card-component-ref-{id}"><p>Engineer</p><p>Acme</p>'
            '<p>Bengaluru</p><p>{age}</p></div>')
    html = "".join(card.format(id=i, age=a) for i, a in
                   [("4000000001", "Posted 5 hours ago"), ("4000000002", "1 day ago"),
                    ("4000000003", "Posted 2 days ago"), ("4000000004", "Reposted 1 week ago"), ("4000000005", "")])
    page = browser.new_page()
    page.set_content(f"<div>{html}</div>")
    li = L.LinkedIn.__new__(L.LinkedIn)
    li.log, li.card_age, li.max_age_h = SimpleNamespace(step=lambda *a, **k: None), {}, 48
    ids = li._ids_on_page(page)
    page.close()
    assert len(ids) == 5
    assert [li.too_old(i) for i in ids] == [False, False, True, True, False]   # no age shown -> kept


def test_search_urls_get_linkedins_own_48_hour_filter():
    li = L.LinkedIn.__new__(L.LinkedIn)
    li.max_age_h = 48
    assert li.with_age_filter("https://www.linkedin.com/jobs/search/?keywords=java&f_TPR=r604800").endswith(
        "keywords=java&f_TPR=r172800")
    li.max_age_h = 0
    assert li.with_age_filter("https://x/?a=1") == "https://x/?a=1"


def test_new_settings_defaults():
    book = Book(MemoryStore())
    book.setup()
    s = book.settings()
    assert (s.max_linkedin_jobs, s.max_submissions, s.linkedin_max_age_h) == (25, 100, 48)
    rows = book.store.rows("Settings")
    i = next(k for k, r in enumerate(rows) if r["Setting"] == "Max LinkedIn job age (hours)")
    book.store.update("Settings", i + 2, {"Value": ""})
    assert book.settings().linkedin_max_age_h == 0          # cleared cell = no age limit


def test_scoring_view_lists_each_job(tmp_path):
    from autoapply.careerops import CareerOps

    (tmp_path / "batch").mkdir()
    (tmp_path / "reports").mkdir()
    (tmp_path / "batch" / "batch-input.tsv").write_text(
        "id\turl\tsource\tnotes\n1\thttps://jobs.lever.co/a/1\tx\tAcme - SWE\n2\thttps://boards.greenhouse.io/b/2\tx\t\n")
    state = tmp_path / "batch" / "batch-state.tsv"
    state.write_text("id\turl\tstatus\tstarted\tfinished\treport\tscore\terror\n")

    class Log:
        events = []

        def step(self, m, **k):
            pass

        def emit(self, kind, **d):
            self.events.append((kind, d))

    co = CareerOps(tmp_path, Log())
    tick = co._batch_progress()
    state.write_text("id\turl\tstatus\tstarted\tfinished\treport\tscore\terror\n"
                     "1\thttps://jobs.lever.co/a/1\tcompleted\t-\t-\t003\t4.3\t-\n"
                     "2\thttps://boards.greenhouse.io/b/2\tprocessing\t-\t-\t-\t-\t-\n")
    tick()
    tick()                                              # unchanged: sent once
    assert len(Log.events) == 1
    kind, d = Log.events[0]
    assert kind == "scoring" and d["done"] == 1 and d["total"] == 2
    assert [(j["name"], j["status"], j["score"]) for j in d["jobs"]] == [
        ("Acme - SWE", "scored", "4.3"), ("boards.greenhouse.io", "scoring", "")]


def test_models_cheaper_where_it_does_not_matter(tmp_path):
    from autoapply.careerops import CareerOps
    (tmp_path / "config").mkdir()
    co = CareerOps(tmp_path, SimpleNamespace(step=lambda *a, **k: None))
    assert co.worker_model() == "claude-sonnet-5-5"                     # no profile: standard tier
    (tmp_path / "config" / "profile.yml").write_text("name: x\nspend_tier: economy\n")
    assert co.worker_model() == "claude-haiku-5-5"
    book = Book(MemoryStore())
    book.setup()
    s = book.settings()
    assert (s.ai_model, s.ai_match_model) == ("claude-sonnet-5-5", "claude-haiku-5-5")

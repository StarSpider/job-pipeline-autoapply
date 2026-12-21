"""Stage 1 tests: sheet layout, Q/A, duplicate check, run log, redaction, Google Doc writer."""

import json

import pytest

from autoapply import config
from autoapply.jobid import job_id_from, normalize_url
from autoapply.logs.gdoc import GoogleDocSink
from autoapply.logs.redact import Redactor
from autoapply.logs.runlog import RunLogger
from autoapply.sheet import schema as S
from autoapply.sheet.book import Book, Job
from autoapply.sheet.store import MemoryStore
from autoapply.text import match_option, question_key, split_choices


@pytest.fixture
def book():
    b = Book(MemoryStore())
    b.setup()
    return b


@pytest.fixture(autouse=True)
def temp_state(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    import autoapply.logs.gdoc as g
    monkeypatch.setattr(g, "load_state", config.load_state)
    monkeypatch.setattr(g, "save_state", config.save_state)


# ---------------------------------------------------------------- sheet layout
def test_all_eight_tabs_with_requested_application_columns(book):
    assert set(book.store.tables) == {t.name for t in S.ALL_TABS}
    cols = book.store.tables["Applications"].header
    for c in ["Job ID", "Job URL", "Applied", "Applied Date", "Outcome", "Confirmation Received",
              "ATS Score /5", "HM Score /5", "career-ops Score /5"]:
        assert c in cols


def test_setup_is_safe_to_run_twice(book):
    n_q, n_s = len(book.questions()), len(book.store.rows("Settings"))
    book.setup()
    assert len(book.questions()) == n_q and len(book.store.rows("Settings")) == n_s


def test_default_settings_match_agreed_design(book):
    s = book.settings()
    assert (s.submit, s.min_career_ops, s.min_ats, s.min_hm, s.max_submissions) == (False, 4.0, 3.9, 3.0, 100)
    assert s.linkedin_pause_s == 30 and "naukri.com" in s.never_open


# ------------------------------------------------------------------------- Q/A
def test_question_keys_ignore_case_and_marks():
    assert question_key("Current CTC (in LPA)? *") == question_key("current ctc (in lpa)")
    assert question_key("Full name ✱") == "full name"


def test_choice_matching():
    assert split_choices("Yes | Yes, I am authorized") == ["Yes", "Yes, I am authorized"]
    assert match_option("yes", ["Yes", "No"]) == "Yes"
    assert match_option("Decline", ["Male", "Decline to self identify"]) == "Decline to self identify"
    assert match_option("Maybe", ["Yes", "No"]) is None


def test_new_question_then_same_as_link(book):
    full = book.lookup("Full Name")["entry"]
    qid = book.add_question("Legal full name *", "text", [], True, "Acme - SDE")
    new = next(q for q in book.questions() if q["id"] == qid)
    assert new["status"] == "NEEDS ANSWER"
    sugg = book.store.rows("Q/A")[new["row"] - 2]["Suggested Answer"]
    assert sugg == ""                       # Full Name has no answer yet, so nothing to suggest
    book.store.update("Q/A", full["row"], {"Your Answer": "Jane Doe", "Status": "READY"})
    book.store.update("Q/A", new["row"], {"Same As ID": full["id"], "Status": "READY"})
    hit = book.lookup("Legal full name")
    assert hit["answer"] == "Jane Doe" and hit["status"] == "READY"


def test_touch_merges_options_and_flags_problems(book):
    e = book.lookup("How did you hear about us?")["entry"]
    book.touch(e, "dropdown", ["LinkedIn", "Referral"])
    e = book.lookup("How did you hear about us?")["entry"]
    assert e["options"] == "LinkedIn | Referral" and e["times_seen"] == 1
    book.touch(e, problem="Options at Acme: A | B")
    assert book.lookup("How did you hear about us?")["entry"]["status"] == "NEEDS ANSWER"


# ------------------------------------------------------------ duplicate check
def test_job_ids():
    assert job_id_from("https://boards.greenhouse.io/acme/jobs/4512345") == "GH-4512345"
    assert job_id_from("https://acme.com/careers?gh_jid=777") == "GH-777"
    assert job_id_from("https://acme.wd3.myworkdayjobs.com/en-US/ext/job/Bengaluru/SDE_R-12345") == "WD-R-12345"
    assert job_id_from("https://www.linkedin.com/jobs/view/3999888777/") == "LI-3999888777"
    assert job_id_from("https://x.com/job/1", "Requisition ID: JR-20931 Location: Bengaluru") == "JR-20931"
    assert job_id_from("https://unknown.example/careers/backend").startswith("X-")


def test_normalize_url_drops_tracking_and_apply_suffix():
    a = normalize_url("https://jobs.lever.co/acme/1234/apply?utm_source=linkedin")
    assert a == normalize_url("https://jobs.lever.co/acme/1234")


def test_duplicate_check_by_id_url_or_company_role(book):
    job = Job(url="https://jobs.lever.co/acme/abc", company="Acme", role="Backend Engineer", job_id="LV-abc")
    assert book.find_application(job) is None
    book.add_application(job, "Automatic", confirmation=True)
    assert book.find_application(Job(url="https://other/x", job_id="LV-ABC"))
    assert book.find_application(Job(url="https://jobs.lever.co/acme/abc/apply?ref=1"))
    assert book.find_application(Job(url="https://new/1", company="ACME", role="backend engineer"))
    assert book.find_application(Job(url="https://new/2", company="Acme", role="SRE")) is None


def test_manual_done_moves_to_applications_once(book):
    job = Job(url="https://acme.wd1.myworkdayjobs.com/x_R-1", company="Acme", role="SDE", job_id="WD-R-1")
    book.add_manual(job, "Phone OTP")
    row = book.store.rows("Manual Apply")[0]
    book.store.update("Manual Apply", row["_row"], {"Status": "DONE"})
    assert book.sync_manual_done() == 1 and book.sync_manual_done() == 0
    assert book.applications()[0]["Applied"] == "Manual"


def test_every_attempt_goes_to_run_log(book):
    job = Job(url="u", company="Acme", job_id="J1")
    book.log_attempt("run1", job, "fill page 1", True)
    book.log_attempt("run1", job, "submit", False, "No confirmation")
    rows = book.store.rows("Run Log")
    assert [r["Result"] for r in rows] == ["Success", "Failure"] and rows[1]["Reason"] == "No confirmation"


def test_untrusted_formula_text_is_stored_as_text(book):
    book.record_job(Job(url="u1", company="=IMPORTDATA(\"http://evil\")", job_id="J9"), "SKIPPED", "x")
    assert book.store.rows("Jobs")[0]["Company"].startswith("=")   # RAW write; Google never evaluates it


# ------------------------------------------------------------------ run log
class FakeSink:
    def __init__(self, fail_after=None):
        self.got, self.fail_after = [], fail_after

    def append(self, month, lines):
        if self.fail_after is not None and len(self.got) >= self.fail_after:
            raise ConnectionError("offline")
        self.got.extend(lines)


def test_run_log_masks_secrets_and_keeps_order(tmp_path):
    r = Redactor()
    r.add_secret("S3cret!pass")
    sink = FakeSink()
    log = RunLogger(tmp_path, sink, r)
    events = []
    log.listeners.append(events.append)
    log.start_run("DRY RUN")
    log.job("Acme", "SDE", "J1", "https://a")
    log.step("Typed S3cret!pass into the password box")
    log.step("Email verification code 482913 entered")
    log.step("password: hunter2")
    log.end_run()
    assert log.sync() == (len(sink.got), "")
    text = "\n".join(sink.got)
    assert "S3cret!pass" not in text and "482913" not in text and "hunter2" not in text
    assert sink.got[0].startswith("## Run") and sink.got[1].startswith("### Acme")
    assert events[0]["kind"] == "run_start" and events[-1]["kind"] == "run_end"


def test_queued_lines_are_sent_later_in_order(tmp_path):
    log = RunLogger(tmp_path, FakeSink(fail_after=0))
    log.start_run("DRY RUN")
    log.step("one")
    sent, err = log.sync()
    assert sent == 0 and "offline" in err
    log.step("two")
    good = FakeSink()
    log.sink = good
    assert log.sync()[0] == 3
    assert [l.split("  ", 1)[-1] for l in good.got[1:]] == ["one", "two"]
    assert log.sync()[0] == 0                            # nothing sent twice


# ------------------------------------------------------------ Google Doc writer
class FakeDocs:
    """Mimics the Docs API enough to check headings land on the right lines."""

    def __init__(self):
        self.text = "\n"
        self.styles = []
        self.created = []

    def documents(self):
        return self

    def create(self, body):
        self.created.append(body["title"])
        return _Exec({"documentId": f"doc{len(self.created)}"})

    def get(self, documentId, fields):
        return _Exec({"body": {"content": [{"endIndex": 1}, {"endIndex": len(self.text) + 1}]}})

    def batchUpdate(self, documentId, body):
        for r in body["requests"]:
            if "insertText" in r:
                i = r["insertText"]["location"]["index"] - 1
                self.text = self.text[:i] + r["insertText"]["text"] + self.text[i:]
            else:
                rg = r["updateParagraphStyle"]["range"]
                self.styles.append((self.text[rg["startIndex"] - 1:rg["endIndex"] - 1].strip(),
                                    r["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"]))
        return _Exec({})


class _Exec:
    def __init__(self, v):
        self.v = v

    def execute(self):
        return self.v


def test_google_doc_headings_and_monthly_doc():
    docs = FakeDocs()
    sink = GoogleDocSink(docs)
    sink.append("2026-12", ["## Run 2026-12-14 · DRY RUN", "### Acme · SDE · J1", "09:00:01  step one"])
    sink.append("2026-12", ["09:00:02  step two"])
    assert docs.created == ["Auto-apply logs 2026-12"]
    assert ("Run 2026-12-14 · DRY RUN", "HEADING_2") in docs.styles
    assert ("Acme · SDE · J1", "HEADING_3") in docs.styles
    assert docs.text.strip().splitlines()[-1] == "09:00:02  step two"
    state = json.loads(config.STATE_FILE.read_text())
    assert state["log_docs"]["2026-12"]["chars"] > 0


def test_big_month_rolls_over_to_part_two(monkeypatch):
    import autoapply.logs.gdoc as g
    monkeypatch.setattr(g, "LOG_DOC_MAX_CHARS", 50)
    docs = FakeDocs()
    sink = GoogleDocSink(docs)
    sink.append("2026-12", ["x" * 40])
    sink.append("2026-12", ["y" * 40])
    assert docs.created == ["Auto-apply logs 2026-12", "Auto-apply logs 2026-12 (part 2)"]


def test_google_store_reads_without_ensure_tab():
    """Readers (doctor, panel) open a tab without ensure_tab having run first."""
    from autoapply.sheet.store import GoogleSheetStore

    class FakeWs:
        def get_all_values(self):
            return [["Setting", "Value"], ["Portal email", "a@b.c"]]

    class FakeSs:
        def worksheet(self, name):
            assert name == "Login"
            return FakeWs()

    store = GoogleSheetStore(FakeSs())
    rows = store.rows("Login")
    assert [{k: v for k, v in r.items() if k != "_row"} for r in rows] == [
        {"Setting": "Portal email", "Value": "a@b.c"}]

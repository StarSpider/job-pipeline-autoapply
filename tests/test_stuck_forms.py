"""Failure snapshots, learning from what you type, and Claude pointing at fields the filler could not reach."""

import json
import os

os.environ["AUTOAPPLY_FAKE_AI"] = "1"

from autoapply.forms import learn, rescue, snapshot                # noqa: E402
from autoapply.forms.engine import Context                       # noqa: E402
from autoapply.forms.page import Field, PlanItem                    # noqa: E402
from autoapply.logs.runlog import RunLogger                         # noqa: E402
from autoapply.sheet.book import Book, Job                          # noqa: E402
from autoapply.sheet.store import MemoryStore                       # noqa: E402


def _book():
    b = Book(MemoryStore())
    b.setup()
    return b


def test_next_button_never_submit():
    assert rescue.next_text_ok("Continue") and rescue.next_text_ok("Save and Continue") and rescue.next_text_ok("Next")
    for bad in ("Submit application", "Apply now", "Review and submit", "Back", "Sign in to continue", "Withdraw"):
        assert not rescue.next_text_ok(bad), bad


def test_rescue_points_at_a_button_and_a_field(tmp_path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.set_content('<button>Back</button><button>Submit application</button><button>Continue</button>')
        btn = rescue.find_next_button(pg, "m")
        assert btn is not None and btn.inner_text() == "Continue"
        pg.set_content('<button>Submit application</button><button>Back</button>')
        assert rescue.find_next_button(pg, "m") is None          # nothing safe to press: stays Manual
        pg.set_content('<div>Current city <input name="c1"></div>')
        item = PlanItem(Field(uid="gone", label="Current city", type="text"), value="Bengaluru")
        assert rescue.fill_via_rescue(pg, "m", item) is True
        assert pg.input_value('input[name="c1"]') == "Bengaluru"
        pg.set_content('<div>Current city <input name="c1" value="Pune"></div>')
        assert rescue.fill_via_rescue(pg, "m", item) is False     # never types over what is there
        b.close()


def test_failure_snapshot_is_saved_for_a_form_that_cannot_be_found(tmp_path):
    from playwright.sync_api import sync_playwright
    book = _book()
    log = RunLogger(tmp_path / "logs")
    log.start_run("x")
    ctx = Context(book=book, log=log, settings=book.settings(), run_id=log.run_id, submit_allowed=False,
                  screenshot_dir=tmp_path / "screenshots")
    job = Job(url="about:blank", company="Acme", role="Dev", job_id="A1", site="x")
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.set_content('<h1>No form here</h1><input type="password" value="hunter2"><input value="Jane Doe">')
        path = snapshot.save(pg, tmp_path / "failures", job, "MANUAL", "No application form found on the page", ctx.trace)
        b.close()
    assert path
    data = json.loads(open(path).read())
    assert data["company"] == "Acme" and data["outcome"] == "MANUAL" and "No form here" in data["page"]["text"]
    html = open(path.replace(".json", ".html")).read()
    assert "hunter2" not in html and "Jane Doe" not in html
    assert snapshot.worth_saving("MANUAL", "No application form found on the page")
    assert not snapshot.worth_saving("MANUAL", "CAPTCHA not solved within 5 min")
    assert not snapshot.worth_saving("APPLIED", "")


def test_learning_from_what_you_type():
    book = _book()
    book.add_answered("Current city", "text", [], "Bengaluru", "t", note="n")
    f = lambda label, val, t="text": Field(uid=label, label=label, type=t, value=val)
    res = learn.record_page(book, [
        f("Current city", "Bengaluru"),                 # same: nothing to do
        f("Preferred work location", "Pune"),          # new: learned
        f("Do you have a disability?", "No"),          # sensitive: never recorded
        f("Password", "x"), f("Middle name", ""),      # skipped
    ], "learn 2026-12-17")
    assert res["same"] == 1 and [n[1] for n in res["new"]] == ["Preferred work location"]
    dis = next((q for q in book.questions() if "disab" in q["question"].lower()), None)
    assert dis is None or dis["answer"] != "No"                  # never taken from what you typed
    hit = book.lookup("Preferred work location")
    assert hit["status"] == "READY" and hit["answer"] == "Pune"
    res = learn.record_page(book, [f("Current city", "Mumbai")], "learn 2026-12-17")
    assert len(res["differs"]) == 1
    q = next(x for x in book.questions() if x["question"] == "Current city")
    row = next(r for r in book.store.rows("Q/A") if r["_row"] == q["row"])
    assert q["answer"] == "Bengaluru" and "Mumbai" in row["Suggested Answer"]   # suggested, never overwritten

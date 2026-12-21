"""Workday: Autofill with Resume, then My Experience corrected from the master resume."""

import os

import pytest

os.environ["AUTOAPPLY_FAKE_AI"] = "1"

from pathlib import Path                                         # noqa: E402

from autoapply.forms.engine import Context                       # noqa: E402
from autoapply.logs.runlog import RunLogger                      # noqa: E402
from autoapply.pipeline import process_job                       # noqa: E402
from autoapply.sheet.book import Book, Job                       # noqa: E402
from autoapply.sheet.store import MemoryStore                    # noqa: E402
from tests import mock_portals                                   # noqa: E402

TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "Resume_Template.tex"


def test_workday_experience_corrected_from_resume(tmp_path):
    from playwright.sync_api import sync_playwright
    srv, base = mock_portals.start()
    book = Book(MemoryStore())
    book.setup()
    pdf = tmp_path / "NovaBank.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    job = Job(url=base + "/wdexp/nova", company="Nova Bank", role="Backend Engineer", job_id="WD-9",
              resume_file=str(pdf))
    with sync_playwright() as p:
        b = p.chromium.launch()
        for submit in (False, True):
            log = RunLogger(tmp_path / "logs")
            log.start_run("x")
            ctx = Context(book=book, log=log, settings=book.settings(), run_id=log.run_id, submit_allowed=submit,
                          screenshot_dir=tmp_path / "s", template=TEMPLATE, workday_rules=True)
            out = process_job(b.new_context(), job if submit is False else Job(**{**job.__dict__, "job_id": "WD-9b",
                              "role": "Backend Engineer II", "url": base + "/wdexp/nova2"}), ctx)
            assert out.status == ("APPLIED" if submit else "READY"), out.detail
        b.close()
    srv.shutdown()
    body = next(s["body"] for s in mock_portals.SUBMISSIONS if s["path"].startswith("/wdexp"))
    for v in ["Acme Bank", "Software Engineer, Backend", "01/2023", "Bengaluru, India",
              "Globex Analytics", "05/2022", "10/2022", "Example Institute of Technology", "M.Tech",
              "Computer Software Engineering", '"current1"\r\n\r\non', "Team Leadership: Led a team of four engineers"]:
        assert v in body, v
    log = "\n".join(f.read_text() for f in (tmp_path / "logs").glob("*.log"))
    assert 'corrected: Work Experience 1 "Company *": "Acme Bank Grp" -> "Acme Bank"' in log
    assert "Autofill with Resume using NovaBank.pdf" in log
    assert not any(q["question"].startswith("Job Title") for q in book.questions())   # resume, not Q/A

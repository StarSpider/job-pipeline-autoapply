"""Stage 6 tests: control panel API with a simulated run (no Google, no browser for the run)."""

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from autoapply import config
from autoapply.logs.runlog import RunLogger
from autoapply.panel import server as S
from autoapply.sheet.book import Book, Job
from autoapply.sheet.store import MemoryStore


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(S, "load_state", config.load_state)
    monkeypatch.setattr(S, "save_state", config.save_state)
    monkeypatch.setattr(S, "LOCAL_LOG_DIR", tmp_path / "logs")
    S.set_pin("2468")
    book = Book(MemoryStore())
    book.setup()
    book.record_job(Job(url="https://x/1", company="Acme", role="SDE", job_id="J1", site="greenhouse"), "FAILED", "boom")
    book.add_application(Job(url="https://x/2", company="Bolt", role="SRE", job_id="J2"), "Automatic", True)
    gate = threading.Event()

    def factory():
        return book, RunLogger(tmp_path / "logs"), None

    def fake_run(book, log, gmail, dry_run, stop, cont):
        log.start_run("DRY RUN" if dry_run else "SUBMIT")
        log.job("Zeta", "ML Engineer", "Z1", "https://zeta/jobs/1")
        log.step("Gate 1 passed: career-ops 4.4", stage="Score")
        log.step("Scores: ATS 4.1, HM 3.6. Red flags: none", stage="Score")
        log.step("Opening https://boards.greenhouse.io/zeta/jobs/1", stage="Log in")
        log.step("Page 2: 9 fields found", stage="Fill")
        log.alert("captcha", "CAPTCHA at Zeta: solve it, then press Continue")
        gate.set()
        for _ in range(100):
            if cont.is_set() or stop.is_set():
                break
            time.sleep(0.05)
        log.alert("", "CAPTCHA cleared, carrying on")
        log.step("Result: READY TO SUBMIT (dry run): Dry run: all 2 page(s) filled and checked; not submitted",
                 stage="Submit", ok=True)
        log.count("ready (dry run)")
        log.end_run()
        return {"stopped": ""}

    a = S.create_app(factory, fake_run)
    a.state.gate = gate
    return a


def login(c, pin="2468"):
    return c.post("/api/login", json={"pin": pin})


def test_pin_required_and_lockout(app):
    c = TestClient(app)
    assert c.get("/api/status").status_code == 401
    for _ in range(5):
        assert login(c, "0000").status_code == 401
    assert login(c).status_code == 429                         # locked for 5 minutes after 5 wrong PINs


def test_live_run_captcha_continue_and_history(app):
    c = TestClient(app)
    assert login(c).status_code == 200
    assert c.post("/api/start", json={"dry_run": True}).json()["ok"]
    assert app.state.gate.wait(5)
    st = c.get("/api/status").json()
    assert st["running"] and st["step"] == "Fill" and st["alert"]["kind"] == "captcha"
    assert st["job"]["company"] == "Zeta" and st["job"]["ats"] == 4.1 and st["job"]["page"] == "2"
    assert c.post("/api/start", json={}).status_code == 409    # one run at a time
    c.post("/api/continue")
    for _ in range(100):
        if not c.get("/api/status").json()["running"]:
            break
        time.sleep(0.05)
    st = c.get("/api/status").json()
    assert not st["running"] and st["alert"] is None and st["counts"].get("ready (dry run)") == 1
    texts = [e["text"] for e in c.get("/api/log").json()]
    assert any("CAPTCHA at Zeta" in t for t in texts) and any("Run summary" in t for t in texts)
    h = c.get("/api/history").json()
    assert h["runs"][0]["mode"] == "DRY RUN" and "ready (dry run) 1" in h["runs"][0]["summary"]
    assert h["applications"][0]["company"] == "Bolt"


def test_retry_and_today(app):
    c = TestClient(app)
    login(c)
    t = c.get("/api/today").json()
    assert t["by_status"]["FAILED"] == 1 and t["max_submissions"] == 100 and t["recent"][0]["company"] == "Acme"
    assert c.post("/api/retry", json={"job_id": "J1"}).json()["marked"] == 1
    assert c.get("/api/today").json()["by_status"].get("RETRY") == 1


def test_events_stream(app):
    c = TestClient(app)
    login(c)
    app.state.live.on_event({"kind": "step", "text": "hello", "time": "t"})
    with c.stream("GET", "/api/events?limit=1") as r:
        for line in r.iter_lines():
            if line.startswith("data:"):
                assert json.loads(line[5:])["text"] == "hello"
                break

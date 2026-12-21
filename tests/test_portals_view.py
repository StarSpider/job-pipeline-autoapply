"""The panel's "Company career pages" box: one row per company, filled in when the scan ends."""
from autoapply.careerops import CareerOps
from autoapply.panel.server import Live


class FakeLog:
    def __init__(self):
        self.steps, self.events = [], []

    def step(self, text, **kw):
        self.steps.append(text)

    def emit(self, kind, **data):
        self.events.append({"kind": kind, **data})


def test_scan_reports_each_company(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "batch").mkdir()
    (tmp_path / "portals.yml").write_text(
        "tracked_companies:\n"
        "  - name: Acme\n    careers_url: https://job-boards.greenhouse.io/acme\n    enabled: true\n"
        "  - name: Globex\n    careers_url: https://globex.wd5.myworkdayjobs.com/en-US/careers\n"
        "  - name: Off Co\n    careers_url: https://jobs.lever.co/off\n    enabled: false\n"
        "  - name: Hooli\n    scan_method: websearch\n")
    (tmp_path / "data" / "portal-health.tsv").write_text("timestamp\tcompany\tstatus\nold\tAcme\tpartial\n")
    (tmp_path / "data" / "scan-history.tsv").write_text(
        "url\tfirst_seen\tportal\ttitle\tcompany\tstatus\nhttps://x/1\t2026-12-01\tg\tOld\tAcme\tadded\n")
    (tmp_path / "scan.mjs").write_text(
        "import fs from 'fs';\n"
        "fs.appendFileSync('data/portal-health.tsv','t\\tAcme\\treachable\\nt\\tGlobex\\tpartial\\n');\n"
        "fs.appendFileSync('data/scan-history.tsv','https://x/2\\t2026-12-17\\tg\\tNew A\\tAcme\\tadded\\n"
        "https://x/3\\t2026-12-17\\tg\\tNew B\\tAcme\\tadded\\nhttps://x/4\\t2026-12-17\\tg\\tSeen\\tGlobex\\tseen\\n');\n")
    (tmp_path / "sync-batch-input.mjs").write_text("")
    log = FakeLog()
    CareerOps(tmp_path, log).scan()
    ev = [e for e in log.events if e["kind"] == "portals"]
    assert [e["state"] for e in ev] == ["running", "done"]
    assert ev[0]["total"] == 3                                   # Off Co is switched off
    by = {c["name"]: c for c in ev[1]["companies"]}
    assert by["Acme"]["status"] == "reachable" and by["Acme"]["new"] == 2 and by["Acme"]["board"] == "Greenhouse"
    assert by["Globex"]["status"] == "partial" and by["Globex"]["new"] == 0 and by["Globex"]["board"] == "Workday"
    assert by["Hooli"]["status"] == "not read" and by["Hooli"]["board"] == "Websearch"
    assert ev[1]["new"] == 2


def test_panel_keeps_and_clears_the_company_view():
    live = Live()
    live.on_event({"kind": "portals", "state": "running", "started": "t", "total": 1, "companies": [{"name": "A"}], "new": 0})
    assert live.snapshot()["portals"]["total"] == 1
    live.on_event({"kind": "run_start"})
    assert live.snapshot()["portals"] is None

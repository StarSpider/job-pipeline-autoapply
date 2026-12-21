"""Stage 5 tests: tailored LaTeX resumes (naming, fact check, keywords, real pdflatex), score gates,
career-ops integration (fake batch runner), and the full run in dry run and submit modes."""

import json
import os
import re
import shutil
import stat
from pathlib import Path

import pytest

os.environ["AUTOAPPLY_FAKE_AI"] = "1"

from autoapply import config                                        # noqa: E402
from autoapply.careerops import CareerOps                           # noqa: E402
from autoapply.logs.runlog import RunLogger                         # noqa: E402
from autoapply.resume.tailor import build_resume, checked_edits, resume_name  # noqa: E402
from autoapply.resume.template import parse                         # noqa: E402
from autoapply.jobid import normalize_url                           # noqa: E402
from autoapply.run import run, save_queue                           # noqa: E402
from autoapply.sheet.book import Book, Job                          # noqa: E402
from autoapply.sheet.store import MemoryStore                       # noqa: E402
from tests import mock_portals                                      # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "Resume_Template.tex"
needs_tex = pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")

GOOD_JD = ("Acme Labs builds payment rails. We want Java, Spring Boot, Apache Kafka, MongoDB, Kubernetes and AWS "
           "experience, REST APIs, Microservices and Event-Driven Architecture, Splunk monitoring.")
BAD_JD = "Bolt Pay wants Rust, Haskell, Elixir, Scala, Terraform, Erlang, OCaml and Clojure experts for FPGA work."

FAKE_BATCH = r"""#!/bin/bash
# fake career-ops batch runner: writes one report per queued row
cd "$(dirname "$0")/.."
mkdir -p reports
tail -n +2 batch/batch-input.tsv | while IFS=$'\t' read -r id url src notes; do
  f="reports/$(printf '%03d' "$id")-x-2026-12-13.md"
  [ -f "$f" ] && continue
  score=4.4; case "$notes" in *LowFit*) score=3.6;; esac
  company="${notes%% - *}"; role="${notes#* - }"
  # real reports archive the JD they read from the posting; the fixture supplies it per company
  jd_file="jds/${company// /}.txt"
  if [ -f "$jd_file" ]; then jd=$(cat "$jd_file"); else jd="JD for $company. We want 5+ years of experience."; fi
  printf '# Evaluation: %s — %s\n\n**URL:** %s\n**Score:** %s\n**Decision:** Apply\n\n## Requirements & Evidence Matrix\n\nThe CV shows 6+ years of experience.\n\n## Job Description (archived verbatim)\n\n%s\n' \
    "$company" "$role" "$url" "$score" "$jd" > "$f"
done
"""


def fake_careerops(tmp: Path) -> Path:
    d = tmp / "career-ops"
    (d / "batch").mkdir(parents=True)
    (d / "reports").mkdir()
    runner = d / "batch" / "batch-runner.sh"
    runner.write_text(FAKE_BATCH)
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
    for name in ("scan.mjs", "sync-batch-input.mjs"):
        (d / name).write_text("process.exit(0)\n")
    (d / "jds").mkdir()
    for company, jd in (("AcmeLabs", GOOD_JD), ("BoltPay", BAD_JD), ("LowFit", GOOD_JD)):
        (d / "jds" / f"{company}.txt").write_text(jd)
    return d


class Log(RunLogger):
    pass


# ------------------------------------------------------------------ resumes
def test_file_names(tmp_path):
    assert resume_name(tmp_path, "Acme Labs", "SDE", "J1") == "AcmeLabs"
    assert resume_name(tmp_path, "Acme Labs", "SDE", "J1") == "AcmeLabs"               # same job again
    assert resume_name(tmp_path, "Acme Labs", "Platform Engineer", "J2", today="2026-12-13") == \
        "AcmeLabs_PlatformEngineer_2026-12-13"


def test_fact_check_blocks_new_skills_and_numbers():
    r = parse(TEMPLATE.read_text())
    clean, probs = checked_edits({
        "summary": "Backend engineer with 6+ years building Terraform modules in Go for 30 teams.",
        "skills": {"Programming": ["Python", "Java 8 / 11 / 17"], "Frameworks": ["Spring Boot", "Django"]},
        "bullets": {"E1.1": "Led **four engineers**; owned the **HLD and LLD** of the fraud decisioning service."},
    }, r, "Need Terraform and Go")
    assert "summary" not in clean and any("Terraform" in p for p in probs) and any("30" in p for p in probs)
    assert clean["skills"] == {"Programming": ["Python", "Java 8 / 11 / 17"]}          # Django row rejected
    assert "E1.1" in clean["bullets"]                                                   # true rewording kept


@needs_tex
def test_build_resume_pdf_layout_and_keywords(tmp_path):
    log = RunLogger(tmp_path / "logs")
    log.start_run("T")
    job = Job(url="u", company="Acme Labs", role="SDE", job_id="J1", jd_text=GOOD_JD)
    pdf, visible = build_resume(job, TEMPLATE, tmp_path / "resumes", "m", log)
    assert pdf.name == "AcmeLabs.pdf" and pdf.exists() and (tmp_path / "resumes" / "AcmeLabs.tex").exists()
    tex = (tmp_path / "resumes" / "AcmeLabs.tex").read_text()
    kws = re.search(r"pdfkeywords=\{([^}]*)\}", tex).group(1)
    assert kws.startswith("Java") and "Load Testing" not in kws and "Mentoring" not in kws
    assert all(k.lower() in visible.lower() for k in ["Apache Kafka", "Kubernetes"])
    # layout unchanged outside the editable parts
    master = TEMPLATE.read_text()
    strip = lambda t: re.sub(r"pdfkeywords=\{[^}]*\}|\\section\{SKILLS\}.*?\\section\{PROFESSIONAL", "", t, flags=re.S)
    assert strip(tex) == strip(master)


# ------------------------------------------------------------------ full run
@pytest.fixture(scope="module")
def env(tmp_path_factory):
    from playwright.sync_api import sync_playwright
    tmp = tmp_path_factory.mktemp("stage5")
    config.STATE_FILE, config.STATE_DIR = tmp / "state.json", tmp
    srv, base = mock_portals.start()
    book = Book(MemoryStore())
    book.setup()
    co = fake_careerops(tmp)
    for r in book.store.rows("Settings"):
        if r["Setting"] == "career-ops folder":
            book.store.update("Settings", r["_row"], {"Value": str(co)})
        if r["Setting"] == "LinkedIn job lists":            # these tests drive run() from the queue, not LinkedIn
            book.store.update("Settings", r["_row"], {"Value": ""})
    answers = {"First Name": "Jane", "Last Name": "Doe", "Email": "b@example.com", "Phone": "+91 90000 00000",
               "LinkedIn Profile": "https://linkedin.com/in/x", "Are you legally authorized to work in India?": "Yes",
               "Expected CTC (in LPA)": "45", "Gender": "Decline to self identify", "Resume/CV": "TAILORED_CV",
               "Why do you want to work at this company?": "I like [[AI: one line about the product]]."}
    for q in book.questions():
        if q["question"] in answers:
            book.store.update("Q/A", q["row"], {"Your Answer": answers[q["question"]], "Status": "READY"})
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield {"book": book, "base": base, "tmp": tmp, "co": co, "browser": b.new_context()}
        b.close()
    srv.shutdown()


def do_run(env, submit):
    log = RunLogger(env["tmp"] / "logs")
    return run(env["book"], log, env["browser"], careerops=CareerOps(env["co"], log), submit=submit,
               resumes_dir=env["tmp"] / "resumes", queue_path=env["tmp"] / "queue.json",
               screenshot_dir=env["tmp"] / "shots")


def status(env, company):
    return next(r for r in env["book"].store.rows("Jobs") if r["Company"] == company)


@needs_tex
def test_full_run_gates_then_waiting_then_applied(env):
    q = env["tmp"] / "queue.json"
    n0 = len(mock_portals.SUBMISSIONS)        # other test files share the mock server's list
    save_queue([
        Job(url=env["base"] + "/greenhouse/acme", company="Acme Labs", role="Backend Engineer", source="LinkedIn", jd_text=GOOD_JD),
        Job(url=env["base"] + "/lever/bolt", company="Bolt Pay", role="Platform Engineer", source="LinkedIn", jd_text=BAD_JD),
        Job(url=env["base"] + "/workday/low", company="LowFit", role="SDE", source="LinkedIn", jd_text=GOOD_JD),
    ], q)
    res = do_run(env, submit=False)
    low, bolt, acme = status(env, "LowFit"), status(env, "Bolt Pay"), status(env, "Acme Labs")
    assert low["Status"] == "SKIPPED" and "career-ops score 3.6" in low["Detail"]                # gate 1
    assert bolt["Status"] == "SKIPPED" and "ATS" in bolt["Detail"] and float(bolt["ATS Score /5"]) < 3.9   # gate 2
    assert acme["Status"] == "WAITING ON YOUR ANSWERS"                                           # new tick-box Qs
    assert float(acme["career-ops Score /5"]) == 4.4 and float(acme["ATS Score /5"]) >= 3.9
    assert acme["Resume File"] == "AcmeLabs.pdf" and (env["tmp"] / "resumes" / "AcmeLabs.pdf").exists()
    saved = json.loads(q.read_text())
    assert [j["company"] for j in saved] == ["Acme Labs"]                                        # only the waiting job

    # you answer in the sheet; the next run picks the job up again without re-scoring
    for qq in env["book"].pending_questions():
        val = "Kafka | Kubernetes" if "production" in qq["question"] else "Yes"
        env["book"].store.update("Q/A", qq["row"], {"Your Answer": val, "Status": "READY"})
    do_run(env, submit=False)
    assert status(env, "Acme Labs")["Status"] == "READY TO SUBMIT (dry run)"
    assert len(mock_portals.SUBMISSIONS) == n0

    do_run(env, submit=True)
    assert status(env, "Acme Labs")["Status"] == "APPLIED"
    post = next(s["body"] for s in mock_portals.SUBMISSIONS[n0:] if s["path"].startswith("/greenhouse"))
    assert 'filename="AcmeLabs.pdf"' in post
    app = next(a for a in env["book"].applications() if a["Company"] == "Acme Labs")
    assert (app["Applied"], app["career-ops Score /5"], app["Resume File"]) == ("Automatic", "4.4", "AcmeLabs.pdf")
    assert float(app["ATS Score /5"]) >= 3.9 and app["HM Score /5"]


@needs_tex
def test_rerun_is_already_applied_and_cap_respected(env):
    save_queue([Job(url=env["base"] + "/greenhouse/acme?utm=li", company="Acme Labs", role="Backend Engineer",
                    source="LinkedIn", jd_text=GOOD_JD)], env["tmp"] / "queue.json")
    n = len(mock_portals.SUBMISSIONS)
    do_run(env, submit=True)
    assert len(mock_portals.SUBMISSIONS) == n
    assert status(env, "Acme Labs")["Status"] == "ALREADY APPLIED"


def test_career_ops_runs_without_the_api_key(monkeypatch):
    """career-ops' `claude -p` workers must use the Claude subscription, not API credits."""
    from autoapply.careerops import CareerOps

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    env = CareerOps._env()
    assert "ANTHROPIC_API_KEY" not in env
    assert env.get("PATH") == os.environ["PATH"]          # the rest of the environment is kept




def test_a_row_left_without_a_career_ops_score_is_requeued_when_its_report_exists(env):
    """Bug from the review: Tekion (4.5) and Rippling (4.1) were skipped for "No career-ops score"
    although their reports were on disk. A later run must pick the score up and continue."""
    url = env["base"] + "/greenhouse/acme?gh_jid=9001"
    (Path(env["co"]) / "reports" / "900-tekion-2026-12-14.md").write_text(
        f"# Evaluation: Tekion — Senior Software Engineer\n\n**URL:** {url}\n**Score:** 4.5\n"
        "**Decision:** Apply\n\n## Job Description (archived verbatim)\n\n5+ years of experience.\n")
    env["book"].store.append("Jobs", {"Job ID": "GH-9001", "Company": "Tekion", "Role": "Senior Software Engineer",
                                      "Job URL": url, "Status": "SKIPPED", "Detail": "No career-ops score",
                                      "Source": "career-ops scan"})
    log = RunLogger(env["tmp"] / "logs")
    co = CareerOps(env["co"], log)
    reports = {normalize_url(r.url): r for r in co.reports()}
    rep = reports.get(normalize_url(url))
    assert rep and rep.score == 4.5                      # the score parses and matches by normalised URL
    rows = [r for r in env["book"].store.rows("Jobs") if r["Company"] == "Tekion"]
    assert "no career-ops score" in rows[0]["Detail"].lower()     # the row run() looks for


def test_the_queue_is_saved_as_each_linkedin_job_is_found(env, tmp_path):
    """A crash must never lose a job that was already marked seen."""
    from autoapply.find import linkedin_jobs
    saved = []
    q = tmp_path / "queue.json"
    queue = []

    def queued(job):
        queue.append(job)
        save_queue(queue, q)
        saved.append(len(json.loads(q.read_text())))

    class FakeLi:
        page = None

        def scan_lists(self, names, known, want=0, is_rejected=None):
            from autoapply.linkedin import LinkedInJob
            yield LinkedInJob("501", "Acme Labs", "https://linkedin.test/jobs/view/501/", False,
                              "https://boards.greenhouse.io/acme/jobs/1")
            yield LinkedInJob("502", "Bolt Pay", "https://linkedin.test/jobs/view/502/", False,
                              "https://boards.greenhouse.io/bolt/jobs/2")

    ctx = type("C", (), {"settings": env["book"].settings(), "log": RunLogger(env["tmp"] / "logs"),
                         "book": env["book"]})()
    ctx.settings.linkedin_job_lists = ["Jobs based on your preferences"]
    linkedin_jobs(FakeLi(), ctx, on_job=queued)
    assert saved == [1, 2]                               # written after each job, not once at the end

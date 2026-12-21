# job_pipeline: rules for Claude Code

Python pipeline that applies to jobs for Jane, driven by a Google Sheet.
The approved design is the "Job auto-apply pipeline: design for approval" doc; follow it.
Build happens in stages; finish, test and show each stage before starting the next.

## Stages
1. Google Sheet (9 tabs) + run logs (local file + monthly Google Doc)   <- done
2. Form filling: single and multi-page (Workday), Q/A matching, read-back checks   <- done
3. Logins (Google sign-in, portal password, account creation), Gmail codes/links, reply tracking   <- done
4. LinkedIn Jobs: own job lists first, search kept (30 s between pages, stop + Mac notification on any warning), routing   <- done
5. Tailored resumes (LaTeX from templates/Resume_Template.tex), score gates, career-ops   <- done
6. React control panel (FastAPI backend, PIN, Mac + phone on same Wi-Fi)   <- done

## Fixed rules
- Language: Python 3.11+. career-ops stays Node.js and is only called as a command.
- Gates: career-ops score >= 4.0, ATS score >= 3.9, hiring-manager score >= 3.0 (all out of 5). Below any: SKIPPED.
- Experience gate on the clean JD, before resume tailoring (autoapply/experience.py, regex, never AI):
  overall requirement 7 years or more -> REJECTED (the candidate has 6). The overall requirement is the
  highest non-preferred figure, so a skill line ("3+ years AWS") never lowers it; ranges count by their
  lower number; "preferred"/"nice to have"/"bonus"/"is a plus" don't count; no years or unclear -> keep.
- Rejected jobs (too senior, Easy Apply, no Apply button) go to the Rejected tab + data/rejected.json only,
  never to Jobs or Applications, and are never opened or scored again (checked in the duplicate check).
- Starts in DRY RUN. Never click Submit unless Settings > Mode is SUBMIT. Max 20 submissions per run.
- Dry run creates portal accounts and fills every page (Next is clicked), but never clicks the final Submit.
- Settings caps per run (0 = no limit): LinkedIn list pages, LinkedIn jobs opened (15). career-ops
  scoring has no cap. Jobs past a cap are left for the next run and stay in data/queue.json.
- LinkedIn only routes: collection stops as soon as there are enough new ids (not seen, not rejected)
  for "Max LinkedIn jobs to open per run", across all lists, and the pages read are logged.
  Every job collected is opened, never judged by title or company, and no JD text is read or stored from LinkedIn. Each queued job is written to
  data/queue.json immediately, so a crash never loses a job already marked seen.
- The JD is the career-ops report's "## Job Description (archived verbatim)" section only (the rest
  of the report quotes the CV). career-ops can't read the page -> the pipeline reads it in its own
  browser and has career-ops evaluate that JD text (same worker, `--append-system-prompt-file
  batch/batch-prompt-match.md`, liveness gate kept); still nothing -> scoring.py against the master
  resume, labelled "pipeline score" in the Jobs row. Page unreadable -> Manual Apply.
  A job career-ops finished with (closed/expired posting, dealbreaker, blacklist) is SKIPPED with
  career-ops' own reason and never re-read: only a fetch failure ("JD unavailable") takes the fallback.
- Before applying: duplicate check in Applications (Job ID, normalised URL, company + role). Found: ALREADY APPLIED.
- Never open naukri.com. LinkedIn Easy Apply: skip. Instahyre/Wellfound: use their one-click apply.
- Every form answer comes from the Q/A tab. Unknown question (even optional): add to Q/A, job waits.
  Choice fields must match an option on the form; never leave a tick box, dropdown or radio empty.
- Phone (SMS) OTP: Manual Apply. Email OTP and verification links: read from Gmail (read-only) automatically.
- Visible CAPTCHA: pause, Mac notification, wait for the user (Settings > CAPTCHA wait), never solve or bypass it.
- Record every result (success or failure) in the sheet: Jobs, Run Log, Applications.
- Log every step to the run log. Never log passwords, OTP codes or email bodies (Redactor masks them).
- Sheet writes are RAW (text from job pages must never run as a formula).
- Resumes: CompanyName.tex / CompanyName.pdf; a second role at the same company: CompanyName_Role_Date.
  Keep the template's layout exactly. Tailoring only rewords and reorders facts already in the master
  resume; never add employers, titles, dates, numbers, skills or bullet points that are not in it.
  pdfkeywords per job: only terms visible on that resume, ordered by the job description.
- Google permissions: drive.file + gmail.readonly only.

## Layout
- autoapply/sheet/   schema (tabs, columns, dropdowns, seeds), store (Google/Memory), book (all sheet operations)
- autoapply/logs/    runlog (local file first, then sync), gdoc (monthly Google Doc), redact
- autoapply/jobid.py Job IDs + URL normalisation for the duplicate check
- autoapply/experience.py  years of experience a JD requires overall (rule-based)
- autoapply/extract.py     reads a JD from the company page when career-ops could not
- autoapply/rejected.py    data/rejected.json + the Rejected tab: never opened again
- autoapply/forms/   extract.js (reads fields in the page), page.py (walls, fill, read-back, buttons),
                     plan.py (Q/A -> answers, new questions), engine.py (page-by-page fill, dry run, submit)
- autoapply/pipeline.py  one job: duplicate check -> fill -> record in Jobs / Run Log / Applications / Manual Apply
- autoapply/browser.py   Chromium (default; AUTOAPPLY_BROWSER=firefox|safari|chrome) with its own profile (~/.job_pipeline/browser-profile-<engine>)
- autoapply/ai.py        Claude fills [[AI: ...]] slots and drafts Suggested Answers (AUTOAPPLY_FAKE_AI=1 in tests)
- autoapply/sites.py     site detection, never-open list, ATS form URLs
- autoapply/auth/walls.py  WallHandler: Continue with Google -> portal password -> create account
                          (+ Gmail verification link) -> email OTP from Gmail. Max 2 tries per wall per job.
- autoapply/mail/gmail.py   read-only Gmail: search, verification_link, verification_code (bodies never logged)
- autoapply/mail/replies.py reply tracking: recruiting filter, match to Applications, label, update outcome
- autoapply/linkedin.py     LinkedIn job lists (Settings > LinkedIn job lists: Jobs home -> Show all -> every page;
                            "More jobs for you" has no Show all and is read on the Jobs page; a list redirected
                            to AI-powered search is logged and skipped) and search (kept, off when titles and
                            URLs are empty), exact-text Easy Apply vs Apply / Apply on company website
                            (new tab, same-tab href or redirect unwrapped). Company name only: no JD, no title,
                            30 s pause after every LinkedIn page load, LinkedInStop on warning/sign-out (+ Mac notification)
- autoapply/find.py         LinkedIn results -> Jobs; Easy Apply / Naukri -> SKIPPED; seen IDs in state.json
- autoapply/forms/oneclick.py Instahyre / Wellfound one-click apply (dialog questions from Q/A)
- autoapply/forms/workday.py  Autofill with Resume, then Work Experience / Education fields corrected from the template
- autoapply/resume/template.py parse/render the editable parts of the template (rest stays byte-identical)
- autoapply/resume/tailor.py  Claude edits -> fact check (no new numbers/terms) -> pdfkeywords -> pdflatex (<= 2 pages);
                              names CompanyName / CompanyName_Role_Date via resumes/index.json
- autoapply/scoring.py        ATS + hiring-manager score (/5) + red flags (offline keyword estimate in tests)
- autoapply/careerops.py      career-ops: scan.mjs, batch-input.tsv + batch-runner.sh --mode match, reports/*.md
- autoapply/panel/server.py   FastAPI: PIN login (lockout after 5 wrong), /api/status|log|events(SSE)|start|stop|continue|
                              retry|today|history; runs run() in a thread; serves panel/dist
- panel/                      React (Vite) page: src/App.jsx + styles.css; `npm run build` -> panel/dist (shipped built)
- autoapply/run.py            the full run (order and gates in its docstring); data/queue.json carries unfinished jobs
- autoapply/text.py  question keys, option matching, [[AI: ...]] slots
- tests/             pytest, offline (MemoryStore, fake Docs service)

## Setup
SETUP.md is the step-by-step setup (steps 1-15). `python -m autoapply doctor` checks each step by number.
Steps marked "You" (Google consent, sign-ins, passwords, sudo, PIN) must be done by the user; explain them, don't attempt them.

## Commands
- `python -m autoapply doctor` (setup check, step numbers match SETUP.md)
- `python -m autoapply setup | check | log-test | sync-logs` (add `--offline` to skip Google)
- `python -m autoapply fill URL --company X --role Y --resume PATH` (single form, always DRY RUN)
- `python -m autoapply browser-login` (one-time manual sign-in to Google + LinkedIn in the pipeline profile)
- `python -m autoapply check-replies` (Gmail -> Applications outcomes)
- `python -m autoapply linkedin-scan` (LinkedIn -> data/queue.json; skips recorded in Jobs)
- `python -m autoapply panel [--set-pin] [--port 8790]` (control panel; Mac + phone)
- `python -m autoapply run [--dry-run]` (everything; Settings > Mode decides submit unless --dry-run)
- `python -m pytest -q` (stage 2 tests drive a real browser against tests/mock_portals.py)

- 21 Dec 2026: Hirist/Indeed links ignored (sites.IGNORED_HOSTS); Oracle HCM and njoyn go straight to Manual (sites.MANUAL_ONLY); panel has a Review mode; LinkedIn switch in Settings.

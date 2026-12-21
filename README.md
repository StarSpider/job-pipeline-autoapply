# job_pipeline (autoapply)

A job-application assistant that runs on your own computer. It finds jobs, scores them against your resume,
builds a tailored resume PDF for each good match, fills in the application form in a real browser, and then
**waits for you to review and click Submit**. A Google Sheet is the control panel and the record of everything it does.

> **Safety first.** The pipeline starts in `DRY RUN`. In **Review mode** it fills the form and stops; it never
> clicks Submit, you do. It only submits by itself if you set `Settings > Mode = SUBMIT`. Always read what it filled in.

## What it does

1. **Finds jobs** from company career portals ([career-ops](https://github.com/career-ops-hq/career-ops) scan) and,
   optionally, LinkedIn job lists (off by default; set `LinkedIn = NO` in Settings to keep it off).
2. **Scores each job** (career-ops score, ATS match, hiring-manager view) and skips weak matches, jobs that need
   more experience than you have, and sites you never want to use.
3. **Builds a tailored resume** from your own LaTeX template (`templates/Resume_Template.tex`). It reorders and
   rewords what is true; it does not invent experience.
4. **Fills the application form**: Greenhouse, Lever, Ashby, Workday and generic forms. It reads each
   answer back to check it took, and learns your answers in the Q/A tab of the sheet.
5. **Handles logins**: Google sign-in, portal passwords, account creation, and email verification codes or links from Gmail.
   In Review mode it can also wait while you create an account yourself, then carry on.
6. **Tracks everything** in a Google Sheet (jobs, applications, rejected, Q/A, settings) and in run logs.
7. **Control panel** (web page on `localhost:8790`, PIN protected): Start, Dry run, **Review**, Submit, Stop, Continue.

Portals that need a human (Oracle HCM, njoyn, Hirist, Indeed) are marked **Manual** and left for you.

## Requirements

| Needs | Notes |
| --- | --- |
| macOS, Linux or Windows 10/11 | Developed on macOS (Apple Silicon). Windows is supported, see [Windows](#windows). Notifications work on all three. |
| Python 3.11+ | `python3 --version` |
| Node.js 18+ | For the control panel build and for career-ops |
| LaTeX (`pdflatex`) | For resume PDFs. macOS: `brew install --cask basictex` then `sudo tlmgr install lmodern enumitem titlesec xcolor colortbl hyperref`. Windows: MiKTeX (`winget install MiKTeX.MiKTeX`). Linux: `sudo apt install texlive-latex-extra lmodern` |
| A Google account | Sheet, Gmail (verification codes) and Docs (run log) through your own OAuth client |
| Anthropic API key | Resume tailoring, scoring and answer help. Billed to you. |
| Claude Code (optional) | career-ops scoring runs it in the background |

## career-ops (job scanning and scoring)

The pipeline relies on **[career-ops](https://github.com/career-ops-hq/career-ops)**, a separate MIT-licensed open-source
job-search agent. It scans company job portals, scores each posting from 1 to 5 against your CV, and runs inside an AI
command-line tool such as Claude Code. The pipeline only calls its commands (`scan.mjs`, `batch/batch-runner.sh --mode match`);
it never changes career-ops, and it is not part of this repository. Install it once, next to this project:

```bash
cd ~
npx @santifer/career-ops init          # creates ~/career-ops (needs Node.js)
# or: git clone https://github.com/career-ops-hq/career-ops.git && cd career-ops && npm install
cd ~/career-ops && claude              # first start: it asks about your CV, profile and target roles
```

Edit the company portals you care about in `~/career-ops/portals.yml`. The sheet's Settings tab has a
`career-ops folder` entry (default `~/career-ops`) if you install it elsewhere. Scoring needs the Claude Code CLI and
a Claude plan; when its usage limit is hit, jobs show as "Page couldn't be read" until the limit resets.

## Quick start

```bash
git clone https://github.com/StarSpider/job-pipeline-autoapply.git
cd job-pipeline-autoapply

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium

export ANTHROPIC_API_KEY=sk-ant-...        # put this in ~/.zshrc so it persists

cd panel && npm install && npm run build && cd ..   # control panel (once)

python -m autoapply doctor                 # lists what is done and what is missing
```

Then follow **[SETUP.md](SETUP.md)**, a step-by-step guide for macOS, Windows and Linux. The one-time steps are:

1. Create a Google OAuth client (Desktop app) and save it as `~/.job_pipeline/google_oauth_client.json`.
   Set the consent screen to **In production**, otherwise the token expires every 7 days.
2. `python -m autoapply setup` creates the Google Sheet and the log doc.
3. Fill the **Login / Q/A / Settings** tabs of the sheet (name, contact, notice period, salary, locations). Every tab, setting and starting question is listed in [docs/SHEET.md](docs/SHEET.md).
4. Replace `templates/Resume_Template.tex` with **your** resume in the same LaTeX layout (it ships with a fictional
   "Jane Doe" example).
5. `python -m autoapply browser-login` once to sign in to Google in the pipeline's browser.
6. Install career-ops in `~/career-ops` and onboard it (SETUP.md step 8).

### Windows

Open **PowerShell** (not cmd) and use these in place of the macOS lines above:

```powershell
winget install Python.Python.3.12 OpenJS.NodeJS.LTS Git.Git MiKTeX.MiKTeX
# open a NEW PowerShell window so the new tools are on PATH

git clone https://github.com/StarSpider/job-pipeline-autoapply.git
cd job-pipeline-autoapply

py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
python -m playwright install chromium

setx ANTHROPIC_API_KEY "sk-ant-..."   # then open a new PowerShell window and activate the venv again

cd panel; npm install; npm run build; cd ..
python -m autoapply doctor
```

Everything else (`python -m autoapply panel`, `run --review`, the Google sheet) is the same as on macOS.
Notes for Windows:

- **career-ops** runs its scoring through bash scripts. Install **Git for Windows** (the line above does); the pipeline
  finds its `bash.exe` automatically. If scoring misbehaves, the most reliable route is **WSL2** (Ubuntu): install
  everything inside WSL and follow the Linux steps. Browser windows then open through WSLg on Windows 11.
- File names under `~/.job_pipeline` become `C:\Users\<you>\.job_pipeline`. Set `JOB_PIPELINE_HOME` to move it.
- A leftover pipeline browser that holds the profile can be closed from Task Manager (look for "Chrome for Testing").
- Windows support was added by porting the macOS code and has had less testing: please report problems as issues.

## Everyday use

```bash
source .venv/bin/activate
python -m autoapply panel          # then open http://localhost:8790
```

In the panel pick **Dry run** (fill, never submit) or **Review** (fill, then hand the browser to you), and press **Start**.
Command line equivalents:

```bash
python -m autoapply run --review                 # full run, you click Submit
python -m autoapply run --dry-run                # full run, nothing submitted
python -m autoapply fill "<job url>" --company "Acme" --role "Backend Engineer" \
       --resume resumes/Acme.pdf --review        # test one form
python -m autoapply check-replies                # read Gmail for replies to applications
```

## Browser

The pipeline drives its **own** browser profile in `~/.job_pipeline/`, separate from your everyday browser.
The default is Playwright Chromium with the usual automation flags removed, so Google sign-in works.
Change it with `AUTOAPPLY_BROWSER=firefox|webkit|chrome` (empty means Chromium).
Only one run can use a profile at a time; if you see "profile already in use", close the other window or run
`pkill -f job_pipeline/browser-profile` (macOS/Linux) or close it in Task Manager (Windows).

## Settings you will want

Set these in the sheet's **Settings** tab: `Mode` (DRY RUN / SUBMIT), `LinkedIn` (YES/NO), `Max submissions per run`,
`Never open sites`, score gates, and your target locations. State lives in `~/.job_pipeline/` (override with
`JOB_PIPELINE_HOME`); your sheet, tokens, logs and resumes are never part of this repository.

## Project layout

```
autoapply/            pipeline package
  run.py              the full run: scan, score, resume, fill
  pipeline.py         one job end to end
  forms/              form reading and filling (generic engine, Workday)
  auth/               login, account creation, email codes
  resume/             LaTeX template parsing and tailoring
  sheet/              Google Sheet access
  panel/              FastAPI backend of the control panel
panel/                React (Vite) control panel
templates/            resume template (replace with yours)
tests/                pytest suite, with mock job portals
tools/                helper scripts
SETUP.md              step-by-step setup
CLAUDE.md             rules for Claude Code if you let it help with changes
```

## Tests

```bash
python -m pytest -q tests
```

Most tests use local mock portals and need Playwright's Chromium. `AUTOAPPLY_FAKE_AI=1` avoids real API calls
(the tests set it).

## Known limits

- Tuned for software-engineering roles in India; the experience gate and default locations assume this. Change them in Settings and in `autoapply/experience.py`.
- Oracle HCM, njoyn and iframe-based forms are manual.
- Review mode stops at the first page that needs you; fix it, click Save and Continue yourself, and re-run.
- Portals change their pages often. Expect to adjust selectors.

## Responsible use

You are responsible for what you submit and for following each site's terms of service. Review every application.
Do not use this to spam employers, to misstate your experience, or to scrape sites that forbid it. LinkedIn
automation is off by default because it can get your account restricted.

## License

MIT, see [LICENSE](LICENSE). Contributions are welcome: open an issue before a large change, and run the tests.

# job-pipeline-autoapply

**An AI-assisted job application pipeline that runs on your own computer.** It finds jobs, scores them against your
résumé, writes a tailored résumé PDF for each good match, fills in the company's application form in a real browser,
and then **stops so you can check it and click Submit yourself.**

Your Google Sheet is the control panel: your answers, settings, every job it looked at, every application, and every
reply it found in Gmail live there.

> **Status:** works end to end for Greenhouse, Lever, Ashby and Workday and many generic forms. Some portals are always
> handled by hand (see [Supported portals](#supported-portals)). Portals change their pages often, so expect to
> adjust things. Read [Responsible use](#responsible-use) first.

---

## Contents

- [How it works](#how-it-works) · [Features](#features) · [Supported portals](#supported-portals)
- [Modes: Dry run, Review, Submit](#modes-dry-run-review-submit)
- [Requirements](#requirements) · [career-ops](#career-ops-job-scanning-and-scoring) · [Quick start](#quick-start)
- [Everyday use](#everyday-use) · [Command reference](#command-reference) · [Control panel](#control-panel)
- [Configuration](#configuration) · [Security and privacy](#security-and-privacy) · [Project layout](#project-layout)
- [Documentation](#documentation) · [Tests](#tests) · [FAQ](#faq) · [Known limits](#known-limits)
- [Contributing](#contributing) · [Responsible use](#responsible-use) · [License](#license)

---

## How it works

```
 career-ops portal scan ─┐
 LinkedIn job lists ─────┼─►  job links ─►  duplicate / rejected check ─►  read the job description
 jobs you add by hand ───┘                                                          │
                                                                                    ▼
   Gate 1: career-ops score ≥ 4.0  ─►  experience check (e.g. "7+ years")  ─►  tailor your résumé (LaTeX → PDF)
                                                                                    │
                                          Gate 2/3: ATS score ≥ 3.9, hiring-manager score ≥ 3.0
                                                                                    ▼
   open the application form ─► log in / create account (Google, password, emailed code) ─► fill every page
                                                                                    │
                      read every answer back to check it took ─► unknown question? it goes to your Q/A tab
                                                                                    ▼
                                      REVIEW: the browser stays open ─► you check it and click Submit
                                                                                    ▼
                      sheet updated (Jobs, Applications, Run Log) ─► Gmail replies matched to your applications
```

1. **Find.** Jobs come from [career-ops](https://github.com/career-ops-hq/career-ops) (it scans company career portals),
   from your LinkedIn job lists (optional, off by default), or from links you give it.
2. **Filter.** Jobs you already applied to, rejected jobs, blocked sites and jobs that need more experience than you have
   are dropped before any money is spent.
3. **Score.** career-ops scores the job from 1 to 5. Your tailored résumé must then clear an ATS score and a
   hiring-manager score. Below any gate the job is skipped, and the reason is written in the sheet.
4. **Tailor.** Your master résumé (`templates/Resume_Template.tex`) is reworded and reordered for the job, and built into
   a two-page PDF. It only rewords facts already in your résumé; it does not add employers, titles, dates or numbers.
5. **Fill.** A real browser (Playwright's Chromium, own profile) opens the form. Every answer comes from your **Q/A** tab.
   After filling, each field is read back and compared with the intended answer.
6. **Ask.** A question it has not seen is added to the Q/A tab and the job waits. You answer once and it is reused.
7. **Hand over.** In Review mode the form stays open with everything filled. **You click Submit.**
8. **Record.** Every step is written to the sheet and to the run log. Replies in Gmail update each application's outcome.

## Features

- **Tailored résumé per job** from your own LaTeX template, with ATS and hiring-manager scoring.
- **Form filling across multi-page forms**, with read-back checks, dropdown and tick-box matching, and file upload.
- **One Q/A tab for every answer.** Questions are matched by meaning, so the same answer serves different wordings.
- **Account handling.** Google sign-in, one portal password, automatic account creation on supported portals, and
  verification codes or links read from Gmail (read-only). In Review mode you can create an account yourself and the
  pipeline carries on once you are signed in.
- **Review mode.** It never clicks Submit; it hands you a filled form.
- **Control panel** (a web page on your computer, PIN protected) with Start, Dry run, Review, Stop, Continue and Retry,
  live progress and history.
- **Reply tracking.** Gmail replies are matched to applications (confirmation, assessment, interview, offer, rejection).
- **Safety rails.** Score gates, a per-run cap, blocked and ignored sites, a duplicate check, CAPTCHAs never solved
  automatically, and passwords and codes masked in every log.
- **Runs on macOS, Windows and Linux.**

## Supported portals

| Portal | How it is handled |
| --- | --- |
| Greenhouse, Lever, Ashby | Filled automatically |
| Workday (`myworkdayjobs.com`) | Filled automatically, including My Information, My Experience and the question pages. Account creation and email verification are handled; you can also create the account yourself |
| Generic company forms | Filled when the fields can be read; if not, the job goes to **Manual Apply** |
| Instahyre, Wellfound | One-click apply |
| Oracle Recruiting Cloud (`*.oraclecloud.com`), njoyn | Always **Manual Apply** (they need an account and an emailed code at every step). Test one with `AUTOAPPLY_TRY_ORACLE=1` |
| LinkedIn Easy Apply, Naukri | Skipped |
| Hirist, Indeed links | Ignored (not scored, not opened) |
| Phone (SMS) codes, CAPTCHAs | Handed to you |

The list of ignored and blocked sites is a setting (`Never open sites`) plus `IGNORED_HOSTS` and `MANUAL_ONLY` in `autoapply/sites.py`.

## Modes: Dry run, Review, Submit

| Mode | What it does | Who clicks Submit |
| --- | --- | --- |
| **Dry run** (default) | Scores, builds résumés and fills every page, but stops before the final Submit | nobody |
| **Review** | Same, then holds the filled browser window open and waits | **you** |
| **Submit** (`Settings > Mode = SUBMIT`) | Clicks Submit itself after the checks pass, at most the `Max submissions per run` | the pipeline |

Start with Dry run, then Review. Move to Submit only when you trust the results.

## Requirements

| Needs | Notes |
| --- | --- |
| macOS, Linux or Windows 10/11 | Developed on macOS (Apple Silicon). Windows is supported, see [Windows](#windows). Notifications work on all three |
| Python 3.11+ | `python3 --version` |
| Node.js 18+ | For the control panel build and for career-ops |
| LaTeX (`pdflatex`) | For résumé PDFs. macOS: `brew install --cask basictex` then `sudo tlmgr install lmodern enumitem titlesec xcolor colortbl hyperref`. Windows: MiKTeX (`winget install MiKTeX.MiKTeX`). Linux: `sudo apt install texlive-latex-extra lmodern` |
| A Google account | Sheet, Gmail (verification codes) and Docs (run log), through your own OAuth client |
| Anthropic API key | Résumé tailoring, scoring and answer help. Billed to you |
| Claude Code and a Claude plan | career-ops scoring runs it in the background |
| A screen | A run opens a real browser window, so it can't run on a server without a display |

**What it costs:** the software is free. You pay for your Anthropic API usage (résumé tailoring and scoring calls) and
for the Claude plan career-ops uses. Both grow with the number of jobs you process, so use `Max submissions per run`.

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

Then follow **[SETUP.md](SETUP.md)**, a step-by-step guide for macOS, Windows and Linux (about 1 to 1.5 hours the first
time). The one-time steps are:

1. Create a Google OAuth client (Desktop app) and save it as `~/.job_pipeline/google_oauth_client.json`.
   Set the consent screen to **In production**, otherwise the token expires every 7 days.
2. `python -m autoapply setup` creates the Google Sheet and the log doc.
3. Fill the **Login / Q/A / Settings** tabs of the sheet (name, contact, notice period, salary, locations). Every tab,
   setting and starting question is listed in [docs/SHEET.md](docs/SHEET.md).
4. Replace `templates/Resume_Template.tex` with **your** résumé in the same LaTeX layout (it ships with a fictional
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

## Command reference

All commands are run as `python -m autoapply <command>` inside the activated environment.

| Command | What it does |
| --- | --- |
| `doctor` | Checks every setup step and prints the fix for anything missing |
| `setup` | Signs in to Google once and creates the sheet and the log doc |
| `check` | Lists what is still missing in the sheet (Login, Q/A, Settings) |
| `browser-login` | Opens the pipeline's browser so you can sign in to Google and LinkedIn once |
| `run` | The full run: scan, score, résumé, fill. Add `--dry-run` (never submit) or `--review` (you click Submit) |
| `fill "<url>" --company C --role R --resume file.pdf` | Fills one form. Add `--review` to keep it open for you |
| `panel` | Starts the control panel. `--set-pin` changes the PIN, `--port N` changes the port |
| `linkedin-scan` | Reads your LinkedIn job lists and lists jobs with an external Apply link |
| `check-replies` | Reads Gmail for replies to your applications |
| `learn "<url>"` | Opens a form, lets you fill it by hand, and saves what you typed to the Q/A tab |
| `log-test` / `sync-logs` | Tests the Google log doc / pushes local logs to it |

Useful options: `--headless` hides the browser, `--offline` runs without Google (in-memory sheet, local log only).

## Control panel

`python -m autoapply panel` serves a web page at **http://localhost:8790** (PIN on first start). It shows the current
step, the current job with its scores, today's counts and the live log, plus **History** for every application and past
run. Buttons: **Start**, **Dry run**, **Review**, **Stop** (finishes the current step), **Continue** (after you solve a
CAPTCHA, create an account or finish a Review), **Retry failed** and **Retry** per job. Five wrong PINs lock it for
5 minutes. It also shows runs started from the terminal. To open it from your phone, use `http://<computer address>:8790`
on the same Wi-Fi.

## Configuration

| Where | What |
| --- | --- |
| **Google Sheet > Settings** | Mode, score gates, limits, LinkedIn options, blocked sites, career-ops folder, AI model. Every row is explained in [docs/SHEET.md](docs/SHEET.md) |
| **Google Sheet > Q/A** | Your answers to application questions |
| **Google Sheet > Login** | Your Gmail ID, portal email and one portal password |
| `templates/Resume_Template.tex` | Your master résumé |

Environment variables:

| Variable | Meaning |
| --- | --- |
| `ANTHROPIC_API_KEY` | Your Anthropic API key (required for tailoring and scoring) |
| `AUTOAPPLY_BROWSER` | `chromium` (default, also used when empty), `firefox`, `webkit`/`safari`, or `chrome`. Each has its own profile |
| `JOB_PIPELINE_HOME` | Where the private state lives (default `~/.job_pipeline`) |
| `AUTOAPPLY_TRY_ORACLE` | Set to `1` to let the pipeline try Oracle Recruiting Cloud instead of handing it to you |
| `AUTOAPPLY_FAKE_AI` | Set by the tests so they make no real API calls |

### Browser

The pipeline drives its **own** browser profile in `~/.job_pipeline/`, separate from your everyday browser. The default
is Playwright Chromium with the usual automation flags removed, so Google sign-in works. Only one run can use a profile at
a time. If you see "profile already in use", close the other window or run `pkill -f job_pipeline/browser-profile`
(macOS/Linux) or close "Chrome for Testing" in Task Manager (Windows).

## Security and privacy

- **Everything runs on your computer.** There is no server of ours. Your résumé text and the job descriptions are sent to
  the Anthropic API to tailor and score; Google receives only the sheet and doc the pipeline creates.
- **Google permissions are minimal:** files the pipeline itself creates in your Drive, and **read-only** Gmail. It cannot
  send, delete or change mail.
- **Secrets stay out of the project.** The Google token, OAuth client file, panel PIN and browser profile live in
  `~/.job_pipeline/`. `.gitignore` also keeps `data/`, `resumes/`, `logs/`, screenshots and tokens out of git.
- **Passwords and codes are masked** (`****`) in the run log. Your portal password sits in your private Google Sheet:
  keep the sheet private and use a password that is not your Gmail password.
- **Never commit** `~/.job_pipeline/`, your tailored résumés or your screenshots. Never paste your API key into a chat or an issue.
- The panel listens on your computer. Its PIN stops other people on your Wi-Fi; do not expose the port to the internet.

## Project layout

```
autoapply/            the pipeline package
  run.py              the full run: scan, score, résumé, fill
  pipeline.py         one job end to end
  forms/              form reading and filling (generic engine, Workday)
  auth/               login, account creation, emailed codes
  resume/             LaTeX template parsing and tailoring
  sheet/              Google Sheet access and its layout
  logs/               local run log and the monthly Google Doc
  mail/               Gmail reading and reply matching
  panel/              FastAPI backend of the control panel
panel/                React (Vite) control panel
templates/            résumé template (replace with yours)
docs/                 SHEET.md: every tab, setting and question
tests/                pytest suite with mock job portals
tools/                helper scripts
SETUP.md              step-by-step setup
CLAUDE.md             rules for Claude Code if you let it help with changes
```

## Documentation

- **[SETUP.md](SETUP.md)**: step-by-step setup for macOS, Windows and Linux, with a check after every step.
- **[docs/SHEET.md](docs/SHEET.md)**: every Google Sheet tab, every setting, and all starting questions.
- **[CLAUDE.md](CLAUDE.md)**: the rules the code follows (gates, never submit in review, what is logged).

## Tests

```bash
python -m pytest -q tests
```
About 180 tests, around 10 minutes. They use local mock portals and need Playwright's Chromium. `AUTOAPPLY_FAKE_AI=1`
is set by the tests, so they make no API calls.

## FAQ

**Will it apply to jobs without asking me?** Not unless you set `Mode = SUBMIT` and start a run without Review. In
Dry run and Review modes it never clicks Submit.

**Does it lie on my application?** It must not. Tailoring only rewords and reorders what is in your own résumé, and
every form answer comes from your Q/A tab. Read every application before you submit it.

**Why does it stop and ask me questions?** A question it has never seen is added to the Q/A tab. Answer it once, set
`READY`, and run again; it is reused for every later job.

**A portal asks me to create an account.** In Review mode create it yourself in the browser window; the pipeline waits
(up to 30 minutes), sees you are signed in, and continues.

**Jobs show "Page couldn't be read".** Often your Claude usage limit is used up and the message shows when it resets.
Stop the run and start it again after the reset.

**Google says "This browser or app may not be secure".** Skip the Google sign-in in `browser-login`. Portals then use the
Login-tab email and password, and Gmail is read through the API token.

**Can it run on a schedule?** Not yet. Start runs from the panel or the command line.

**Can I use it outside India or for non-engineering jobs?** Yes with changes: the experience check, default locations and
sample answers assume a software role in India. Edit them in Settings and `autoapply/experience.py`.

## Known limits

- Oracle HCM, njoyn and iframe-based forms are handled by hand.
- Review mode stops at the first page that needs you; fix it, click Save and Continue yourself, and run it again.
- Portals change their pages often. Expect to adjust selectors, and please report forms that break.
- The Windows port has had less testing than macOS.

## Contributing

Contributions are welcome. Open an issue before a large change, keep the safety rules (never submit in Review mode,
never log secrets, never invent résumé content), add a test for what you fix, and run `python -m pytest -q tests`.
Do not include real names, addresses, résumés or screenshots in issues or pull requests.

## Responsible use

You are responsible for what you submit and for following each site's terms of service. Review every application.
Do not use this to spam employers, to misstate your experience, or to scrape sites that forbid it. LinkedIn automation is
off by default because it can get your account restricted. The software is provided as is, without warranty.

## License

MIT, see [LICENSE](LICENSE).

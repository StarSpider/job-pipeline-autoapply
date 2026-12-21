# Setup: from a fresh Mac to your first dry run

> **Windows or Linux?** The steps below are written for a Mac. For Windows use the PowerShell lines in the
> [README](README.md#windows) for steps 2 to 5 and 13, and `python -m autoapply doctor` prints the right install
> command for your system at each step. The Google, sheet, sign-in and career-ops steps are the same everywhere.

Follow the steps in order. Each step says **who does it**:

- **Claude Code** can run it for you when you ask (it shows each command and asks before running it).
- **You** must do it yourself: sign-ins, approvals in a browser, passwords, and anything that needs `sudo`.

At any point, run this to see which steps are done and what is missing (step numbers match this file):

```bash
python -m autoapply doctor
```

Plan about 1.5 hours for the first setup. Nothing is ever submitted to a job site until step 14.

---

## What you need before starting

| Item | Why |
| --- | --- |
| This Mac, with `job_pipeline` on the Desktop | Everything runs here |
| A Claude subscription (Pro or Max) | Claude Code, and career-ops scoring (it runs Claude Code in the background) |
| An Anthropic API key (console.anthropic.com), with billing set up | Resume tailoring, ATS/HM scores, [[AI: ...]] answer parts, email labels. Billed separately from your subscription |
| The Gmail ID you will apply with | Google sign-in on portals, verification emails, reply tracking |
| Your LinkedIn login | The LinkedIn job search |

---

## Step 1. Install Claude Code and open the project (You)

1. Open **Terminal** (Spotlight: Cmd+Space, type Terminal).
2. If you don't have Homebrew yet (`brew --version` prints "command not found"), install it from https://brew.sh and follow
   the two lines it prints at the end to add `brew` to your PATH.
3. Install Claude Code:
   ```bash
   curl -fsSL https://claude.ai/install.sh | bash
   ```
   Open a new Terminal window and check: `claude --version`.
4. Start Claude Code in the project:
   ```bash
   cd ~/Desktop/job_pipeline
   claude
   ```
   The first time, it asks you to log in with your Claude account.
5. Paste this to Claude Code:
   > Read CLAUDE.md and SETUP.md. Take me through SETUP.md one step at a time, starting at step 2.
   > Run the commands that you can run, tell me exactly what to do for the steps marked "You",
   > and run `python -m autoapply doctor` after each step to confirm it is done.

Claude Code reads `CLAUDE.md` at the start of every session, so it always knows the rules you set
(score minimums, dry run first, never fabricating resume content, Naukri never opened, and so on).

---

## Step 2. Python and packages (Claude Code)

```bash
brew install python@3.12                 # skip if python3 --version shows 3.11 or newer
cd ~/Desktop/job_pipeline
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Every later command in this file assumes the `.venv` is active. In a new Terminal window run
`cd ~/Desktop/job_pipeline && source .venv/bin/activate` first.

---

## Step 3. Browsers (Claude Code)

```bash
brew install --cask google-chrome        # skip if Chrome is already in Applications
python -m playwright install chromium    # used by the tests
```

The pipeline drives Playwright's **Chromium** (started without the automation markers, so Google allows sign-in) with its **own profile** (`~/.job_pipeline/browser-profile-chromium`), separate from
your everyday browser. Other engines: `AUTOAPPLY_BROWSER=firefox|safari|chrome` (each has its own profile). Install once: `python -m playwright install chromium firefox webkit`. Your normal Chrome, bookmarks and passwords are never touched.

---

## Step 4. LaTeX for the resume PDFs (Claude Code + You for the password)

Claude Code can run the first line; the second needs your Mac password, so run it yourself:

```bash
brew install --cask basictex
```

Open a **new** Terminal window, then:

```bash
sudo tlmgr update --self && sudo tlmgr install titlesec enumitem xcolor colortbl
```

Check: `python -m autoapply doctor` shows `[OK] 4 Resume template compiles`. If it names a missing `.sty` file,
install that package the same way (`sudo tlmgr install <name>`).

---

## Step 5. Anthropic API key (You)

1. Go to https://console.anthropic.com, set up billing, and create an API key.
2. In Terminal (type it yourself; don't paste the key into a chat):
   ```bash
   echo 'export ANTHROPIC_API_KEY=sk-ant-PASTE-YOUR-KEY' >> ~/.zshrc
   source ~/.zshrc
   ```
3. Restart Claude Code (`/exit`, then `claude`) so it sees the key.

Without a key the pipeline still runs, but resumes are not tailored, scores fall back to a rough keyword estimate,
and answers containing `[[AI: ...]]` cannot be filled.

---

## Step 6. Let the pipeline use Google (You, in the browser, about 10 minutes)

1. Open https://console.cloud.google.com and sign in with the Gmail ID you will apply with.
2. Top bar > project picker > **New project**, name it `job-pipeline`, **Create**, then select it.
3. **APIs & Services > Library**: search for and **Enable** each of:
   **Google Sheets API**, **Google Docs API**, **Google Drive API**, **Gmail API**.
4. **APIs & Services > OAuth consent screen** (may be called "Google Auth Platform"):
   - User type **External**, app name `job-pipeline`, your email as support and developer contact.
   - **Audience / Test users**: add your Gmail ID.
5. **APIs & Services > Credentials > Create credentials > OAuth client ID**: application type **Desktop app**,
   name `job-pipeline`, **Create**, then **Download JSON**.
6. Move the file into place (Claude Code can do this once it's in Downloads):
   ```bash
   mkdir -p ~/.job_pipeline && mv ~/Downloads/client_secret_*.json ~/.job_pipeline/google_oauth_client.json
   ```

The pipeline asks for only two permissions: files **it creates** in your Drive (the sheet and log docs, nothing else),
and **read-only** Gmail (it cannot send, delete or change mail).

---

## Step 7. Create the Google Sheet and the log doc (Claude Code runs it, You approve)

```bash
python -m autoapply setup
```

A browser window opens. Choose your Gmail ID. Google shows "Google hasn't verified this app" because it is your
own private app: click **Continue**, tick both permissions, **Continue**.

The command prints two links: your **Google Sheet** ("Job auto-apply") and this month's **log doc**
("Auto-apply logs 2026-12"). Bookmark both. Keep the sheet private: it will hold your portal password.

Check the log doc works: `python -m autoapply log-test`, then look at the log doc: a test run appears, and the
password and code in it show as `****`.

---

## Step 8. Fill the Google Sheet (You)

**Login tab**
| Setting | Value |
| --- | --- |
| Google sign-in Gmail ID | the Gmail ID picked on "Continue with Google" screens |
| Portal email | the email used to log in to / create accounts on portals |
| Portal password | one password for every company portal; **different from your Gmail password** |

**Q/A tab**: answer the 25 common questions (name, email, phone, LinkedIn, current company and title,
experience, current and expected CTC, notice period, work authorization, sponsorship, relocation,
how did you hear about us, demographics) and set **Status** to `READY`. Leave `Resume/CV` as `TAILORED_CV`.
- Choice questions: type the option exactly; list fallbacks with `|`, e.g. `Yes | Yes, I am authorized`.
- Tick-box lists: list every option to tick, e.g. `Kafka | Kubernetes | AWS EKS`.
- AI parts: write your own answer and put `[[AI: instruction]]` where Claude should add a job-specific line.
- Not answering an optional question: set Status to `LEAVE BLANK`.

**Rejected tab**: filled by the pipeline, not by you. A job lands here when its job description asks
for 7 or more years overall, when LinkedIn only offers Easy Apply, or when there is no Apply button.
Those jobs are kept in `data/rejected.json` too and are never opened or scored again.

**What LinkedIn is used for**: routing only. Every job in your job lists is opened (never filtered by
title), Easy Apply ones are rejected, and the "Apply" button is followed to the company's own page.
The job description always comes from that company page, through career-ops; when career-ops cannot
read the page, the pipeline reads it in its own Chrome and has career-ops rate that text instead.

**Settings tab**
| Setting | What to put |
| --- | --- |
| Mode | leave `DRY RUN` until step 14 |
| Min scores | already 4.0 (career-ops), 3.9 (ATS), 3.0 (HM) |
| Max submissions per run | 20 |
| LinkedIn job lists | `Jobs based on your preferences, Jobs where you're more likely to hear back, More jobs for you` (the sections on linkedin.com/jobs; these drive the scan) |
| LinkedIn list pages per run | `0` = every page of each list (25 jobs a page; `1` for a small first run) |
| Max LinkedIn jobs to open per run | `15`; the rest wait for the next run. `0` = no limit |
| LinkedIn search titles | leave empty. LinkedIn's keyword search now lands on an "AI-powered job search" page that lists no jobs; fill this only if that changes |
| LinkedIn locations | e.g. `Bengaluru, Remote` (search only) |
| LinkedIn search URLs | optional: full LinkedIn search URLs, used as given (their `geoId` applies exactly) |
| LinkedIn experience level / posted within | e.g. `Mid-Senior level` / `Past 24 hours` |
| career-ops folder | `~/career-ops` (step 10 installs it there) |

Check: `python -m autoapply check` lists what is still missing.

---

## Step 9. Sign in once in the pipeline's browser (You)

```bash
python -m autoapply browser-login
```

A browser window (Chromium) opens with the pipeline's own profile and two tabs:
1. **Google**: sign in to the Gmail ID from the Login tab, including 2-step verification.
2. **LinkedIn**: sign in (email + password, or "Continue with Google").

Come back to Terminal and press Enter. These sign-ins are kept for every future run.

If Google refuses the sign-in in that window ("This browser or app may not be secure"): skip it. Portals then use
the portal email + password from the Login tab instead of "Continue with Google", and LinkedIn can be signed in
with email + password.

---

## Step 10. career-ops: job scan and scoring (Claude Code + You)

career-ops finds jobs on company portals and gives every job the career-ops score (gate 1: at least 4.0).
It is a separate open-source project: https://github.com/career-ops-hq/career-ops (MIT). It runs inside Claude Code or a similar AI CLI.

1. Install it in your home folder (Claude Code can run this):
   ```bash
   cd ~ && npx @santifer/career-ops init
   ```
   This creates `~/career-ops`. If `node` is missing: `brew install node` first.
2. Onboard it with your resume (You, about 15 minutes):
   ```bash
   cd ~/career-ops && claude
   ```
   Follow its onboarding: give it your resume (`~/Desktop/job_pipeline/templates/Resume_Template.tex` or the PDF),
   your target roles, locations and salary, and keep the company portals you care about in `portals.yml`.
3. Back in the job_pipeline Claude Code session, check: `python -m autoapply doctor` shows the career-ops folder `[OK]`.

The pipeline only runs career-ops' commands (`scan.mjs`, and `batch/batch-runner.sh --mode match` for scoring); it
never changes career-ops. Its own resume PDFs are not used: every resume is built from your LaTeX template.

---

## Step 11. Check everything (Claude Code)

```bash
python -m pytest -q             # about 50 tests; every one should pass (takes a few minutes)
python -m autoapply doctor      # every required line [OK]
```

---

## Step 12. First dry runs (Claude Code runs them, You review)

Dry runs fill and check everything but **never click Submit**.

1. **One form by hand** (optional but useful): pick a Greenhouse or Lever job and a resume PDF:
   ```bash
   python -m autoapply fill "https://boards.greenhouse.io/<company>/jobs/<id>" --company "Company" --role "Role" --resume ~/Desktop/your-resume.pdf
   ```
   Any question it hasn't seen goes to the Q/A tab and the command stops. Answer it, set READY, run again.
2. **LinkedIn only**: `python -m autoapply linkedin-scan`. Reads the lists in Settings > LinkedIn job lists
   (Jobs home -> **Show all** -> every card, up to 3 pages each) and lists jobs with an external Apply link;
   Easy Apply and Naukri jobs are recorded as SKIPPED. Every LinkedIn page is followed by a 30 second pause,
   so this takes a while.
   **Set your LinkedIn job preferences first** (linkedin.com/jobs > *Open to work* / job alerts: titles, locations,
   on-site/remote, start date). Those preferences are what fills "Top job picks for you", so the scan is only as
   good as they are.
3. **The full run**:
   ```bash
   python -m autoapply run --dry-run
   ```
4. Review after each dry run:
   - **Jobs tab**: every job, its three scores, red flags and what happened.
   - **Q/A tab**: rows with `NEEDS ANSWER` are new questions. Answer them; those jobs are picked up on the next run.
   - **resumes/**: `CompanyName.pdf` for each job that passed gate 1. Open a few and check the wording.
   - **screenshots/**: every filled form page. Check the answers look right.
   - **Log doc**: every step of the run.
   - **Manual Apply tab**: jobs that need you (phone OTP, CAPTCHA not solved in time, form errors).

Repeat dry runs for a few days until the screenshots and resumes look right. When something is wrong, tell Claude
Code what you saw and point it at the screenshot or the log lines (see "Fixing problems" below).

---

## Step 13. Control panel (Claude Code starts it, You set the PIN)

```bash
python -m autoapply panel
```

- The first time it asks you to choose a PIN (4 to 8 digits). Change it later with `python -m autoapply panel --set-pin`.
- It prints two links: `http://localhost:8790` for this Mac and `http://<your Mac's address>:8790` for your phone on
  the same Wi-Fi. If macOS asks whether Python may accept incoming connections, choose **Allow**.
- Keep that Terminal window open while you use the panel (Ctrl+C stops it).

On the page: **Start** (tick **Dry run** to never submit), **Stop** (finishes the current step first),
**Continue (CAPTCHA)** after you solve a puzzle in the pipeline's Chrome on the Mac, **Retry failed**, and **Retry**
per job. **Live** shows the current step, the current job with its scores, today's counts and the live log;
**History** shows every application with its outcome and past runs. Five wrong PINs lock it for 5 minutes.

---

## Step 14. Going live (You)

When the dry runs look right:
1. In the Settings tab set **Mode** to `SUBMIT`.
2. Start a run from the control panel with **Dry run** unticked, or `python -m autoapply run`.

Jobs that passed a dry run (`READY TO SUBMIT (dry run)`) are submitted first. At most 20 applications per run.
Every application lands in the **Applications** tab, and Gmail replies update its Outcome.

---

## Step 15. Daily use

- Start a run from the control panel (or `python -m autoapply run`).
- Answer new questions in the Q/A tab; those jobs continue on the next run.
- Apply by hand to the Manual Apply jobs, then set their Status to `DONE` (they move to Applications as Manual).
- To try a job again, set its Jobs-tab Status to `RETRY` (or press Retry in the panel).
- Replies: each run checks Gmail; `python -m autoapply check-replies` does it on its own.
- A schedule for automatic daily runs will be added once you decide the timing.

---

## Fixing problems with Claude Code

Open Claude Code in the project (`cd ~/Desktop/job_pipeline && claude`) and describe what happened, for example:

> The dry run for <Company> on Workday stopped at page 2. Here is the screenshot screenshots/<file>.png and the
> log lines from the log doc: <paste>. Fix it, add a test for it, and run the tests.

Useful things to give it: the screenshot from `screenshots/`, the lines from the log doc (or `logs/<month>.log`),
and the Jobs-tab row. Claude Code follows `CLAUDE.md`, so fixes keep your rules. After any change, it should run
`python -m pytest -q`.

| Problem | What to do |
| --- | --- |
| `doctor` shows `[FIX]` | Run the command shown under it, or ask Claude Code to |
| "Google hasn't verified this app" | Expected for your private app: click Continue (step 7) |
| Google token expired / access error | `rm ~/.job_pipeline/google_token.json` then `python -m autoapply setup` |
| LinkedIn stopped the run | Open the pipeline's Chrome (`python -m autoapply browser-login`), check LinkedIn, wait a day if it warned you |
| A portal's form is filled wrongly | Give Claude Code the screenshot and log lines; meanwhile apply by hand |
| Resume PDF not built | `python -m autoapply doctor` step 4; install the LaTeX package it names |
| career-ops scores missing | Check `~/career-ops` works on its own: `cd ~/career-ops && claude` |
| Phone can't open the panel | Same Wi-Fi as the Mac; allow Python in System Settings > Network > Firewall |
| Excel/Sheet edits not picked up | Edit values only; don't insert or delete rows while a run is going |

---

## Where things are kept

| What | Where |
| --- | --- |
| Google token, sheet and doc IDs, panel PIN, LinkedIn jobs already opened | `~/.job_pipeline/` (private, outside the project) |
| The pipeline's browser profile (its sign-ins) | `~/.job_pipeline/browser-profile-chromium` |
| Run logs (written first, always complete) | `job_pipeline/logs/` and the monthly Google Doc |
| Tailored resumes | `job_pipeline/resumes/` (`CompanyName.tex` / `.pdf`) |
| Screenshots of filled forms | `job_pipeline/screenshots/` |
| Jobs waiting for the next run | `job_pipeline/data/queue.json` |
| Your master resume | `job_pipeline/templates/Resume_Template.tex` (edit this to change every future resume) |
| Rules for Claude Code | `job_pipeline/CLAUDE.md` |


## Changes of 21 Dec 2026
- **Browser:** Chromium is the default (`autoapply/config.py`, `autoapply/browser.py`). Override per run with `AUTOAPPLY_BROWSER=firefox|safari|chrome`.
- **Review mode:** panel button **Review** (or `python -m autoapply run --review`): fills the form, holds it open, you click Submit and press Continue. The pipeline never clicks Submit in this mode. Rebuild the panel after UI changes: `cd panel && npm install && npm run build`.
- **LinkedIn switch** in Settings (`LinkedIn` = NO turns LinkedIn off).
- **Ignored links:** Hirist and Indeed (`IGNORED_HOSTS` in `autoapply/sites.py`). Oracle Recruiting Cloud and njoyn go straight to Manual Apply (`MANUAL_ONLY`); test one Oracle job with `AUTOAPPLY_TRY_ORACLE=1 python -m autoapply fill <link> ...`.
- **Control panel** shows runs started from the Terminal too (`logs/live-events.jsonl`).

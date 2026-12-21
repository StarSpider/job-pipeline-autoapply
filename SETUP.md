# Setup guide: from nothing to your first filled application

This guide works on **macOS, Windows 10/11 and Linux**. Follow the steps in order and don't skip ahead. After each step
there is a **Check** line, so you know it worked before you go on.

- **Time:** about 1 to 1.5 hours the first time (most of it is downloads, the Google setup and your résumé).
- **Safety:** nothing is ever submitted to a job site until you decide. The pipeline starts in `DRY RUN`, and in
  **Review mode** it fills the form and stops so *you* click Submit.
- **Stuck at any point?** Run `python -m autoapply doctor`. It lists every step as OK or FIX and prints the command
  to fix it for your system. See also [Troubleshooting](#troubleshooting).

## Contents

0. [What you need](#step-0-what-you-need)
1. [Install the tools](#step-1-install-the-tools)
2. [Get the code](#step-2-get-the-code)
3. [Your Anthropic API key](#step-3-your-anthropic-api-key)
4. [Let the pipeline use Google](#step-4-let-the-pipeline-use-google)
5. [Create your Google Sheet](#step-5-create-your-google-sheet)
6. [Fill in the sheet](#step-6-fill-in-the-sheet)
7. [Put your résumé into the template](#step-7-put-your-résumé-into-the-template)
8. [Install career-ops](#step-8-install-career-ops)
9. [Sign in once in the pipeline's browser](#step-9-sign-in-once-in-the-pipelines-browser)
10. [Check everything](#step-10-check-everything)
11. [Test one form](#step-11-test-one-form)
12. [Start the control panel and do a Review run](#step-12-start-the-control-panel-and-do-a-review-run)
13. [Going live](#step-13-going-live)
14. [Daily use](#step-14-daily-use) · [Troubleshooting](#troubleshooting) · [Where things are kept](#where-things-are-kept)

---

## Step 0. What you need

| Item | Why | Cost |
| --- | --- | --- |
| A Gmail / Google account | Google Sheet (your control panel), verification codes from Gmail, run log | free |
| An Anthropic API key (console.anthropic.com, billing set up) | Tailors résumés, scores jobs, helps with answers | pay as you go |
| Claude Code and a Claude plan (Pro or Max) | career-ops scores jobs by running it in the background | subscription |
| Your résumé | You will paste it into the LaTeX template in step 7 | |
| A LinkedIn login (optional) | Only if you turn on the LinkedIn job search. It is off by default | |

Use a computer you can leave on while a run goes. A run opens a real browser window, so it can't run on a server
without a screen.

---

## Step 1. Install the tools

You need **Python 3.11+**, **Node.js 18+**, **Git** and **LaTeX**.

### macOS
```bash
# Homebrew first, if `brew --version` fails: https://brew.sh
brew install python@3.12 node git
brew install --cask basictex
```
Open a **new** Terminal window, then install the LaTeX packages (needs your password):
```bash
sudo tlmgr update --self && sudo tlmgr install lmodern enumitem titlesec xcolor colortbl hyperref
```

### Windows 10/11
Open **PowerShell** (Start menu, type PowerShell):
```powershell
winget install Python.Python.3.12 OpenJS.NodeJS.LTS Git.Git MiKTeX.MiKTeX
```
Close PowerShell and open a **new** one so the new programs are found. The first time MiKTeX builds a résumé it may
offer to install missing packages: choose **Install packages on-the-fly: Yes** in the MiKTeX Console (Settings).

### Linux (Debian / Ubuntu)
```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip nodejs npm git texlive-latex-extra lmodern
```

### Claude Code (all systems, needed by career-ops)
- macOS / Linux: `curl -fsSL https://claude.ai/install.sh | bash`
- Windows (PowerShell): `irm https://claude.ai/install.ps1 | iex`

Then run `claude` once and log in with your Claude account.

**Check:** these four each print a version.
```
python3 --version      # Windows: python --version   (3.11 or newer)
node --version
git --version
pdflatex --version
```

---

## Step 2. Get the code

Pick a folder to keep it in (this guide uses your home folder) and run:

### macOS / Linux
```bash
cd ~
git clone https://github.com/StarSpider/job-pipeline-autoapply.git
cd job-pipeline-autoapply

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium

cd panel && npm install && npm run build && cd ..
```

### Windows (PowerShell)
```powershell
cd ~
git clone https://github.com/StarSpider/job-pipeline-autoapply.git
cd job-pipeline-autoapply

py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium

cd panel; npm install; npm run build; cd ..
```
If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.

> **Every time you open a new terminal window**, go to the project folder and activate the environment first:
> macOS/Linux `cd ~/job-pipeline-autoapply && source .venv/bin/activate`, Windows `cd ~\job-pipeline-autoapply; .venv\Scripts\Activate.ps1`.
> Your prompt then starts with `(.venv)`. All `python -m autoapply ...` commands below need it.

The pipeline uses its **own** browser (Playwright's Chromium, with its own profile), never your everyday browser, so your
bookmarks and passwords are untouched. Other engines: `AUTOAPPLY_BROWSER=firefox|webkit|chrome`.

**Check:** `python -m autoapply doctor` runs. Lines for later steps will say FIX; that's fine for now.

---

## Step 3. Your Anthropic API key

1. Go to https://console.anthropic.com, set up billing and create an API key.
2. Store it as an environment variable. Type it yourself; **never paste a key into a chat or a file in the project.**

macOS (zsh) / Linux:
```bash
echo 'export ANTHROPIC_API_KEY=sk-ant-PASTE-YOUR-KEY' >> ~/.zshrc     # Linux with bash: ~/.bashrc
source ~/.zshrc
```
Windows (PowerShell):
```powershell
setx ANTHROPIC_API_KEY "sk-ant-PASTE-YOUR-KEY"
```
Then close and reopen the terminal and activate the environment again.

**Check:** `python -m autoapply doctor` shows `ANTHROPIC_API_KEY set` as OK.
Without a key the pipeline still runs, but résumés are not tailored and scores are only a rough estimate.

---

## Step 4. Let the pipeline use Google

About 10 minutes, all in the browser. This creates your own private "app", so Google lets the pipeline use *your*
sheet and Gmail. Nobody else gets access.

1. Open https://console.cloud.google.com and sign in with the Gmail you will apply with.
2. Top bar, project picker, **New project**. Name it `job-pipeline`, **Create**, then select it.
3. **APIs & Services > Library**: search for and **Enable** each of **Google Sheets API**, **Google Docs API**,
   **Google Drive API** and **Gmail API**.
4. **APIs & Services > OAuth consent screen** (it may be called "Google Auth Platform"):
   - User type **External**, app name `job-pipeline`, your email as support and developer contact.
   - **Audience / Test users**: add your own Gmail.
   - When it is set up, set the publishing status to **In production**. If you leave it on "Testing", Google expires
     your sign-in every 7 days and you will see `invalid_grant: Token has been expired or revoked`.
5. **APIs & Services > Credentials > Create credentials > OAuth client ID**. Application type **Desktop app**, name
   `job-pipeline`, **Create**, then **Download JSON**.
6. Move the downloaded file to the pipeline's private folder and rename it `google_oauth_client.json`:

macOS / Linux:
```bash
mkdir -p ~/.job_pipeline && mv ~/Downloads/client_secret_*.json ~/.job_pipeline/google_oauth_client.json
```
Windows (PowerShell):
```powershell
mkdir $HOME\.job_pipeline -Force
Move-Item $HOME\Downloads\client_secret_*.json $HOME\.job_pipeline\google_oauth_client.json
```

The pipeline asks for only two permissions: files **it creates** in your Drive (the sheet and the log docs, nothing
else) and **read-only** Gmail (it cannot send, delete or change mail).

**Check:** the file `~/.job_pipeline/google_oauth_client.json` exists.

---

## Step 5. Create your Google Sheet

```bash
python -m autoapply setup
```
A browser window opens. Choose your Gmail. Google shows **"Google hasn't verified this app"**, because it is your own
private app: click **Advanced**, then **Go to job-pipeline (unsafe)** or **Continue**, tick both permissions and continue.

The command prints two links: your Google Sheet **"Job auto-apply"** and this month's log doc. Bookmark both and keep the
sheet private, because it holds your portal password.

**Check:** `python -m autoapply log-test` runs, and the log doc shows a test run with passwords hidden as `****`.

---

## Step 6. Fill in the sheet

The sheet is where you control everything. `python -m autoapply setup` already created all **nine tabs** (Applications, Jobs, Run Log, Email Updates, Q/A, Manual Apply, Rejected, Login, Settings) with dropdowns. You fill **Login**, **Q/A** and **Settings**; the pipeline writes the rest. The full list of tabs, columns, settings and every starting question (about 70) is in **[docs/SHEET.md](docs/SHEET.md)**.

Fill these tabs:

**Login tab**
| Setting | Value |
| --- | --- |
| Google sign-in Gmail ID | the Gmail ID picked on "Continue with Google" screens |
| Portal email | the email used to log in to / create accounts on portals |
| Portal password | one password for every company portal; **different from your Gmail password** |

**Q/A tab**: answer the common questions at the top first (about 25; the rest are added at your first run, see docs/SHEET.md) (name, email, phone, LinkedIn, current company and title,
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
| Mode | leave `DRY RUN` until step 13 |
| Min scores | already 4.0 (career-ops), 3.9 (ATS), 3.0 (HM) |
| Max submissions per run | 20 |
| LinkedIn job lists | `Jobs based on your preferences, Jobs where you're more likely to hear back, More jobs for you` (the sections on linkedin.com/jobs; these drive the scan) |
| LinkedIn list pages per run | `0` = every page of each list (25 jobs a page; `1` for a small first run) |
| Max LinkedIn jobs to open per run | `15`; the rest wait for the next run. `0` = no limit |
| LinkedIn search titles | leave empty. LinkedIn's keyword search now lands on an "AI-powered job search" page that lists no jobs; fill this only if that changes |
| LinkedIn locations | e.g. `Bengaluru, Remote` (search only) |
| LinkedIn search URLs | optional: full LinkedIn search URLs, used as given (their `geoId` applies exactly) |
| LinkedIn experience level / posted within | e.g. `Mid-Senior level` / `Past 24 hours` |
| career-ops folder | `~/career-ops` (step 8 installs it there) |

**Check:** `python -m autoapply check` lists what is still missing.

---

## Step 7. Put your résumé into the template

Every résumé the pipeline builds comes from **one LaTeX file: `templates/Resume_Template.tex`**. It ships with a
fictional person ("Jane Doe") so you can see the layout. Replace her details with yours.

1. Open `templates/Resume_Template.tex` in any text editor.
2. Replace the name, contact line, summary, skills, experience, projects and education with your own. **Keep the
   structure**: the section titles (`SUMMARY`, `SKILLS`, `PROFESSIONAL EXPERIENCE`, `KEY PROJECTS`, `EDUCATION`) and the
   macros (`\roleX{...}`, `\lb{...}`, `\proj{...}`, `\edu{...}`). Copy an existing block and edit it to add another job.
3. Special characters need a backslash in LaTeX: write `\&` for &, `\%` for %, `\$` for $. Bold is `\textbf{word}`.
4. Keep it to **two pages**. The pipeline checks this and builds a shorter version if a tailored one runs over.
5. Only write what is true. The pipeline rewords and reorders your own content for each job; it must not invent
   experience, and its rules forbid it.

A quick way to do this: ask Claude (or any assistant) to "convert my résumé into this LaTeX template, keeping every macro".

**Check:** `python -m autoapply doctor` shows `Resume template compiles` as OK. If it names a missing `.sty` file,
install that LaTeX package (macOS `sudo tlmgr install <name>`; MiKTeX installs it on the fly).

---

## Step 8. Install career-ops

[career-ops](https://github.com/career-ops-hq/career-ops) is a separate open-source (MIT) project. It scans company job
portals and scores each posting from 1 to 5 against your CV. The pipeline only calls its commands and never changes it.

```bash
cd ~
npx @santifer/career-ops init          # creates ~/career-ops (Windows: C:\Users\<you>\career-ops)
cd career-ops
claude                                  # first start: it asks about your CV, profile and target roles
```
Answer its questions (about 15 minutes) and list the companies you care about in `portals.yml`. Then go back to the
pipeline folder.

On **Windows**, career-ops runs bash scripts. Git for Windows (installed in step 1) provides bash and the pipeline finds it.
If scoring misbehaves, the most reliable option is WSL2 (Ubuntu): do all of this inside WSL and follow the Linux steps.

**Check:** `python -m autoapply doctor` shows the career-ops folder, Node.js and the Claude CLI as OK.

---

## Step 9. Sign in once in the pipeline's browser

```bash
python -m autoapply browser-login
```
A Chromium window opens with the pipeline's own profile. Sign in to **Google** (the Gmail from the Login tab) and, only
if you use the LinkedIn search, to **LinkedIn**. Then press Enter in the terminal. The sign-ins are kept for later runs.

If Google says "This browser or app may not be secure", skip Google. Portals then use the email and password from the
Login tab. Gmail is read through the API token from step 5 either way.

**Check:** the command ends with `Saved.`

---

## Step 10. Check everything

```bash
python -m autoapply doctor
python -m pytest -q tests          # about 10 minutes; all tests should pass
```
`doctor` should show every line OK. Fix any FIX line with the command printed under it.

---

## Step 11. Test one form

Pick any real job opening on Greenhouse, Lever or Ashby, and a résumé PDF (make one with your template, or use any PDF).

```bash
python -m autoapply fill "<job link>" --company "Company" --role "Role" --resume path/to/resume.pdf --review
```
`--review` fills the form, leaves the browser open and waits for you. **It never clicks Submit.** Look at what was filled.
Questions it hasn't seen are added to the **Q/A** tab with the status `NEEDS ANSWER`: answer them in the sheet, set the
status to `READY`, and run the same command again. In a few rounds your common answers are saved for good.

If a site wants you to create an account, **create it yourself in the browser window**; the pipeline waits (up to 30
minutes), notices that you are signed in, and carries on filling.

---

## Step 12. Start the control panel and do a Review run

```bash
python -m autoapply panel
```
The first time it asks you to choose a PIN (4 to 8 digits). Open **http://localhost:8790** in your normal browser and
log in. Keep the terminal window open while you use the panel (Ctrl+C stops it).

On the page:
- **Dry run**: fills and checks everything, never submits.
- **Review**: fills each form, then holds the browser open for you. Check it, click **Submit** yourself, then press
  **Continue** in the panel.
- **Stop** ends the run after the current step. **Retry** re-runs a job.

Start with **Review** and a small **Max submissions per run** (for example 3). The panel shows the current job, its
scores, today's counts and the live log.

The pipeline does these steps for every job: score it (career-ops at least 4.0, ATS at least 3.9, hiring-manager at
least 3.0), build a tailored résumé, fill the form, and wait for you. Jobs below the scores are skipped.

**Don't run the panel and `fill` at the same time**: they share one browser profile, and the second one fails with
"profile already in use".

---

## Step 13. Going live

When your dry runs and review runs look right, and only then:
1. In the sheet's Settings tab set **Mode** to `SUBMIT`.
2. Start a run with **Dry run** and **Review** off, from the panel or with `python -m autoapply run`.

At most 20 applications go out per run. Every application is recorded in the **Applications** tab and Gmail replies
update its outcome. If you would rather click Submit yourself every time, stay in Review mode.

---

## Step 14. Daily use

- Start a run from the panel (or `python -m autoapply run --review`).
- Answer new questions in the Q/A tab; those jobs continue on the next run.
- Apply by hand to the **Manual Apply** jobs, then set their Status to `DONE`.
- To try a job again set its Jobs-tab Status to `RETRY` (or press Retry in the panel).
- `python -m autoapply check-replies` reads Gmail for replies on its own.

Some portals can't be automated and are always left for you: Oracle Recruiting Cloud, njoyn, and Hirist/Indeed links.

---

## Setup checklist

Tick these off as you go. If a box is not ticked, `python -m autoapply doctor` shows which step to redo.

- [ ] Python 3.11+, Node.js, Git and LaTeX installed (step 1)
- [ ] Code cloned, `.venv` created and active, packages and Chromium installed, panel built (step 2)
- [ ] `ANTHROPIC_API_KEY` set (step 3)
- [ ] Google project with four APIs enabled, consent screen **In production**, OAuth client file saved (step 4)
- [ ] `python -m autoapply setup` finished and printed the sheet link (step 5)
- [ ] Login, Q/A and Settings tabs filled; Mode still `DRY RUN` (step 6)
- [ ] Your résumé is in `templates/Resume_Template.tex` and `doctor` says it compiles (step 7)
- [ ] career-ops installed in `~/career-ops` and onboarded (step 8)
- [ ] `browser-login` finished with `Saved.` (step 9)
- [ ] `doctor` all OK and the tests pass (step 10)
- [ ] One form tested with `fill ... --review` (step 11)
- [ ] First Review run from the panel (step 12)

## What you should see

| After | You should see |
| --- | --- |
| `python -m autoapply doctor` | A list where each line starts with OK, WARN or FIX and the step number; at the end all required lines are OK |
| `python -m autoapply setup` | A browser tab asking you to approve access, then two links: the sheet and the log doc |
| Opening the sheet | Nine tabs along the bottom; **Q/A** already holds about 25 questions with `NEEDS ANSWER` |
| `python -m autoapply browser-login` | A Chromium window with two tabs, then `Saved.` in the terminal after you press Enter |
| `fill ... --review` | A browser window with the form filled, then a terminal message "The form is filled and open in the browser window. Nothing has been submitted." |
| `python -m autoapply panel` | `http://localhost:8790` printed in the terminal, and a PIN page in your browser |
| A Review run | A job card in the panel, the form filling in the browser, then an alert asking you to check it and click Continue |

## Common first-time mistakes

1. **Forgetting to activate the environment.** `command not found: python` or `No module named ...` means the prompt does not
   start with `(.venv)`. Activate it again (step 2).
2. **Leaving the Google consent screen on "Testing".** Sign-in works at first and breaks after 7 days. Set it to **In production**.
3. **Putting the API key in a file in the project.** Use the environment variable only.
4. **Running the panel and `fill` together.** They share one browser profile. Stop one before starting the other.
5. **Switching Mode to SUBMIT too early.** Do several Dry run and Review runs first, and read every screenshot.
6. **Editing the résumé template without keeping its macros.** Keep `\roleX`, `\lb`, `\proj`, `\edu` and the section titles, or tailoring can't read it.
7. **Answering a question with different words than the options.** For dropdowns and radios type the option exactly, or give fallbacks with `|`.
8. **Closing the terminal while a run is going.** The run stops. Keep the window open.

## Glossary

| Term | Meaning |
| --- | --- |
| **Dry run** | Fills forms but never submits |
| **Review mode** | Fills a form, keeps the browser open, and waits for you to check it and click Submit |
| **ATS score** | How well your résumé matches the job description for automated résumé screening, out of 5 |
| **HM score** | How the résumé looks to a hiring manager, out of 5 |
| **Gate** | A minimum score a job must pass to continue (career-ops 4.0, ATS 3.9, HM 3.0 by default) |
| **Q/A tab** | The sheet tab holding your saved answers to application questions |
| **Manual Apply** | The sheet tab listing jobs you must apply to yourself |
| **OAuth client** | The Google "app" you create in step 4 so the pipeline can use your sheet and Gmail |
| **venv / `.venv`** | The private Python environment for this project |
| **career-ops** | A separate open-source job-search agent that scans portals and scores postings |
| **Playwright** | The tool that drives the browser; the pipeline uses its own Chromium with its own profile |


---

## Troubleshooting

| Problem | What to do |
| --- | --- |
| `doctor` shows FIX | Run the command printed under it |
| `command not found: python` | Activate the environment: `source .venv/bin/activate` (Windows `.venv\Scripts\Activate.ps1`) |
| "Google hasn't verified this app" | Expected for your private app: Advanced, then continue (step 5) |
| `invalid_grant: Token has been expired or revoked` | Delete `~/.job_pipeline/google_token.json`, run `python -m autoapply setup` again, and set the consent screen to **In production** (step 4) |
| "profile is already in use" | Another run or the panel is using the pipeline's browser. Close it, or `pkill -f job_pipeline/browser-profile` (macOS/Linux) / close "Chrome for Testing" in Task Manager (Windows) |
| Google refuses sign-in in the browser | Skip Google in step 9; use the portal email and password from the Login tab |
| Scores missing, jobs show "Page couldn't be read" | Your Claude usage limit may be used up (the message shows when it resets). Stop the run and start it again after the reset |
| Résumé PDF not built | `python -m autoapply doctor`, step 7; install the LaTeX package it names |
| A form is filled wrongly | Open `screenshots/` and the log; apply by hand and report the form as an issue |
| Phone can't open the panel | Same Wi-Fi as the computer; allow Python through the firewall |
| Sheet edits not picked up | Edit values only; don't insert or delete rows while a run is going |

For developers: `CLAUDE.md` holds the rules for changing the code with Claude Code, and `python -m pytest -q tests` should pass after any change.

---

## Where things are kept

| What | Where |
| --- | --- |
| Google token, sheet and doc IDs, panel PIN | `~/.job_pipeline/` (private, outside the project; Windows `C:\Users\<you>\.job_pipeline`) |
| The pipeline's browser profile (its sign-ins) | `~/.job_pipeline/browser-profile-chromium` |
| Run logs | `logs/` in the project and the monthly Google Doc |
| Tailored résumés | `resumes/` (`CompanyName.tex` and `.pdf`) |
| Screenshots of filled forms | `screenshots/` |
| Jobs waiting for the next run | `data/queue.json` |
| Your master résumé | `templates/Resume_Template.tex` |

Set `JOB_PIPELINE_HOME` to keep the private folder somewhere else.

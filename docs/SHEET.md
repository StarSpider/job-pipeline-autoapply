# The Google Sheet: every tab, every setting, every question

`python -m autoapply setup` creates a Google Sheet named **Job auto-apply** with the nine tabs below, with dropdowns and column widths already set. You normally fill only **Login**, **Q/A** and **Settings**; the pipeline writes the other tabs.

Columns are found by their header name, so you can reorder columns or add your own. Missing columns are added at the end. Edit values only: do not insert or delete rows while a run is going. Keep the sheet private, because it holds your portal password.

## The nine tabs

| Tab | Written by | What it is for |
| --- | --- | --- |
| **Applications** | Pipeline | Every application sent (automatic or manual) with scores, resume used and the reply outcome from Gmail. You may edit Outcome. |
| **Jobs** | Pipeline | Every job the pipeline looked at, its three scores, red flags and what happened. Set Status to RETRY to try a job again. |
| **Run Log** | Pipeline | One row per step of every run, with Success or Failure and the reason. Read it when something went wrong. |
| **Email Updates** | Pipeline | Gmail replies matched to your applications (confirmation, assessment, interview, selection, rejection, offer). |
| **Q/A** | You | Your saved answers to application questions. The pipeline adds every question it has not seen, and you answer it once. |
| **Manual Apply** | Pipeline, then you | Jobs the pipeline could not or should not apply to by itself (OTP, CAPTCHA, Oracle, odd forms). Apply by hand, then set Status to DONE. |
| **Rejected** | Pipeline | Jobs dropped for good (too senior, Easy Apply only, no Apply button). They are never opened or scored again. |
| **Login** | You | Your Gmail ID, the email for portal accounts and one portal password. |
| **Settings** | You | Mode, score gates, limits and LinkedIn options. |

### Applications

Columns: `Job ID`, `Company`, `Role`, `Job URL`, `Applied`, `Applied Date`, `Confirmation Received`, `Outcome`, `Outcome Date`, `Last Email Subject`, `career-ops Score /5`, `ATS Score /5`, `HM Score /5`, `Resume File`

Dropdowns: `Applied`: Automatic, Manual; `Confirmation Received`: Yes, No; `Outcome`: Awaiting, Assessment, Interview, Selected, Rejected, Offer

### Jobs

Columns: `Last Run`, `Job ID`, `Company`, `Role`, `Source`, `Site`, `Job URL`, `Status`, `career-ops Score /5`, `ATS Score /5`, `HM Score /5`, `Red Flags`, `Detail`, `Waiting On`, `Resume File`, `Screenshot`

Dropdowns: `Status`: APPLIED, ALREADY APPLIED, READY TO SUBMIT (dry run), WAITING ON YOUR ANSWERS, PAUSED FOR CAPTCHA, MANUAL APPLY, SKIPPED, FAILED, RETRY

### Run Log

Columns: `Time`, `Run ID`, `Job ID`, `Company`, `Step`, `Result`, `Reason`

Dropdowns: `Result`: Success, Failure

### Email Updates

Columns: `Received`, `From`, `Subject`, `Company`, `Matched Job ID`, `Type`, `Gmail Link`

Dropdowns: `Type`: confirmation, assessment, interview, selected, rejection, offer, other

### Q/A

Columns: `ID`, `Question`, `Field Type`, `Options Seen`, `Your Answer`, `Status`, `Same As ID`, `Suggested Answer`, `Times Seen`, `First Seen At`, `Last Seen`, `Notes`, `Also Asked As`

Dropdowns: `Status`: NEEDS ANSWER, READY, LEAVE BLANK

### Manual Apply

Columns: `Added`, `Job ID`, `Company`, `Role`, `Scores`, `Apply Link`, `Why Manual`, `Resume File`, `Status`, `Notes`

Dropdowns: `Status`: TO DO, DONE, NOT INTERESTED

### Rejected

Columns: `Job ID`, `Company`, `Reason`

### Login

Columns: `Setting`, `Value`, `Notes`

### Settings

Columns: `Setting`, `Value`, `What It Does`

## Login tab: fill these three rows

| Setting | What to put |
| --- | --- |
| Google sign-in Gmail ID | The Gmail account picked on every "Continue with Google" screen. |
| Portal email | Used to log in or create accounts on portals without Google sign-in. |
| Portal password | One password for every company portal. Make it different from your Gmail password. Keep this sheet private. |

## Settings tab: every setting and its default

| Setting | Default | What it does |
| --- | --- | --- |
| Mode | `DRY RUN` | DRY RUN fills and checks every form but never clicks Submit. Change to SUBMIT after you approve the dry runs. |
| Min career-ops score (out of 5) | `4.0` | Jobs scored below this by career-ops are skipped. |
| Min ATS score (out of 5) | `3.9` | The tailored resume must score at least this for ATS match. |
| Min hiring-manager score (out of 5) | `3.0` | The tailored resume must score at least this from a hiring manager's view. |
| Max submissions per run | `100` | Safety cap on applications sent in one run. |
| LinkedIn search titles | (empty) | Comma-separated, e.g. Senior Software Engineer, Backend Engineer |
| LinkedIn locations | (empty) | Comma-separated, e.g. Bengaluru, Remote |
| LinkedIn job lists | `Jobs based on your preferences, Jobs where you're more likely to hear back, More jobs for you` | LinkedIn's own job lists on linkedin.com/jobs. Each one's "Show all" is followed and every job opened. Comma-separated; empty turns lists off. |
| LinkedIn list pages per run | `0` | How many pages of each LinkedIn job list to read (25 jobs a page). 0 = every page. |
| Max LinkedIn jobs to open per run | `25` | Stop opening LinkedIn job pages after this many in one run; the rest are picked up next run. 0 = no limit. |
| Max LinkedIn job age (hours) | `48` | Only LinkedIn jobs posted less than this many hours ago (read from the job card, e.g. "5 hours ago", "1 day ago"). Older ones are not opened. Jobs that show no age are kept. Empty = no age limit. |
| LinkedIn search URLs | (empty) | Optional: paste full LinkedIn job-search URLs (one per line or comma-separated). Used instead of titles x locations, so LinkedIn's own location IDs (geoId) apply exactly. |
| LinkedIn experience level | `Mid-Senior level` | Internship, Entry level, Associate, Mid-Senior level, Director, Executive |
| LinkedIn posted within | `Past 24 hours` | Past 24 hours, Past week or Past month |
| LinkedIn pause between pages (seconds) | `30` | Wait between LinkedIn job pages. The run stops on any LinkedIn warning. |
| CAPTCHA wait (minutes) | `10` | How long to wait for you to solve a CAPTCHA before moving the job to Manual Apply. |
| Never open sites | `naukri.com, hirist.com, indeed.com` | Comma-separated domains the pipeline never opens. Hirist and Indeed links are also ignored in code (not scored, not on Manual Apply). |
| career-ops folder | `~/career-ops` | Where career-ops is installed on this Mac. |
| LinkedIn | `YES` | YES: each run also searches LinkedIn (the lists, titles and URLs below). NO: LinkedIn is never opened, whatever those say. |
| career-ops portal scan | `YES` | YES: each run also asks career-ops to scan the company portals in its portals.yml. |
| AI model | `claude-sonnet-5-5` | Model for resume tailoring, ATS/HM scores, [[AI: ...]] parts and email labels (API credits). Sonnet is the balance of quality and cost; Opus costs several times more. |
| AI model for form questions | `claude-haiku-5-5` | Cheaper model for matching form questions to your Q/A answers and picking dropdown options (one short call per form page). |
| AI helps with stuck forms | `YES` | YES: when the normal filler cannot reach a field or find the Next button, Claude points at the right element on the page. It never writes answers and can never click Submit. NO turns it off. |

Keep `Mode` on `DRY RUN` until your dry and review runs look right. Keep `LinkedIn` on `NO` unless you want the LinkedIn search (it can get an account restricted).

## Q/A tab: how it works

Each row is one question that application forms ask. **Your Answer** is what gets typed in. **Status** decides what happens:

| Status | Meaning |
| --- | --- |
| `READY` | Use `Your Answer` |
| `NEEDS ANSWER` | The pipeline stops on a job that asks it, and lists it in the sheet. Answer it, set `READY`, run again |
| `LEAVE BLANK` | Skip this question when it is optional |

How to write answers:
- **Choice questions** (radio and dropdown): type the option as it appears, for example `Yes`. List fallbacks with `|`, for example `Yes | Yes, I am authorized`.
- **Tick-box lists**: list every option to tick, for example `Kafka | Kubernetes | AWS EKS`.
- **Long answers**: write your own text. Put `[[AI: instruction]]` where Claude should add a job-specific sentence.
- **Resume/CV**: leave `TAILORED_CV`, which means the PDF built for that company.
- **Same As ID**: if two rows are the same question in different words, put the first row's ID here.
- New questions from forms are added automatically with `NEEDS ANSWER`. Answer them once and they are reused everywhere.

## Questions the sheet starts with

### Common questions (added when the sheet is created)
Answer all of these first.

| Question | Type | Options |
| --- | --- | --- |
| First Name | text |  |
| Last Name | text |  |
| Full Name | text |  |
| Email | text |  |
| Phone | text |  |
| Current Location | text |  |
| LinkedIn Profile | text |  |
| GitHub | text |  |
| Website / Portfolio | text |  |
| Resume/CV | file |  |
| Cover Letter | file |  |
| Current Company | text |  |
| Current Title | text |  |
| Total years of experience | text |  |
| Current CTC (in LPA) | text |  |
| Expected CTC (in LPA) | text |  |
| Notice period | text |  |
| Are you legally authorized to work in India? | radio | Yes | No |
| Will you now or in the future require visa sponsorship? | radio | Yes | No |
| Are you willing to relocate? | radio | Yes | No |
| How did you hear about us? | dropdown |  |
| Why do you want to work at this company? | long text |  |
| Gender | dropdown |  |
| Veteran Status | dropdown |  |
| Disability Status | dropdown |  |

### More common questions (added at the first run)
Address, phone and education fields that Workday, Oracle and similar portals ask on every application.

| Question | Type | Options |
| --- | --- | --- |
| Middle Name | text |  |
| Preferred first name | text |  |
| Address Line 1 | text |  |
| Address Line 2 | text |  |
| City | text |  |
| State / Province | text |  |
| Postal Code | text |  |
| Country | dropdown |  |
| Country Phone Code | dropdown |  |
| Phone Device Type | dropdown |  |
| Current employment status | dropdown |  |
| Highest level of education | dropdown |  |
| School / University | text |  |
| Degree | text |  |
| Field of Study | text |  |
| Graduation year | text |  |
| Skills | text |  |
| Languages you speak | text |  |
| Earliest start date | text |  |
| Preferred work location | text |  |
| Can your notice period be bought out or shortened? | radio | Yes | No |
| Are you willing to work in shifts? | radio | Yes | No |
| Do you have a referral at this company? Referrer name | text |  |
| I agree to receive careers emails with news and events | checkbox (single) |  |

### Sensitive questions (only you answer these)
Claude never invents these. A form field is filled from them only when it asks the same thing; otherwise the question comes to you. Answer them honestly, or set `LEAVE BLANK` where optional.

| Question | Type | Options |
| --- | --- | --- |
| Current fixed salary (in LPA) | text |  |
| Current variable pay (in LPA) | text |  |
| Current RSU / ESOP value per year (in LPA) | text |  |
| Are you currently serving notice? If yes, your last working day | text |  |
| Date of birth | date |  |
| Nationality | dropdown |  |
| Country of residence | dropdown |  |
| Full name as per Aadhaar / PAN / passport | text |  |
| Preferred pronouns | dropdown |  |
| Are you at least 18 years old? | radio | Yes | No |
| Have you previously worked for this company? | radio | Yes | No |
| Have you worked for this company as a contractor or consultant? | radio | Yes | No |
| Are you related to anyone who works at this company? | radio | Yes | No |
| Are you bound by a non-compete or non-solicitation agreement? | radio | Yes | No |
| Have you ever been convicted of a criminal offence? | radio | Yes | No |
| Do you consent to a background check? | radio | Yes | No |
| Do you agree to the privacy policy / terms and the processing of your data? | checkbox (single) |  |
| Would you like to receive job alerts or marketing emails from the company? | radio | Yes | No |
| Are you willing to work from the office or hybrid? | radio | Yes | No |
| Reason for leaving your current job | long text |  |
| Ethnicity / race | dropdown |  |
| Sexual orientation | dropdown |  |


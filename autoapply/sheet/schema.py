"""The Google Sheet layout: eight tabs, their columns, dropdowns and starting rows.

Columns are found by header name, so you can reorder columns or add your own
in the sheet without breaking the pipeline. Missing columns are added at the end.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ---- value lists (also used as dropdowns in the sheet) ----
QA_STATUS = ["NEEDS ANSWER", "READY", "LEAVE BLANK"]
APPLIED_HOW = ["Automatic", "Manual"]
YES_NO = ["Yes", "No"]
OUTCOMES = ["Awaiting", "Assessment", "Interview", "Selected", "Rejected", "Offer"]
MANUAL_STATUS = ["TO DO", "DONE", "NOT INTERESTED"]
RESULT = ["Success", "Failure"]
EMAIL_TYPES = ["confirmation", "assessment", "interview", "selected", "rejection", "offer", "other"]

JOB_STATUS = [
    "APPLIED",
    "ALREADY APPLIED",
    "READY TO SUBMIT (dry run)",
    "WAITING ON YOUR ANSWERS",
    "PAUSED FOR CAPTCHA",
    "MANUAL APPLY",
    "SKIPPED",
    "FAILED",
    "RETRY",
]


@dataclass(frozen=True)
class Tab:
    name: str
    columns: list[str]
    dropdowns: dict[str, list[str]] = field(default_factory=dict)
    widths: dict[str, int] = field(default_factory=dict)


APPLICATIONS = Tab(
    "Applications",
    [
        "Job ID", "Company", "Role", "Job URL", "Applied", "Applied Date", "Confirmation Received",
        "Outcome", "Outcome Date", "Last Email Subject", "career-ops Score /5", "ATS Score /5",
        "HM Score /5", "Resume File",
    ],
    {"Applied": APPLIED_HOW, "Confirmation Received": YES_NO, "Outcome": OUTCOMES},
    {"Job URL": 320, "Role": 220, "Last Email Subject": 260},
)

JOBS = Tab(
    "Jobs",
    [
        "Last Run", "Job ID", "Company", "Role", "Source", "Site", "Job URL", "Status",
        "career-ops Score /5", "ATS Score /5", "HM Score /5", "Red Flags", "Detail",
        "Waiting On", "Resume File", "Screenshot",
    ],
    {"Status": JOB_STATUS},
    {"Job URL": 320, "Detail": 360, "Red Flags": 300},
)

RUN_LOG = Tab(
    "Run Log",
    ["Time", "Run ID", "Job ID", "Company", "Step", "Result", "Reason"],
    {"Result": RESULT},
    {"Reason": 420},
)

EMAIL_UPDATES = Tab(
    "Email Updates",
    ["Received", "From", "Subject", "Company", "Matched Job ID", "Type", "Gmail Link"],
    {"Type": EMAIL_TYPES},
    {"Subject": 320, "Gmail Link": 260},
)

QA = Tab(
    "Q/A",
    [
        "ID", "Question", "Field Type", "Options Seen", "Your Answer", "Status", "Same As ID",
        "Suggested Answer", "Times Seen", "First Seen At", "Last Seen", "Notes", "Also Asked As",
    ],
    {"Status": QA_STATUS},
    {"Question": 320, "Options Seen": 260, "Your Answer": 360, "Suggested Answer": 300, "Notes": 260,
     "Also Asked As": 320},
)

MANUAL_APPLY = Tab(
    "Manual Apply",
    ["Added", "Job ID", "Company", "Role", "Scores", "Apply Link", "Why Manual", "Resume File", "Status", "Notes"],
    {"Status": MANUAL_STATUS},
    {"Apply Link": 320, "Why Manual": 260},
)

REJECTED = Tab(
    "Rejected",
    ["Job ID", "Company", "Reason"],
    {},
    {"Job ID": 260, "Company": 220, "Reason": 420},
)

LOGIN = Tab("Login", ["Setting", "Value", "Notes"], {}, {"Setting": 260, "Value": 280, "Notes": 360})

SETTINGS = Tab("Settings", ["Setting", "Value", "What It Does"], {}, {"Setting": 300, "Value": 260, "What It Does": 460})

ALL_TABS = [APPLICATIONS, JOBS, RUN_LOG, EMAIL_UPDATES, QA, MANUAL_APPLY, REJECTED, LOGIN, SETTINGS]

# ---- starting rows ----
LOGIN_ROWS = [
    ["Google sign-in Gmail ID", "", "The Gmail account picked on every \"Continue with Google\" screen."],
    ["Portal email", "", "Used to log in or create accounts on portals without Google sign-in."],
    ["Portal password", "", "One password for every company portal. Make it different from your Gmail password. Keep this sheet private."],
]

DEFAULT_SETTINGS = [
    ["Mode", "DRY RUN", "DRY RUN fills and checks every form but never clicks Submit. Change to SUBMIT after you approve the dry runs."],
    ["Min career-ops score (out of 5)", "4.0", "Jobs scored below this by career-ops are skipped."],
    ["Min ATS score (out of 5)", "3.9", "The tailored resume must score at least this for ATS match."],
    ["Min hiring-manager score (out of 5)", "3.0", "The tailored resume must score at least this from a hiring manager's view."],
    ["Max submissions per run", "100", "Safety cap on applications sent in one run."],
    ["LinkedIn search titles", "", "Comma-separated, e.g. Senior Software Engineer, Backend Engineer"],
    ["LinkedIn locations", "", "Comma-separated, e.g. Bengaluru, Remote"],
    ["LinkedIn job lists", "Jobs based on your preferences, Jobs where you're more likely to hear back, More jobs for you", "LinkedIn's own job lists on linkedin.com/jobs. Each one's \"Show all\" is followed and every job opened. Comma-separated; empty turns lists off."],
    ["LinkedIn list pages per run", "0", "How many pages of each LinkedIn job list to read (25 jobs a page). 0 = every page."],
    ["Max LinkedIn jobs to open per run", "25", "Stop opening LinkedIn job pages after this many in one run; the rest are picked up next run. 0 = no limit."],
    ["Max LinkedIn job age (hours)", "48", "Only LinkedIn jobs posted less than this many hours ago (read from the job card, e.g. \"5 hours ago\", \"1 day ago\"). Older ones are not opened. Jobs that show no age are kept. Empty = no age limit."],
    ["LinkedIn search URLs", "", "Optional: paste full LinkedIn job-search URLs (one per line or comma-separated). Used instead of titles x locations, so LinkedIn's own location IDs (geoId) apply exactly."],
    ["LinkedIn experience level", "Mid-Senior level", "Internship, Entry level, Associate, Mid-Senior level, Director, Executive"],
    ["LinkedIn posted within", "Past 24 hours", "Past 24 hours, Past week or Past month"],
    ["LinkedIn pause between pages (seconds)", "30", "Wait between LinkedIn job pages. The run stops on any LinkedIn warning."],
    ["CAPTCHA wait (minutes)", "10", "How long to wait for you to solve a CAPTCHA before moving the job to Manual Apply."],
    ["Never open sites", "naukri.com, hirist.com, indeed.com", "Comma-separated domains the pipeline never opens. Hirist and Indeed links are also ignored in code (not scored, not on Manual Apply)."],
    ["career-ops folder", "~/career-ops", "Where career-ops is installed on this computer."],
    ["LinkedIn", "YES", "YES: each run also searches LinkedIn (the lists, titles and URLs below). NO: LinkedIn is never opened, whatever those say."],
    ["career-ops portal scan", "YES", "YES: each run also asks career-ops to scan the company portals in its portals.yml."],
    ["AI model", "claude-sonnet-5-5", "Model for resume tailoring, ATS/HM scores, [[AI: ...]] parts and email labels (API credits). Sonnet is the balance of quality and cost; Opus costs several times more."],
    ["AI model for form questions", "claude-haiku-5-5", "Cheaper model for matching form questions to your Q/A answers and picking dropdown options (one short call per form page)."],
    ["AI helps with stuck forms", "YES", "YES: when the normal filler cannot reach a field or find the Next button, Claude points at the right element on the page. It never writes answers and can never click Submit. NO turns it off."],
]

# Common questions, answered once. Answers start empty and NEEDS ANSWER.
SEED_QUESTIONS = [
    ("First Name", "text"), ("Last Name", "text"), ("Full Name", "text"), ("Email", "text"),
    ("Phone", "text"), ("Current Location", "text"), ("LinkedIn Profile", "text"),
    ("GitHub", "text"), ("Website / Portfolio", "text"),
    ("Resume/CV", "file", "", "TAILORED_CV", "TAILORED_CV = the resume PDF built for that company."),
    ("Cover Letter", "file", "", "", "A file path, or set Status to LEAVE BLANK."),
    ("Current Company", "text"), ("Current Title", "text"), ("Total years of experience", "text"),
    ("Current CTC (in LPA)", "text"), ("Expected CTC (in LPA)", "text"), ("Notice period", "text"),
    ("Are you legally authorized to work in India?", "radio", "Yes | No"),
    ("Will you now or in the future require visa sponsorship?", "radio", "Yes | No"),
    ("Are you willing to relocate?", "radio", "Yes | No"),
    ("How did you hear about us?", "dropdown"),
    ("Why do you want to work at this company?", "long text", "",
     "", "Write your own answer. Put [[AI: instruction]] where Claude should add a job-specific part."),
    ("Gender", "dropdown"), ("Veteran Status", "dropdown"), ("Disability Status", "dropdown"),
]


# More common form questions, added to the Q/A tab for you to answer once, up front. They are the ones that
# application forms (Workday, Greenhouse, Lever, Ashby, Oracle) ask again and again. Existing rows are never changed.
EXTRA_SEEDS = [
    ("Middle Name", "text"), ("Preferred first name", "text"),
    ("Address Line 1", "text"), ("Address Line 2", "text"), ("City", "text"), ("State / Province", "text"),
    ("Postal Code", "text"), ("Country", "dropdown"),
    ("Country Phone Code", "dropdown"), ("Phone Device Type", "dropdown"),
    ("Current employment status", "dropdown"),
    ("Highest level of education", "dropdown"), ("School / University", "text"), ("Degree", "text"),
    ("Field of Study", "text"), ("Graduation year", "text"),
    ("Skills", "text"), ("Languages you speak", "text"),
    ("Earliest start date", "text"), ("Preferred work location", "text"),
    ("Can your notice period be bought out or shortened?", "radio", "Yes | No"),
    ("Are you willing to work in shifts?", "radio", "Yes | No"),
    ("Do you have a referral at this company? Referrer name", "text"),
    ("I agree to receive careers emails with news and events", "checkbox (single)"),
]

# Questions only you can answer. Claude never invents these: a form field is filled from them only when it
# asks the same thing (matched by meaning); otherwise the question comes to you. Added to the Q/A tab once,
# so you can answer them all up front.
SENSITIVE_NOTE = "Sensitive: only you answer this. Claude never fills it on its own."
SENSITIVE_SEEDS = [
    ("Current fixed salary (in LPA)", "text"), ("Current variable pay (in LPA)", "text"),
    ("Current RSU / ESOP value per year (in LPA)", "text"),
    ("Are you currently serving notice? If yes, your last working day", "text"),
    ("Date of birth", "date"), ("Nationality", "dropdown"), ("Country of residence", "dropdown"),
    ("Full name as per Aadhaar / PAN / passport", "text"), ("Preferred pronouns", "dropdown"),
    ("Are you at least 18 years old?", "radio", "Yes | No"),
    ("Have you previously worked for this company?", "radio", "Yes | No"),
    ("Have you worked for this company as a contractor or consultant?", "radio", "Yes | No"),
    ("Are you related to anyone who works at this company?", "radio", "Yes | No"),
    ("Are you bound by a non-compete or non-solicitation agreement?", "radio", "Yes | No"),
    ("Have you ever been convicted of a criminal offence?", "radio", "Yes | No"),
    ("Do you consent to a background check?", "radio", "Yes | No"),
    ("Do you agree to the privacy policy / terms and the processing of your data?", "checkbox (single)"),
    ("Would you like to receive job alerts or marketing emails from the company?", "radio", "Yes | No"),
    ("Are you willing to work from the office or hybrid?", "radio", "Yes | No"),
    ("Reason for leaving your current job", "long text"),
    ("Ethnicity / race", "dropdown"), ("Sexual orientation", "dropdown"),
]

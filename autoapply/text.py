"""Text helpers: stable keys for form questions, option matching, [[AI: ...]] slots."""

from __future__ import annotations

import re
import unicodedata

_NOISE = re.compile(r"\((?:required|optional)\)|[*✱]", re.I)
_STOP = set(
    "a an the of to in on for and or your you are is do does did have has with what which please "
    "this that be at as by from if any i we our my me us it".split()
)


def question_key(label: str) -> str:
    """'Current CTC (in LPA)? *' -> 'current ctc in lpa'. Two labels match when keys are equal."""
    s = _NOISE.sub(" ", str(label or ""))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


# Different portals word the same basic question differently ("Name" / "Full Name", "Phone Number" / "Phone").
# canonical_key() maps those wordings to ONE key so a question you answered once is reused everywhere.
# This is an explicit list, not guesswork: anything not listed must match exactly or becomes a new question.
_TRAILING = re.compile(r"\b(strongly preferred|preferred|optional|required|select one|please specify|url|link|"
                       r"profile url|profile link|if any|if applicable)\s*$")
_CANON = [
    (r"(full |legal |full legal |your )?name|name full|your full name", "full name"),
    (r"(mobile|phone|contact|cell)( phone)?( number| no)?|phone number mobile|mobile phone number", "phone"),
    (r"e ?mail( address)?|email id|your email( address)?", "email"),
    (r"linked ?in( profile)?( url)?", "linkedin profile"),
    (r"git ?hub( profile)?( url)?", "github"),
    (r"(personal )?(website|portfolio|blog)( url)?|website portfolio|portfolio website", "website portfolio"),
    (r"resume|cv|resume cv|cv resume|upload (your )?(resume|cv)|attach (your )?(resume|cv)|resume upload", "resume cv"),
    (r"(current )?(location|city)|location city|current city|city of residence|where are you (currently )?(based|located)",
     "current location"),
    (r"(total )?(years of|yrs of) ((work|professional|relevant|industry) )?experience|total (work )?experience"
     r"|total years of (work|professional) experience|how many years of (professional |work )?experience do you have",
     "total years of experience"),
    (r".*\bnotice period\b.*", "notice period"),
    (r"(current|present) (company|employer)( name)?", "current company"),
    (r"(current|present) (job )?(title|designation|role)", "current title"),
    (r".*\b(require|need)s?\b.*\bsponsorship\b.*", "will you now or in the future require visa sponsorship"),
    (r"how did you (hear|learn|find out) about (us|this (job|role|position|opportunity))|source|referral source",
     "how did you hear about us"),
    (r"gender( identity)?", "gender"),
    (r"(veteran|protected veteran) status", "veteran status"),
    (r"disability( status)?", "disability status"),
]
_CANON = [(re.compile(rf"^(?:{a})$"), b) for a, b in _CANON]


def canonical_key(label: str) -> str:
    """question_key(), then known rewordings mapped to one key: 'Phone Number*' -> 'phone'."""
    k = question_key(label)
    for _ in range(2):
        k = _TRAILING.sub("", k).strip()
    for rx, canon in _CANON:
        if rx.match(k):
            return canon
    return k


def display_label(label: str) -> str:
    s = re.sub(r"\s+", " ", str(label or "")).strip()
    s = re.sub(r"\s*[*✱]\s*$", "", s)
    return re.sub(r"\s*\(required\)\s*$", "", s, flags=re.I).strip()


def _tokens(s: str) -> set[str]:
    return {t for t in question_key(s).split() if t and t not in _STOP}


def similarity(a: str, b: str) -> float:
    """Token overlap 0..1. Used only to SUGGEST an answer, never to fill one."""
    A, B = _tokens(a), _tokens(b)
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


def split_choices(answer: str) -> list[str]:
    """'Yes | Yes, I am authorized' -> ['Yes', 'Yes, I am authorized']"""
    return [p.strip() for p in str(answer or "").split("|") if p.strip()]


def match_option(choice: str, options: list[str]) -> str | None:
    """Return the form's own option text matching the user's choice, or None.
    Exact (normalised) match first; then a single option that starts with the choice."""
    c = question_key(choice)
    if not c:
        return None
    keyed = [(o, question_key(o)) for o in options]
    for o, k in keyed:
        if k == c:
            return o
    starts = [o for o, k in keyed if k.startswith(c)]
    if len(starts) == 1:
        return starts[0]
    def bare(x):  # "India +91" against a plain country list, and the other way round
        return question_key(re.sub(r"\s*\(?\+\d[\d\s-]*\)?\s*$", "", x or ""))
    cb = bare(choice)
    if cb:
        same = [o for o in options if bare(o) == cb]
        if len(same) == 1:
            return same[0]
    return None


AI_SLOT = re.compile(r"\[\[\s*AI\s*:\s*(.*?)\]\]", re.I | re.S)


def ai_slots(text: str) -> list[str]:
    return [m.strip() for m in AI_SLOT.findall(str(text or ""))]


def fill_ai_slots(text: str, fills: list[str]) -> str:
    it = iter(fills)
    return AI_SLOT.sub(lambda _m: next(it, ""), str(text))

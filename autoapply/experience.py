"""Years-of-experience gate: skip a job whose minimum required experience is too high.

Rule-based on purpose (no AI): if the text is unclear the job is kept and career-ops scores it.
- The job's OVERALL requirement decides: the highest non-preferred number found, so
  "8+ years in software development; 3+ years with AWS" is 8 (a skill line never lowers it).
- Ranges count by their lower number: "7-10", "7 to 10", "7 - 10 yrs" -> 7.
- "8 plus years" counts as 8; only "is a plus", "would be a plus", "preferred",
  "nice to have" and "bonus" mark a requirement as optional.
- Years must be tied to work ("7+ years of experience", "8+ years in software development"):
  "founded 10 years ago" and "10 years of history" are company facts, not requirements.
"""

from __future__ import annotations

import re

MAX_YEARS = 7                      # a minimum of this many years or more: skipped

# 7, 7+, 7 plus, 7-10, 7 – 10, 7 to 10 ... followed by years/yrs. Group 1 is the lower bound.
_YEARS = re.compile(r"(\d{1,2})\s*(?:\+|plus\b)?\s*(?:[-–—]|to)?\s*(?:\d{1,2})?\s*\+?\s*(?:years?|yrs?)\b", re.I)
_EXPERIENCE = re.compile(r"\bexperience\b|\bexp\b|\bexperienced\b", re.I)
# "8+ years in software development", "3+ years with AWS": a requirement even without the word
# "experience". The years must be followed by what they were spent on.
_SPENT_ON = re.compile(r"^\s*(?:in|with|of|as|building|developing|designing|leading|writing|working)\b", re.I)
# Company facts that happen to mention years.
_COMPANY_FACT = re.compile(r"\bago\b|\bhistory\b|founded|established|anniversary|in business|"
                           r"\bserving\b|\bsince\b|\bold\b", re.I)
_PREFERRED = re.compile(r"(?:is|are|would be)\s+a\s+plus|preferred|nice[\s-]to[\s-]have|bonus", re.I)
_CLAUSE = re.compile(r"[.;\n•·]|(?<=\s)-\s")


def _clause_of(text: str, at: int) -> str:
    """The sentence or bullet the match sits in."""
    start = max((m.end() for m in _CLAUSE.finditer(text, 0, at)), default=0)
    end = next((m.start() for m in _CLAUSE.finditer(text, at)), len(text))
    return text[start:end]


# "Engineer III : Typically 6+ years ..." - a JD that lists the bar for several levels at once.
_LEVEL_LINE = re.compile(r"^[\s·•*\-–]*([A-Za-z][\w ./&()-]{2,60}?)\s*[:\-–—]\s*(?:typically|usually|generally|"
                         r"minimum|min\.?|at least|requires?)?\s*\d{1,2}\s*(?:\+|plus)?\s*(?:[-–—]|to)?\s*\d{0,2}\s*\+?\s*(?:years?|yrs?)\b",
                         re.I | re.M)
_LEVEL_WORD = re.compile(r"\b(engineer|developer|staff|principal|senior|lead|architect|manager|associate|"
                         r"level|band|grade|[ivx]{1,4}|[1-9])\b", re.I)


def _norm_words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (s or "").lower())


def _level_lines(jd_text: str) -> list[tuple[str, str]]:
    """(title, line) for every 'Title : N+ years' line, when the JD lists two or more levels."""
    out = []
    for m in _LEVEL_LINE.finditer(jd_text or ""):
        title = m.group(1).strip()
        if _LEVEL_WORD.search(title) and not _EXPERIENCE.fullmatch(title.strip()):
            line_end = jd_text.find("\n", m.start())
            out.append((title, jd_text[m.start(): line_end if line_end > 0 else len(jd_text)]))
    titles = {t.lower() for t, _ in out}
    return out if len(titles) >= 2 else []


def _for_role(levels: list[tuple[str, str]], role: str) -> str | None:
    """The level line whose title is in the job's own title ("Engineer III, Software" -> "Engineer III")."""
    words = _norm_words(role)
    best = None
    for title, line in levels:
        tw = _norm_words(title)
        n = len(tw)
        if n and any(words[i:i + n] == tw for i in range(len(words) - n + 1)):
            if not best or n > best[0]:
                best = (n, line)
    return best[1] if best else None


def min_years(jd_text: str, role: str = "") -> int | None:
    """The job's overall minimum: the highest requirement it states, or None when it states none.

    A skill-specific line ("3+ years with AWS") never lowers the overall requirement, so the
    highest non-preferred figure is the bar the candidate has to clear.
    """
    if not jd_text:
        return None
    levels = _level_lines(jd_text)
    if levels:
        # The JD lists several levels: only this job's own level line counts. If the job's title names none
        # of them, the level lines are left out (unclear -> keep) and the rest of the JD decides.
        line = _for_role(levels, role)
        if line is not None:
            return min_years(line)
        for _, line in levels:
            jd_text = jd_text.replace(line, " ")
    found: list[int] = []
    for m in _YEARS.finditer(jd_text):
        near = jd_text[max(0, m.start() - 40):m.end() + 60]
        after = jd_text[m.end():m.end() + 30]
        if not (_EXPERIENCE.search(near) or _SPENT_ON.match(after)):
            continue                                   # "founded 10 years ago"
        clause = _clause_of(jd_text, m.start())
        if _COMPANY_FACT.search(clause):
            continue                                   # "10 years of history", "serving India for 12 years"
        if _PREFERRED.search(clause):
            continue                                   # preferred / nice to have / bonus / is a plus
        found.append(int(m.group(1)))
    return max(found) if found else None


def too_senior(jd_text: str, max_years: int = MAX_YEARS, role: str = "") -> tuple[bool, str]:
    """(skip?, one-line reason). Unclear or no years mentioned: keep the job."""
    y = min_years(jd_text, role)
    if y is not None and y >= max_years:
        return True, f"Requires {y}+ years experience"
    return False, ""

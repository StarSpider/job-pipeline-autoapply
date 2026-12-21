"""Decide what goes into every field, using only answers you approved in the Q/A tab."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..sheet.book import Book, Job
from ..text import ai_slots, match_option, split_choices
from .match import is_sensitive, match_fields, pick_options
from .page import Field, PlanItem

CHOICE = {"dropdown", "multi-select", "radio", "checkbox", "buttons", "checkbox (single)"}
MULTI = {"multi-select", "checkbox"}
_YES = ("y", "yes", "true", "agree", "i agree", "checked", "tick")


def fit_amount(answer: str, max_length: int | None) -> str:
    """A saved rupee amount ("1500000") for a short box that cannot hold it (maxlength 3) is a lakhs box:
    send "15" instead of letting the browser silently cut it to "150". Anything else is returned unchanged."""
    s = (answer or "").strip()
    if not max_length or len(s) <= max_length:
        return answer
    digits = re.sub(r"(?i)[,\s\u20b9]|\brs\.?|\binr\b", "", s)
    if not re.fullmatch(r"\d+(\.\d+)?", digits) or float(digits) < 100000:
        return answer
    lakhs = f"{float(digits) / 100000:.2f}".rstrip("0").rstrip(".")
    return lakhs if len(lakhs) <= max_length else answer


@dataclass
class Plan:
    items: list[PlanItem] = field(default_factory=list)
    waiting_on: list[str] = field(default_factory=list)     # Q/A IDs the job waits for
    problems: list[str] = field(default_factory=list)
    new_questions: list[dict] = field(default_factory=list)
    left_blank: list[str] = field(default_factory=list)     # optional fields with no answer: left empty
    notes: list[str] = field(default_factory=list)          # what Claude matched or worked out, for the log

    @property
    def ready(self) -> bool:
        return not self.waiting_on


def build_plan(book: Book, fields: list[Field], job: Job, cv_fill=None, model: str = "") -> Plan:
    """Answers come from your Q/A tab: by exact wording, by a known rewording, or (one Claude call per
    page) by meaning. Optional fields with no answer are left blank; only required ones pause the job."""
    plan = Plan()
    seen_at = f"{job.company} - {job.role}"
    unknown: list[Field] = []
    mismatched: list[tuple[Field, dict, str]] = []

    def wait(qid: str, why: str) -> None:
        if qid not in plan.waiting_on:
            plan.waiting_on.append(qid)
        plan.problems.append(f"{qid} \"{why}\"")

    def blank(f: Field) -> None:
        plan.left_blank.append(f.label)

    def use(f: Field, hit: dict) -> None:
        entry, status, answer = hit["entry"], hit["status"], hit["answer"]
        if status == "LEAVE BLANK":
            if f.required:
                book.touch(entry, f.type, f.options, problem=f"Set to LEAVE BLANK, but {job.company} requires it.")
                wait(entry["id"], f"{f.label}: required at {job.company}")
            else:
                book.touch(entry, f.type, f.options)
            return
        if status != "READY" or not answer.strip():
            book.touch(entry, f.type, f.options)
            if f.required:
                wait(entry["id"], f"{f.label}: no READY answer yet")
            else:
                blank(f)
            return

        if f.type == "file":
            path = job.resume_file if answer.strip().upper() == "TAILORED_CV" else answer.strip()
            if not path or not Path(path).expanduser().exists():
                book.touch(entry, f.type)
                if f.required:
                    wait(entry["id"], f"{f.label}: file not found ({path or 'no tailored resume yet'})")
                else:
                    blank(f)
                return
            book.touch(entry, f.type)
            plan.items.append(PlanItem(f, value=str(Path(path).expanduser()), qa_id=entry["id"]))
            return

        if f.type in CHOICE:
            choices = split_choices(answer)
            if f.type == "checkbox (single)":
                picks = ["Yes" if (choices[0].lower() if choices else "").startswith(_YES) else "No"]
            elif f.type in MULTI:
                picks = list(dict.fromkeys(p for p in (match_option(c, f.options) for c in choices) if p))
            else:
                first = next((p for p in (match_option(c, f.options) for c in choices) if p), None)
                picks = [first] if first else []
            if not picks:
                mismatched.append((f, entry, answer))       # Claude may find the option that means the same
                return
            book.touch(entry, f.type, f.options)
            plan.items.append(PlanItem(f, picks=picks, qa_id=entry["id"]))
            return

        book.touch(entry, f.type)
        if not ai_slots(answer):
            fitted = fit_amount(answer, f.max_length)
            if fitted != answer:
                plan.notes.append(f'"{f.label}": {answer} rupees sent as {fitted} (the box takes {f.max_length} characters, so lakhs)')
                answer = fitted
        plan.items.append(PlanItem(f, value=answer, template=answer if ai_slots(answer) else "", qa_id=entry["id"]))

    resume_uid = _resume_field(fields)

    for f in fields:
        if f.type == "file" and _AUTOFILL.search(f.label or ""):
            continue                                    # "Autofill from resume" helper: not part of the form
        if f.uid == resume_uid and job.resume_file and Path(job.resume_file).exists():
            # The resume field always gets the resume built for this job; it is never a Q/A question.
            plan.items.append(PlanItem(f, value=str(Path(job.resume_file)), qa_id="TAILORED_CV"))
            continue
        if cv_fill:                                     # Workday My Experience: from your resume
            item = cv_fill(f)
            if item:
                plan.items.append(item)
                continue
        hit = book.lookup(f.label)
        if hit:
            use(f, hit)
        else:
            unknown.append(f)

    # ---- fields with no exact match: one Claude call places them by meaning
    if unknown:
        try:
            found = match_fields(model, job.company, unknown, book.questions())
        except Exception as e:                          # Claude unavailable: behave as before, ask
            found = {}
            plan.notes.append(f"Could not match questions by meaning: {str(e)[:120]}")
        by_id = {q["id"]: q for q in book.questions()}
        for f in unknown:
            m = found.get(f.uid)
            if m and m["match_id"] in by_id:
                entry = by_id[m["match_id"]]
                book.add_variant(entry, f.label)
                plan.notes.append(f'"{f.label}" is the same as {entry["id"]} "{entry["question"]}" '
                                  f'(Claude, {m["confidence"]:.2f})')
                use(f, book.lookup(entry["question"]) or {"entry": entry, "target": entry,
                                                           "status": entry["status"], "answer": entry["answer"]})
                continue
            if m and m["derived_value"]:
                entry = book.add_answered(f.label, f.type, f.options, m["derived_value"], seen_at,
                                          note=f"Worked out by Claude from your other answers "
                                               f"(confidence {m['confidence']:.2f}). Correct it here if it is wrong.")
                plan.notes.append(f'"{f.label}" worked out from your answers: {m["derived_value"]} '
                                  f'(Claude, {m["confidence"]:.2f}; saved as {entry["id"]})')
                use(f, {"entry": entry, "target": entry, "status": "READY", "answer": entry["answer"]})
                continue
            if not f.required:
                if is_sensitive(f.label):              # yours to answer some day, but it does not block this job
                    qid = book.add_question(f.label, f.type, f.options, False, seen_at)
                    plan.notes.append(f'Optional sensitive question {qid} "{f.label}" added to Q/A; left blank here')
                blank(f)
                continue
            qid = book.add_question(f.label, f.type, f.options, f.required, seen_at)
            plan.new_questions.append({"id": qid, "question": f.label, "type": f.type, "options": f.options})
            wait(qid, f"{f.label}: new question")

    # ---- READY answers that are not literally among a dropdown's options
    if mismatched:
        try:
            picks = pick_options(model, [{"uid": f.uid, "label": f.label, "answer": a, "options": f.options}
                                         for f, _, a in mismatched])
        except Exception:
            picks = {}
        for f, entry, answer in mismatched:
            if f.uid in picks:
                book.touch(entry, f.type, f.options)
                plan.items.append(PlanItem(f, picks=[picks[f.uid]], qa_id=entry["id"]))
                plan.notes.append(f'"{f.label}": your answer "{answer}" -> option "{picks[f.uid]}" (Claude)')
            elif not f.required:
                book.touch(entry, f.type, f.options)
                blank(f)
            else:
                book.touch(entry, f.type, f.options, problem=(
                    f"At {job.company} none of your choices matched. Options there: "
                    f"{' | '.join(f.options)}. Add the right one to Your Answer with |."))
                wait(entry["id"], f"{f.label}: answer not among the form's options")

    return plan


_AUTOFILL = re.compile(r"auto-?fill|autofill|parse (your )?resume|import (from|your)", re.I)
_RESUME = re.compile(r"\b(resume|r[eé]sum[eé]|cv|curriculum vitae)\b", re.I)
_GENERIC_FILE = re.compile(r"^\s*(attach|attach file|upload|upload file|choose file|browse|drop files? here|file)?\s*[*:]?\s*$", re.I)


def _resume_field(fields: list[Field]) -> str | None:
    """The file field that takes the resume: one labelled resume/CV, else the first unlabeled ("Attach")
    file field when the form has no field labelled resume. A cover-letter field never counts."""
    files = [f for f in fields if f.type == "file" and not _AUTOFILL.search(f.label or "")
             and not re.search(r"cover", f.label or "", re.I)]
    named = next((f for f in files if _RESUME.search(f.label or "")), None)
    if named:
        return named.uid
    generic = next((f for f in files if _GENERIC_FILE.match(f.label or "")), None)
    if generic:
        return generic.uid
    # an oddly labelled upload ("(File size should be <= 2 MB)"): the first file field that is not a cover letter
    return files[0].uid if files else None

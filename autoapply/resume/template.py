"""Reads Resume_Template.tex into the parts a job may change, and writes them back.

Changeable parts (everything else stays byte-for-byte as in the template):
  headline        the line under your name (items separated by |)
  summary         the SUMMARY paragraph
  skills          the items in each SKILLS row (row labels and row order are fixed)
  bullets         the text and order of bullets inside each role / project (the bold label is kept)
  stacks          the order of items in each "Stack:" line (same items only)
  pdfkeywords     the PDF's keyword list
Text is exchanged with Claude as plain text where **word** means bold.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- tex <-> plain
_TEX_ESC = [("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"), ("_", r"\_"),
            ("{", r"\{"), ("}", r"\}"), ("~", r"\textasciitilde{}"), ("^", r"\textasciicircum{}")]


def tex_to_plain(s: str) -> str:
    s = re.sub(r"\\textbf\{([^{}]*)\}", r"**\1**", s)
    s = s.replace(r"\&", "&").replace(r"\%", "%").replace(r"\$", "$").replace(r"\#", "#").replace(r"\_", "_")
    s = s.replace("$|$", "|").replace("---", "—").replace("--", "–")
    s = re.sub(r"\\[a-zA-Z]+\{([^{}]*)\}", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def plain_to_tex(s: str) -> str:
    out = []
    for i, part in enumerate(re.split(r"\*\*", str(s))):
        for a, b in _TEX_ESC:
            part = part.replace(a, b) if a != "\\" else part.replace("\\", "")
        part = part.replace("—", "---").replace("–", "--")
        out.append(f"\\textbf{{{part}}}" if i % 2 and part.strip() else part)
    return re.sub(r"\s+", " ", "".join(out)).strip()


# ------------------------------------------------------------------- the parts
@dataclass
class Bullet:
    id: str
    label: str            # bold lead-in kept as is (may be "")
    text: str             # plain text
    span: tuple[int, int] # position of the whole "\item ..." line in the tex


@dataclass
class Block:
    id: str
    title: str
    bullets: list[Bullet]
    stack: list[str]
    stack_span: tuple[int, int]


@dataclass
class Resume:
    tex: str
    headline: list[str]
    headline_span: tuple[int, int]
    summary: str
    summary_span: tuple[int, int]
    skills: dict[str, list[str]]
    skill_spans: dict[str, tuple[int, int]]
    blocks: list[Block] = field(default_factory=list)
    keywords_span: tuple[int, int] | None = None

    def plain_text(self) -> str:
        """Everything a reader sees, as plain text (used for fact checks and scoring)."""
        body = self.tex[self.tex.find(r"\begin{document}"):]
        body = re.sub(r"\\(roleX|proj|edu|role)\{", " {", body)
        return tex_to_plain(re.sub(r"\\(section|lb|href)\{([^{}]*)\}", r" \2 ", body)).replace("{", " ").replace("}", " ")


def _split_items(s: str) -> list[str]:
    """Split on commas that are not inside parentheses."""
    out, depth, cur = [], 0, ""
    for ch in s:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def parse(tex: str) -> Resume:
    m = re.search(r"\{\\small\\color\{midblue\}\s*(.*?)\s*\}\\\\\[4pt\]", tex, re.S)
    headline = [tex_to_plain(x) for x in m.group(1).split("$|$")] if m else []
    headline_span = m.span(1) if m else (0, 0)

    s = re.search(r"\\section\{SUMMARY\}\s*\{\\small\s*(.*?)\\par\}", tex, re.S)
    summary_span = s.span(1)

    skills, spans = {}, {}
    sk = re.search(r"\\section\{SKILLS\}(.*?)\\section\{", tex, re.S)
    for r in re.finditer(r"\\textbf\{([^{}]+?):\}\s*(.*?)(?=\\\\\[1\.5pt\]|\\par\})", sk.group(1), re.S):
        label = tex_to_plain(r.group(1))
        skills[label] = [tex_to_plain(x) for x in _split_items(r.group(2))]
        spans[label] = (sk.start(1) + r.start(2), sk.start(1) + r.end(2))

    blocks: list[Block] = []
    for n, b in enumerate(re.finditer(
            r"\\(roleX\{([^{}]*)\}\{([^{}]*)\}(?:\{[^{}]*\}){3}|proj\{([^{}]*)\}\{[^{}]*\})\s*\{([^{}]*)\}\s*"
            r"\\begin\{itemize\}(?:\[[^\]]*\])?(.*?)\\end\{itemize\}", tex, re.S), start=1):
        title = tex_to_plain(b.group(2) + " — " + b.group(3)) if b.group(2) else tex_to_plain(b.group(4))
        bid = f"{'E' if b.group(2) else 'P'}{n}"
        bullets = []
        for k, it in enumerate(re.finditer(r"\\item\s+(?:\\lb\{([^{}]*)\}\s*)?(.*?)(?=\n\s*\\item|\s*$)",
                                           b.group(6), re.S), start=1):
            bullets.append(Bullet(f"{bid}.{k}", it.group(1) or "", tex_to_plain(it.group(2)),
                                  (b.start(6) + it.start(), b.start(6) + it.end())))
        blocks.append(Block(bid, title, bullets, [tex_to_plain(x) for x in _split_items(b.group(5))], b.span(5)))

    kw = re.search(r"pdfkeywords=\{([^{}]*)\}", tex)
    return Resume(tex, headline, headline_span, tex_to_plain(s.group(1)), summary_span, skills, spans, blocks,
                  kw.span(1) if kw else None)


def render(r: Resume, edits: dict, keywords: list[str]) -> str:
    """Apply validated edits to the template text. Unknown or missing parts keep the original."""
    repl: list[tuple[int, int, str]] = []
    if edits.get("headline"):
        repl.append((*r.headline_span, " $|$ ".join(plain_to_tex(x) for x in edits["headline"])))
    if edits.get("summary"):
        repl.append((*r.summary_span, plain_to_tex(edits["summary"])))
    for label, items in (edits.get("skills") or {}).items():
        if label in r.skill_spans and items:
            repl.append((*r.skill_spans[label], ", ".join(plain_to_tex(x) for x in items)))
    texts = edits.get("bullets") or {}
    orders = edits.get("bullet_order") or {}
    for b in r.blocks:
        order = orders.get(b.id) or [x.id for x in b.bullets]
        by_id = {x.id: x for x in b.bullets}
        if sorted(order) != sorted(by_id):
            order = [x.id for x in b.bullets]
        lines = []
        for bid in order:
            x = by_id[bid]
            text = plain_to_tex(texts.get(bid, x.text))
            lines.append("\\item " + (f"\\lb{{{x.label}}} " if x.label else "") + text)
        first, last = b.bullets[0].span[0], b.bullets[-1].span[1]
        repl.append((first, last, "\n  ".join(lines)))
        st = (edits.get("stacks") or {}).get(b.id)
        if st and sorted(map(str.lower, st)) == sorted(map(str.lower, b.stack)):
            repl.append((*b.stack_span, ", ".join(plain_to_tex(x) for x in st)))
    if r.keywords_span and keywords:
        repl.append((*r.keywords_span, " ".join(k.replace("{", "").replace("}", "") for k in keywords)))
    out = r.tex
    for a, b, text in sorted(repl, key=lambda t: t[0], reverse=True):
        out = out[:a] + text + out[b:]
    return out

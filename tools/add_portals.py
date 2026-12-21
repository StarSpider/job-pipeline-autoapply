#!/usr/bin/env python3
"""Add the companies found by find_boards.py to career-ops' portals.yml.

    python3 tools/add_portals.py --dry-run
    python3 tools/add_portals.py

Reads tools/boards.tsv, tools/boards2.tsv and tools/boards3.tsv, drops the rows with
no board, keeps one entry per company, skips any company portals.yml already tracks,
and writes the rest into the tracked_companies block, right before `job_boards:`.
portals.yml is copied to portals.yml.bak-<date> first. Nothing else in the file is touched.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sys
from datetime import date
from pathlib import Path

JP = Path(__file__).resolve().parent
CAREER_OPS = Path.home() / "career-ops"

# Boards whose slug looked like a different company's, or that need a better URL.
# They go in switched off, with a note, so a run never reads the wrong company's jobs.
HOLD = {
    "impact analytics", "super money", "eternal zomato", "porter", "pine labs",
    "yes bank", "navi", "zepto", "rapido", "urban company", "m2p fintech",
    "deel", "kraken", "confluent", "atlassian", "american express",
}
# Not worth adding at all.
DROP = {"sap labs india"}

# career-ops reads these board types straight; the rest need its browser extraction.
PLAIN = {"greenhouse", "lever", "ashby", "smartrecruiters", "workable", "bamboohr",
         "recruitee", "pinpoint"}


def key(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def tracked(portals: str) -> set[str]:
    out = set()
    block = portals[portals.index("\ntracked_companies:"):]
    for m in re.finditer(r"^\s*-\s*name:\s*(.+?)\s*$", block, re.M):
        out.add(norm(m.group(1).strip().strip('"\'')))
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--portals", default=str(CAREER_OPS / "portals.yml"))
    a = p.parse_args()

    rows: dict[str, dict] = {}
    # boards3 is looked up from real postings, so it wins over the guessed slugs.
    for fname in ("boards2.tsv", "boards.tsv", "boards3.tsv"):
        f = JP / fname
        if not f.exists():
            print(f"  (no {fname}, skipping)")
            continue
        with open(f, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                if r.get("board_url"):
                    rows[key(r["company"])] = r

    portals_path = Path(a.portals)
    text = portals_path.read_text(encoding="utf-8")
    already = tracked(text)

    add, hold, skip = [], [], []
    for k, r in sorted(rows.items(), key=lambda kv: kv[1]["company"].lower()):
        if k in DROP:
            continue
        if norm(r["company"]) in already:
            skip.append(r["company"])
            continue
        (hold if (k in HOLD or r.get("status") == "check name") else add).append(r)

    def entry(r: dict, on: bool) -> str:
        bits = [f"{r['ats']} board" if r.get("ats") else "career page"]
        if r.get("city"):
            bits.append(r["city"])
        if r.get("india_jobs"):
            bits.append(f"{r['india_jobs']} India role(s) when checked")
        if r.get("matching_jobs"):
            bits.append(f"{r['matching_jobs']} matching backend/Java/payments titles")
        note = ". ".join(bits) + "."
        if not on:
            note += " Switched off because the board may belong to another company - confirm the URL first."
        elif r["ats"] not in PLAIN:
            note += " Needs career-ops browser extraction."
        def q(v: str) -> str:
            return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'

        lines = [f"  - name: {q(r['company'])}",
                 f"    careers_url: {q(r['board_url'])}",
                 f"    notes: {q(note)}",
                 f"    enabled: {'true' if on else 'false'}"]
        return "\n".join(lines)

    block = "\n".join(
        [f"\n  # --- added {date.today().isoformat()}: India and India-hiring companies ---"]
        + [entry(r, True) for r in add]
        + ([f"\n  # --- boards still to confirm, left off ---"] if hold else [])
        + [entry(r, False) for r in hold]
    ) + "\n"

    print(f"{len(add)} to add, {len(hold)} to add switched off, "
          f"{len(skip)} already tracked ({', '.join(skip) if skip else 'none'})\n")
    for r in add:
        print(f"  on   {r['company']:<24} {r['board_url']}")
    for r in hold:
        print(f"  off  {r['company']:<24} {r['board_url']}")

    m = re.search(r"^job_boards:", text, re.M)
    if not m:
        print("\ncould not find the job_boards: line in portals.yml", file=sys.stderr)
        return 1
    new = text[: m.start()].rstrip("\n") + "\n" + block + "\n" + text[m.start():]

    if a.dry_run:
        print(f"\ndry run: nothing written. {len(new.splitlines())} lines after the change "
              f"({len(text.splitlines())} now)")
        return 0

    backup = portals_path.with_suffix(f".yml.bak-{date.today().isoformat()}")
    shutil.copy2(portals_path, backup)
    portals_path.write_text(new, encoding="utf-8")
    print(f"\nwritten. backup at {backup}")
    try:
        import yaml
        d = yaml.safe_load(new)
        tc = d.get("tracked_companies") or []
        print(f"portals.yml parses: {len(tc)} companies, "
              f"{sum(1 for c in tc if c.get('enabled'))} switched on")
    except ImportError:
        print("install pyyaml to have the file checked automatically")
    except Exception as e:
        print(f"WARNING: portals.yml no longer parses ({e}). Restore with:\n"
              f"  cp {backup} {portals_path}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

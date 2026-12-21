"""Control panel backend (FastAPI). Serves the React page and runs the pipeline in a background thread.

    python -m autoapply panel                 start on http://<this Mac>:8790 (Mac + phone on the same Wi-Fi)
    python -m autoapply panel --set-pin       choose the PIN

Everything except the PIN screen needs a session from POST /api/login.
Live updates use Server-Sent Events at /api/events.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from ..config import LOCAL_LOG_DIR, PROJECT_DIR, load_state, save_state

DIST = PROJECT_DIR / "panel" / "dist"
STEPS = ["Find jobs", "Route", "Score", "Log in", "Fill", "Check", "Submit"]
STAGE_TO_STEP = {"Track replies": "Find jobs"}


# ------------------------------------------------------------------ PIN
def hash_pin(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 200_000).hex()


def set_pin(pin: str) -> None:
    if not re.fullmatch(r"\d{4,8}", pin):
        raise ValueError("PIN must be 4 to 8 digits")
    salt = secrets.token_hex(8)
    state = load_state()
    state["panel_pin"] = {"salt": salt, "hash": hash_pin(pin, salt)}
    save_state(state)


def check_pin(pin: str) -> bool:
    p = load_state().get("panel_pin")
    return bool(p) and secrets.compare_digest(hash_pin(pin, p["salt"]), p["hash"])


# ------------------------------------------------------------------ live state
class Live:
    """What the page shows right now, built from the run log's events."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.events: deque[dict] = deque(maxlen=400)
        self.seq = 0
        self.subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self.reset(running=False, mode="")

    def reset(self, running: bool, mode: str) -> None:
        self.running, self.mode = running, mode
        self.step, self.job, self.alert, self.counts, self.stopped = "", {}, None, {}, ""
        self.scoring = None
        self.portals = None

    def snapshot(self) -> dict:
        with self.lock:
            return {"running": self.running, "mode": self.mode, "step": self.step, "steps": STEPS,
                    "job": self.job, "alert": self.alert, "counts": self.counts, "stopped": self.stopped,
                    "scoring": self.scoring, "portals": self.portals, "seq": self.seq}

    def on_event(self, ev: dict) -> None:
        if ev.get("kind") == "portals":                 # company-by-company scan view: kept, sent, not a log line
            with self.lock:
                self.portals = {k: ev.get(k) for k in ("state", "started", "total", "companies", "new")}
                subs = list(self.subscribers)
            for loop, q in subs:
                loop.call_soon_threadsafe(q.put_nowait, {**ev, "seq": 0})
            return
        if ev.get("kind") == "scoring":                # job-by-job scoring view: kept, sent, not a log line
            with self.lock:
                self.scoring = {k: ev.get(k) for k in ("jobs", "done", "total", "time")}
                subs = list(self.subscribers)
            for loop, q in subs:
                loop.call_soon_threadsafe(q.put_nowait, {**ev, "seq": 0})
            return
        with self.lock:
            self.seq += 1
            ev = {**ev, "seq": self.seq}
            self.events.append(ev)
            kind, text = ev.get("kind"), ev.get("text", "")
            if kind == "run_start":
                self.counts, self.job, self.alert, self.scoring, self.portals = {}, {}, None, None, None
            elif kind == "job":
                self.job = {"company": ev.get("company"), "role": ev.get("role"), "job_id": ev.get("job_id"),
                            "site": "", "page": "", "career_ops": None, "ats": None, "hm": None}
                self.step = "Route"
            elif kind == "alert":
                self.alert = {"kind": ev["alert"], "message": ev["message"]} if ev.get("alert") else None
            elif kind == "run_end":
                self.counts = ev.get("counts", self.counts)
            if ev.get("stage"):
                self.step = STAGE_TO_STEP.get(ev["stage"], ev["stage"])
            j = self.job
            if j:
                if m := re.search(r"Opening (\S+)", text):
                    j["site"] = re.sub(r"^https?://(www\.)?", "", m.group(1)).split("/")[0]
                if m := re.search(r"Page (\d+):", text):
                    j["page"] = m.group(1)
                if m := re.search(r"career-ops (\d+(?:\.\d+)?)", text):
                    j["career_ops"] = float(m.group(1))
                if m := re.search(r"Scores: ATS (\d+(?:\.\d+)?), HM (\d+(?:\.\d+)?)", text):
                    j["ats"], j["hm"] = float(m.group(1)), float(m.group(2))
                if m := re.search(r"Result: ([A-Z ()a-z]+?):", text):
                    j["result"] = m.group(1)
                    key = {"APPLIED": "applied", "READY TO SUBMIT (dry run)": "ready (dry run)",
                           "WAITING ON YOUR ANSWERS": "waiting", "MANUAL APPLY": "manual", "SKIPPED": "skipped",
                           "FAILED": "failed", "ALREADY APPLIED": "already applied"}.get(m.group(1).strip())
                    if key:
                        self.counts[key] = self.counts.get(key, 0) + 1
            subs = list(self.subscribers)
        for loop, q in subs:
            loop.call_soon_threadsafe(q.put_nowait, ev)


# ------------------------------------------------------- runs started elsewhere
def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, TypeError, ValueError):
        return False


class ExternalFollower(threading.Thread):
    """Shows a run started from the Terminal (`python -m autoapply run` or `fill`) in the panel, live.

    Every RunLogger mirrors its events to logs/live-events.jsonl; this reads new lines once a second and feeds
    them to the same Live state the panel's own runs use. Runs started from the panel itself are ignored here
    (same pid), so nothing is counted twice. A run from another process can be watched but not stopped here."""

    def __init__(self, live: "Live", runner: "Runner", path: Path):
        super().__init__(daemon=True, name="panel-external-follower")
        self.live, self.runner, self.path = live, runner, Path(path)
        self.offset: int | None = None
        self.ext_pid = None

    def run(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:
                pass
            time.sleep(1)

    def _read_new(self) -> list[dict]:
        size = self.path.stat().st_size if self.path.exists() else 0
        if self.offset is None:                      # panel just started: join a run that is still going
            self.offset = 0
            last = self._last_event()
            if not (last and last.get("pid") != os.getpid() and _pid_alive(last.get("pid"))
                    and last.get("kind") != "run_end"):
                self.offset = size
                return []
        if size < self.offset:                       # a new run emptied the file
            self.offset = 0
        if size == self.offset:
            return []
        with self.path.open("rb") as f:
            f.seek(self.offset)
            chunk = f.read()
        end = chunk.rfind(b"\n") + 1
        self.offset += end
        out = []
        for line in chunk[:end].decode("utf-8", "replace").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out

    def _last_event(self) -> dict | None:
        try:
            lines = self.path.read_text(encoding="utf-8").strip().splitlines()
            return json.loads(lines[-1]) if lines else None
        except Exception:
            return None

    def tick(self) -> None:
        for ev in self._read_new():
            pid = ev.pop("pid", None)
            if pid == os.getpid() or self.runner.busy():
                continue
            kind = ev.get("kind")
            if kind == "run_start":
                self.live.reset(running=True, mode=str(ev.get("mode", "")))
                self.ext_pid = pid
            elif not self.live.running and kind not in ("run_end", "idle") and _pid_alive(pid):
                self.live.running, self.ext_pid = True, pid
            self.live.on_event(ev)
            if kind == "run_end":
                self.live.running, self.ext_pid = False, None
        if self.ext_pid and not self.runner.busy() and not _pid_alive(self.ext_pid):
            self.live.running, self.ext_pid = False, None
            self.live.on_event({"kind": "idle", "text": "Pipeline idle", "time": datetime.now().isoformat(timespec="seconds")})


# ------------------------------------------------------------------ runner
class Runner:
    """Runs the pipeline in its own thread (Playwright needs its own thread)."""

    def __init__(self, live: Live, book_factory, run_fn):
        self.live = live
        self.book_factory = book_factory     # () -> (book, log, gmail)
        self.run_fn = run_fn                 # (book, log, gmail, dry_run, stop_event, continue_event) -> dict
        self.thread: threading.Thread | None = None
        self.stop = threading.Event()
        self.cont = threading.Event()

    def busy(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def start(self, dry_run: bool, review: bool = False) -> None:
        if self.busy():
            raise RuntimeError("A run is already in progress")
        self.stop.clear()
        self.cont.clear()
        self.live.reset(running=True, mode="REVIEW" if review else ("DRY RUN" if dry_run else "SETTINGS"))
        self.thread = threading.Thread(target=self._go, args=(dry_run, review), daemon=True)
        self.thread.start()

    def _go(self, dry_run: bool, review: bool = False) -> None:
        try:
            book, log, gmail = self.book_factory()
            log.listeners.append(self.live.on_event)
            self.live.mode = "REVIEW" if review else ("DRY RUN" if dry_run or not book.settings().submit else "SUBMIT")
            res = self.run_fn(book, log, gmail, dry_run, self.stop, self.cont, **({"review": True} if review else {}))
            self.live.stopped = (res or {}).get("stopped", "")
            log.sync()
        except Exception as e:
            self.live.on_event({"kind": "step", "text": f"Run failed: {type(e).__name__}: {e}", "ok": False,
                                "time": datetime.now().isoformat(timespec="seconds")})
            self.live.stopped = str(e)
        finally:
            self.live.running = False
            self.live.on_event({"kind": "idle", "text": "Pipeline idle", "time": datetime.now().isoformat(timespec="seconds")})

    def continue_after_captcha(self) -> None:
        self.cont.set()


# ------------------------------------------------------------------ history
def run_history(log_dir: Path | None = None, limit: int = 30) -> list[dict]:
    log_dir = log_dir or LOCAL_LOG_DIR
    runs = []
    for f in sorted(log_dir.glob("????-??.log"), reverse=True):
        cur = None
        for line in f.read_text(encoding="utf-8").splitlines():
            if m := re.match(r"## Run (\S+ \S+) · (.+?) · run (\S+)", line):
                cur = {"started": m.group(1), "mode": m.group(2), "id": m.group(3), "summary": "", "ended": ""}
                runs.append(cur)
            elif cur and "Run summary:" in line:
                cur["summary"] = line.split("Run summary:", 1)[1].strip()
                cur["ended"] = line[:8]
    runs.sort(key=lambda r: r["id"], reverse=True)
    return runs[:limit]


# ------------------------------------------------------------------ app
def create_app(book_factory, run_fn, *, sheet_book=None, follow_dir: Path | None = None) -> FastAPI:
    """book_factory/run_fn are injected so tests can run without Google or a browser.
    sheet_book: () -> Book for read-only views (applications, jobs, today's counts)."""
    app = FastAPI(title="Job auto-apply control panel", docs_url=None, redoc_url=None)
    live = Live()
    runner = Runner(live, book_factory, run_fn)
    sessions: dict[str, float] = {}
    fails: deque[float] = deque(maxlen=10)
    app.state.live, app.state.runner = live, runner
    if follow_dir is not None:                    # production only: also show runs started from the Terminal
        ExternalFollower(live, runner, Path(follow_dir) / "live-events.jsonl").start()

    def auth(session: str | None = Cookie(default=None)) -> None:
        if not session or sessions.get(session, 0) < time.time():
            raise HTTPException(401, "Enter your PIN")

    @app.post("/api/login")
    async def login(body: dict, response: Response):
        recent = [t for t in fails if t > time.time() - 300]
        if len(recent) >= 5:
            raise HTTPException(429, "Too many wrong PINs. Try again in 5 minutes.")
        if not check_pin(str(body.get("pin", ""))):
            fails.append(time.time())
            raise HTTPException(401, "Wrong PIN")
        token = secrets.token_urlsafe(24)
        sessions[token] = time.time() + 12 * 3600
        response.set_cookie("session", token, httponly=True, samesite="strict", max_age=12 * 3600)
        return {"ok": True}

    @app.get("/api/status", dependencies=[Depends(auth)])
    async def status():
        return live.snapshot()

    @app.get("/api/log", dependencies=[Depends(auth)])
    async def recent_log():
        return list(live.events)[-200:]

    @app.post("/api/start", dependencies=[Depends(auth)])
    async def start(body: dict | None = None):
        try:
            runner.start(dry_run=bool((body or {}).get("dry_run")), review=bool((body or {}).get("review")))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        return {"ok": True}

    @app.post("/api/stop", dependencies=[Depends(auth)])
    async def stop():
        if not runner.busy():
            return {"ok": True}
        runner.stop.set()
        live.on_event({"kind": "step", "text": "Stopping: career-ops and the browser are being closed",
                       "time": datetime.now().isoformat(timespec="seconds")})
        return {"ok": True}

    @app.post("/api/continue", dependencies=[Depends(auth)])
    async def cont():
        runner.continue_after_captcha()
        return {"ok": True}

    def _book():
        return sheet_book() if sheet_book else book_factory()[0]

    @app.post("/api/retry", dependencies=[Depends(auth)])
    async def retry(body: dict):
        """Mark Jobs-tab rows RETRY: one job (job_id) or every FAILED job from today (all_failed)."""
        book = await asyncio.to_thread(_book)
        rows = book.store.rows("Jobs", refresh=True)
        today = datetime.now().strftime("%Y-%m-%d")
        n = 0
        for r in rows:
            hit = (body.get("job_id") and r["Job ID"] == body["job_id"]) or \
                  (body.get("all_failed") and r["Status"] == "FAILED" and r["Last Run"].startswith(today))
            if hit:
                book.store.update("Jobs", r["_row"], {"Status": "RETRY"})
                n += 1
        book.flush()
        return {"marked": n}

    @app.get("/api/today", dependencies=[Depends(auth)])
    async def today_counts():
        book = await asyncio.to_thread(_book)
        today = datetime.now().strftime("%Y-%m-%d")
        rows = [r for r in book.store.rows("Jobs", refresh=True) if r["Last Run"].startswith(today)]
        c: dict[str, int] = {}
        for r in rows:
            c[r["Status"]] = c.get(r["Status"], 0) + 1
        applied = sum(1 for a in book.applications() if a["Applied Date"] == today and a["Applied"] == "Automatic")
        s = book.settings()
        recent = sorted(rows, key=lambda r: r["Last Run"], reverse=True)[:20]
        outcomes = {a["Job ID"]: a["Outcome"] for a in book.applications()}
        return {"by_status": c, "submitted_today": applied, "max_submissions": s.max_submissions,
                "mode": "SUBMIT" if s.submit else "DRY RUN",
                "recent": [{"job_id": r["Job ID"], "company": r["Company"], "role": r["Role"], "site": r["Site"],
                            "status": r["Status"], "detail": r["Detail"][:200], "outcome": outcomes.get(r["Job ID"], "")}
                           for r in recent]}

    @app.get("/api/history", dependencies=[Depends(auth)])
    async def history():
        book = await asyncio.to_thread(_book)
        apps = [{"job_id": a["Job ID"], "company": a["Company"], "role": a["Role"], "applied": a["Applied"],
                 "date": a["Applied Date"], "outcome": a["Outcome"], "outcome_date": a["Outcome Date"],
                 "confirmation": a["Confirmation Received"], "ats": a["ATS Score /5"], "hm": a["HM Score /5"],
                 "career_ops": a["career-ops Score /5"], "url": a["Job URL"]} for a in book.applications()]
        apps.sort(key=lambda a: a["date"], reverse=True)
        return {"runs": run_history(), "applications": apps}

    @app.get("/api/events")
    async def events(request: Request, session: str | None = Cookie(default=None), since: int = 0, limit: int = 0):
        auth(session)
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()
        live.subscribers.append((loop, q))

        async def gen():
            sent = 0
            try:
                for ev in list(live.events):
                    if ev["seq"] > since:
                        yield f"data: {json.dumps(ev)}\n\n"
                        sent += 1
                        if limit and sent >= limit:
                            return
                while not await request.is_disconnected():
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(ev)}\n\n"
                        sent += 1
                        if limit and sent >= limit:
                            return
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"
            finally:
                live.subscribers.remove((loop, q))

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    if DIST.exists():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

        @app.get("/{path:path}")
        async def spa(path: str):
            return FileResponse(DIST / "index.html")

    return app


# ------------------------------------------------------------------ real wiring
def production_app() -> FastAPI:
    """Wires the panel to Google, the pipeline's Chrome and the real run()."""
    from .. import __main__ as cli
    from ..auth.walls import WallHandler
    from ..browser import pipeline_browser
    from ..careerops import CareerOps
    from ..run import run

    def book_factory():
        book, log, _ = cli.open_book_and_log(offline=False)
        return book, log, cli.GMAIL["client"]

    def run_fn(book, log, gmail, dry_run, stop, cont, review=False):
        def review_wait(message):
            """Review mode: show a message, wait for the Continue button. False if you pressed Stop."""
            cont.clear()
            log.alert("review", message)
            while not stop.is_set():
                if cont.wait(1):
                    cont.clear()
                    log.alert("", "Continuing")
                    return True
            log.alert("", "Run stopped")
            return False

        def continue_once():
            if cont.is_set():
                cont.clear()
                return True
            return False
        s = book.settings()
        with pipeline_browser(headless=False) as browser:
            try:
                return run(book, log, browser, careerops=CareerOps(s.career_ops_dir, log, should_stop=stop.is_set),
                           gmail=gmail, submit=False if dry_run else None, should_stop=stop.is_set,
                           captcha_continue=continue_once, review=review, review_wait=review_wait,
                           wall_handler_factory=lambda ctx: WallHandler(ctx, gmail))
            except Exception as e:
                if not stop.is_set():
                    raise
                # Stop closed the page mid-step (Playwright TargetClosedError): that is the stop,
                # not a failure.
                log.step(f"Run stopped by you ({type(e).__name__})", stage="Submit")
                return {"stopped": "by you"}

    cache = {}

    def sheet_book():
        if "book" not in cache:
            from .. import google_auth
            from ..config import SHEET_TITLE
            from ..sheet.book import Book
            from ..sheet.store import GoogleSheetStore
            creds = google_auth.credentials(interactive=False)
            cache["book"] = Book(GoogleSheetStore(google_auth.spreadsheet(creds, SHEET_TITLE)))
        return cache["book"]

    return create_app(book_factory, run_fn, sheet_book=sheet_book, follow_dir=LOCAL_LOG_DIR)

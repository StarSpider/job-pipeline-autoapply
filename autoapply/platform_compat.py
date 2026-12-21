"""Small differences between macOS, Linux and Windows, kept in one place."""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


def _utf8_defaults() -> None:
    """Windows opens text files in the legacy code page (cp1252) unless told otherwise. Resumes, logs and job
    descriptions contain characters outside it, so make UTF-8 the default for Path.read_text/write_text and for
    the console. Other systems already default to UTF-8, so nothing changes there."""
    if not IS_WIN:
        return
    os.environ.setdefault("PYTHONUTF8", "1")          # child Python processes
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    _read, _write = pathlib.Path.read_text, pathlib.Path.write_text

    def read_text(self, encoding=None, errors=None):
        return _read(self, encoding=encoding or "utf-8", errors=errors)

    def write_text(self, data, encoding=None, errors=None, newline=None):
        try:
            return _write(self, data, encoding=encoding or "utf-8", errors=errors, newline=newline)
        except TypeError:                              # Python < 3.10 has no newline argument
            return _write(self, data, encoding=encoding or "utf-8", errors=errors)

    pathlib.Path.read_text, pathlib.Path.write_text = read_text, write_text


_utf8_defaults()


def popen_group_kwargs() -> dict:
    """Start a child in its own process group, so Stop can end the whole worker tree."""
    if IS_WIN:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def kill_tree(p: subprocess.Popen, force: bool = False) -> None:
    """End a child and everything it started."""
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, timeout=20)
        else:
            import signal
            os.killpg(os.getpgid(p.pid), signal.SIGKILL if force else signal.SIGTERM)
    except Exception:
        try:
            p.kill()
        except Exception:
            pass


def bash_exe() -> str:
    """The bash that runs career-ops' batch scripts. On Windows use Git for Windows' bash, not the WSL launcher
    in System32 (that one runs inside another Linux with other paths)."""
    if IS_WIN:
        for root in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
            cand = os.path.join(root, "Git", "bin", "bash.exe")
            if os.path.exists(cand):
                return cand
        found = shutil.which("bash")
        if found and "system32" not in found.lower():
            return found
    return "bash"


def kill_browser_hint() -> str:
    """The command that closes a leftover pipeline browser that still holds the profile."""
    if IS_WIN:
        return 'taskkill /F /IM chrome.exe /FI "WINDOWTITLE ne ''" (or close the pipeline browser window)'
    return "pkill -f job_pipeline/browser-profile"


def install_hint(what: str) -> str:
    """Platform-specific install command for the tools doctor checks."""
    hints = {
        "python": {"darwin": "brew install python@3.12, then recreate .venv",
                   "win32": "winget install Python.Python.3.12, then recreate .venv", "linux": "install python3.12"},
        "node": {"darwin": "brew install node", "win32": "winget install OpenJS.NodeJS.LTS",
                 "linux": "install Node.js 18+"},
        "latex": {"darwin": "brew install --cask basictex, open a new terminal, then step 4's tlmgr line",
                  "win32": "winget install MiKTeX.MiKTeX (let it install missing packages on the fly)",
                  "linux": "sudo apt install texlive-latex-extra lmodern"},
        "pkgs": {"darwin": "source .venv/bin/activate && pip install -r requirements.txt",
                 "win32": r".venv\Scripts\activate && pip install -r requirements.txt",
                 "linux": "source .venv/bin/activate && pip install -r requirements.txt"},
        "apikey": {"darwin": "echo 'export ANTHROPIC_API_KEY=sk-ant-...' >> ~/.zshrc && source ~/.zshrc",
                   "win32": 'setx ANTHROPIC_API_KEY "sk-ant-..."  (then open a new terminal)',
                   "linux": "echo 'export ANTHROPIC_API_KEY=sk-ant-...' >> ~/.bashrc && source ~/.bashrc"},
        "claude": {"darwin": "curl -fsSL https://claude.ai/install.sh | bash",
                   "win32": "irm https://claude.ai/install.ps1 | iex", "linux": "curl -fsSL https://claude.ai/install.sh | bash"},
    }
    key = "darwin" if IS_MAC else "win32" if IS_WIN else "linux"
    return hints[what][key]

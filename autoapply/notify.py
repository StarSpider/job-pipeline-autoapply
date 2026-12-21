"""Desktop notifications for things that need you: CAPTCHA, account needed, LinkedIn warning.
macOS: Notification Centre with a sound. Windows: a tray balloon. Linux: notify-send. Never raises."""

from __future__ import annotations

import subprocess
import sys


def notify(title: str, message: str) -> None:
    try:
        if sys.platform == "darwin":
            esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
            script = f'display notification "{esc(message)}" with title "{esc(title)}" sound name "Glass"'
            subprocess.run(["osascript", "-e", script], check=False, timeout=10)
        elif sys.platform == "win32":
            q = lambda s: s.replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
                  "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; "
                  f"$n.BalloonTipTitle = '{q(title)}'; $n.BalloonTipText = '{q(message)}'; $n.Visible = $true; "
                  "$n.ShowBalloonTip(10000); [System.Media.SystemSounds]::Asterisk.Play(); Start-Sleep -Seconds 6; $n.Dispose()")
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.run(["notify-send", title, message], check=False, timeout=10)
    except Exception:
        pass

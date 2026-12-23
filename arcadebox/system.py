"""The few things Arcade Box does to the machine itself."""
import os
import re
import subprocess
import sys
from pathlib import Path

from .paths import APP_DIR


def _git(*args, timeout=10):
    return subprocess.run(["git", "-C", str(APP_DIR), *args], capture_output=True, text=True,
                          timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})


def guess_github_user():
    """Whoever this copy of Arcade Box was cloned from."""
    try:
        url = _git("remote", "get-url", "origin").stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    match = re.search(r"github\.com[:/]([A-Za-z0-9-]+)/", url)
    return match.group(1) if match else ""


def update_app():
    """Returns (changed, message)."""
    try:
        before = _git("rev-parse", "HEAD").stdout
        result = _git("pull", "--ff-only", timeout=120)
        if result.returncode:
            return False, "Couldn't update. Check the internet connection."
        if _git("rev-parse", "HEAD").stdout == before:
            return False, "Arcade Box is already up to date."
        return True, "Updated!"
    except (OSError, subprocess.SubprocessError):
        return False, "Couldn't update. Try again later."


def autostart_file():
    config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config) / "autostart" / "arcade-box.desktop"


def autostart_on():
    return autostart_file().exists()


def set_autostart(on):
    path = autostart_file()
    if on:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[Desktop Entry]\nType=Application\nName=Arcade Box\n"
                        f'Exec="{APP_DIR / "run.sh"}"\n')
    else:
        path.unlink(missing_ok=True)


def restart():
    os.chdir(APP_DIR)
    os.execv(sys.executable, [sys.executable, "-m", "arcadebox", *sys.argv[1:]])

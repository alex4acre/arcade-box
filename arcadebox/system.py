"""The few things Arcade Box does to the machine itself."""
import importlib.util
import os
import re
import shutil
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


def missing_packages():
    """Is there something install.sh would add?"""
    return not (shutil.which("node") or shutil.which("nodejs")) or importlib.util.find_spec("numpy") is None


def update_ready():
    """Is there a newer version, or an update that still needs its install step?"""
    try:
        if _git("fetch", "--quiet", timeout=60).returncode == 0:
            count = _git("rev-list", "--count", "HEAD..@{upstream}").stdout.strip()
            if count.isdigit() and int(count):
                return True
    except (OSError, subprocess.SubprocessError):
        pass    # offline: look again later
    return missing_packages()


def update_app(progress=lambda text: None):
    """Download the new version and install what it needs.

    Returns (restart, message). If the new version can't start, the old one
    is put back.
    """
    try:
        progress("Downloading the update...")
        before = _git("rev-parse", "HEAD").stdout.strip()
        if _git("pull", "--ff-only", timeout=300).returncode:
            return False, "Couldn't update. Check the internet connection."
        changed = _git("rev-parse", "HEAD").stdout.strip() != before
        if not changed and not missing_packages():
            return False, "Arcade Box is already up to date."
        if changed:
            check = subprocess.run([sys.executable, "-c", "import arcadebox.app"], cwd=APP_DIR,
                                   capture_output=True, timeout=120)
            if check.returncode:
                _git("reset", "--keep", before)
                return False, "The new version has a problem, so this one was kept."
        progress("Installing. This can take a few minutes...")
        # There's no terminal to type a password in, so sudo mustn't ask for one.
        result = subprocess.run(["sh", str(APP_DIR / "install.sh")], cwd=APP_DIR, capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=1800,
                                env={**os.environ, "ARCADE_SUDO": "sudo -n"})
        if result.returncode or missing_packages():
            return False, ("Almost done, but the install step didn't finish. In a terminal, run: "
                           f"{APP_DIR / 'install.sh'}")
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

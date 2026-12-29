"""The few things Arcade Box does to the machine itself."""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .paths import APP_DIR, data_dir

PI_UPDATES_SCRIPT = Path(__file__).resolve().parent / "pi_updates.sh"
UNATTENDED = Path("/usr/bin/unattended-upgrade")
UPDATED_STAMP = Path("/var/lib/apt/periodic/upgrade-stamp")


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


def _download(timeout):
    """Get the newest version, without installing it. False when offline."""
    try:
        return _git("fetch", "--quiet", timeout=timeout).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _downloaded():
    """Is there a newer version on this Pi, waiting to be installed?"""
    try:
        count = _git("rev-list", "--count", "HEAD..@{upstream}").stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return count.isdigit() and int(count) > 0


def update_ready():
    """Download a newer version if there is one. Is there something to install, from now or before?"""
    _download(300)
    return _downloaded() or missing_packages()


def update_app(progress=lambda text: None):
    """Install the new version and what it needs. It's usually downloaded already, and then this works offline too.

    Returns (restart, message). If the new version can't start, the old one
    is put back.
    """
    try:
        before = _git("rev-parse", "HEAD").stdout.strip()
        if _downloaded():
            progress("Installing the update...")
            _download(15)       # there may be an even newer one, but don't wait long for it
        else:
            progress("Looking for an update...")
            if not _download(300):
                return False, "Couldn't update. Check the internet connection."
        if _git("merge", "--ff-only", "@{upstream}", timeout=120).returncode:
            return False, "Couldn't update: Arcade Box's own files were changed on this Pi."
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


@dataclass
class PiUpdates:
    """The operating system's automatic updates."""
    on: bool
    restart: bool   # at 4 AM, when an update needs it
    last: str       # the day they last ran


def pi_updates():
    """The settings now in use, or None if this computer doesn't use apt."""
    if not shutil.which("apt-get"):
        return None
    try:
        dump = subprocess.run(["apt-config", "dump"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    values = dict(re.findall(r'^(\S+) "(.*)";$', dump, re.M))
    on = UNATTENDED.exists() and values.get("APT::Periodic::Unattended-Upgrade", "0") not in ("", "0")
    restart = values.get("Unattended-Upgrade::Automatic-Reboot", "").lower()
    try:
        last = time.strftime("%d %b %Y", time.localtime(UPDATED_STAMP.stat().st_mtime))
    except OSError:
        last = ""
    # Restarting is the default until someone chooses.
    return PiUpdates(on, restart in ("true", "1", "yes") if on or restart else True, last)


def needs_password():
    """Does sudo want a password? Raspberry Pi OS can be set up either way."""
    try:
        return subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=30).returncode != 0
    except (OSError, subprocess.SubprocessError):
        return True


def set_pi_updates(on, restart, password=None):
    """Returns (worked, message). The password goes to sudo and isn't kept."""
    sudo = ["sudo", "-n"] if password is None else ["sudo", "-S", "-k", "-p", ""]
    typed = None if password is None else (password + "\n").encode()

    def run(command, output, timeout):
        # its own session, so closing Arcade Box can't cut an install short
        return subprocess.run(sudo + command, input=typed, stdout=output, stderr=subprocess.STDOUT,
                              timeout=timeout, start_new_session=True).returncode == 0
    log = data_dir() / "logs" / "pi-updates.log"
    try:
        if not run(["true"], subprocess.DEVNULL, 60):
            return False, "That password didn't work." if password is not None else "The Pi didn't allow that."
        log.parent.mkdir(exist_ok=True)
        with open(log, "wb") as output:
            worked = run(["sh", str(PI_UPDATES_SCRIPT), "on" if on else "off",
                          "restart" if restart else "no-restart"], output, 1800)
    except (OSError, subprocess.SubprocessError):
        worked = False
    if not worked:
        return False, "Couldn't change that. Check the internet connection and try again."
    return True, "Automatic Pi updates are " + ("on." if on else "off.")


class PowerError(Exception):
    """A problem worded so it can go straight on the screen."""


def power_off(restart=False):
    """Shut down properly, so nothing on the SD card gets damaged."""
    what = "reboot" if restart else "poweroff"
    # Whoever sits at the Pi may do this. The second is for when someone else is logged in too.
    for command in (["systemctl", "--no-ask-password", what], ["sudo", "-n", "systemctl", what]):
        try:
            if subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, timeout=30).returncode == 0:
                return
        except (OSError, subprocess.SubprocessError):
            pass
    raise PowerError(f"This Pi won't let Arcade Box {'restart' if restart else 'shut'} it{'' if restart else ' down'}. "
                     "Use Exit to desktop and the desktop's menu.")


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

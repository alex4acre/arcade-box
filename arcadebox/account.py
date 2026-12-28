"""Signing in to GitHub with a short code, so private games show up too.

The TV shows the code and somebody types it on GitHub's own site. What comes back
can only read the repositories they chose there. It's kept in a file that only this
user of the Pi can open, and only ever goes to github.com and api.github.com.
"""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .paths import data_dir, read_json, write_json

# Of the GitHub App (see README). Not a secret. Without one, there's no signing in.
CLIENT_ID = "Iv23liYLgpubxVmKNIoo"
SITE = "https://github.com/login"
DEVICE_PAGE = "github.com/login/device"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
EARLY = 300     # seconds before the end to get a new token
lock = threading.Lock()


class AccountError(Exception):
    """A problem worded so it can go straight on the screen."""


@dataclass
class Code:
    text: str       # what to type
    device: str
    interval: float
    ends: float


def login_file():
    return data_dir() / "github-login.json"


def _ask(path, **values):
    """A question to the sign-in part of github.com. The answer can be an "error" too."""
    request = urllib.request.Request(f"{SITE}/{path}", urllib.parse.urlencode({"client_id": CLIENT_ID, **values}).encode(),
                                     {"User-Agent": "arcade-box", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            answer = json.loads(response.read(100_000))
    except urllib.error.HTTPError as e:
        raise AccountError(f"GitHub had a problem (error {e.code}).")
    except OSError:
        raise AccountError("Can't reach GitHub. Check the internet connection.")
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise AccountError("GitHub sent something unexpected. Try again.")
    return answer


def _keep(answer):
    now = time.time()
    write_json(login_file(), {      # only readable by this user, see write_json
        "token": answer["access_token"], "refresh": answer.get("refresh_token", ""),
        "ends": now + float(answer["expires_in"]) if answer.get("expires_in") else 0})
    return answer["access_token"]


def start():
    """Ask for a code to show."""
    answer = _ask("device/code")
    try:
        return Code(answer["user_code"], answer["device_code"], float(answer.get("interval", 5)),
                    time.monotonic() + float(answer.get("expires_in", 900)))
    except (KeyError, TypeError, ValueError):
        raise AccountError("GitHub didn't give a code. Try again later.")


def wait(code, stop):
    """Until somebody typed the code. False if stop is set first."""
    interval = code.interval
    while not stop.wait(interval):
        if time.monotonic() > code.ends:
            raise AccountError("The code is too old now. Try again for a new one.")
        try:
            answer = _ask("oauth/access_token", device_code=code.device, grant_type=DEVICE_GRANT)
        except AccountError:
            continue        # the connection may come back
        if answer.get("access_token"):
            if stop.is_set():
                return False
            with lock:
                _keep(answer)
            return True
        error = answer.get("error")
        if error == "slow_down":
            interval += 5
        elif error == "access_denied":
            raise AccountError("Signing in was canceled on GitHub.")
        elif error == "expired_token":
            raise AccountError("The code is too old now. Try again for a new one.")
        elif error != "authorization_pending":
            raise AccountError("GitHub didn't accept that. Try again.")
    return False


def signed_in():
    return bool(CLIENT_ID and read_json(login_file(), {}).get("token"))


def sign_out():
    login_file().unlink(missing_ok=True)


def token():
    """For api.github.com, or "" when nobody is signed in. It's replaced every few hours."""
    if not CLIENT_ID:
        return ""
    with lock:
        login = read_json(login_file(), {})
        if not login.get("token") or not login.get("ends") or time.time() < login["ends"] - EARLY:
            return login.get("token", "")
        answer = _ask("oauth/access_token", grant_type="refresh_token", refresh_token=login.get("refresh", ""))
        if answer.get("access_token"):
            return _keep(answer)
        sign_out()
        raise AccountError("Your GitHub sign-in has ended. Sign in again in System > Games.")

"""Finds Wi-Fi networks and connects to them, with nmcli, like the desktop's own menu does."""
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

CONNECT_SECONDS = 45
REFUSED = "not authorized|insufficient privileges|permission"


class WifiError(Exception):
    """A problem worded so it can go straight on the screen."""


class WrongPassword(WifiError):
    pass


@dataclass
class Network:
    name: str
    signal: int         # 0 to 100
    security: str       # "" is open to everybody
    now: bool = False   # connected to it
    saved: list = field(default_factory=list)       # the ids of its saved settings

    @property
    def needs_account(self):
        """Company and school networks want a user name too."""
        return "802.1X" in self.security

    @property
    def strength(self):
        return "Strong" if self.signal >= 65 else "Good" if self.signal >= 40 else "Weak"


@dataclass
class Status:
    problem: str = ""       # why Wi-Fi can't work here
    on: bool = True
    name: str = ""          # of the network it's on
    cable: bool = False


def _nmcli(*args, timeout=30, typed=""):
    """Returns (worked, what it said). typed: a password, which other programs could see among the args."""
    env = {**os.environ, "LC_ALL": "C.UTF-8"}
    problem = ""
    # Whoever sits at the Pi may do this. The second is for when someone else is logged in too.
    for sudo in ([], ["sudo", "-n"]):
        try:
            done = subprocess.run([*sudo, "nmcli", *args], capture_output=True, text=True, errors="replace",
                                  input=typed + "\n" if typed else "", timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return False, "timeout"
        except OSError as e:
            return False, str(e)
        if done.returncode == 0:
            return True, done.stdout
        problem = problem or done.stderr.strip()        # what sudo says about itself doesn't matter
        if not re.search(REFUSED, problem, re.I):
            break
    return False, problem


def _fields(text):
    """The rows of nmcli -t. It writes a : inside a name as \\: and a \\ as \\\\."""
    for line in text.splitlines():
        if line:
            yield [re.sub(r"\\(.)", r"\1", part) for part in re.findall(r"(?:^|:)((?:[^\\:]|\\.)*)", line)]


def _devices():
    """([Wi-Fi devices], [the others]), each (name, state)"""
    worked, text = _nmcli("-t", "-f", "DEVICE,TYPE,STATE", "device")
    if not worked:
        raise WifiError("Arcade Box can't set up Wi-Fi on this system. Use the desktop's network menu.")
    found = [f for f in _fields(text) if len(f) == 3]
    return [(d, s) for d, kind, s in found if kind == "wifi"], [(d, s) for d, kind, s in found if kind == "ethernet"]


def _seen(device, rescan):
    """The networks in the air, the strongest first. One name can come from several boxes in a house."""
    worked, text = _nmcli("-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list",
                          "ifname", device, "--rescan", rescan)
    if not worked:
        raise WifiError("Couldn't look for networks. Try again in a moment.")
    found = {}
    for row in _fields(text):
        if len(row) != 4 or not row[3] or not row[1].isdigit():     # no name: hidden
            continue
        now, signal, security, name = row
        network = found.setdefault(name, Network(name, 0, security))
        network.signal = max(network.signal, int(signal))
        network.now = network.now or now.strip() == "*"
    return sorted(found.values(), key=lambda n: (not n.now, -n.signal, n.name))


def status():
    if not shutil.which("nmcli"):
        return Status("Arcade Box can't set up Wi-Fi on this system. Use the desktop's network menu.")
    try:
        wifi, others = _devices()
        cable = any(state == "connected" for _, state in others)
        if not wifi:
            return Status("This Pi has no Wi-Fi.", cable=cable)
        if _nmcli("-t", "radio", "wifi")[1].strip() == "disabled":
            return Status(on=False, cable=cable)
        return Status(name=next((n.name for n in _seen(wifi[0][0], "no") if n.now), ""), cable=cable)
    except WifiError as e:
        return Status(str(e))


def _saved():
    """{network name: [ids]}"""
    found = {}
    for row in _fields(_nmcli("-t", "-f", "UUID,TYPE", "connection", "show")[1]):
        if len(row) == 2 and "wireless" in row[1]:
            worked, name = _nmcli("-e", "no", "-g", "802-11-wireless.ssid", "connection", "show", "uuid", row[0])
            if worked and name.strip("\n"):
                found.setdefault(name.strip("\n"), []).append(row[0])
    return found


def _device():
    wifi = _devices()[0]
    if not wifi:
        raise WifiError("This Pi has no Wi-Fi.")
    return wifi[0][0]


def networks():
    """Everything in reach, looked for again. Takes a few seconds."""
    device = _device()
    found = _seen(device, "yes") or _seen(device, "auto")
    saved = _saved()
    for network in found:
        network.saved = saved.get(network.name, [])
    return found


def turn_on():
    if not _nmcli("radio", "wifi", "on")[0] or status().on is False:
        raise WifiError("Couldn't turn Wi-Fi on. On the desktop, click the network picture at the top right. "
                        "It may ask for your country first.")


def _current(device):
    """The id of what it's connected to now."""
    worked, text = _nmcli("-g", "GENERAL.CON-UUID", "device", "show", device)
    return text.strip() if worked else ""


def connect(network, password=None):
    """Returns what to know about the connection, or "". If it fails, it goes back to the network it was on."""
    device = _device()
    before = _current(device)
    wait = "-w", str(CONNECT_SECONDS)
    if network.saved and password is None:
        worked, text = _nmcli(*wait, "connection", "up", "uuid", network.saved[0], timeout=CONNECT_SECONDS + 15)
    else:
        old = _saved()
        for uuid in old.get(network.name, []):      # their password didn't work
            _nmcli("connection", "delete", "uuid", uuid)
        ask = ("--ask",) if password else ()        # it reads what's typed, so no other program sees it
        worked, text = _nmcli(*ask, *wait, "device", "wifi", "connect", network.name, "ifname", device,
                              typed=password or "", timeout=CONNECT_SECONDS + 15)
        if not worked:
            known = {uuid for uuids in old.values() for uuid in uuids}
            for uuid in set(_saved().get(network.name, [])) - known:
                _nmcli("connection", "delete", "uuid", uuid)
    if not worked:
        if before and before not in network.saved:
            _nmcli("-w", "30", "connection", "up", "uuid", before, timeout=45)
        if re.search(REFUSED, text, re.I):
            raise WifiError("The Pi doesn't allow that here. Use the desktop's network menu.")
        if re.search("no network with ssid|not found", text, re.I):
            raise WifiError(f"{network.name} is out of reach now.")
        # A wrong one is reported in many ways, also as taking too long
        if password or network.security and re.search("secret|password", text, re.I):
            raise WrongPassword(f"{network.name} didn't accept that password.")
        raise WifiError(f"Couldn't connect to {network.name}. Try again, or move the Pi closer to the Wi-Fi box.")
    reach = _nmcli("-t", "networking", "connectivity", "check")[1].strip()
    return {"portal": "It wants you to sign in on a web page first. Do that with the desktop's browser.",
            "limited": "But it has no internet right now.", "none": "But it has no internet right now."}.get(reach, "")


def forget(network):
    for uuid in network.saved:
        if not _nmcli("connection", "delete", "uuid", uuid)[0]:
            raise WifiError(f"Couldn't forget {network.name}.")

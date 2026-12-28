"""How the Pi is doing: temperature, work, memory, power and the controllers' batteries.

Everything comes from files that Linux keeps in memory, so looking costs next to nothing.
"""
import collections
import shutil
import threading
import time
from pathlib import Path

import pygame

from .look import ACCENT, BAD, K, LINE, Painter
from .paths import data_dir

SYS, PROC = Path("/sys"), Path("/proc")
EVERY, KEEP = 5, 30 * 60        # seconds between samples, and how long they're kept
HOT, WARM = 80, 65              # degrees. At 80 the Pi slows itself down
Sample = collections.namedtuple("Sample", "at temperature busy free")   # degrees, %, %. None: not known
Battery = collections.namedtuple("Battery", "name product level charging")     # level: 0 to 4
LEVELS = {"critical": 0, "low": 1, "normal": 2, "high": 3, "full": 4}
WORDS = ("Very low", "Low", "Half", "Good", "Full")
NINTENDO = {"2006": "Left Joy-Con", "2007": "Right Joy-Con", "2009": "Pro Controller"}


def _read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def temperature():
    text = _read(SYS / "class/thermal/thermal_zone0/temp")
    return int(text) / 1000 if text.lstrip("-").isdigit() else None


def _cpu():
    """(time spent working, all time) since the start."""
    numbers = [int(n) for n in _read(PROC / "stat").partition("\n")[0].split()[1:9]]
    return (sum(numbers) - sum(numbers[3:5]), sum(numbers)) if len(numbers) > 4 else None


def memory():
    """(MB free for programs, MB in total)"""
    lines = dict(line.split(":", 1) for line in _read(PROC / "meminfo").splitlines() if ":" in line)
    try:
        return tuple(int(lines[k].split()[0]) / 1024 for k in ("MemAvailable", "MemTotal"))
    except (KeyError, ValueError, IndexError):
        return None


def time_on():
    """Since the Pi started, in words."""
    try:
        minutes = int(float(_read(PROC / "uptime").split()[0]) // 60)
    except (IndexError, ValueError):
        return ""
    parts = [(minutes // 1440, "day"), (minutes // 60 % 24, "hour"), (minutes % 60, "minute")]
    first = next((i for i, (n, _) in enumerate(parts) if n), 2)
    return " ".join(f"{n} {word}{'' if n == 1 else 's'}" for n, word in parts[first:first + 2] if n or first == 2)


def power():
    """(what's wrong with the power supply or "", is it wrong right now), or None if the Pi doesn't say."""
    try:
        bits = int(_read(SYS / "devices/platform/soc/soc:firmware/get_throttled"), 16)
    except ValueError:
        return None
    return ("Power supply too weak", True) if bits & 1 else \
        ("Power supply was too weak", False) if bits & 0x10000 else ("", False)


def storage():
    """GB free for games."""
    try:
        return shutil.disk_usage(data_dir()).free / 1e9
    except OSError:
        return None


def batteries():
    """Of the controllers that are connected and say it."""
    found = []
    for folder in sorted((SYS / "class/power_supply").glob("*")):
        about = dict(line.split("=", 1) for line in _read(folder / "device/uevent").splitlines() if "=" in line)
        if _read(folder / "scope") != "Device" and "HID_ID" not in about:
            continue            # the computer's own battery
        percent, level = _read(folder / "capacity"), LEVELS.get(_read(folder / "capacity_level").lower())
        if percent.isdigit():
            level = 0 if int(percent) < 8 else min(4, int(percent) // 25 + 1)
        if level is None:
            continue
        maker, product = ([part[-4:].lower() for part in about.get("HID_ID", "").split(":")[1:]] + ["", ""])[:2]
        name = NINTENDO.get(product) if maker == "057e" else None
        found.append(Battery(name or about.get("HID_NAME") or _read(folder / "model_name") or "Controller",
                             product, level, _read(folder / "status") == "Charging"))
    return found


class Monitor:
    """Looks now and then, also during games, so there's something to plot."""

    def __init__(self):
        self.samples = collections.deque(maxlen=KEEP // EVERY)
        self.batteries = []
        self.cpu = _cpu()
        self.thread = None

    def start(self):
        if not self.thread:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def look(self):
        before, self.cpu = self.cpu, _cpu()
        busy = None
        if before and self.cpu and self.cpu[1] > before[1]:
            busy = 100 * (self.cpu[0] - before[0]) / (self.cpu[1] - before[1])
        found = memory()
        self.samples.append(Sample(time.monotonic(), temperature(), busy, found and 100 * found[0] / found[1]))
        self.batteries = batteries()

    def _run(self):
        while True:
            time.sleep(EVERY if self.samples else 1)
            self.look()

    def latest(self, what):
        return getattr(self.samples[-1], what) if self.samples else None





def plot(size, points, low, high, now, limit=None):
    """points: [(when, value)]. The right edge is now, the left edge half an hour ago."""
    w, h = size
    picture = pygame.Surface((w * K, h * K), pygame.SRCALPHA)
    paint = Painter(picture)
    for part in (0, 1, 2):
        y = min(h - 1, h * part // 2)
        paint.line(LINE, (0, y), (w, y))

    def at(when, value):
        value = max(low, min(high, value))
        return w - 5 - (now - when) / KEEP * (w - 5), 4 + (h - 9) * (high - value) / (high - low)
    if limit is not None:
        y = at(now, limit)[1]
        for x in range(0, w, 8):
            paint.line(BAD, (x, y), (x + 3, y))
    piece = []
    for when, value in [*points, (None, None)]:
        # Not a line across a time when nobody looked
        if value is None or piece and when - piece[-1][0] > EVERY * 4:
            if len(piece) > 1:
                for (_, a), (_, b) in zip(piece, piece[1:]):
                    paint.line(ACCENT, a, b, 2)
            piece = []
        if value is not None:
            piece.append((when, at(when, value)))
    if points and points[-1][1] is not None:
        paint.circle(ACCENT, at(*points[-1]), 3.5)
    return picture

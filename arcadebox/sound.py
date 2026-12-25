"""Chooses where the sound comes out and how loud, so nobody needs the desktop's menus.

Uses pactl, or wpctl on systems that only have that.
"""
import array
import math
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import pygame

from .paths import data_dir

VOLUMES = (20, 40, 60, 80, 100)
RATE = 44100


class SoundError(Exception):
    """A problem worded so it can go straight on the screen."""


@dataclass
class Output:
    id: str
    name: str
    volume: int     # percent
    muted: bool
    chosen: bool


def _run(*args):
    try:
        done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=10,
                              env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        raise SoundError("This Pi's sound isn't answering. Restart the Pi and try again.")
    if done.returncode:
        raise SoundError(f"This Pi's sound said: {(done.stderr or done.stdout).strip()[:60] or 'something went wrong'}")
    return done.stdout


def _friendly(name, description):
    both = f"{name} {description}".lower()
    if "hdmi" in both:
        return "TV (HDMI)"
    if "bcm2835" in both or "headphone" in both or description.startswith("Built-in Audio"):
        return "Headphone jack"
    return description or name


def _pactl_outputs():
    chosen = re.search(r"^Default Sink: (.+)$", _run("pactl", "info"), re.M)
    chosen, found = chosen.group(1).strip() if chosen else "", []
    for part in re.split(r"^Sink #\d+$", _run("pactl", "list", "sinks"), flags=re.M)[1:]:
        fields = dict(re.findall(r"^\t([A-Z][\w ]*): (.*)$", part, re.M))
        name, volume = fields.get("Name", ""), re.search(r"(\d+)%", fields.get("Volume", ""))
        if name and name != "auto_null":        # what there is when nothing can play
            found.append(Output(name, _friendly(name, fields.get("Description", "")), int(volume.group(1)) if volume else 100,
                                fields.get("Mute") == "yes", name == chosen))
    return found


def _wpctl_outputs():
    text = _run("wpctl", "status")
    audio = text[text.find("\nAudio"):].split("\nVideo")[0]
    sinks = re.search(r"Sinks:\n(.*?)(?:\n\W*\n|\n[^\n]*:\n|\Z)", audio, re.S)
    found = []
    for line in sinks.group(1).splitlines() if sinks else []:
        match = re.search(r"(\*)?\s*(\d+)\. (.+?)\s+\[vol: ([\d.]+)( MUTED)?\]", line)
        if match and match.group(3) != "Dummy Output":
            star, number, name, volume, muted = match.groups()
            found.append(Output(number, _friendly("", name), round(float(volume) * 100), bool(muted), bool(star)))
    return found


def outputs():
    """Everywhere the sound could come out."""
    if shutil.which("pactl"):
        found = _pactl_outputs()
    elif shutil.which("wpctl"):
        found = _wpctl_outputs()
    else:
        raise SoundError("Arcade Box can't change this Pi's sound. Use the speaker icon on the desktop.")
    names = [o.name for o in found]
    for i, o in enumerate(found):       # a Pi 4 has two HDMI sockets
        if names.count(o.name) > 1:
            o.name += f" {names[:i + 1].count(names[i])}"
    return found


def status():
    """(the outputs, why there aren't any or "")"""
    try:
        found = outputs()
    except SoundError as e:
        return [], str(e)
    return found, "" if found else "This Pi has no sound output. Is the TV on and plugged in?"


def set_volume(output, percent):
    if shutil.which("pactl"):
        _run("pactl", "set-sink-volume", output.id, f"{percent}%")
        _run("pactl", "set-sink-mute", output.id, "0")
    else:
        _run("wpctl", "set-volume", output.id, f"{percent / 100:.2f}")
        _run("wpctl", "set-mute", output.id, "0")


def choose(output):
    """Send all sound here from now on, also after a restart. It mustn't be silent."""
    _run(*(("pactl", "set-default-sink") if shutil.which("pactl") else ("wpctl", "set-default")), output.id)
    set_volume(output, output.volume if output.volume >= VOLUMES[0] else 60)


def find(saved, found):
    """The saved output among these, or None."""
    return next((o for o in found if o.id == saved.get("id") and o.name == saved.get("name")), None) \
        or next((o for o in found if o.name == saved.get("name")), None)       # wpctl's numbers change


def restore(saved, volume_too):
    """Go back to the saved output. False if it isn't there, or not yet."""
    output = find(saved, outputs())
    if not output:
        return False
    if volume_too and saved.get("volume") in range(1, 101):
        output.volume = saved["volume"]
        choose(output)
    elif not output.chosen:
        choose(output)
    return True


def screen_connected():
    """Is a TV on the HDMI cable, as far as the Pi can tell?"""
    for path in Path("/sys/class/drm").glob("card*-HDMI*/status"):
        try:
            if path.read_text().strip() == "connected":
                return True
        except OSError:
            pass
    return False


def cards():
    """The sound cards Linux itself knows, as text."""
    try:
        return Path("/proc/asound/cards").read_text()
    except OSError:
        return ""


def hdmi_missing(found):
    """Could there be HDMI sound here, that isn't among these outputs?"""
    return not any("HDMI" in o.name for o in found) and (screen_connected() or "hdmi" in cards().lower())


def switch_on_hdmi():
    """An HDMI card can be there but switched off (its profile, as pactl calls it)."""
    if not shutil.which("pactl"):
        return
    for part in re.split(r"^Card #\d+$", _run("pactl", "list", "cards"), flags=re.M)[1:]:
        name = re.search(r"^\tName: (.+)$", part, re.M)
        active = re.search(r"^\tActive Profile: (.+)$", part, re.M)
        if not name or "hdmi" not in part.lower() or active and "output:" in active.group(1):
            continue
        profiles = [(available != "no", int(priority), profile) for profile, priority, available in re.findall(
            r"^\t\t(output:\S+): .*\(sinks: [1-9]\d*, sources: \d+, priority: (\d+)(?:, available: (\w+))?\)", part, re.M)
            if "hdmi" in profile or "stereo" in profile]
        if profiles:
            _run("pactl", "set-card-profile", name.group(1), max(profiles)[2])


def look_again():
    """Bring HDMI sound back. If the TV was off when the Pi looked, it can miss it for good."""
    notes = []

    def attempt(what, action):
        try:
            action()
            notes.append(f"{what}: {[o.name for o in outputs()]}")
        except SoundError as e:
            notes.append(f"{what}: {e}")
        return any("HDMI" in o.name for o in status()[0])

    def restart():
        for service in ("wireplumber", "pipewire-media-session", "pulseaudio"):
            try:
                if subprocess.run(["systemctl", "--user", "--quiet", "is-active", service], timeout=10).returncode == 0:
                    subprocess.run(["systemctl", "--user", "restart", service], capture_output=True, timeout=30)
                    notes.append(f"restarted {service}")
                    time.sleep(3)
                    return
            except (OSError, subprocess.SubprocessError):
                return
    if not attempt("switched on", switch_on_hdmi):
        attempt("restarted", restart)
        attempt("switched on again", switch_on_hdmi)
    _write_log(notes)


def _write_log(notes):
    """What someone would need to find out why there's no HDMI sound."""
    parts = [time.ctime(), *notes, f"TV connected: {screen_connected()}", cards()]
    for command in (["pactl", "info"], ["pactl", "list", "cards"], ["wpctl", "status"]):
        if shutil.which(command[0]):
            try:
                parts.append(f"--- {' '.join(command)}\n{_run(*command)}")
            except SoundError as e:
                parts.append(f"--- {' '.join(command)}: {e}")
    try:
        (data_dir() / "logs").mkdir(exist_ok=True)
        (data_dir() / "logs" / "sound.log").write_text("\n".join(parts))
    except OSError:
        pass


def why_no_hdmi():
    if not screen_connected():
        return "The Pi doesn't see the TV on the HDMI cable. Is the TV on?"
    if "hdmi" not in cards().lower():
        return "HDMI sound is switched off in the Pi's own setup (config.txt)."
    return "The Pi sees the TV, but gets no HDMI sound. Leave the TV on and choose System > Shut down > Restart."


def next_volume(percent):
    return next((v for v in VOLUMES if v > percent), VOLUMES[0])


def chime():
    """Three notes, to hear if it works. Uses the output chosen just now, as a game would."""
    samples = array.array("h", bytes(RATE * 2 * 6 // 10))    # quiet at first, because a TV can miss the start
    for pitch, ms in ((523, 140), (659, 140), (784, 420)):
        size = RATE * ms // 1000
        samples.extend(int(9000 * min(1, i / 200) * (1 - i / size) * math.sin(2 * math.pi * pitch * i / RATE)) for i in range(size))
    pygame.mixer.quit()
    try:
        pygame.mixer.init(RATE, -16, 1, allowedchanges=0)
        sound = pygame.mixer.Sound(buffer=samples.tobytes())
        sound.play()
        pygame.time.wait(int(sound.get_length() * 1000) + 300)
    except pygame.error as e:
        raise SoundError(f"The sound couldn't play: {e}")
    finally:
        pygame.mixer.quit()     # games need it

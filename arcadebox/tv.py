"""Turns the TV on and to the Pi's input, or off, and hears what it shows, over the HDMI cable (HDMI-CEC).

It talks to Linux's CEC devices itself, so there's nothing to install. The
numbers and layouts come from linux/cec.h.
"""
import errno
import fcntl
import glob
import os
import select
import struct
import threading
import time

from .paths import data_dir

G_PHYS_ADDR, G_LOG_ADDRS, S_LOG_ADDRS, TRANSMIT = 0x80026101, 0x805C6103, 0xC05C6104, 0xC0386105
RECEIVE, S_MODE = 0xC0386106, 0x40046109
LISTEN = 0x11       # send messages, and get those that Linux doesn't answer itself
LOG_ADDRS = "=4sHBBII15s4s4s4s48sx"
MSG = "=QQIIII16sBBBBBBBx"
NOWHERE = 0xFFFF                # the TV hasn't told the Pi which input it's on
TV, NOBODY, EVERYONE = 0, 15, 15
IMAGE_VIEW_ON, TEXT_VIEW_ON, ACTIVE_SOURCE = 0x04, 0x0D, 0x82
KEY_DOWN, KEY_UP, POWER_ON_KEY = 0x44, 0x45, 0x6D
ASK_POWER, POWER_IS = 0x8F, 0x90
STANDBY, REFUSE, KEYS = 0x36, 0x00, (0x44, 0x45)
ROUTING_CHANGE, ROUTING_INFORMATION, SET_STREAM_PATH = 0x80, 0x81, 0x86
ON, OFF, TURNING_ON = 0, 1, 2
POWER = {ON: "on", OFF: "off", TURNING_ON: "turning on", 3: "turning off"}
HEARD = 1
PAUSE = 3           # seconds between tries, because a TV that's starting up may miss some
TRIES = 6           # to turn it on
TURN_ON_WAIT = 45   # seconds, for a TV that says it's still off
SETTLE = 15         # seconds. A TV says it's on before it listens to which input it should show
TURN_OFF_WAIT = 8   # seconds before a TV that was just turned off can be turned on again

_busy = threading.Lock()    # one conversation with the TV at a time
_latest = 0                 # the newest wish, on or off. Older ones give up
_off_at = None


def devices():
    return sorted(glob.glob("/dev/cec*"))


def _ioctl(fd, request, data):
    data = bytearray(data)
    fcntl.ioctl(fd, request, data, True)
    return bytes(data)


def _input(fd):
    return struct.unpack("=H", _ioctl(fd, G_PHYS_ADDR, bytes(2)))[0]


def _name(fd):
    """The Pi's number among the HDMI devices. Asks for one if it has none yet."""
    found = struct.unpack(LOG_ADDRS, _ioctl(fd, G_LOG_ADDRS, bytes(92)))
    if not found[1]:
        if found[3]:            # asked before, but it didn't work out
            _ioctl(fd, S_LOG_ADDRS, bytes(92))
        # A playback device, with CEC 1.4 and no vendor
        wanted = struct.pack(LOG_ADDRS, bytes(4), 0, 5, 1, 0xFFFFFFFF, 0, b"Arcade Box", b"\x04", b"\x03", b"\x10", b"")
        found = struct.unpack(LOG_ADDRS, _ioctl(fd, S_LOG_ADDRS, wanted))
    return found[0][0] if found[1] else NOBODY


def _send(fd, sender, to, *data):
    message = bytes([sender << 4 | to, *data])
    sent = struct.unpack(MSG, _ioctl(fd, TRANSMIT, struct.pack(MSG, 0, 0, len(message), 0, 0, 0, message, *[0] * 7)))
    return bool(sent[9] & HEARD)


def _power(fd, sender):
    """What the TV says about itself: a number from POWER, or None if it doesn't say."""
    if sender == NOBODY:
        return None
    message = bytes([sender << 4 | TV, ASK_POWER])
    got = struct.unpack(MSG, _ioctl(fd, TRANSMIT, struct.pack(MSG, 0, 0, 2, 1000, 0, 0, message, POWER_IS, *[0] * 6)))
    return got[6][2] if got[8] & HEARD and got[2] >= 3 else None


def _wake(path, log, outdated):
    """(did the TV hear it, what it says about its power)

    Turns it on, waits until it says it's on, and then asks for the Pi's input.
    """
    heard, power, passed, on_at, tries = False, None, 0, None, 0
    fd = os.open(path, os.O_RDWR)
    try:
        while True:
            tries += 1
            try:
                here = _input(fd)       # some TVs only say this once they're on
                sender = _name(fd) if here != NOWHERE else NOBODY
                power = _power(fd, sender)
                log(f"{passed} s: input {here:04x}, we are {sender}, TV is {POWER.get(power, 'not saying')}")
                if power == ON:
                    heard = True
                    if on_at is None:
                        on_at = passed
                ways = []
                if power == ON:
                    ways = [[IMAGE_VIEW_ON]] if on_at else []       # some want both, every time
                elif power != TURNING_ON and tries <= TRIES:
                    # Not every TV listens to the same one.
                    ways = [[IMAGE_VIEW_ON]] if tries == 1 else [[IMAGE_VIEW_ON], [TEXT_VIEW_ON]]
                    if tries > 2 and power is not None:
                        ways += [[KEY_DOWN, POWER_ON_KEY], [KEY_UP]]
                for way in ways:
                    if _send(fd, sender, TV, *way):
                        heard = True
                    else:
                        log(f"  no answer to {bytes(way).hex()}")
                if here != NOWHERE:
                    _send(fd, sender, EVERYONE, ACTIVE_SOURCE, here >> 8, here & 255)
                    log("  asked for the Pi's input")
            except OSError as e:
                log(f"  {e}")
                if e.errno not in (errno.ENONET, errno.EBUSY, errno.ENOTCONN):
                    raise
            if on_at is not None:
                # It was on from the start, or it has had time to get going.
                done = passed >= on_at + (SETTLE if on_at else PAUSE)
            else:
                done = tries >= TRIES if power is None else passed >= TURN_ON_WAIT
            if done or outdated():
                return heard, power
            time.sleep(PAUSE)
            passed += PAUSE
            if outdated():
                return heard, power
    finally:
        os.close(fd)


def _wish():
    """Starts a new wish. Returns a function that says if a newer one came."""
    global _latest
    _latest += 1
    mine = _latest
    return lambda: mine != _latest


def _write_log(name, lines):
    try:
        (data_dir() / "logs").mkdir(exist_ok=True)
        (data_dir() / "logs" / name).write_text("\n".join(lines) + "\n")
    except OSError:
        pass


def wake():
    """Takes some seconds. Returns what went wrong, or "". The details go to logs/tv.log."""
    found, lines = devices(), []
    if not found:
        return "This computer can't send messages to the TV."
    outdated = _wish()
    heard, problem = False, ""
    with _busy:
        if _off_at is not None and time.monotonic() - _off_at < TURN_OFF_WAIT:
            time.sleep(_off_at + TURN_OFF_WAIT - time.monotonic())
        for path in found:
            if outdated():
                return ""
            lines.append(f"{time.ctime()} {path}")
            try:
                listened, power = _wake(path, lines.append, outdated)
                heard = heard or listened
                if listened and power not in (ON, TURNING_ON, None):
                    problem = ("The TV got the message but stayed off. "
                               "Look for a TV setting that lets devices turn it on.")
            except PermissionError:
                problem = "The Pi doesn't let Arcade Box talk to the TV."
            except OSError as e:
                problem = f"Talking to the TV failed: {e.strerror}."
        if outdated():
            return ""
    if not heard:
        problem = problem or "The TV didn't answer. Turn on HDMI-CEC in the TV's own settings."
    _write_log("tv.log", [*lines, problem or "worked, as far as the Pi can tell"])
    return problem


def turn_off():
    """Takes some seconds. Returns what went wrong, or "". The details go to logs/tv-off.log."""
    global _off_at
    outdated, lines, problem = _wish(), [time.ctime()], "The TV didn't answer."
    with _busy:
        for path in devices():
            try:
                fd = os.open(path, os.O_RDWR)
            except OSError as e:
                problem = f"Talking to the TV failed: {e.strerror}."
                continue
            try:
                for _ in range(3):
                    if outdated():
                        return ""
                    if _input(fd) == NOWHERE:
                        break
                    sender = _name(fd)
                    heard = _send(fd, sender, TV, STANDBY)      # only the TV, not everything on it
                    _off_at = time.monotonic()
                    time.sleep(PAUSE)
                    power = _power(fd, sender)
                    lines.append(f"{path}: {'heard' if heard else 'no answer'}, TV is {POWER.get(power, 'not saying')}")
                    if heard and power not in (ON, TURNING_ON):
                        problem = ""
                        break
                    if heard:
                        problem = "The TV got the message but stayed on."
            except OSError as e:
                problem = f"Talking to the TV failed: {e.strerror}."
            finally:
                os.close(fd)
    _write_log("tv-off.log", [*lines, problem or "worked, as far as the Pi can tell"])
    return problem


class Watcher:
    """Listens to what the TV says about its input.

    Not every TV says everything, so away_at is only set once it has said it's
    off or on something else, and a player pressing buttons counts for more.
    """
    GRACE = 10      # seconds in which someone may still be putting the controller down
    ASK_EVERY = 60  # seconds, because not every TV says it when it's turned off

    def __init__(self):
        self.follow = True
        self.quiet = False          # don't ask the TV anything while Arcade Box sleeps
        self.showing = None         # is it Arcade Box? None: the TV hasn't said
        self.away_at = None         # since when it isn't
        self.selected_at = None     # when somebody last chose the Pi's input
        self.power = None
        self.heard = []             # [(time, text)], the newest first
        self.thread = None

    def start(self):
        if not self.thread:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def used(self, at):
        """Somebody pressed a button then, so they see the screen, whatever the TV said before."""
        if self.away_at is not None and at - self.away_at > self.GRACE:
            self.forget()

    def forget(self):
        self.showing = self.away_at = None

    def _note(self, text):
        self.heard = [(time.strftime("%H:%M:%S"), text), *self.heard[:49]]
        _write_log("tv-heard.log", [" ".join(line) for line in self.heard])

    def _shows(self, showing):
        self.showing = showing
        if showing is False:
            self.away_at = self.away_at if self.away_at is not None else time.monotonic()
        else:
            self.away_at = None
        if showing:
            self.selected_at = time.monotonic()

    def _went_off(self):
        self.power = OFF
        self._note("Turned off")
        self._shows(False)

    def hear(self, message, here):
        """One message. Returns the answer it should get: (to, *data), or None."""
        sender, to = message[0] >> 4, message[0] & 15
        code, rest = (message[1] if len(message) > 1 else None), message[2:]
        if code is None:
            return None
        if code == STANDBY and sender == TV:
            self._went_off()
            return None
        where = {ACTIVE_SOURCE: rest[:2], ROUTING_INFORMATION: rest[:2], SET_STREAM_PATH: rest[:2],
                 ROUTING_CHANGE: rest[2:4]}.get(code)
        if where is not None:
            if len(where) == 2 and here != NOWHERE:
                place = where[0] << 8 | where[1]
                ours = place == here
                # A box between the Pi and the TV was chosen, which may or may not show the Pi.
                box = place and not ours and any(place == here & mask for mask in (0xF000, 0xFF00, 0xFFF0))
                self.power = ON
                self._note("Shows Arcade Box" if ours else "Shows a box the Pi is on" if box else
                           "Shows something else" + (f" (HDMI {place >> 12})" if place else ""))
                self._shows(None if box else ours)
                if ours and code == SET_STREAM_PATH:
                    return EVERYONE, ACTIVE_SOURCE, here >> 8, here & 255
            return None
        if to == EVERYONE or code in (REFUSE, *KEYS):
            return None
        if code == ASK_POWER:
            return sender, POWER_IS, ON
        return sender, REFUSE, code, 0      # "I don't know that one", as Linux says when nobody listens

    def _ask(self, fd, name):
        power = _power(fd, name)
        if power == OFF and self.power == ON:
            self._went_off()
        elif power in (ON, OFF):
            self.power = power

    def _listen(self, fd):
        """Until it goes wrong, or following is turned off."""
        _ioctl(fd, S_MODE, struct.pack("=I", LISTEN))
        name, name_at, ask_at = NOBODY, None, 0
        while self.follow:
            now, here = time.monotonic(), _input(fd)
            if here != NOWHERE and (name_at is None or now - name_at > 30):
                name, name_at = _name(fd), now
            if here != NOWHERE and not self.quiet and now >= ask_at:
                ask_at = now + self.ASK_EVERY
                self._ask(fd, name)
            if not select.select([fd], [], [], 1)[0]:
                continue
            got = struct.unpack(MSG, _ioctl(fd, RECEIVE, struct.pack(MSG, 0, 0, 0, 1000, 0, 0, b"", *[0] * 7)))
            answer = self.hear(got[6][:got[2]], here)
            if answer and name != NOBODY:
                _send(fd, name, *answer)

    def _run(self):
        while True:
            if self.follow:
                for path in devices():
                    try:
                        fd = os.open(path, os.O_RDWR)
                    except OSError:
                        continue
                    try:
                        if _input(fd) != NOWHERE or len(devices()) == 1:
                            self._listen(fd)
                    except OSError:
                        pass        # the TV went away, or it's busy. Try again
                    finally:
                        os.close(fd)
            time.sleep(5)

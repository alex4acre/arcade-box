"""Turns the TV on and to the Pi's input, over the HDMI cable (HDMI-CEC).

It talks to Linux's CEC devices itself, so there's nothing to install. The
numbers and layouts come from linux/cec.h.
"""
import errno
import fcntl
import glob
import os
import struct
import time

from .paths import data_dir

G_PHYS_ADDR, G_LOG_ADDRS, S_LOG_ADDRS, TRANSMIT = 0x80026101, 0x805C6103, 0xC05C6104, 0xC0386105
LOG_ADDRS = "=4sHBBII15s4s4s4s48sx"
MSG = "=QQIIII16sBBBBBBBx"
NOWHERE = 0xFFFF                # the TV hasn't told the Pi which input it's on
TV, NOBODY, EVERYONE = 0, 15, 15
IMAGE_VIEW_ON, TEXT_VIEW_ON, ACTIVE_SOURCE = 0x04, 0x0D, 0x82
KEY_DOWN, KEY_UP, POWER_ON_KEY = 0x44, 0x45, 0x6D
ASK_POWER, POWER_IS = 0x8F, 0x90
ON, TURNING_ON = 0, 2
POWER = {ON: "on", 1: "off", TURNING_ON: "turning on", 3: "turning off"}
HEARD = 1
PAUSE = 3           # seconds between tries, because a TV that's starting up may miss some
TRIES = 6           # to turn it on
TURN_ON_WAIT = 45   # seconds, for a TV that says it's still off
SETTLE = 15         # seconds. A TV says it's on before it listens to which input it should show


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


def _wake(path, log):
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
            if done:
                return heard, power
            time.sleep(PAUSE)
            passed += PAUSE
    finally:
        os.close(fd)


def wake():
    """Takes some seconds. Returns what went wrong, or "". The details go to logs/tv.log."""
    found, lines = devices(), []
    if not found:
        return "This computer can't send messages to the TV."
    heard, problem = False, ""
    for path in found:
        lines.append(f"{time.ctime()} {path}")
        try:
            listened, power = _wake(path, lines.append)
            heard = heard or listened
            if listened and power not in (ON, TURNING_ON, None):
                problem = "The TV got the message but stayed off. Look for a TV setting that lets devices turn it on."
        except PermissionError:
            problem = "The Pi doesn't let Arcade Box talk to the TV."
        except OSError as e:
            problem = f"Talking to the TV failed: {e.strerror}."
    if not heard:
        problem = problem or "The TV didn't answer. Turn on HDMI-CEC in the TV's own settings."
    lines.append(problem or "worked, as far as the Pi can tell")
    try:
        (data_dir() / "logs").mkdir(exist_ok=True)
        (data_dir() / "logs" / "tv.log").write_text("\n".join(lines) + "\n")
    except OSError:
        pass
    return problem

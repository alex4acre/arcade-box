"""The power button on the Pi's pins: GPIO3 (pin 5) and ground (pin 6).

A short press sleeps or wakes, and holding it shuts the Pi down. When the Pi is off,
a press starts it, which it does by itself. Without a button nothing ever happens:
the Pi has a resistor that keeps this pin at "not pressed".
"""
import fcntl
import glob
import os
import select
import struct
import threading
import time

PIN = 3
HOLD = 3            # seconds
SHORTEST = 0.03     # less is only a contact bouncing
CHIPS = (b"pinctrl-bcm", b"pinctrl-rp1")        # the pins of every Pi, not of other computers

# From linux/gpio.h
GET_CHIPINFO, GET_LINE, GET_VALUES = 0x8044B401, 0xC250B407, 0xC010B40E
INPUT, RISING, FALLING, PULL_UP = 0x4, 0x10, 0x20, 0x100
LINE_REQUEST, CONFIG_AT, COUNT_AT, FD_AT = 592, 288, 560, 588
EVENT, EVENT_UP, EVENT_DOWN = 48, 1, 2


def open_pin():
    """Something to read presses from, or None: no Pi, not allowed, or the pin is used for something else."""
    for path in sorted(glob.glob("/dev/gpiochip*")):
        try:
            chip = os.open(path, os.O_RDWR | os.O_CLOEXEC)
        except OSError:
            continue
        try:
            info = bytearray(68)
            fcntl.ioctl(chip, GET_CHIPINFO, info)
            if not bytes(info[32:64]).startswith(CHIPS):
                continue
            request = bytearray(LINE_REQUEST)
            struct.pack_into("I", request, 0, PIN)
            request[256:266] = b"arcade-box"
            struct.pack_into("Q", request, CONFIG_AT, INPUT | PULL_UP | RISING | FALLING)
            struct.pack_into("I", request, COUNT_AT, 1)
            fcntl.ioctl(chip, GET_LINE, request)
            pin = struct.unpack_from("i", request, FD_AT)[0]
            os.set_inheritable(pin, False)
            return pin
        except OSError:
            continue
        finally:
            os.close(chip)
    return None


def is_down(pin):
    values = bytearray(struct.pack("QQ", 0, 1))
    fcntl.ioctl(pin, GET_VALUES, values)
    return not struct.unpack_from("Q", values)[0] & 1


class Button:
    def __init__(self, on_hold, pin=None):
        """on_hold() runs at once, on a thread of its own, so it also works when the rest hangs."""
        self.on_hold = on_hold
        self.since = None       # it's down, and has been from then on
        self.pressed_at = None
        self.pin = open_pin() if pin is None else pin
        if self.pin is not None:
            threading.Thread(target=self._watch, daemon=True).start()

    def pressed(self):
        """Has there been a short press just now? Tells it once."""
        at, self.pressed_at = self.pressed_at, None
        return at is not None and time.monotonic() - at < 2

    def held(self):
        since = self.since
        return time.monotonic() - since if since is not None else 0

    def _next(self, timeout=None):
        """The next change, or None if there's none in this time."""
        if select.select([self.pin], [], [], timeout)[0]:
            data = os.read(self.pin, EVENT)
            if len(data) < EVENT:
                raise OSError("no more")
            return struct.unpack_from("I", data, 8)[0]

    def _watch(self):
        try:
            while True:
                if self._next() != EVENT_DOWN:      # also when it was down at the start
                    continue
                self.since = time.monotonic()
                while True:
                    change = self._next(max(0, self.since + HOLD - time.monotonic()))
                    if change != EVENT_DOWN:
                        break
                took, self.since = time.monotonic() - self.since, None
                if change == EVENT_UP:
                    if took >= SHORTEST:
                        self.pressed_at = time.monotonic()
                elif is_down(self.pin):
                    self.on_hold()
        except OSError:
            self.since = None

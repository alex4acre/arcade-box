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

G_PHYS_ADDR, G_LOG_ADDRS, S_LOG_ADDRS, TRANSMIT = 0x80026101, 0x805C6103, 0xC05C6104, 0xC0386105
LOG_ADDRS = "=4sHBBII15s4s4s4s48sx"
MSG = "=QQIIII16sBBBBBBBx"
NOWHERE = 0xFFFF                # the TV hasn't told the Pi which input it's on
TV, NOBODY, EVERYONE = 0, 15, 15
IMAGE_VIEW_ON, ACTIVE_SOURCE = 0x04, 0x82
HEARD = 1
PAUSES = (0, 3, 5)              # a TV that's starting up may miss the first time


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


def _wake(path):
    heard = False
    fd = os.open(path, os.O_RDWR)
    try:
        for pause in PAUSES:
            time.sleep(pause)
            try:
                here = _input(fd)       # some TVs only say this once they're on
                sender = _name(fd) if here != NOWHERE else NOBODY
                if not heard:
                    heard = _send(fd, sender, TV, IMAGE_VIEW_ON)
                if here != NOWHERE:
                    _send(fd, sender, EVERYONE, ACTIVE_SOURCE, here >> 8, here & 255)
            except OSError as e:
                if e.errno not in (errno.ENONET, errno.EBUSY, errno.ENOTCONN):
                    raise
    finally:
        os.close(fd)
    return heard


def wake():
    """Takes some seconds. Returns what went wrong, or ""."""
    found = devices()
    if not found:
        return "This computer can't send messages to the TV."
    heard, problem = False, ""
    for path in found:
        try:
            heard = _wake(path) or heard
        except PermissionError:
            problem = "The Pi doesn't let Arcade Box talk to the TV."
        except OSError as e:
            problem = f"Talking to the TV failed: {e.strerror}."
    return "" if heard else problem or "The TV didn't answer. Turn on HDMI-CEC in the TV's own settings."

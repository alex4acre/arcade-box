"""Reads the motion sensors of Joy-Cons on Linux. A starting point: nothing here has run on the Pi yet.

    python3 joycon_motion.py                    show live readings of every Joy-Con, and count strokes
    python3 joycon_motion.py --record swim.csv  also save them, to tune with real swings

Python only: no packages needed.
"""
import argparse
import math
import os
import struct
import time

EVENT = struct.Struct("llHHi")      # the size fits both 32 and 64 bit
EV_SYN, EV_ABS, SYN_DROPPED = 0, 3, 3
ACCEL, GYRO = {0: 0, 1: 1, 2: 2}, {3: 0, 4: 1, 5: 2}      # X, Y, Z and RX, RY, RZ
PER_G, PER_DEGREE = 4096, 14247                 # what the Linux driver (hid-nintendo) promises


def find(listing="/proc/bus/input/devices"):
    """[(name, address, /dev/input/eventN)] of every motion sensor. The address is also its buttons'."""
    found = []
    with open(listing, encoding="utf-8", errors="replace") as f:
        blocks = f.read().split("\n\n")
    for block in blocks:
        name = address = event = ""
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line[8:].strip('"')
            elif line.startswith("U: Uniq="):
                address = line[8:].strip()
            elif line.startswith("H: Handlers="):
                event = next((w for w in line[12:].split() if w.startswith("event")), "")
        # "... IMU", "... IMU (Grip)" or "... (IMU)", depending on the kernel
        if event and "imu" in name.lower().replace("(", " ").replace(")", " ").split():
            found.append((name, address, f"/dev/input/{event}"))
    return found


class Motion:
    """One sensor. read() never waits, and gives the samples since the last time."""

    def __init__(self, path):
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        self.accel, self.gyro = [0.0] * 3, [0.0] * 3    # in g, and in degrees per second
        self.lost = False

    def read(self):
        """[(seconds, (x, y, z) accel, (x, y, z) gyro)]. Raises OSError when the Joy-Con is gone."""
        samples = []
        while True:
            try:
                data = os.read(self.fd, EVENT.size * 64)
            except BlockingIOError:
                return samples
            if not data:
                return samples
            for sec, usec, kind, code, value in EVENT.iter_unpack(data):
                if kind == EV_SYN and code == SYN_DROPPED:      # we were too slow: skip to the next whole sample
                    self.lost = True
                elif kind == EV_SYN:
                    if not self.lost:
                        samples.append((sec + usec / 1e6, tuple(self.accel), tuple(self.gyro)))
                    self.lost = False
                elif kind == EV_ABS and code in ACCEL:          # only what changed is sent
                    self.accel[ACCEL[code]] = value / PER_G
                elif kind == EV_ABS and code in GYRO:
                    self.gyro[GYRO[code]] = value / PER_DEGREE

    def close(self):
        os.close(self.fd)


class Strokes:
    """Counts big swings, whichever way the hand is turned. The numbers are guesses: tune them with recordings."""

    START, END = 250, 120       # degrees per second. Two numbers, so a shaky swing doesn't count twice
    TURN = 80                   # degrees it has to turn in all, so a flick of the wrist doesn't count
    LONGEST = 1.5               # seconds. Longer is waving about

    def __init__(self):
        self.last = self.began = None
        self.turned = self.speed = 0.0

    def add(self, sample):
        """Returns (degrees turned, seconds it took) when a stroke ends, or None."""
        when, _, gyro = sample
        passed = min(when - self.last, 0.05) if self.last is not None else 0.0
        self.last = when
        size = math.sqrt(sum(v * v for v in gyro))
        self.speed += (size - self.speed) * min(1, max(passed, 0) / 0.03)
        if self.began is None:
            if self.speed > self.START:
                self.began, self.turned = when, 0.0
            return None
        self.turned += size * passed
        if self.speed > self.END:
            return None
        took, self.began = when - self.began, None
        return (self.turned, took) if self.turned >= self.TURN and took <= self.LONGEST else None


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--record", metavar="FILE")
    options = options.parse_args()
    sensors = []
    for name, _, path in find():
        try:
            sensors.append([name, Motion(path), Strokes(), 0, 0])
        except PermissionError:
            print(f"{name}: this user may not read {path}")
    if not sensors:
        return print("No motion sensor found. Is a Joy-Con connected?")
    file = open(options.record, "w") if options.record else None
    if file:
        file.write("name,seconds,ax,ay,az,gx,gy,gz\n")
    began = shown = time.monotonic()
    try:
        while sensors:
            for sensor in sensors[:]:
                name, motion, strokes, *_ = sensor
                try:
                    samples = motion.read()
                except OSError:
                    print(f"{name}: disconnected")
                    sensors.remove(sensor)
                    continue
                for sample in samples:
                    sensor[3] += 1
                    if file:
                        file.write(",".join([name, f"{sample[0]:.4f}", *(f"{v:.3f}" for v in sample[1] + sample[2])]) + "\n")
                    if stroke := strokes.add(sample):
                        sensor[4] += 1
                        print(f"{name}: stroke {sensor[4]}, {stroke[0]:.0f} degrees in {stroke[1]:.2f} s")
            now = time.monotonic()
            if now - shown > 1:
                shown = now
                for name, motion, _, count, _ in sensors:
                    print(f"{name}: {count / (now - began):.0f} a second",
                          "accel", *(f"{v:+.2f}" for v in motion.accel), "gyro", *(f"{v:+.0f}" for v in motion.gyro))
            time.sleep(0.01)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

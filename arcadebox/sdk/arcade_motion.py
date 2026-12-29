"""Swinging a Joy-Con, for games you play by moving.

    from arcade_input import Controls
    from arcade_motion import Motion

    controls = Controls()
    motion = Motion(controls)
    while not controls.quit:
        controls.update(pygame.event.get())
        motion.update()                         # once a frame, right after controls
        for arm in (motion.left, motion.right): # None when that Joy-Con isn't connected
            if arm:
                for stroke in arm.strokes:      # big swings that ended since the last frame
                    swim(arm.side, stroke.degrees / stroke.seconds)

arm.speed is how fast it turns right now, in degrees per second. arm.accel (in g, with
gravity in it) and arm.gyro are the plain numbers: x points to the triggers, y to the left,
and z up out of the buttons.

A stroke counts as playing, so Arcade Box doesn't go to sleep. Only buttons wake it up again.
It works on Linux, where a Joy-Con's motion sensor is a device next to its buttons.
"""
import collections
import math
import os
import struct
import time

if __package__:
    from .arcade_input import is_sensor, side_of
else:
    from arcade_input import is_sensor, side_of

DEVICES = "/proc/bus/input/devices"
SIDES = {("057e", "2006"): "left", ("057e", "2007"): "right"}     # maker and model. Names differ between kernels
EVENT = struct.Struct("llHHi")      # fits both 32 and 64 bit
SYN, ABS, MSC = 0, 3, 4
SYN_REPORT, SYN_DROPPED, TIMESTAMP = 0, 3, 5
PER_G, PER_DEGREE = 4096, 14247     # what the Linux driver, hid-nintendo, promises
LOOK_EVERY = 2                      # seconds between looking for sensors that came
PAUSED = 1                          # seconds without update(): the game slept, so what's waiting is old

Stroke = collections.namedtuple("Stroke", "degrees seconds")


def find():
    """{path: "left" or "right"} of the motion sensors of Joy-Cons."""
    try:
        with open(DEVICES, encoding="utf-8", errors="replace") as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return {}
    found = {}
    for block in blocks:
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        name = lines.get("N", "").partition("=")[2].strip('"')
        ids = dict(word.lower().split("=", 1) for word in lines.get("I", "").split() if "=" in word)
        side = SIDES.get((ids.get("vendor"), ids.get("product")))
        event = next((w for w in lines.get("H", "").replace("=", " ").split() if w.startswith("event")), None)
        if event and side and is_sensor(name):
            found[f"/dev/input/{event}"] = side
    return found


class Counter:
    """Finds big swings, whichever way the hand is turned."""
    # Not tuned with real arms yet
    START, END = 250, 120       # degrees per second. Two numbers, so a shaky swing doesn't count twice
    TURN = 80                   # degrees in all, so a flick of the wrist doesn't count
    LONGEST = 1.5               # seconds

    def __init__(self):
        self.reset()

    def reset(self):
        self.turned = self.seconds = self.speed = 0.0
        self.swinging = False

    def add(self, passed, gyro):
        """Returns a Stroke when one ends."""
        size = math.sqrt(gyro[0] ** 2 + gyro[1] ** 2 + gyro[2] ** 2)
        self.speed += (size - self.speed) * min(1, passed / 0.03)
        if not self.swinging:
            if self.speed <= self.START:
                return None
            self.swinging, self.turned, self.seconds = True, 0.0, 0.0
        self.turned += size * passed
        self.seconds += passed
        if self.speed > self.END:
            return None
        self.swinging = False
        return Stroke(self.turned, self.seconds) if self.turned >= self.TURN and self.seconds <= self.LONGEST else None


class Arm:
    """One Joy-Con that's being swung."""

    def __init__(self, path, side):
        self.path, self.side = path, side
        self.accel, self.gyro = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        self.strokes, self.count = [], 0
        self.samples, self.since = 0, time.monotonic()      # readings so far
        self.watching = None            # a function that gets every (seconds passed, accel, gyro)
        self._counter, self._at, self._passed, self._lost = Counter(), None, 0.005, False
        self._file = os.open(path, os.O_RDONLY | os.O_NONBLOCK)

    @property
    def speed(self):
        return self._counter.speed

    @property
    def swinging(self):
        return self._counter.swinging

    def update(self, forget=False):
        """Raises OSError when it's gone."""
        self.strokes = []
        while True:
            try:
                data = os.read(self._file, EVENT.size * 128)
            except BlockingIOError:
                break
            if not data:
                break
            for _, _, kind, code, value in EVENT.iter_unpack(data):
                if kind == ABS:                 # only what changed is sent
                    if code < 3:
                        self.accel[code] = value / PER_G
                    elif code < 6:
                        self.gyro[code - 3] = value / PER_DEGREE
                elif kind == MSC and code == TIMESTAMP:     # microseconds. Three readings arrive at once
                    if self._at is not None:
                        self._passed = min((value - self._at & 0xFFFFFFFF) / 1e6, 0.05)
                    self._at = value
                elif kind == SYN and code == SYN_DROPPED:   # too slow: what follows isn't whole
                    self._lost = True
                elif kind == SYN and code == SYN_REPORT:
                    if not self._lost and not forget:
                        self._reading()
                    self._lost = False
        if forget:
            self._counter.reset()

    def _reading(self):
        self.samples += 1
        if self.watching:
            self.watching(self._passed, tuple(self.accel), tuple(self.gyro))
        stroke = self._counter.add(self._passed, self.gyro)
        if stroke:
            self.strokes.append(stroke)
            self.count += 1

    def close(self):
        os.close(self._file)


class Motion:
    def __init__(self, controls=None):
        self.controls = controls
        self.arms = []
        self.refused = False        # there is a sensor, but this user may not read it
        self._looked_at = self._updated_at = None

    def _look(self):
        here = find()
        for arm in [a for a in self.arms if a.path not in here]:
            self._drop(arm)
        known = {a.path for a in self.arms}
        self.refused = False
        for path, side in here.items():
            if path not in known:
                try:
                    self.arms.append(Arm(path, side))
                except PermissionError:
                    self.refused = True
                except OSError:
                    pass        # gone again

    def _drop(self, arm):
        self.arms.remove(arm)
        arm.close()

    def update(self):
        now = time.monotonic()
        slept = self._updated_at is not None and now - self._updated_at > PAUSED
        self._updated_at = now
        if self._looked_at is None or now - self._looked_at >= LOOK_EVERY:
            self._looked_at = now
            self._look()
        for arm in self.arms[:]:
            try:
                arm.update(forget=slept)
            except OSError:
                self._drop(arm)
        if self.controls and any(arm.strokes for arm in self.arms):
            self.controls.still_playing()

    def _side(self, side):
        return next((a for a in self.arms if a.side == side), None)

    @property
    def left(self):
        return self._side("left")

    @property
    def right(self):
        return self._side("right")

    def of(self, player):
        """The arm of one of controls.players, or None. Two Joy-Cons for the same side can't be told apart."""
        side = side_of(player.stick) if player.stick else None
        same = [a for a in self.arms if a.side == side] if side else []
        return same[0] if len(same) == 1 else None

    def close(self):
        while self.arms:
            self._drop(self.arms[0])


def record(path):
    """Save every reading, to tune the counting with real swings."""
    motion = Motion()
    with open(path, "w") as file:
        file.write("side,passed,ax,ay,az,gx,gy,gz\n")
        print("Swing! Press Ctrl+C to stop.")
        try:
            while True:
                motion.update()
                for arm in motion.arms:
                    if not arm.watching:
                        arm.watching = lambda passed, accel, gyro, side=arm.side: file.write(
                            ",".join([side, f"{passed:.4f}", *(f"{v:.3f}" for v in accel + gyro)]) + "\n")
                    for stroke in arm.strokes:
                        print(f"{arm.side} {arm.count}: {stroke.degrees:.0f} degrees in {stroke.seconds:.2f} seconds")
                time.sleep(0.01)
        except KeyboardInterrupt:
            print(f"Saved in {path}")


if __name__ == "__main__":
    import sys
    record(sys.argv[1] if len(sys.argv) > 1 else "swings.csv")

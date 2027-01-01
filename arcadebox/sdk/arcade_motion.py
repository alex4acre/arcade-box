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

For slow, careful games, such as carrying or balancing something, use the tilt instead:

    arm.center()                                # how it's held now is straight. Do this at the start
    lean, lift = arm.tilt                       # degrees: right is +, and the end with the triggers up is +

    arm.heading                                 # degrees it points to the right, for aiming at the screen

arm.speed is how fast it turns right now, in degrees per second, and arm.turned how far this
stroke has gone, so a slow one can already do something. arm.accel (in g, with
gravity in it) and arm.gyro are the plain numbers: x points to the triggers, y to the left,
and z up out of the buttons.

A stroke counts as playing, and so does tilting in a game that uses the tilt, so Arcade Box doesn't go to sleep. Only buttons wake it up again.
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
    """Finds strokes, slow or fast, whichever way the hand is turned.

    It follows how far the hand has turned from where it began, so shaking, which goes back and
    forth, adds up to nothing. A stroke ends when the hand stops, turns back, or has gone all the way around.
    """
    START, END = 60, 35         # degrees per second. Two numbers, so a shaky stroke doesn't count twice
    TURN = 80                   # degrees. Less is a flick of the wrist
    BACK = 25                   # degrees the other way: that's the arm coming back
    AROUND = 360
    STOPPED = 0.1               # seconds
    LONGEST = 5                 # seconds. Slower is just moving about

    def __init__(self):
        self.reset()

    def reset(self):
        self.speed = 0.0
        self.swinging = False
        self._begin()

    def _begin(self, start=(0.0, 0.0, 0.0)):
        self._sum, self._far = list(start), (0.0, 0.0, 0.0)     # where it is now, and the farthest it got
        self.turned = self.seconds = self._far_at = self._still = 0.0

    def _done(self):
        good = self.turned >= self.TURN and self._far_at <= self.LONGEST
        return Stroke(self.turned, self._far_at) if good else None

    def add(self, passed, gyro):
        """Returns a Stroke when one ends."""
        size = math.hypot(*gyro)
        self.speed += (size - self.speed) * min(1, passed / 0.03)
        if not self.swinging:
            if self.speed <= self.START:
                return None
            self.swinging = True
            self._begin()
        self.seconds += passed
        for i in range(3):
            self._sum[i] += gyro[i] * passed
        turned = math.hypot(*self._sum)
        if turned > self.turned + 1:        # a hand that stands still drifts a little too
            self.turned, self._far, self._far_at = turned, tuple(self._sum), self.seconds
        self._still = self._still + passed if self.speed < self.END else 0.0
        if self._still >= self.STOPPED or self.seconds > self.LONGEST + 1:
            stroke, self.swinging = self._done(), False
        elif self.turned >= self.AROUND:
            stroke = self._done()
            self._begin()
        elif self.turned - turned > self.BACK:
            stroke = self._done()
            self._begin([now - far for now, far in zip(self._sum, self._far)])
        else:
            return None
        return stroke


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _length_one(v):
    size = math.hypot(*v)
    return tuple(c / size for c in v) if size > 1e-6 else (0.0, 0.0, 1.0)


class Tilt:
    """Which way is up, seen from the Joy-Con.

    How it turns tells at once, but adds up small mistakes. Gravity never drifts away, but every move of the
    hand shakes it. So it follows the turning, and gravity slowly corrects that.
    """
    SMOOTH = 0.12       # seconds, with gravity alone. More is calmer, less follows faster
    CORRECT = 0.6       # seconds, when it knows how it turns
    SHOVED = 0.25       # g more or less than gravity alone: then it's being swung, and says little
    NEW = 10            # degrees from before, to count as somebody playing

    def __init__(self):
        self.up = None
        self.used = False               # does the game look at it?
        self._played_at = None
        self.center()

    def add(self, passed, accel, gyro=None):
        if self.up is None:
            if any(accel):
                self.up = self._played_at = _length_one(accel)
            return
        if gyro:
            # What stays where it is in the room turns the other way, seen from the Joy-Con
            u, (x, y, z) = self.up, (math.radians(speed) * passed for speed in gyro)
            self.up = _length_one((u[0] - y * u[2] + z * u[1], u[1] - z * u[0] + x * u[2], u[2] - x * u[1] + y * u[0]))
        if abs(math.hypot(*accel) - 1) < self.SHOVED:
            part = min(1, passed / (self.CORRECT if gyro else self.SMOOTH))
            self.up = _length_one([u + (a - u) * part for u, a in zip(self.up, _length_one(accel))])

    def center(self):
        self._straight = up = self.up or (0.0, 0.0, 1.0)
        # The end with the triggers. When that already points up or down, the back of the buttons takes over
        end = (1.0, 0.0, 0.0) if abs(up[0]) < 0.8 else (0.0, 0.0, -1.0 if up[0] > 0 else 1.0)
        along = _dot(end, up)
        self._end = _length_one([e - u * along for e, u in zip(end, up)])
        u, e = up, self._end
        self._left = (u[1] * e[2] - u[2] * e[1], u[2] * e[0] - u[0] * e[2], u[0] * e[1] - u[1] * e[0])

    def degrees(self):
        self.used = True
        up = self.up or self._straight
        straight = _dot(up, self._straight)
        return tuple(math.degrees(math.atan2(_dot(up, way), straight)) for way in (self._left, self._end))

    def moved(self):
        """Has somebody tilted it since the last time this said so?"""
        if not self.used or self.up is None or _dot(self.up, self._played_at) > math.cos(math.radians(self.NEW)):
            return False
        self._played_at = self.up
        return True


class Heading:
    """Which way it points, left or right, like a compass that starts at 0.

    Gravity can't tell that, only adding up how it turns can. Every sensor says it turns a tiny bit when it
    doesn't, and that adds up too, so it has to be found out while somebody plays. A hand is never completely
    still, and waiting for that doesn't work: either it's never still enough, or a slow move counts as the error.
    But a hand goes back and forth and the error is always the same. So every stretch of time has a say, calm ones
    far more than others, and the one in the middle is right: then a few bad ones change nothing.
    """
    PIECE = 0.2         # seconds
    STRETCH = 15        # pieces. Long enough for a swaying hand to come back
    REMEMBER = 300      # stretches, one begins with every piece. The ones that say the least go first,
    FADE = 0.9995       # and they all say a bit less with every new one: a sensor changes when it gets warm
    LIKELY = 4          # degrees per second. Few sensors are worse than this,
    MOST = 6            # and none than this

    def __init__(self):
        self.degrees = 0.0
        self.used = False
        self._played_at = 0.0
        self._off = [0.0] * 3
        self._time, self._turned = 0.0, [0.0] * 3
        self._pieces = collections.deque(maxlen=self.STRETCH)
        self._stretches = [([0.0] * 3, 0.005)]      # until it knows more: a good sensor

    def add(self, passed, gyro, up):
        self._time += passed
        for i, speed in enumerate(gyro):
            self._turned[i] += speed * passed
        if self._time >= self.PIECE:
            self._pieces.append([turned / self._time for turned in self._turned])
            self._time, self._turned = 0.0, [0.0] * 3
            if len(self._pieces) >= 3:
                self._learn()
        # Around the line that goes straight up, however it's held. To the right is +
        self.degrees -= _dot([speed - off for speed, off in zip(gyro, self._off)], up) * passed

    def _learn(self):
        count = len(self._pieces)
        middle = [sum(piece[i] for piece in self._pieces) / count for i in range(3)]
        uneven = math.sqrt(sum((piece[i] - middle[i]) ** 2 for piece in self._pieces for i in range(3)) / count)
        uneven += sum(max(0, abs(speed) - self.LIKELY) for speed in middle)
        # Short ones at the start only help until there's something better
        self._stretches = [(speeds, say * self.FADE) for speeds, say in self._stretches]
        if len(self._stretches) >= self.REMEMBER:
            self._stretches.remove(min(self._stretches, key=lambda stretch: stretch[1]))
        self._stretches.append((middle, (count / self.STRETCH) ** 2 / (1 + uneven ** 2)))
        half = sum(say for _, say in self._stretches) / 2
        for i in range(3):
            so_far = 0
            for speed, say in sorted((middle[i], say) for middle, say in self._stretches):
                so_far += say
                if so_far >= half:
                    break
            self._off[i] = max(-self.MOST, min(self.MOST, speed))

    def center(self):
        self.degrees = self._played_at = 0.0

    def moved(self):
        """Like Tilt.moved()"""
        if not self.used or abs(self.degrees - self._played_at) < Tilt.NEW:
            return False
        self._played_at = self.degrees
        return True


class Arm:
    """One Joy-Con that's being swung."""

    def __init__(self, path, side):
        self.path, self.side = path, side
        self.accel, self.gyro = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        self.strokes, self.count = [], 0
        self.samples, self.since = 0, time.monotonic()      # readings so far
        self.watching = None            # a function that gets every (seconds passed, accel, gyro)
        self._tilt, self._heading = Tilt(), Heading()
        self._counter, self._at, self._passed, self._lost = Counter(), None, 0.005, False
        self._file = os.open(path, os.O_RDONLY | os.O_NONBLOCK)

    @property
    def speed(self):
        return self._counter.speed

    @property
    def swinging(self):
        return self._counter.swinging

    @property
    def turned(self):
        """Degrees so far in the stroke that's going on, to show something before it ends."""
        return self._counter.turned if self.swinging else 0.0

    @property
    def tilt(self):
        """(lean, lift) in degrees from how it was held at center()."""
        return self._tilt.degrees()

    @property
    def heading(self):
        """Degrees it points to the right of where it pointed at center(). An arm that moves sideways turns too."""
        self._heading.used = True
        return self._heading.degrees

    def center(self):
        """How it's held now is straight, whichever way that is."""
        self._tilt.center()
        self._heading.center()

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
        self._tilt.add(self._passed, self.accel, self.gyro)
        if self._tilt.up:
            self._heading.add(self._passed, self.gyro, self._tilt.up)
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
        if self.controls and any([arm._tilt.moved() or arm._heading.moved() or arm.strokes for arm in self.arms]):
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

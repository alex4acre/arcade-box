"""MakeCode Arcade's animations: pictures in turn, and movement along a path.

Follows pxt-common-packages (libs/game/animation.ts), Copyright (c) Microsoft
Corporation, MIT License. See LICENSE-MAKECODE.txt.
"""
import math

import makecode as mc

# How many numbers follow each letter in a path, such as "l 10 0 h -10".
# Small letters count from where the step starts, capitals from the corner.
NUMBERS = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "T": 2, "C": 6, "S": 4, "Z": 0}


def _round(x):
    return math.floor(x + 0.5)


def _number(text):
    n = mc.mc_parseFloat(text)
    if math.isnan(n):
        raise ValueError(f"an animation's path has {text!r} where a number should be")
    return n


class _Path:
    def __init__(self, text):
        words, self.steps = text.split(), []
        while words:
            letter = words.pop(0)
            count = NUMBERS.get(letter.upper())
            if count is None or len(words) < count:
                raise ValueError(f"an animation's path has a mistake at {letter!r}")
            self.steps.append((letter, [_number(w) for w in words[:count]]))
            del words[:count]
        self.reset()

    def reset(self):
        self.at, self.start, self.last, self.control = 0, None, None, None

    def run(self, sprite, step_ms, elapsed):
        """Put the sprite where it should be by now. True at the end."""
        node = math.floor(elapsed / step_ms) if step_ms else len(self.steps)
        if self.start is None:
            self.start = self.last = (sprite.x, sprite.y)
        while self.at < min(node, len(self.steps)):
            self.control = self.move(sprite, *self.steps[self.at], 1)
            self.last = (sprite.x, sprite.y)
            self.at += 1
        if node >= len(self.steps):
            return True
        self.move(sprite, *self.steps[self.at], (elapsed % step_ms) / step_ms)
        return False

    def move(self, sprite, letter, numbers, along):
        """Go part of the way (0 to 1) through a step. Gives its last control point."""
        (x0, y0), kind = self.last, letter.upper()
        from_x, from_y = (0, 0) if letter == kind else (x0, y0)
        if kind in "HVZ":
            end = {"H": lambda: (numbers[0] + from_x, y0), "V": lambda: (x0, numbers[0] + from_y),
                   "Z": lambda: self.start}[kind]()
            points = [end]
        else:
            points = [(numbers[i] + from_x, numbers[i + 1] + from_y) for i in range(0, len(numbers), 2)]
        if kind == "M":
            if along == 1:
                sprite.setPosition(*points[0])
            return None
        if kind in "TS":        # carries on smoothly from the curve before
            if self.control is None:
                raise ValueError("in an animation's path, S and T have to follow a curve")
            points.insert(0, (2 * x0 - self.control[0], 2 * y0 - self.control[1]))
        left = 1 - along
        if len(points) == 1:
            x1, y1 = points[0]
            sprite.setPosition(_round((x1 - x0) * along) + x0, _round((y1 - y0) * along) + y0)
            return None
        if len(points) == 2:
            parts = (left * left, 2 * left * along, along * along)
        else:
            parts = (left ** 3, 3 * left * left * along, 3 * left * along * along, along ** 3)
        points.insert(0, (x0, y0))
        sprite.setPosition(*(_round(sum(p * point[axis] for p, point in zip(parts, points))) for axis in (0, 1)))
        return points[-2]


class _Pictures:
    def __init__(self, sprite, frames, ms, loop):
        self.sprite, self.frames, self.ms, self.loop = sprite, frames, ms, loop
        self.elapsed, self.last = 0, -1

    def update(self, ms):
        self.elapsed += ms
        frame = math.floor(self.elapsed / self.ms)
        if frame != self.last and self.frames:
            if not self.loop and frame >= len(self.frames):
                return True
            self.sprite.setImage(self.frames[frame % len(self.frames)])
        self.last = frame
        return False


class _Movement:
    def __init__(self, sprite, path, ms, loop):
        self.sprite, self.path, self.ms, self.loop = sprite, path, ms, loop
        self.start, self.elapsed = (sprite.x, sprite.y), 0

    def update(self, ms):
        self.elapsed += ms
        if self.path.run(self.sprite, self.ms, self.elapsed):
            if not self.loop:
                return True
            self.elapsed = 0
            self.path.reset()
            self.sprite.setPosition(*self.start)
        return False


class _Action:
    """The older kind: a sprite shows these pictures while it has this action."""

    def __init__(self, action, ms):
        self.action, self.ms = action, ms
        self.frames, self.sprites = [], []
        self.at, self.since = -1, 0

    def addAnimationFrame(self, frame):
        self.frames.append(frame)
        self.at = len(self.frames) - 1

    def setInterval(self, ms):
        self.ms = ms

    def update(self, ms):
        self.since += ms
        if self.since >= self.ms and self.frames:
            self.at, self.since = (self.at + 1) % len(self.frames), 0
        self.sprites = [s for s in self.sprites if not s.gone]
        for sprite in self.sprites:
            if sprite.action == self.action and self.frames and sprite.image is not self.frames[self.at]:
                sprite.setImage(self.frames[self.at])


def update(ms):
    """Move every animation on. The main loop calls this for each frame."""
    for action in mc.rt.actions:
        action.update(ms)
    for anim in list(mc.rt.animations):
        if (anim.sprite.gone or anim.update(ms)) and anim in mc.rt.animations:
            mc.rt.animations.remove(anim)


def _start(anim):
    """A new animation takes the place of a sprite's old one of the same kind."""
    mc.rt.animations = [a for a in mc.rt.animations if a.sprite is not anim.sprite or type(a) is not type(anim)]
    mc.rt.animations.append(anim)


class animation:
    class AnimationTypes:
        All, ImageAnimation, MovementAnimation = range(3)

    flyToCenter = "L 80 60"
    shake = "m 4 -1 m 1 2 m -6 2 m -4 -8 m 8 8 m 2 -4 m -8 0 m 6 3 m -3 -2"
    bounceRight = "q 7 0 15 40 q 10 -30 15 -25 q 10 5 15 25 q 5 -25 10 0 q 4 -15 8 0 q 2 -10 4 0 q 1 -5 1 0 q 0 -2 1 0"
    bounceLeft = "q -7 0 -15 40 q -10 -30 -15 -25 q -10 5 -15 25 q -5 -25 -10 0 q -4 -15 -8 0 q -2 -10 -4 0 q -1 -5 -1 0 q 0 -2 -1 0"
    parachuteRight = ("q 20 10 40 5 q 2 -2 0 0 q -15 10 -30 5 q -2 -2 0 0 q 10 10 20 5 q 2 -2 0 0 q -5 5 -10 3 q -1 -1 0 0 "
                      "q 2 2 5 1 l 0 2 l 0 2 l 0 2")
    parachuteLeft = ("q -20 10 -40 5 q -2 -2 0 0 q 15 10 30 5 q 2 -2 0 0 q -10 10 -20 5 q -2 -2 0 0 q 5 5 10 3 q 1 -1 0 0 "
                     "q -2 2 -5 1 l 0 2 l 0 2 l 0 2")
    easeRight = "h 5 h 10 h 20 h 30 h 20 h 10 h 5"
    easeLeft = "h -5 h -10 h -20 h -30 h -20 h -10 h -5"
    easeDown = "v 5 v 10 v 20 v 30 v 20 v 10 v 5"
    easeUp = "v -5 v -10 v -20 v -30 v -20 v -10 v -5"
    waveRight = "c 25 -15 15 -5 20 0"
    waveLeft = "c -25 -15 -15 -5 -20 0"
    bobbing = "c 0 -20 0 20 0 0"
    bobbingRight = "c 5 -20 15 20 20 0"
    bobbingLeft = "c -5 -20 -15 20 -20 0"

    @staticmethod
    def animationPresets(path):
        return path

    @staticmethod
    def runImageAnimation(sprite, frames, ms=None, loop=False):
        _start(_Pictures(sprite, frames, ms or 500, bool(loop)))

    @staticmethod
    def runMovementAnimation(sprite, text, ms=None, loop=False):
        path = _Path(text)
        # MakeCode doesn't move a sprite that isn't given a time
        if path.steps and ms:
            _start(_Movement(sprite, path, ms / len(path.steps), bool(loop)))

    @staticmethod
    def stopAnimation(kind, sprite):
        types = {1: (_Pictures,), 2: (_Movement,)}.get(kind, (_Pictures, _Movement))
        mc.rt.animations = [a for a in mc.rt.animations if a.sprite is not sprite or not isinstance(a, types)]
        if kind != animation.AnimationTypes.MovementAnimation:
            sprite.action = -1

    @staticmethod
    def createAnimation(action, ms):
        mc.rt.actions.append(_Action(action, ms))
        return mc.rt.actions[-1]

    @staticmethod
    def attachAnimation(sprite, action):
        if sprite not in action.sprites:
            action.sprites.append(sprite)

    @staticmethod
    def setAction(sprite, action):
        sprite.action = action

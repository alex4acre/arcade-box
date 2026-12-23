"""The parts of MakeCode Arcade that converted games need, on top of Pygame.

arcadebox/makecode/convert.js turns a game into Python that uses the names in
this file: sprites, controller, game, music and so on. They work as they do in
MakeCode, and api.d.ts lists them all. Names starting with mc_ are small helpers
for places where TypeScript and Python count or compare differently.

The drawing rules (circles, lines, text) follow pxt-common-packages, Copyright
(c) Microsoft Corporation, MIT License. See LICENSE-MAKECODE.txt.
"""
import functools
import json
import math
import os
import random
import re
import sys
import threading
import time
import types
from pathlib import Path

import pygame

import makecode_font
from arcade_input import Controls

try:
    import numpy
except ImportError:
    numpy = None        # the game still runs, but without sound

W, H = 160, 120
FRAME = 0.02            # MakeCode draws 50 times a second
DEFAULT_PALETTE = ["#000000", "#ffffff", "#ff2121", "#ff93c4", "#ff8135", "#fff609", "#249ca3", "#78dc52",
                   "#003fad", "#87f2ff", "#8e2ec4", "#a4839f", "#5c406c", "#e5cdc4", "#91463d", "#000000"]


# ------------------------------------------------------------ TypeScript helpers

mc_floor, mc_ceil, mc_random = math.floor, math.ceil, random.random
mc_sin, mc_cos, mc_tan, mc_asin, mc_acos, mc_atan2 = math.sin, math.cos, math.tan, math.asin, math.acos, math.atan2
mc_exp, mc_pi = math.exp, math.pi


def mc_log(x):
    return math.log(x) if x > 0 else -math.inf if x == 0 else math.nan


def mc_sqrt(x):
    return math.sqrt(x) if x >= 0 else math.nan


def mc_pow(a, b):
    return a ** b


def mc_sign(x):
    return (x > 0) - (x < 0)


def mc_constrain(x, low, high):
    return max(low, min(high, x))


def mc_idiv(a, b):
    return int(a / b)


def mc_rem(a, b):
    """% in TypeScript keeps the sign of the first number."""
    if a >= 0 and b > 0:
        return a % b
    result = math.fmod(a, b)
    return int(result) if isinstance(a, int) and isinstance(b, int) else result


def mc_i32(x):
    x = int(x)
    return x if -2147483648 <= x <= 2147483647 else ((x + 0x80000000) & 0xFFFFFFFF) - 0x80000000


def mc_shl(a, b):
    return mc_i32(int(a) << (int(b) & 31))


def mc_ushr(a, b):
    return (int(a) & 0xFFFFFFFF) >> (int(b) & 31)


def mc_range(start, end, step, inclusive=False):
    if type(start) is int and type(end) is int and type(step) is int:
        return range(start, end + (inclusive and (1 if step > 0 else -1)), step)
    return _float_range(start, end, step, inclusive)


def _float_range(x, end, step, inclusive):
    while (x < end if step > 0 else x > end) or (inclusive and x == end):
        yield x
        x += step


def mc_str(x):
    if x is None:
        return "null"
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, float):
        return str(int(x)) if x.is_integer() else repr(x)
    return str(x)


def mc_parseInt(s):
    match = re.match(r"\s*([+-]?\d+)", s)
    return int(match.group(1)) if match else math.nan


def mc_parseFloat(s):
    match = re.match(r"\s*([+-]?\d*\.?\d+)", s)
    return float(match.group(1)) if match else math.nan


def mc_char(s, i):
    return s[int(i)] if 0 <= i < len(s) else ""


def mc_substr(s, start, length=None):
    start = max(0, start + len(s)) if start < 0 else start
    return s[start:] if length is None else s[start:start + max(0, length)]


def mc_index(items, item):
    for i, other in enumerate(items):
        if other == item:
            return i
    return -1


def mc_remove(items, item):
    i = mc_index(items, item)
    if i >= 0:
        items.pop(i)
    return i >= 0


def mc_join(items, separator):
    return separator.join(mc_str(i) for i in items)


def mc_each(items, use):
    for item in list(items):
        use(item)


def mc_compare(compare):
    return functools.cmp_to_key(compare)


def mc_object(**fields):
    return types.SimpleNamespace(**fields)


def mc_percent_chance(percent):
    return random.random() * 100 < percent


def randint(low, high):
    low, high = int(low), int(high)
    return random.randint(min(low, high), max(low, high))


def parseColor(text):
    text = text.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


# ------------------------------------------------------------ pictures

class _Palette:
    colors = [(0, 0, 0)] * 256

    @classmethod
    def use(cls, hexes):
        colors = [parseColor(h) for h in (hexes or DEFAULT_PALETTE)][:16]
        cls.colors = colors + [(0, 0, 0)] * (256 - len(colors))


_circles = {}
_texts = {}


class Image:
    """A picture made of color numbers. 0 is see-through."""

    def __init__(self, width, height, surface=None):
        self.width, self.height = int(width), int(height)
        if surface is None:
            surface = pygame.Surface((max(0, self.width), max(0, self.height)), 0, 8)
        surface.set_palette(_Palette.colors)
        surface.set_colorkey(0)
        self.surface = surface
        self.changed()

    def changed(self):
        self._mask = self._box = None

    def mask(self):
        if self._mask is None:
            self._mask = pygame.mask.from_surface(self.surface)
        return self._mask

    def box(self):
        """The smallest rectangle around what isn't see-through."""
        if self._box is None:
            self._box = self.surface.get_bounding_rect()
        return self._box

    def clone(self):
        return Image(self.width, self.height, self.surface.copy())

    def doubled(self):
        size = (self.width * 2, self.height * 2)
        return Image(*size, pygame.transform.scale(self.surface, size))

    def copyFrom(self, other):
        self.drawImage(other, 0, 0)

    def fill(self, c):
        self.surface.fill(c & 15)
        self.changed()

    def fillRect(self, x, y, w, h, c):
        if w >= 1 and h >= 1:
            self.surface.fill(c, (int(x), int(y), int(w), int(h)))
            self._mask = self._box = None

    def drawRect(self, x, y, w, h, c):
        if w <= 0 or h <= 0:
            return
        self.fillRect(x, y, w, 1, c)
        self.fillRect(x, y + h - 1, w, 1, c)
        self.fillRect(x, y, 1, h, c)
        self.fillRect(x + w - 1, y, 1, h, c)

    def setPixel(self, x, y, c):
        self.surface.set_at((int(x), int(y)), c)
        self._mask = self._box = None

    def getPixel(self, x, y):
        x, y = int(x), int(y)
        return self.surface.get_at_mapped((x, y)) if 0 <= x < self.width and 0 <= y < self.height else 0

    def drawTransparentImage(self, other, x, y):
        self.surface.blit(other.surface, (int(x), int(y)))
        self._mask = self._box = None

    def drawImage(self, other, x, y):
        self.surface.fill(0, (int(x), int(y), other.width, other.height))
        self.drawTransparentImage(other, x, y)

    def flipX(self):
        self._replace(pygame.transform.flip(self.surface, True, False))

    def flipY(self):
        self._replace(pygame.transform.flip(self.surface, False, True))

    def _replace(self, surface):
        surface.set_palette(_Palette.colors)
        surface.set_colorkey(0)
        self.surface = surface
        self.changed()

    def replace(self, old, new):
        table = bytes(new if i == old else i for i in range(256))
        size = self.surface.get_size()
        if size[0] and size[1]:
            pixels = pygame.image.tostring(self.surface, "P").translate(table)
            self._replace(pygame.image.fromstring(pixels, size, "P"))

    def drawLine(self, x0, y0, x1, y1, c):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        if x1 < x0:
            x0, y0, x1, y1 = x1, y1, x0, y0
        if y0 == y1:
            self.fillRect(x0, y0, x1 - x0 + 1, 1, c)
        elif x0 == x1:
            self.fillRect(x0, min(y0, y1), 1, abs(y1 - y0) + 1, c)
        else:
            pygame.draw.line(self.surface, _color(self.surface, c), (x0, y0), (x1, y1))
            self.changed()

    def drawCircle(self, cx, cy, r, c):
        cx, cy, r = int(cx), int(cy), int(r)
        x, y, dx, dy = r - 1, 0, 1, 1
        err = dx - (r << 1)
        while x >= y:
            for px, py in ((x, y), (y, x)):
                for sx in (px, -px):
                    self.setPixel(cx + sx, cy + py, c)
                    self.setPixel(cx + sx, cy - py, c)
            if err <= 0:
                y += 1
                err += dy
                dy += 2
            if err > 0:
                x -= 1
                dx += 2
                err += dx - (r << 1)

    def fillCircle(self, cx, cy, r, c):
        r = int(r)
        if r <= 0:
            return
        if (r, c) not in _circles:
            stamp = Image(r * 2, r * 2)
            x, y, dx, dy = r - 1, 0, 1, 1
            err = dx - (r << 1)
            while x >= y:
                for px, py in ((x, y), (y, x), (-x, y), (-y, x)):
                    stamp.fillRect(r + px, r - py, 1, 1 + (py << 1), c)
                if err <= 0:
                    y += 1
                    err += dy
                    dy += 2
                if err > 0:
                    x -= 1
                    dx += 2
                    err += dx - (r << 1)
            _circles[r, c] = stamp
        self.drawTransparentImage(_circles[r, c], int(cx) - r, int(cy) - r)

    def fillTriangle(self, x0, y0, x1, y1, x2, y2, c):
        points = [(int(x0), int(y0)), (int(x1), int(y1)), (int(x2), int(y2))]
        pygame.draw.polygon(self.surface, _color(self.surface, c), points)
        self.changed()

    def print(self, text, x, y, color=None, font=None):
        font, color = font or image.font8, color or 1
        for i, line in enumerate(text.split("\n")):
            if line:
                self.drawTransparentImage(_letters(line, color, font), x, y + i * (font.charHeight + 2))

    def printCenter(self, text, y, color=None, font=None):
        font = font or image.font8
        self.print(text, (self.width - len(text) * font.charWidth) / 2, y, color, font)


def _color(surface, c):
    """For pygame.draw, which wants a color or a mapped number."""
    return int(c)


def _letters(text, color, font):
    key = (text, color, font.name, font.size)
    found = _texts.get(key)
    if found is None:
        if len(_texts) > 600:
            _texts.clear()
        size = font.size
        found = Image(len(text) * font.charWidth, font.charHeight)
        for i, letter in enumerate(text):
            for column, bits in enumerate(font.columns(letter)):
                for row in range(font.charHeight // size):
                    if bits >> row & 1:
                        found.fillRect((i * 6 + column) * size, row * size, size, size, color)
        _texts[key] = found
    return found


class Font:
    def __init__(self, name, letters, height, size=1):
        self.name, self.letters, self.size, self.height = name, letters, size, height
        self.charWidth, self.charHeight = 6 * size, height * size

    def columns(self, letter):
        return bytes.fromhex(self.letters.get(letter, self.letters[" "]))


class image:
    font8 = Font("font8", makecode_font.FONT8, 8)
    font5 = Font("font5", makecode_font.FONT5, 5)

    @staticmethod
    def create(w, h):
        return Image(w, h)

    @staticmethod
    def scaledFont(font, size):
        size = int(size)
        return font if size < 2 else Font(font.name, font.letters, font.height, font.size * size)

    @staticmethod
    def doubledFont(font):
        return image.scaledFont(font, 2)


def img(text):
    rows = [r for r in ("".join(line.split()) for line in text.splitlines()) if r]
    width = max(map(len, rows), default=0)
    if not width:
        return Image(0, 0)
    table = {ord(d): i for i, d in enumerate("0123456789abcdef")}
    table.update({ord("."): 0, ord("#"): 1})
    table.update({ord(d): i for i, d in enumerate("ABCDEF", 10)})
    pixels = "".join(r.ljust(width, ".") for r in rows).translate(table).encode("latin-1")
    return Image(width, len(rows), pygame.image.fromstring(pixels, (width, len(rows)), "P"))


def hex(text):
    return bytes.fromhex("".join(text.split()))


# ------------------------------------------------------------ running things at once

class _Stop(BaseException):
    """Ends a task when the game is over or restarts."""


class _Reset(BaseException):
    pass


class _Task:
    """Code that can pause. Only one task, or the main loop, runs at a time."""

    def __init__(self, body):
        self.go = threading.Semaphore(0)
        self.until, self.condition = 0, None
        self.done, self.error, self.stopping = False, None, False
        self.thread = threading.Thread(target=self._run, args=(body,), daemon=True)
        self.started = False

    def _run(self, body):
        self.go.acquire()
        try:
            if not self.stopping:
                body()
        except _Stop:
            pass
        except BaseException as e:
            self.error = e
        self.done = True
        rt.back.release()

    def resume(self):
        if not self.started:
            self.started = True
            self.thread.start()
        rt.task, before = self, rt.task
        self.go.release()
        rt.back.acquire()
        rt.task = before
        if self.error:
            raise self.error

    def wait(self):
        rt.back.release()
        self.go.acquire()
        if self.stopping:
            raise _Stop()


_paused = 0     # seconds spent in the pause menu, so games don't notice them


def _clock():
    return time.monotonic() - _paused


class _Runtime:
    """Everything that starts afresh when a game restarts."""

    def __init__(self):
        self.back = threading.Semaphore(0)
        self.task = None
        self.tasks = []
        self.started = _clock()
        self.updates, self.intervals, self.renderables = [], [], []
        self.updating = None
        self.dialog = None
        self.background, self.background_image = 0, None
        self.sprites, self.moved = [], []
        self.kinds = 1000
        self.order = 0
        self.overlaps, self.tile_overlaps, self.busy = [], [], set()
        self.created, self.destroyed = [], []
        self.camera = types.SimpleNamespace(x=0, y=0, sprite=None)
        self.map = None
        self.score, self.life, self.countdown = None, None, None
        self.show_score = self.show_life = True
        self.others = []        # the scores of players 2 to 4
        self.life_zero = self.countdown_end = None
        self.over_messages = {}
        self.frames = 0

    def next_order(self):
        self.order += 1
        return self.order


rt = _Runtime()
screen = None


def _now():
    return (_clock() - rt.started) * 1000


def _start(body):
    task = _Task(body)
    rt.tasks.append(task)
    return task


def pause(ms):
    if rt.task is None:
        raise RuntimeError("This game pauses while it draws the screen")
    rt.task.until = _clock() + max(0, ms) / 1000
    rt.task.wait()


def pauseUntil(condition, timeout=None):
    if rt.task is None:
        raise RuntimeError("This game pauses while it draws the screen")
    if condition():
        return
    rt.task.condition = condition
    rt.task.until = _clock() + timeout / 1000 if timeout else math.inf
    rt.task.wait()


def forever(body):
    def loop():
        while True:
            body()
            pause(20)
    _start(loop)


def _run_tasks():
    """Give a turn to every task that is ready."""
    now = _clock()
    for task in list(rt.tasks):
        if task.condition:
            if now < task.until and not task.condition():
                continue
            task.condition = None
        elif now < task.until:
            continue
        task.until = 0
        task.resume()
        if task.done and task in rt.tasks:
            rt.tasks.remove(task)


def _stop_tasks():
    for task in rt.tasks:
        task.stopping = True
        if task.started and not task.done:
            task.go.release()
            rt.back.acquire()
    rt.tasks.clear()


class control:
    @staticmethod
    def runInParallel(body):
        _start(body)

    inBackground = runInParallel

    @staticmethod
    def millis():
        return int(_now())


# ------------------------------------------------------------ buttons

class ControllerButtonEvent:
    Pressed, Released, Repeated = 0, 1, 2


class _Button:
    def __init__(self, name):
        self.name = name
        self.handlers = {0: [], 1: [], 2: []}
        self.down = False
        self.repeat_at = 0

    def isPressed(self):
        return self.down

    def onEvent(self, event, handler):
        self.handlers[event] = [handler]

    def update(self, down, events):
        changed, self.down = down != self.down, down
        now = _clock()
        if changed:
            self.repeat_at = now + 0.5
        if not events:
            return
        if changed:
            fired = self.handlers[0 if down else 1]
        elif down and now >= self.repeat_at:
            self.repeat_at = now + 0.05
            fired = self.handlers[2]
        else:
            return
        for handler in fired:
            _start(handler)


class ControllerButton:
    Left, Up, Right, Down, A, B = range(1, 7)


class _Controller:
    """One player's buttons."""

    def __init__(self):
        self.A, self.B, self.up, self.down = _Button("a"), _Button("b"), _Button("up"), _Button("down")
        self.left, self.right, self.menu = _Button("left"), _Button("right"), _Button("menu")
        self.buttons = [self.left, self.up, self.right, self.down, self.A, self.B, self.menu]
        self.moving = []        # [sprite, vx, vy, was moving]

    def clear(self):
        for button in self.buttons:
            button.handlers = {0: [], 1: [], 2: []}
        self.moving = []

    def isPressed(self, button):
        return self.buttons[button - 1].down

    def onButtonEvent(self, button, event, handler):
        self.buttons[button - 1].onEvent(event, handler)

    def moveSprite(self, sprite, vx=100, vy=100):
        for m in self.moving:
            if m[0] is sprite:
                if m[1] and not vx:
                    sprite.vx = 0
                if m[2] and not vy:
                    sprite.vy = 0
                m[1], m[2] = vx, vy
                return
        self.moving.append([sprite, vx, vy, False])

    def dx(self, step=100):
        return (self.right.down - self.left.down) * step * FRAME

    def dy(self, step=100):
        return (self.down.down - self.up.down) * step * FRAME

    def move(self):
        x = self.right.down - self.left.down
        y = self.down.down - self.up.down
        self.moving = [m for m in self.moving if not m[0].gone]
        for m in self.moving:
            sprite, vx, vy, was_moving = m
            if x or y or was_moving:
                slower = math.sqrt(0.5) if x and y and vx and vy else 1
                if vx:
                    sprite.vx = x * vx * slower
                if vy:
                    sprite.vy = y * vy * slower
            m[3] = bool(x or y)


# As in MakeCode, controller.A is player 1's A button.
controller = _Controller()
_controllers = [controller, _Controller(), _Controller(), _Controller()]
controller.player1, controller.player2, controller.player3, controller.player4 = _controllers


# ------------------------------------------------------------ sprites

class SpriteFlag:
    Ghost, RelativeToCamera, Invisible = "ghost", "relative", "invisible"
    AutoDestroy, StayInScreen, BounceOnWall, GhostThroughWalls = "auto", "stay", "bounce", "through"


class SpriteKind:
    Player, Projectile, Food, Enemy = 1, 2, 3, 4

    @staticmethod
    def create():
        rt.kinds += 1
        return rt.kinds


class Sprite:
    def __init__(self, picture, kind):
        self.image = picture
        self._kind = kind
        self.x, self.y = W / 2, H / 2
        self.vx = self.vy = self.ax = self.ay = 0
        self.z, self.order = 0, rt.next_order()
        self.lifespan = None
        self.scale, self.rotationDegrees = 1, 0
        self.flags = set()
        self.gone = False
        self.saying = None      # (text, started, ends, animated, color, box)

    width = property(lambda self: self.image.width * self.scale)
    height = property(lambda self: self.image.height * self.scale)

    @property
    def left(self):
        return self.x - self.width / 2

    @left.setter
    def left(self, v):
        self.x = v + self.width / 2

    @property
    def right(self):
        return self.x + self.width / 2

    @right.setter
    def right(self, v):
        self.x = v - self.width / 2

    @property
    def top(self):
        return self.y - self.height / 2

    @top.setter
    def top(self, v):
        self.y = v + self.height / 2

    @property
    def bottom(self):
        return self.y + self.height / 2

    @bottom.setter
    def bottom(self, v):
        self.y = v - self.height / 2

    def kind(self):
        return self._kind

    def setKind(self, kind):
        self._kind = kind

    def setImage(self, picture):
        self.image = picture

    def setPosition(self, x, y):
        self.x, self.y = x, y

    def setVelocity(self, vx, vy):
        self.vx, self.vy = vx, vy

    def setFlag(self, flag, on):
        (self.flags.add if on else self.flags.discard)(flag)

    def setStayInScreen(self, on):
        self.setFlag(SpriteFlag.StayInScreen, on)

    def setBounceOnWall(self, on):
        self.setFlag(SpriteFlag.BounceOnWall, on)

    def startEffect(self, effect, ms=None):
        pass

    def sayText(self, text, ms=None, animated=False, color=15, box=1):
        if text is None or text == "":
            self.saying = None
            return
        now = _clock()
        self.saying = (mc_str(text), now, now + ms / 1000 if ms is not None else math.inf, animated, color, box)

    def say(self, text, ms=None):
        self.sayText(text, ms)

    def tilemapLocation(self):
        size = rt.map.size if rt.map else 16
        return _Location(int(self.x // size), int(self.y // size))

    def hitbox(self):
        """(left, top, width, height) of what you can touch"""
        box = self.image.box()
        return (self.left + box.x * self.scale, self.top + box.y * self.scale, box.w * self.scale, box.h * self.scale)

    def overlapsWith(self, other):
        if other is self or self.gone or other.gone or "ghost" in self.flags or "ghost" in other.flags:
            return False
        ax, ay, aw, ah = self.hitbox()
        bx, by, bw, bh = other.hitbox()
        if ax >= bx + bw or bx >= ax + aw or ay >= by + bh or by >= ay + ah:
            return False
        if self.scale != 1 or other.scale != 1:
            return True
        offset = (math.floor(other.left) - math.floor(self.left), math.floor(other.top) - math.floor(self.top))
        return self.image.mask().overlap(other.image.mask(), offset) is not None

    def destroy(self):
        if self.gone:
            return
        self.gone = True
        if self in rt.sprites:
            rt.sprites.remove(self)
        for kind, handler in list(rt.destroyed):
            if kind == self._kind:
                handler(self)

    def draw(self, target):
        if "invisible" in self.flags:
            return
        relative = "relative" in self.flags
        cam_x, cam_y = (0, 0) if relative else (rt.camera.x, rt.camera.y)
        surface, x, y = self.image.surface, self.left, self.top
        if self.scale != 1 or self.rotationDegrees:
            size = (max(1, int(self.width)), max(1, int(self.height)))
            surface = pygame.transform.scale(surface, size)
            if self.rotationDegrees:
                surface = pygame.transform.rotate(surface, -self.rotationDegrees)
            x, y = self.x - surface.get_width() / 2, self.y - surface.get_height() / 2
        x, y = math.floor(x) - cam_x, math.floor(y) - cam_y
        target.surface.blit(surface, (x, y))
        if self.saying:
            self.draw_words(target, x, y)

    def draw_words(self, target, x, y):
        text, started, ends, animated, color, box = self.saying
        now = _clock()
        if now > ends:
            self.saying = None
            return
        if animated:
            text = text[:int((now - started) * 40) + 1]
        lines = _wrap(text, 16)
        w, h = max(map(len, lines)) * 6 + 2, len(lines) * 10
        left = max(1, min(W - w - 1, x + self.width // 2 - w // 2))
        top = max(1, y - h - 4)
        target.fillRect(left, top, w, h, box)
        target.fillRect(left - 1, top + 1, 1, h - 2, box)
        target.fillRect(left + w, top + 1, 1, h - 2, box)
        point = max(left + 2, min(left + w - 3, x + self.width // 2))
        target.fillRect(point - 1, top + h, 3, 1, box)
        target.fillRect(point, top + h + 1, 1, 1, box)
        for i, line in enumerate(lines):
            target.print(line, left + 1, top + 1 + i * 10, color)


class sprites:
    @staticmethod
    def create(picture, kind=0):
        s = Sprite(picture, kind)
        rt.sprites.append(s)
        for k, handler in list(rt.created):
            if k == kind:
                handler(s)
        return s

    @staticmethod
    def createProjectileFromSprite(picture, source, vx, vy):
        s = sprites.create(picture, SpriteKind.Projectile)
        s.setPosition(source.x, source.y)
        s.setVelocity(vx, vy)
        s.setFlag(SpriteFlag.AutoDestroy, True)
        return s

    @staticmethod
    def createProjectileFromSide(picture, vx, vy):
        s = sprites.create(picture, SpriteKind.Projectile)
        s.setVelocity(vx, vy)
        s.setFlag(SpriteFlag.AutoDestroy, True)
        if vx:
            s.x = rt.camera.x + (0 if vx > 0 else W)
        if vy:
            s.y = rt.camera.y + (0 if vy > 0 else H)
        return s

    @staticmethod
    def allOfKind(kind):
        return [s for s in rt.sprites if s._kind == kind]

    @staticmethod
    def destroy(s):
        s.destroy()

    @staticmethod
    def destroyAllSpritesOfKind(kind):
        for s in sprites.allOfKind(kind):
            s.destroy()

    @staticmethod
    def onOverlap(a, b, handler):
        rt.overlaps.append((a, b, handler))

    @staticmethod
    def onCreated(kind, handler):
        rt.created.append((kind, handler))

    @staticmethod
    def onDestroyed(kind, handler):
        rt.destroyed.append((kind, handler))


def _run_once(key, body):
    """Start a handler, unless the same one is still going."""
    if key in rt.busy:
        return
    rt.busy.add(key)

    def run():
        try:
            body()
        finally:
            rt.busy.discard(key)
    _start(run)


def _move_sprites(dt):
    for s in list(rt.sprites):
        s.vx += s.ax * dt
        s.vy += s.ay * dt
        _slide(s, s.vx * dt, s.vy * dt)
        if s.lifespan is not None:
            s.lifespan -= dt * 1000
            if s.lifespan <= 0:
                s.destroy()
                continue
        if "stay" in s.flags or "bounce" in s.flags:
            _keep_in(s)
        if "auto" in s.flags:
            x, y = s.x - rt.camera.x, s.y - rt.camera.y
            if x < -s.width or x > W + s.width or y < -s.height or y > H + s.height:
                s.destroy()
    for a_kind, b_kind, handler in list(rt.overlaps):
        for a in sprites.allOfKind(a_kind):
            for b in sprites.allOfKind(b_kind):
                if a.overlapsWith(b):
                    _run_once((handler, a, b), functools.partial(_if_there, handler, a, b))
    for kind, tile, handler in list(rt.tile_overlaps):
        for s in sprites.allOfKind(kind):
            where = s.tilemapLocation()
            if tiles.tileAtLocationEquals(where, tile):
                _run_once((handler, s), functools.partial(handler, s, where))


def _if_there(handler, a, b):
    if not a.gone and not b.gone:
        handler(a, b)


def _keep_in(s):
    w, h = (rt.map.columns * rt.map.size, rt.map.rows * rt.map.size) if rt.map else (W, H)
    bounce = "bounce" in s.flags
    if s.left < 0 or s.right > w:
        s.x = max(s.width / 2, min(w - s.width / 2, s.x))
        s.vx = -s.vx if bounce else s.vx
    if s.top < 0 or s.bottom > h:
        s.y = max(s.height / 2, min(h - s.height / 2, s.y))
        s.vy = -s.vy if bounce else s.vy


def _slide(s, dx, dy):
    """Move a sprite, stopping at walls."""
    if not rt.map or "ghost" in s.flags or "through" in s.flags:
        s.x += dx
        s.y += dy
        return
    steps = max(1, math.ceil(max(abs(dx), abs(dy)) / 4))
    for _ in range(steps):
        for axis, move in (("x", dx / steps), ("y", dy / steps)):
            if not move:
                continue
            before = getattr(s, axis)
            setattr(s, axis, before + move)
            hit = rt.map.wall_in(s.hitbox())
            if not hit:
                continue
            # line up with the wall
            left, top, w, h = s.hitbox()
            size = rt.map.size
            near, length, tile = (left, w, hit[0]) if axis == "x" else (top, h, hit[1])
            shift = tile * size - (near + length) if move > 0 else (tile + 1) * size - near
            setattr(s, axis, before + move + shift)
            if rt.map.wall_in(s.hitbox()):
                setattr(s, axis, before)
            speed = "v" + axis
            setattr(s, speed, -getattr(s, speed) if "bounce" in s.flags else 0)


# ------------------------------------------------------------ maps

class TileScale:
    Eight, Sixteen, ThirtyTwo = 8, 16, 32


class _Location:
    def __init__(self, column, row):
        self.column, self.row = column, row

    @property
    def x(self):
        return (self.column + 0.5) * (rt.map.size if rt.map else 16)

    @property
    def y(self):
        return (self.row + 0.5) * (rt.map.size if rt.map else 16)


class _Tilemap:
    def __init__(self, data, walls, pictures, size):
        self.columns = data[0] | data[1] << 8
        self.rows = data[2] | data[3] << 8
        self.cells = bytearray(data[4:4 + self.columns * self.rows])
        self.walls, self.tiles, self.size = walls, list(pictures), size
        self.picture = None

    def index(self, column, row):
        inside = 0 <= column < self.columns and 0 <= row < self.rows
        return self.cells[row * self.columns + column] if inside else 0

    def is_wall(self, column, row):
        if not (0 <= column < self.columns and 0 <= row < self.rows):
            return True
        return self.walls.getPixel(column, row) != 0

    def wall_in(self, box):
        left, top, w, h = box
        if w <= 0 or h <= 0:
            return None
        edge = 1e-6     # touching a wall isn't being inside it
        for row in range(math.floor((top + edge) / self.size), math.floor((top + h - edge) / self.size) + 1):
            for column in range(math.floor((left + edge) / self.size), math.floor((left + w - edge) / self.size) + 1):
                if self.is_wall(column, row):
                    return column, row
        return None

    def draw(self, target):
        if self.picture is None:
            self.picture = Image(self.columns * self.size, self.rows * self.size)
            for row in range(self.rows):
                for column in range(self.columns):
                    self.paint(column, row)
        target.surface.blit(self.picture.surface, (-rt.camera.x, -rt.camera.y))

    def paint(self, column, row):
        i = self.index(column, row)
        if 0 < i < len(self.tiles):
            self.picture.drawTransparentImage(self.tiles[i], column * self.size, row * self.size)


class tiles:
    @staticmethod
    def createTilemap(data, walls, pictures, size):
        return _Tilemap(data, walls, pictures, size)

    @staticmethod
    def setCurrentTilemap(tilemap):
        rt.map = tilemap

    @staticmethod
    def getTileLocation(column, row):
        return _Location(int(column), int(row))

    @staticmethod
    def getTilesByType(tile):
        m = rt.map
        return [_Location(c, r) for r in range(m.rows) for c in range(m.columns) if m.tiles[m.index(c, r)] is tile]

    @staticmethod
    def placeOnTile(s, where):
        s.x, s.y = where.x, where.y

    @staticmethod
    def placeOnRandomTile(s, tile):
        found = tiles.getTilesByType(tile)
        if found:
            tiles.placeOnTile(s, random.choice(found))

    @staticmethod
    def setTileAt(where, tile):
        m = rt.map
        if not any(t is tile for t in m.tiles):
            m.tiles.append(tile)
        if 0 <= where.column < m.columns and 0 <= where.row < m.rows:
            m.cells[where.row * m.columns + where.column] = next(i for i, t in enumerate(m.tiles) if t is tile)
            m.picture = None

    @staticmethod
    def setWallAt(where, on):
        rt.map.walls.setPixel(where.column, where.row, 2 if on else 0)

    @staticmethod
    def tileAtLocationEquals(where, tile):
        return rt.map is not None and rt.map.tiles[rt.map.index(where.column, where.row)] is tile

    @staticmethod
    def tileAtLocationIsWall(where):
        return rt.map is not None and rt.map.is_wall(where.column, where.row)


# ------------------------------------------------------------ the screen

class scene:
    @staticmethod
    def cameraFollowSprite(s):
        rt.camera.sprite = s

    @staticmethod
    def centerCameraAt(x, y):
        rt.camera.sprite = None
        _aim_camera(x, y)

    @staticmethod
    def createRenderable(z, draw):
        rt.renderables.append((z, rt.next_order(), draw))

    @staticmethod
    def onOverlapTile(kind, tile, handler):
        rt.tile_overlaps.append((kind, tile, handler))

    @staticmethod
    def setBackgroundColor(c):
        rt.background = c

    @staticmethod
    def setBackgroundImage(picture):
        rt.background_image = picture

    @staticmethod
    def screenWidth():
        return W

    @staticmethod
    def screenHeight():
        return H


def _aim_camera(x, y):
    left, top = x - W / 2, y - H / 2
    if rt.map:
        left = max(0, min(rt.map.columns * rt.map.size - W, left))
        top = max(0, min(rt.map.rows * rt.map.size - H, top))
    rt.camera.x, rt.camera.y = math.floor(left), math.floor(top)


def _draw_scene():
    screen.fill(rt.background)
    if rt.background_image:
        screen.drawTransparentImage(rt.background_image, 0, 0)
    if rt.camera.sprite:
        _aim_camera(rt.camera.sprite.x, rt.camera.sprite.y)
    layers = [(s.z, s.order, s.draw) for s in rt.sprites]
    layers += [(z, order, functools.partial(_draw_with_camera, draw)) for z, order, draw in rt.renderables]
    if rt.map:
        layers.append((-1, 0, rt.map.draw))
    layers.append((100, 0, _draw_info))
    for _, _, draw in sorted(layers, key=lambda layer: layer[:2]):
        draw(screen)


def _draw_with_camera(draw, target):
    draw(target, rt.camera)


def _draw_info(target):
    def label(text, x):
        target.fillRect(x, 0, len(text) * 6 + 2, 11, 3)
        target.fillRect(x + (x > 0), 0, len(text) * 6 + 1, 10, 1)
        target.print(text, x + (2 if x else 1), 1, 3)
    others = _scoring_players()
    if others:
        _draw_player(target, 1, rt.score if rt.show_score else None, rt.life if rt.show_life else None)
        for p in others:
            _draw_player(target, p.number, p._score, p._life)
    elif rt.score is not None and rt.show_score:
        text = mc_str(int(rt.score))
        label(text, W - len(text) * 6 - 2)
    if rt.life is not None and rt.show_life and not others:
        label("Life " + mc_str(int(rt.life)), 0)
    if rt.countdown is not None:
        text = mc_str(math.ceil(max(0, rt.countdown - _now()) / 1000))
        label(text, W // 2 - len(text) * 3)


def _draw_player(target, number, score, life):
    """A player's score and lives, in their own corner and color."""
    lines = [] if score is None else [mc_str(int(score))]
    if life is not None:
        lines.append("Life " + mc_str(int(life)))
    if not lines:
        return
    font = image.font5
    right, low = number in (2, 4), number > 2
    width = max(len(t) for t in lines) * font.charWidth + 3
    height = len(lines) * (font.charHeight + 1) + 3
    x, y = W - width if right else 0, H - height if low else 0
    color = {1: 2, 2: 8, 3: 4, 4: 7}[number]
    tag = font.charWidth + 1
    target.fillRect(x - tag + 1 if right else x, y, width + tag - 1, height, 1)
    target.fillRect(x + 1, y + 1, width - 2, height - 2, color)
    for i, text in enumerate(lines):
        left = x + width - len(text) * font.charWidth - 1 if right else x + 2
        target.print(text, left, y + 2 + i * (font.charHeight + 1), 1, font)
    target.print(str(number), x - tag + 2 if right else x + width, y + (height - font.charHeight) // 2, color, font)


# ------------------------------------------------------------ dialogs

class DialogLayout:
    Bottom, Top, Left, Right, Center, Full = range(6)


def _wrap(text, width):
    """Break text into lines, at spaces when there are any."""
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            while len(word) > width:
                room = width - len(line) - 1 if line else width
                if room > 0 and not line:
                    lines.append(word[:room])
                    word = word[room:]
                else:
                    lines.append(line)
                    line = ""
            if line and len(line) + 1 + len(word) > width:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        lines.append(line)
    return lines


def _frame(target, x, y, w, h):
    target.fillRect(x, y, w, h, 15)
    target.fillRect(x + 1, y + 1, w - 2, h - 2, 1)
    target.drawRect(x + 3, y + 3, w - 6, h - 6, 12)


def _show_dialog(draw, step):
    """Freeze the game under a dialog until step() returns something."""
    pauseUntil(lambda: rt.dialog is None)
    answer = []
    rt.dialog = types.SimpleNamespace(draw=draw, step=lambda: answer.append(step()) or answer[-1], behind=None)
    dialog = rt.dialog
    pauseUntil(lambda: rt.dialog is not dialog)
    return answer[-1]


def _fresh_press(*buttons):
    """A check for a new press, ignoring buttons that are already held."""
    held = {b: True for b in buttons}

    def check():
        for b in buttons:
            # any player can answer
            down = b.down or any(o.name == b.name and o.down for c in _controllers for o in c.buttons)
            if down and not held[b]:
                held[b] = True
                return b
            if not down:
                held[b] = False
        return None
    return check


class game:
    @staticmethod
    def onUpdate(update):
        rt.updates.append(update)

    @staticmethod
    def onUpdateInterval(ms, update):
        rt.intervals.append([ms, 0, update])

    @staticmethod
    def runtime():
        return int(_now())

    @staticmethod
    def reset():
        raise _Reset()

    @staticmethod
    def setGameOverMessage(win, message):
        rt.over_messages[bool(win)] = message

    @staticmethod
    def setGameOverScoringType(kind):
        pass

    @staticmethod
    def over(win=False):
        game.gameOver(win)

    @staticmethod
    def gameOver(win):
        title = rt.over_messages.get(bool(win)) or ("YOU WIN!" if win else "GAME OVER!")
        old, score = info.highScore(), rt.score
        info.saveHighScore()
        music.stopAllSounds()
        music.play(music.powerUp if win else music.wawawawaa, music.PlaybackMode.InBackground)
        press = _fresh_press(controller.A)
        opened = _clock()

        def draw(target):
            h = 66 if score is not None else 44
            _frame(target, 10, 26, 140, h)
            target.printCenter(title, 34, 2 if not win else 7)
            y = 48
            if score is not None:
                best = "New best!" if score > old else "Best: " + mc_str(old)
                target.printCenter("Score: " + mc_str(score), y, 15)
                target.printCenter(best, y + 11, 15)
                y += 24
            if _clock() - opened > 1:
                target.printCenter("A: play again", y + 4, 12, image.font5)
        _show_dialog(draw, lambda: press() if _clock() - opened > 1 else None)
        raise _Reset()

    @staticmethod
    def splash(title, subtitle=None):
        game._message(mc_str(title), subtitle, "A = OK")

    @staticmethod
    def ask(title, subtitle=None):
        return game._message(mc_str(title), subtitle, "A = OK, B = CANCEL", controller.A, controller.B) is controller.A

    @staticmethod
    def _message(title, subtitle, footer, *buttons):
        press = _fresh_press(*(buttons or [controller.A]))
        lines = _wrap(title, 24) + (_wrap(mc_str(subtitle), 24) if subtitle else [])
        h = len(lines) * 10 + 26
        top = (H - h) // 2

        def draw(target):
            _frame(target, 2, top, W - 4, h)
            for i, line in enumerate(lines):
                target.printCenter(line, top + 7 + i * 10, 15)
            target.printCenter(footer, top + h - 13, 12, image.font5)
        return _show_dialog(draw, press)

    @staticmethod
    def showLongText(text, layout):
        third = W // 3 + 5
        x, y, w, h = {
            DialogLayout.Bottom: (2, H - 45, W - 4, 45), DialogLayout.Top: (2, 0, W - 4, 45),
            DialogLayout.Left: (0, 0, third, H), DialogLayout.Right: (W - third, 0, third, H),
            DialogLayout.Center: (27, 7, 106, 106), DialogLayout.Full: (0, 0, W, H),
        }[layout]
        rows = (h - 14) // 10
        lines = _wrap(mc_str(text), (w - 12) // 6)
        pages = [lines[i:i + rows] for i in range(0, len(lines), rows)]
        at = [0]
        press = _fresh_press(controller.A, controller.down, controller.up)

        def draw(target):
            _frame(target, x, y, w, h)
            for i, line in enumerate(pages[at[0]]):
                target.print(line, x + 6, y + 7 + i * 10, 15)
            if _clock() % 0.8 < 0.55:
                target.fillRect(x + w - 11, y + h - 10, 8, 8, 1)
                target.print("A" if at[0] == len(pages) - 1 else "v", x + w - 10, y + h - 10, 2)

        def step():
            button = press()
            if button is controller.up:
                at[0] = max(0, at[0] - 1)
            elif button and at[0] < len(pages) - 1:
                at[0] += 1
            elif button is controller.A or button is controller.down:
                return True
            return None
        _show_dialog(draw, step)


# ------------------------------------------------------------ score and saves

class info:
    @staticmethod
    def score():
        return rt.score or 0

    @staticmethod
    def setScore(n):
        rt.score = n

    @staticmethod
    def changeScoreBy(n):
        rt.score = info.score() + n

    @staticmethod
    def showScore(on):
        rt.show_score = on

    @staticmethod
    def highScore():
        return settings.readNumber("high-score") or 0

    @staticmethod
    def saveHighScore():
        if rt.score is not None and rt.score > info.highScore():
            settings.writeNumber("high-score", rt.score)

    @staticmethod
    def life():
        return 3 if rt.life is None else rt.life

    @staticmethod
    def setLife(n):
        rt.life = n

    @staticmethod
    def changeLifeBy(n):
        rt.life = info.life() + n

    @staticmethod
    def hasLife():
        return rt.life is not None

    @staticmethod
    def showLife(on):
        rt.show_life = on

    @staticmethod
    def onLifeZero(handler):
        rt.life_zero = handler

    @staticmethod
    def startCountdown(seconds):
        rt.countdown = _now() + seconds * 1000

    @staticmethod
    def stopCountdown():
        rt.countdown = None

    @staticmethod
    def onCountdownEnd(handler):
        rt.countdown_end = handler


class _PlayerInfo:
    """The score and lives of player 2, 3 or 4. Player 1's are in info."""

    def __init__(self, number):
        self.number = number
        self._score = self._life = self._zero = None

    def score(self):
        self._score = self._score or 0
        return self._score

    def setScore(self, n):
        self._score = n

    def changeScoreBy(self, n):
        self._score = self.score() + n

    def life(self):
        return 3 if self._life is None else self._life

    def setLife(self, n):
        self._life = n

    def changeLifeBy(self, n):
        self._life = self.life() + n

    def hasLife(self):
        return self._life is not None

    def onLifeZero(self, handler):
        self._zero = handler


class _PlayerNow:
    """info.player2 and so on: always the ones in the game being played now."""

    def __init__(self, index):
        self._index = index

    def __getattr__(self, name):
        return getattr(rt.others[self._index], name)


info.player1 = info
info.player2, info.player3, info.player4 = (_PlayerNow(i) for i in range(3))


def _scoring_players():
    """The players 2 to 4 that have a score or lives, if any."""
    return [p for p in rt.others if p._score is not None or p._life is not None]


def _check_info():
    others = _scoring_players()
    if rt.life is not None and rt.life <= 0:
        rt.life = None
        # With more players, losing one doesn't end the game by itself.
        if rt.life_zero or not others:
            _start(rt.life_zero or (lambda: game.gameOver(False)))
    for p in others:
        if p._life is not None and p._life <= 0:
            p._life = None
            if p._zero:
                _start(p._zero)
    if rt.countdown is not None and _now() >= rt.countdown:
        rt.countdown = None
        _start(rt.countdown_end or (lambda: game.gameOver(False)))


class settings:
    @staticmethod
    def _file():
        return Path(os.environ.get("ARCADE_SAVE_DIR", ".")) / "settings.json"

    @staticmethod
    def _all():
        try:
            data = json.loads(settings._file().read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _save(data):
        new = settings._file().with_suffix(".new")
        try:
            new.write_text(json.dumps(data))
            os.replace(new, settings._file())
        except OSError:
            pass

    @staticmethod
    def exists(key):
        return key in settings._all()

    @staticmethod
    def readNumber(key):
        value = settings._all().get(key)
        return value if isinstance(value, (int, float)) else None

    @staticmethod
    def readString(key):
        value = settings._all().get(key)
        return value if isinstance(value, str) else None

    @staticmethod
    def writeNumber(key, value):
        settings._save({**settings._all(), key: value})

    writeString = writeNumber

    @staticmethod
    def remove(key):
        data = settings._all()
        data.pop(key, None)
        settings._save(data)

    @staticmethod
    def clear():
        settings._save({})


# ------------------------------------------------------------ sound

class WaveShape:
    Sine, Sawtooth, Triangle, Square, Noise = range(5)


class SoundExpressionEffect:
    None_, Vibrato, Tremolo, Warble = range(4)


class InterpolationCurve:
    Linear, Curve, Logarithmic = range(3)


RATE = 22050


class _Playable:
    """Notes in a row: (wave, start pitch, end pitch, start volume, end volume, ms)"""

    def __init__(self, notes):
        self.notes = tuple(notes)

    def ms(self):
        return sum(n[5] for n in self.notes)


@functools.lru_cache(maxsize=256)
def _wave(notes):
    parts = []
    for shape, f0, f1, v0, v1, ms in notes:
        n = int(RATE * ms / 1000)
        if not n:
            continue
        along = numpy.linspace(0, 1, n, endpoint=False)
        turns = numpy.cumsum(f0 + (f1 - f0) * along) / RATE
        turn = turns % 1
        if shape == WaveShape.Sine:
            wave = numpy.sin(turns * 2 * numpy.pi)
        elif shape == WaveShape.Sawtooth:
            wave = turn * 2 - 1
        elif shape == WaveShape.Triangle:
            wave = 4 * numpy.abs(turn - 0.5) - 1
        elif shape == WaveShape.Square:
            wave = numpy.where(turn < 0.5, 1.0, -1.0) * 0.6
        else:
            steps = (turns * 8).astype(int)
            wave = numpy.random.RandomState(1).uniform(-1, 1, steps[-1] + 1)[steps]
        wave = wave * (v0 + (v1 - v0) * along) / 255
        fade = min(n // 2, 60)      # no clicks at the ends
        if fade:
            wave[:fade] *= numpy.linspace(0, 1, fade)
            wave[-fade:] *= numpy.linspace(1, 0, fade)
        parts.append(wave)
    if not parts:
        return None
    return pygame.mixer.Sound(buffer=(numpy.concatenate(parts) * 13000).astype(numpy.int16).tobytes())


def _tune(text, tempo=120):
    """Notes such as "c5:2 e g - a" as MakeCode's melodies write them."""
    names = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
    beat = 60000 / tempo / 4
    octave, length, notes = 4, 4, []
    for token in text.lower().split():
        match = re.fullmatch(r"([a-gr])([#b]?)(\d)?(?::(\d+))?", token)
        if not match:
            continue
        name, sharp, o, n = match.groups()
        octave, length = int(o) if o else octave, int(n) if n else length
        if name == "r":
            notes.append((WaveShape.Triangle, 100, 100, 0, 0, beat * length))
            continue
        semitone = names[name] + (sharp == "#") - (sharp == "b") + (octave - 4) * 12
        pitch = 261.63 * 2 ** (semitone / 12)
        notes.append((WaveShape.Triangle, pitch, pitch, 200, 60, beat * length))
    return _Playable(notes)


def _sweep(*parts):
    return _Playable(parts)


class music:
    class PlaybackMode:
        UntilDone, InBackground, LoopingInBackground = range(3)

    volume = 128
    baDing = _tune("b5:1 e6:3")
    thump = _sweep((WaveShape.Noise, 100, 60, 255, 0, 150))
    jumpUp = _sweep((WaveShape.Square, 250, 800, 160, 60, 250))
    jumpDown = _sweep((WaveShape.Square, 800, 250, 160, 60, 250))
    pewPew = _sweep((WaveShape.Sawtooth, 1600, 200, 160, 40, 250))
    powerUp = _tune("g4:1 c5 e g:2 e:1 g:3")
    powerDown = _tune("g5:1 d#:1 c g4:2 b:1 c5:3")
    zapped = _sweep((WaveShape.Sawtooth, 1600, 100, 200, 60, 400))
    wawawawaa = _tune("e5:3 d#:3 d:3 c#:8")

    @staticmethod
    def createSoundEffect(wave, f0, f1, v0, v1, ms, effect=0, curve=0):
        return _Playable([(wave, f0, f1, v0, v1, ms)])

    @staticmethod
    def melodyPlayable(melody):
        return melody

    @staticmethod
    def stringPlayable(text, tempo):
        # Plain letters are octave 4, "C5" is the high C, and "-" is a rest.
        notes = ["r" if n == "-" else n if n[-1].isdigit() else n + "4" for n in text.split()]
        return _tune(" ".join(notes), tempo)

    @staticmethod
    def tonePlayable(frequency, ms):
        return _Playable([(WaveShape.Triangle, frequency, frequency, 255, 255, ms)])

    @staticmethod
    def setVolume(volume):
        music.volume = max(0, min(255, volume))

    @staticmethod
    def stopAllSounds():
        if pygame.mixer.get_init():
            pygame.mixer.stop()

    @staticmethod
    def play(sound, mode):
        if numpy and pygame.mixer.get_init():
            made = _wave(sound.notes)
            channel = pygame.mixer.find_channel() if made else None
            if channel:
                channel.set_volume(music.volume / 255)
                channel.play(made, loops=-1 if mode == music.PlaybackMode.LoopingInBackground else 0)
        if mode == music.PlaybackMode.UntilDone:
            pause(sound.ms())


# ------------------------------------------------------------ the main loop

def _update(dt):
    for player in _controllers:
        player.move()
    _move_sprites(dt)
    _check_info()
    for update in list(rt.updates):
        update()
    now = _now()
    for interval in list(rt.intervals):
        if now >= interval[1]:
            interval[1] = now + interval[0]
            interval[2]()


def _keep_updating():
    last = _clock()
    while True:
        now = _clock()
        _update(min(0.1, now - last))
        last = now
        pauseUntil(_next_frame(rt.frames))
        if rt.dialog_closed:
            rt.dialog_closed = False
            last = _clock()


def _next_frame(frame):
    return lambda: rt.frames > frame and rt.dialog is None


def _show(display):
    display.fill(_Palette.colors[0])
    display.blit(screen.surface, (0, 0))
    pygame.display.flip()


def _pause_menu(display, controls):
    """Freeze the game and ask what to do. Leaving sets controls.quit."""
    global _paused
    opened = time.monotonic()
    if pygame.mixer.get_init():
        pygame.mixer.pause()
    options = ("RESUME", "RESTART", "EXIT GAME")
    behind, row, choice = screen.surface.copy(), 0, None
    while choice is None and not controls.quit:
        time.sleep(FRAME)
        controls.update(pygame.event.get())
        row = (row + controls.pressed("down") - controls.pressed("up")) % len(options)
        if controls.pressed("b") or controls.pressed("menu"):
            choice = "RESUME"
        elif controls.pressed("a"):
            choice = options[row]
        screen.surface.blit(behind, (0, 0))
        _frame(screen, 34, 24, 92, 72)
        screen.printCenter("PAUSED", 32, 15)
        for i, option in enumerate(options):
            if i == row:
                screen.fillRect(40, 45 + i * 15, 80, 13, 15)
            screen.printCenter(option, 48 + i * 15, 1 if i == row else 15)
        _show(display)
    # The button that chose shouldn't also do something in the game.
    while choice != "EXIT GAME" and not controls.quit and any(controls.held(b.name) for b in controller.buttons):
        time.sleep(FRAME)
        controls.update(pygame.event.get())
    screen.surface.blit(behind, (0, 0))
    if pygame.mixer.get_init():
        pygame.mixer.unpause()
    _paused += time.monotonic() - opened
    if choice == "EXIT GAME":
        controls.quit = True
    elif choice == "RESTART":
        raise _Reset()


def _play(folder, files, display, controls):
    """One go at the game, until it restarts or the player leaves."""
    global rt, screen
    rt = _Runtime()
    rt.dialog_closed = False
    rt.others = [_PlayerInfo(n) for n in (2, 3, 4)]
    for player in _controllers:
        player.clear()
    screen = Image(W, H)
    names = {k: v for k, v in globals().items() if not k.startswith("_") and k not in PRIVATE}
    names["__name__"] = "game"

    def load():
        for file in files:
            path = folder / file
            exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), names)
            # MakeCode has no X, Y, L and R. A game can ask for them with a namespace
            # ArcadeBox of its own, whose functions do nothing in MakeCode.
            if "ArcadeBox_held" in names:
                names["ArcadeBox_held"] = lambda player, button: controls.players[int(player)].held(button)
            if "ArcadeBox_has" in names:
                names["ArcadeBox_has"] = lambda player, button: controls.players[int(player)].has(button)
    _start(load)
    # In a game for one, any controller will do.
    together = not any(re.search(r"\bcontroller\.player[234]\b", (folder / f).read_text(encoding="utf-8")) for f in files)
    cover = Path(os.environ["ARCADE_SAVE_DIR"]) / "cover.png" if "ARCADE_SAVE_DIR" in os.environ else None

    next_frame = _clock()
    while not controls.quit:
        now = _clock()
        if now < next_frame:
            _run_tasks()
            wake = min([t.until for t in rt.tasks] + [next_frame])
            time.sleep(max(0, min(wake, next_frame) - _clock(), 0.001))
            continue
        next_frame = max(next_frame + FRAME, now)

        controls.update(pygame.event.get())
        # As in MakeCode, a game can use the menu button for itself instead.
        if controls.pressed("menu") and not any(any(p.menu.handlers.values()) for p in _controllers):
            _pause_menu(display, controls)
            continue
        for player, pressing in zip(_controllers, controls.players):
            if together and player is controller:
                pressing = controls
            for button in player.buttons:
                down = pressing.held(button.name) or pressing.pressed(button.name)
                button.update(down, events=rt.dialog is None)
        if not rt.updating:
            rt.updating = _start(_keep_updating)
        rt.frames += 1

        if rt.dialog and rt.dialog.step() is not None:
            rt.dialog, rt.dialog_closed = None, True
        _run_tasks()
        if rt.dialog:
            if rt.dialog.behind is None:
                _draw_scene()
                rt.dialog.behind = screen.surface.copy()
            screen.surface.fill(0)
            screen.surface.blit(rt.dialog.behind, (0, 0))
            rt.dialog.draw(screen)
        else:
            _draw_scene()
        _show(display)
        if rt.frames == 100 and cover and not cover.exists():
            try:
                pygame.image.save(display, str(cover))
            except (OSError, pygame.error):
                pass


# names in this file that games shouldn't see
PRIVATE = set("""functools json math os random re sys threading time types Path pygame makecode_font Controls numpy W H FRAME
RATE DEFAULT_PALETTE Font PRIVATE run rt screen annotations parseColor""".split())


def run(folder, files, title="", palette=None):
    """Play a converted game."""
    folder = Path(folder)
    _Palette.use(palette)
    pygame.mixer.pre_init(RATE, -16, 1, 512, allowedchanges=0)     # or the pitch could be wrong
    pygame.init()
    if pygame.mixer.get_init():
        pygame.mixer.set_num_channels(24)
    display = pygame.display.set_mode((W, H), pygame.SCALED | pygame.FULLSCREEN)
    pygame.display.set_caption(title)
    pygame.mouse.set_visible(False)
    controls = Controls()
    try:
        while not controls.quit:
            try:
                _play(folder, files, display, controls)
            except _Reset:
                music.stopAllSounds()
                music.volume = 128
            _stop_tasks()
    finally:
        pygame.quit()

"""The parts of MakeCode Arcade that converted games need, on top of Pygame.

arcadebox/makecode/convert.js turns a game into Python that uses the names in
this file: sprites, controller, game, music and so on. They work as they do in
MakeCode, and api.d.ts lists them all. Names starting with mc_ are small helpers
for places where TypeScript and Python count or compare differently.

The drawing rules (circles, lines, text) follow pxt-common-packages, Copyright
(c) Microsoft Corporation, MIT License. See LICENSE-MAKECODE.txt.
"""
import base64
import functools
import json
import keyword
import math
import os
import random
import re
import signal
import struct
import sys
import threading
import time
import types
from pathlib import Path

import pygame

import game_shown
import makecode_font
from arcade_input import Controls
from arcade_motion import Motion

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


def mc_clamp(low, high, x):
    return max(low, min(high, x))


def mc_round(x, digits):
    scale = 10 ** max(0, int(digits))
    return math.floor(x * scale + 0.5) / scale


def mc_div(a, b):
    if b:
        return a / b
    return math.nan if a == 0 or a != a else math.copysign(math.inf, a)


def mc_idiv(a, b):
    return int(a / b) if b else 0


def mc_rem(a, b):
    """% in TypeScript keeps the sign of the first number."""
    if a >= 0 and b > 0:
        return a % b
    if b == 0:
        return math.nan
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
        if x.is_integer():
            return str(int(x))
        return "NaN" if x != x else repr(x).replace("inf", "Infinity")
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


def mc_each(items, use, counted=False):
    for i, item in enumerate(list(items)):
        use(item, i) if counted else use(item)


def mc_reduce(items, combine, total, counted=False):
    for i, item in enumerate(items):
        total = combine(total, item, i) if counted else combine(total, item)
    return total


def mc_fill(items, value, start=0, end=None):
    end = len(items) if end is None else int(end)
    items[int(start):end] = [value] * (end - int(start))
    return items


def mc_get(items, i):
    if i != i or items is None:
        return None
    return items[int(i)] if 0 <= i < len(items) else None


def mc_set(items, i, value):
    i = int(i)
    if i >= len(items):
        items.extend([None] * (i + 1 - len(items)))
    if i >= 0:
        items[i] = value


def mc_step(thing, name, by):
    value = getattr(thing, name) + by
    setattr(thing, name, value)
    return value


def mc_step_at(items, i, by):
    items[i] += by
    return items[i]


def mc_pick(items):
    return random.choice(items) if items else None


def mc_bytes(text):
    return base64.b64decode(text)


def mc_compare(compare):
    return functools.cmp_to_key(compare)


class _Object(types.SimpleNamespace):
    """{a: 1} in TypeScript. It can also be used by name: seen["a"]"""
    __eq__ = object.__eq__      # only the same as itself
    __hash__ = object.__hash__

    @staticmethod
    def _field(key):
        key = key if type(key) is str else mc_str(key)
        return key + "_" if keyword.iskeyword(key) else key

    def __getattr__(self, name):        # only for a field it wasn't given
        if name.startswith("__"):
            raise AttributeError(name)
        return None

    def __getitem__(self, key):
        return self.__dict__.get(self._field(key))

    def __setitem__(self, key, value):
        self.__dict__[self._field(key)] = value


def mc_object(**fields):
    return _Object(**fields)


def mc_named(fields):
    made = _Object()
    for key, value in fields.items():
        made[key] = value
    return made


def mc_percent_chance(percent):
    return random.random() * 100 < percent


def randint(low, high):
    low, high = int(low), int(high)
    return random.randint(min(low, high), max(low, high))


class console:
    @staticmethod
    def log(*what):
        print(*map(mc_str, what))


def parseColor(text):
    text = text.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


# ------------------------------------------------------------ pictures

class _Palette:
    colors = [(0, 0, 0)] * 256
    shown = None        # other colors, if the game changes them while it runs

    @classmethod
    def use(cls, hexes):
        colors = [parseColor(h) for h in (hexes or DEFAULT_PALETTE)][:16]
        cls.colors = colors + [(0, 0, 0)] * (256 - len(colors))
        cls.shown = None

    @classmethod
    def on_screen(cls):
        """The screen with the colors the game chose. Pictures all keep the same
        palette, or copying from one to another would change color numbers."""
        if not cls.shown:
            return screen.surface
        surface = pygame.image.fromstring(pygame.image.tostring(screen.surface, "P"), (W, H), "P")
        surface.set_palette(cls.shown)
        return surface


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
        self._mask = self._box = self._pixels = None

    def pixels(self):
        if self._pixels is None:
            self._pixels = pygame.image.tostring(self.surface, "P") if self.width and self.height else b""
        return self._pixels

    def equals(self, other):
        """Tiles count as the same when they look the same."""
        return self is other or (other is not None and (self.width, self.height) == (other.width, other.height)
                                 and self.pixels() == other.pixels())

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
            self._mask = self._box = self._pixels = None

    def drawRect(self, x, y, w, h, c):
        if w <= 0 or h <= 0:
            return
        self.fillRect(x, y, w, 1, c)
        self.fillRect(x, y + h - 1, w, 1, c)
        self.fillRect(x, y, 1, h, c)
        self.fillRect(x + w - 1, y, 1, h, c)

    def setPixel(self, x, y, c):
        self.surface.set_at((int(x), int(y)), c)
        self._mask = self._box = self._pixels = None

    def getPixel(self, x, y):
        x, y = int(x), int(y)
        return self.surface.get_at_mapped((x, y)) if 0 <= x < self.width and 0 <= y < self.height else 0

    def drawTransparentImage(self, other, x, y):
        self.surface.blit(other.surface, (int(x), int(y)))
        self._mask = self._box = self._pixels = None

    def drawImage(self, other, x, y):
        self.surface.fill(0, (int(x), int(y), other.width, other.height))
        self.drawTransparentImage(other, x, y)

    def blit(self, x, y, w, h, src, sx, sy, sw, sh, transparent, check):
        """Draws a part of src, stretched. With check it only says whether that would touch something."""
        x, y, w, h, sx, sy, sw, sh = map(int, (x, y, w, h, sx, sy, sw, sh))
        if w <= 0 or h <= 0 or sw <= 0 or sh <= 0:
            return False
        # Only the source pixels that end up in the picture: something very near can be huge
        left, right = max(0, sx, sx - x * sw // w - 1), min(src.width, sx + sw, sx + (self.width - x) * sw // w + 2)
        top, bottom = max(0, sy, sy - y * sh // h - 1), min(src.height, sy + sh, sy + (self.height - y) * sh // h + 2)
        if left >= right or top >= bottom:
            return False
        # Pixel n of the source starts here, rounded up as MakeCode does
        x0, x1 = -(-(left - sx) * w // sw), -(-(right - sx) * w // sw)
        y0, y1 = -(-(top - sy) * h // sh), -(-(bottom - sy) * h // sh)
        if x0 >= x1 or y0 >= y1:
            return False
        part = src.surface.subsurface((left, top, right - left, bottom - top))
        if part.get_size() != (x1 - x0, y1 - y0):
            part = pygame.transform.scale(part, (x1 - x0, y1 - y0))
        at = x + x0, y + y0
        if check:
            part.set_colorkey(0)
            return self.mask().overlap(pygame.mask.from_surface(part), at) is not None
        part.set_colorkey(0 if transparent else None)
        self.surface.blit(part, at)
        self._mask = self._box = self._pixels = None
        return False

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

    def rotated(self, degrees):
        turned = self.clone()
        if degrees % 90 == 0:       # as in MakeCode, only quarter turns
            surface = pygame.transform.rotate(self.surface, -degrees)
            turned = Image(*surface.get_size(), surface)
        return turned

    def scroll(self, dx, dy):
        before = self.clone()
        self.fill(0)
        self.drawTransparentImage(before, dx, dy)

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

    class Dimension:
        Width, Height = 0, 1

    @staticmethod
    def create(w, h):
        return Image(w, h)

    @staticmethod
    def getDimension(picture, dimension):
        return picture.height if dimension else picture.width

    @staticmethod
    def setPalette(colors):
        """Three bytes for each color: red, green and blue"""
        data = bytes(colors)[:48]
        new = [tuple(data[i:i + 3]) for i in range(0, len(data) - 2, 3)]
        _Palette.shown = new + _Palette.colors[len(new):]

    @staticmethod
    def screenImage():
        return screen

    @staticmethod
    def ofBuffer(data):
        """MakeCode's own format: columns of pixels, two in each byte."""
        if data[:1] == b"\x87" and data[1] == 4:
            width, height, start = data[2] | data[3] << 8, data[4] | data[5] << 8, 8
        elif data[:1] == b"\xe4":
            width, height, start = data[1], data[2], 4
        else:
            raise ValueError("this picture is in a format Arcade Box doesn't know")
        column = (height + 7) // 8 * 8
        packed = data[start:start + width * column // 2]
        pixels = bytearray(len(packed) * 2)
        pixels[0::2] = packed.translate(_LOW)
        pixels[1::2] = packed.translate(_HIGH)
        if not width or not height or len(pixels) < width * column:
            return Image(width, height)
        rows = b"".join(pixels[y::column] for y in range(height))
        return Image(width, height, pygame.image.fromstring(rows, (width, height), "P"))

    @staticmethod
    def scaledFont(font, size):
        size = int(size)
        return font if size < 2 else Font(font.name, font.letters, font.height, font.size * size)

    @staticmethod
    def doubledFont(font):
        return image.scaledFont(font, 2)


_LOW, _HIGH = bytes(i & 15 for i in range(256)), bytes(i >> 4 for i in range(256))


@functools.lru_cache(maxsize=512)
def _read_picture(text):
    rows = [r for r in ("".join(line.split()) for line in text.splitlines()) if r]
    width = max(map(len, rows), default=0)
    if not width:
        return Image(0, 0)
    table = {ord(d): i for i, d in enumerate("0123456789abcdef")}
    table.update({ord("."): 0, ord("#"): 1})
    table.update({ord(d): i for i, d in enumerate("ABCDEF", 10)})
    pixels = "".join(r.ljust(width, ".") for r in rows).translate(table).encode("latin-1")
    return Image(width, len(rows), pygame.image.fromstring(pixels, (width, len(rows)), "P"))


def img(text):
    # Games often have these in code that runs over and over.
    return _read_picture(text).clone()


class NumberFormat:
    Int8LE, UInt8LE, Int16LE, UInt16LE, Int32LE, Int8BE, UInt8BE, Int16BE = range(1, 9)
    UInt16BE, Int32BE, UInt32LE, UInt32BE, Float32LE, Float64LE, Float32BE, Float64BE = range(9, 17)


# How struct writes each of them
_FORMATS = dict(enumerate("<b <B <h <H <i >b >B >h >H >i <I >I <f <d >f >d".split(), 1))


class Buffer(bytearray):
    """Bytes a game can change. As in MakeCode, numbers that are too big are cut
    off, and nothing happens outside the buffer."""
    length = property(len)

    def __getitem__(self, at):
        if isinstance(at, slice):
            return Buffer(bytearray.__getitem__(self, at))
        return bytearray.__getitem__(self, int(at)) if 0 <= at < len(self) else 0

    def __setitem__(self, at, value):
        if isinstance(at, slice):
            bytearray.__setitem__(self, at, value)
        elif 0 <= at < len(self):
            bytearray.__setitem__(self, int(at), int(value or 0) & 255)

    getUint8, setUint8 = __getitem__, __setitem__

    def getNumber(self, kind, at):
        size = struct.calcsize(_FORMATS[kind])
        return struct.unpack_from(_FORMATS[kind], self, int(at))[0] if 0 <= at <= len(self) - size else 0

    def setNumber(self, kind, at, value):
        code = _FORMATS[kind]
        size = struct.calcsize(code)
        if not 0 <= at <= len(self) - size:
            return
        if code[1] in "fd":
            data = struct.pack(code, value)
        else:
            data = (int(value) & (1 << size * 8) - 1).to_bytes(size, "little" if code[0] == "<" else "big")
        self.write(at, data)

    def fill(self, value, start=0, length=-1):
        for at in range(int(start), len(self) if length < 0 else min(len(self), int(start + length))):
            self[at] = value

    def slice(self, start=0, length=-1):
        start = int(start if start >= 0 else max(0, len(self) + start))
        return self[start:None if length < 0 else int(start + length)]

    def concat(self, other=None):
        """Either one.concat(other) or Buffer.concat([one, other])"""
        return Buffer(b"".join(map(bytes, self if isinstance(self, list) else (self, other))))

    def write(self, at, other):
        for i, value in enumerate(bytes(other)):
            self[at + i] = value

    def equals(self, other):
        return other is not None and bytes(self) == bytes(other)

    def toHex(self):
        return bytes(self).hex()

    @staticmethod
    def create(size):
        return Buffer(max(0, int(size)))

    @staticmethod
    def fromArray(values):
        return Buffer(int(v or 0) & 255 for v in values)

    @staticmethod
    def fromHex(text):
        return Buffer(bytes.fromhex(text))


class pins:
    createBuffer = Buffer.create
    createBufferFromArray = Buffer.fromArray


def hex(text):
    return Buffer.fromHex("".join(text.split()))


class helpers:
    """What the asset editor's files use."""

    @staticmethod
    def stringTrim(text):
        return text.strip()

    @staticmethod
    def _registerFactory(kind, find):
        rt.factories.setdefault(kind, []).append(find)

    @staticmethod
    def registerTilemapFactory(find):
        helpers._registerFactory("tilemap", find)


def mc_asset(kind, name):
    """assets.image`name` and the others"""
    for find in rt.factories.get(kind, []):
        found = find(name)
        if found is not None:
            return found
    raise ValueError(f"this game has no {kind} called {name!r}")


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


_alive = 0      # when the main loop last ran
_woken = False  # Arcade Box froze the game while everybody was away


def _wake_up(*_):
    """Those hours didn't happen, as far as the game is concerned."""
    global _paused, _woken
    if not _pausing:        # the pause menu already leaves its time out
        _paused += max(0, time.monotonic() - _alive)
        _woken = True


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
        self.factories = {}     # finds things made in the asset editor
        self.animations, self.actions = [], []
        self.sources, self.screen_effects = [], {}
        self.followers = []     # [sprite, target, speed, turn rate]
        self.wall_hits, self.color_hits, self.tile_colors = [], [], {}
        self.shake = None       # (started, ms, size)
        self.on_score = []
        self.show_countdown = True
        self.tempo = 120
        self.dialog_frame = self.dialog_cursor = None
        self.dialog_color = 15
        self.over_sounds = {}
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
    createBuffer = Buffer.create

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
        self.repeatDelay = self.repeatInterval = None

    def isPressed(self):
        return self.down

    def onEvent(self, event, handler):
        self.handlers[event] = [handler]

    def addEventListener(self, event, handler):
        self.handlers[event].append(handler)

    def pauseUntil(self, event):
        happened = []

        def note():
            happened.append(True)
        self.handlers[event].append(note)
        pauseUntil(lambda: happened)
        if note in self.handlers[event]:
            self.handlers[event].remove(note)

    def update(self, down, events):
        changed, self.down = down != self.down, down
        now = _clock()
        if changed:
            self.repeat_at = now + (controller.repeat[0] if self.repeatDelay is None else self.repeatDelay) / 1000
        if not events:
            return
        if changed:
            fired = self.handlers[0 if down else 1]
        elif down and now >= self.repeat_at:
            self.repeat_at = now + (controller.repeat[1] if self.repeatInterval is None else self.repeatInterval) / 1000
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
        self.anyButton = _Button("any")
        self.repeat = (500, 50)

    def clear(self):
        for button in self.buttons + [self.anyButton]:
            button.handlers = {0: [], 1: [], 2: []}
            button.repeatDelay = button.repeatInterval = None
        self.repeat = (500, 50)
        self.moving = []

    def isPressed(self, button):
        return self.buttons[button - 1].down

    def setRepeatDefault(self, delay, interval):
        self.repeat = (delay, interval)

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
    GhostThroughSprites, GhostThroughTiles, DestroyOnWall, ShowPhysics = "ghost sprites", "ghost tiles", "breaks", "physics"


class CollisionDirection:
    Left, Top, Right, Bottom = range(4)


class TileDirection:
    Left, Top, Right, Bottom, Center = range(5)


_BESIDE = ((-1, 0), (0, -1), (1, 0), (0, 1), (0, 0))      # what each direction means


class ScaleAnchor:
    Middle, Top, Left, Right, Bottom = 0, 1, 2, 4, 8
    TopLeft, TopRight, BottomLeft, BottomRight = 3, 5, 10, 12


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
        self.vx = self.vy = self.ax = self.ay = self.fx = self.fy = 0
        self.z, self.order = 0, rt.next_order()
        self.id = self.order
        self.lifespan = None
        self.sx = self.sy = 1
        self.rotationDegrees = 0
        self.flags = set()
        self.gone = self.leaving = False    # leaving: destroyed, but still showing its effect
        self.touching = {}      # the walls it is against: {direction: color of the tile}
        self.when_destroyed = None
        self.action = -1        # for the older animations
        self.saying = None      # (text, started, ends, animated, color, box)

    width = property(lambda self: self.image.width * self.sx)
    height = property(lambda self: self.image.height * self.sy)

    @property
    def scale(self):
        return max(self.sx, self.sy)

    @scale.setter
    def scale(self, size):
        self.sx = self.sy = size

    @property
    def rotation(self):
        return math.radians(self.rotationDegrees)

    @rotation.setter
    def rotation(self, radians):
        self.rotationDegrees = math.degrees(radians)

    def setScale(self, size, anchor=0):
        """Change the size, keeping one side or corner where it is."""
        left, right, top, bottom = self.left, self.right, self.top, self.bottom
        self.scale = size
        if anchor & ScaleAnchor.Left:
            self.left = left
        elif anchor & ScaleAnchor.Right:
            self.right = right
        if anchor & ScaleAnchor.Top:
            self.top = top
        elif anchor & ScaleAnchor.Bottom:
            self.bottom = bottom

    def changeScale(self, by, anchor=0):
        self.setScale(self.scale + by, anchor)

    def follow(self, target, speed=100, turn_rate=400):
        if target is self:
            return
        found = [f for f in rt.followers if f[0] is self]
        rt.followers = [f for f in rt.followers if f[0] is not self]
        if target and speed:
            rt.followers.append([self, target, speed, turn_rate])
        elif found:
            self.vx = self.vy = 0

    def unfollow(self):
        self.follow(None)

    def isHittingTile(self, direction):
        return direction in self.touching

    def tileKindAt(self, direction, tile):
        if not rt.map:
            return False
        where, (x, y) = self.tilemapLocation(), _BESIDE[direction]
        return tiles.tileAtLocationEquals(_Location(where.column + x, where.row + y), tile)

    def onDestroyed(self, handler):
        self.when_destroyed = handler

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
        effect.start(self, ms)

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
        return (self.left + box.x * self.sx, self.top + box.y * self.sy, box.w * self.sx, box.h * self.sy)

    def overlapsWith(self, other):
        if other is self or self.gone or other.gone or self.leaving or other.leaving:
            return False
        if self.flags & _NO_OVERLAP or other.flags & _NO_OVERLAP:
            return False
        ax, ay, aw, ah = self.hitbox()
        bx, by, bw, bh = other.hitbox()
        if ax >= bx + bw or bx >= ax + aw or ay >= by + bh or by >= ay + ah:
            return False
        if self.sx != 1 or self.sy != 1 or other.sx != 1 or other.sy != 1:
            return True
        offset = (math.floor(other.left) - math.floor(self.left), math.floor(other.top) - math.floor(self.top))
        return self.image.mask().overlap(other.image.mask(), offset) is not None

    def destroy(self, effect=None, ms=None):
        if self.gone or self.leaving:
            return
        if effect:
            self.leaving = True
            effect.destroy(self, ms)
        else:
            self.remove()

    def remove(self):
        self.gone = True
        if self in rt.sprites:
            rt.sprites.remove(self)
        if self.when_destroyed:
            self.when_destroyed()
        for kind, handler in list(rt.destroyed):
            if kind == self._kind:
                handler(self)

    def draw(self, target):
        if "invisible" in self.flags:
            return
        relative = "relative" in self.flags
        cam_x, cam_y = (0, 0) if relative else (rt.camera.x, rt.camera.y)
        surface, x, y = self.image.surface, self.left, self.top
        if self.sx != 1 or self.sy != 1 or self.rotationDegrees:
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


_NO_OVERLAP = {"ghost", "ghost sprites"}
_NO_WALLS = {"ghost", "through", "relative"}
_NO_TILES = {"ghost", "ghost tiles", "relative"}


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
        return sprites.createProjectile(picture, vx, vy, SpriteKind.Projectile, source)

    @staticmethod
    def createProjectileFromSide(picture, vx, vy):
        return sprites.createProjectile(picture, vx, vy)

    @staticmethod
    def createProjectile(picture, vx, vy, kind=None, source=None):
        s = sprites.create(picture, kind or SpriteKind.Projectile)
        s.setVelocity(vx, vy)
        s.setFlag(SpriteFlag.AutoDestroy, True)
        s.setFlag(SpriteFlag.DestroyOnWall, True)
        if source:
            s.setPosition(source.x, source.y)
            return s
        # In a map it starts just inside the screen, or it could start in a wall.
        x, y = (-(s.width // 2), -(s.height // 2)) if rt.map else (s.width // 2 - 1, s.height // 2 - 1)
        s.x = rt.camera.x + (W + x if vx < 0 else -x if vx > 0 else 0)
        s.y = rt.camera.y + (H + y if vy < 0 else -y if vy > 0 else 0)
        return s

    @staticmethod
    def allOfKind(kind):
        return [s for s in rt.sprites if s._kind == kind]

    @staticmethod
    def destroy(s, effect=None, ms=None):
        s.destroy(effect, ms)

    @staticmethod
    def destroyAllSpritesOfKind(kind, effect=None, ms=None):
        for s in sprites.allOfKind(kind):
            s.destroy(effect, ms)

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


def _slow(v, friction, dt):
    """Friction brings a speed toward 0."""
    change = abs(friction) * dt
    return max(0, v - change) if v > 0 else min(0, v + change)


def _faster(s, dt):
    """Work out new speeds, and how far to go in this frame."""
    vx, vy = (max(-500, min(500, v)) for v in (s.vx, s.vy))
    s.vx = s.vx + s.ax * dt if s.ax else _slow(s.vx, s.fx, dt) if s.fx else s.vx
    s.vy = s.vy + s.ay * dt if s.ay else _slow(s.vy, s.fy, dt) if s.fy else s.vy
    s.vx, s.vy = (max(-500, min(500, v)) for v in (s.vx, s.vy))
    return (vx + s.vx) / 2 * dt, (vy + s.vy) / 2 * dt


def _follow(dt):
    for f in list(rt.followers):
        s, target, speed, turn_rate = f
        if s.gone or target.gone:
            s.vx = s.vy = 0
            rt.followers.remove(f)
            continue
        dx, dy = target.x - s.x, target.y - s.y
        if abs(dx) < 2 and abs(dy) < 2:
            s.x, s.y, s.vx, s.vy = target.x, target.y, 0, 0
            continue
        most, angle = dt * turn_rate * speed / 50, math.atan2(dy, dx)
        s.vx += mc_clamp(-most, most, math.cos(angle) * speed - s.vx)
        s.vy += mc_clamp(-most, most, math.sin(angle) * speed - s.vy)


def _move_sprites(dt):
    _follow(dt)
    for s in list(rt.sprites):
        if s.gone:
            continue
        dx, dy = _faster(s, dt)
        if s.vx or s.vy:
            s.touching = {}
        _slide(s, dx, dy)
        if s.gone:
            continue
        if s.lifespan is not None:
            s.lifespan -= dt * 1000
            if s.lifespan <= 0:
                s.remove()
                continue
        if "stay" in s.flags or ("bounce" in s.flags and not rt.map):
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
    if rt.tile_overlaps and rt.map:
        for s in list(rt.sprites):
            handlers = [(tile, handler) for kind, tile, handler in rt.tile_overlaps if kind == s._kind]
            if not handlers or s.leaving or s.flags & _NO_TILES:
                continue
            for column, row in rt.map.under(s.hitbox()):
                if rt.map.is_wall(column, row) and "through" not in s.flags:
                    continue
                here = rt.map.tile(column, row)
                for tile, handler in handlers:
                    if here and tile.equals(here):
                        _run_once((handler, s, column, row), functools.partial(_if_still, handler, s, _Location(column, row)))


def _if_still(handler, s, where):
    if not s.gone:
        handler(s, where)


def _if_there(handler, a, b):
    if not a.gone and not b.gone:
        handler(a, b)


def _keep_in(s):
    bounce = "bounce" in s.flags
    x, y, w, h = s.hitbox()
    x, y = x - rt.camera.x, y - rt.camera.y
    if x < 0 or x + w > W:
        s.x -= x if x < 0 else x + w - W
        s.vx = -s.vx if bounce else s.vx
    if y < 0 or y + h > H:
        s.y -= y if y < 0 else y + h - H
        s.vy = -s.vy if bounce else s.vy


def _slide(s, dx, dy):
    """Move a sprite, stopping at walls."""
    # A sprite that is put inside a wall can get out of it, as in MakeCode.
    if not rt.map or s.flags & _NO_WALLS or rt.map.wall_in(s.hitbox()):
        s.x += dx
        s.y += dy
        return
    steps = max(1, math.ceil(max(abs(dx), abs(dy)) / 4))
    going = {"x": dx / steps, "y": dy / steps}
    for _ in range(steps):
        for axis in ("x", "y"):
            move = going[axis]
            if not move:
                continue
            before = getattr(s, axis)
            setattr(s, axis, before + move)
            hits = rt.map.walls_in(s.hitbox())
            if not hits:
                continue
            # line up with the wall
            left, top, w, h = s.hitbox()
            size = rt.map.size
            near, length, tile = (left, w, hits[0][0]) if axis == "x" else (top, h, hits[0][1])
            shift = tile * size - (near + length) if move > 0 else (tile + 1) * size - near
            place = before + move + shift
            exact = math.floor(place * 256 + 0.5) / 256     # or it could be at 31.999999999999996
            setattr(s, axis, exact if abs(exact - place) < 1e-6 else place)
            if rt.map.wall_in(s.hitbox()):
                setattr(s, axis, before)
            speed = "v" + axis
            v = getattr(s, speed)
            _hit_walls(s, (0 if axis == "x" else 1) + (2 if move > 0 else 0), hits)
            if "breaks" in s.flags:
                s.destroy()
            if s.gone:
                return
            if getattr(s, speed) != v:      # the game chose a new speed
                if (getattr(s, speed) > 0) == (move > 0):
                    going[axis] = 0
                else:
                    going[axis] = -move
            elif "bounce" in s.flags:
                setattr(s, speed, -v)
                going[axis] = -move
            else:
                setattr(s, speed, 0)
                going[axis] = 0


def _hit_walls(s, direction, hits):
    """Tell the game about each kind of wall tile that a sprite hit."""
    s.touching[direction] = rt.map.index(*hits[0])
    if not rt.wall_hits and not rt.color_hits:
        return
    for index, (column, row) in {rt.map.index(*hit): hit for hit in reversed(hits)}.items():
        for kind, color, handler in list(rt.color_hits):
            if kind == s._kind and color == index:
                handler(s)
        for kind, handler in list(rt.wall_hits):
            if kind == s._kind:
                handler(s, _Location(column, row))


# ------------------------------------------------------------ maps

class TileScale:
    Four, Eight, Sixteen, ThirtyTwo = 4, 8, 16, 32


class _Location:
    def __init__(self, column, row):
        self.column, self.row = column, row

    @property
    def x(self):
        return (self.column + 0.5) * (rt.map.size if rt.map else 16)

    @property
    def y(self):
        return (self.row + 0.5) * (rt.map.size if rt.map else 16)

    left = property(lambda self: self.column * rt.map.size)
    top = property(lambda self: self.row * rt.map.size)
    right = property(lambda self: self.left + rt.map.size)
    bottom = property(lambda self: self.top + rt.map.size)
    col = property(lambda self: self.column)
    tileSet = property(lambda self: rt.map.index(self.column, self.row))

    def isWall(self):
        return rt.map.is_wall(self.column, self.row)

    def getImage(self):
        return rt.map.tile(self.column, self.row)

    def getNeighboringLocation(self, direction):
        x, y = _BESIDE[direction]
        return _Location(self.column + x, self.row + y)

    def place(self, s):
        s.setPosition(self.x, self.y)


class _Tilemap:
    def __init__(self, data, walls, pictures, size):
        self.columns = data[0] | data[1] << 8
        self.rows = data[2] | data[3] << 8
        self.cells = bytearray(data[4:4 + self.columns * self.rows])
        self.walls, self.tiles, self.size = walls, list(pictures), size
        self.picture = None

    width = property(lambda self: self.columns)
    height = property(lambda self: self.rows)

    def tile(self, column, row):
        """The picture at a place in the map"""
        i = self.index(column, row)
        return self.tiles[i] if i < len(self.tiles) else None

    def kind(self, picture):
        """The number of a tile in this map, which is added if it's new."""
        for i, tile in enumerate(self.tiles):
            if tile.equals(picture):
                return i
        if len(self.tiles) > 255:
            return -1
        self.tiles.append(picture)
        return len(self.tiles) - 1

    def places(self, i):
        return [_Location(c, r) for c in range(self.columns) for r in range(self.rows) if self.index(c, r) == i]

    def put(self, column, row, i):
        if 0 <= column < self.columns and 0 <= row < self.rows and i >= 0:
            self.cells[row * self.columns + column] = i
            if self.picture:
                self.picture.fillRect(column * self.size, row * self.size, self.size, self.size, 0)
                self.paint(column, row)

    def index(self, column, row):
        inside = 0 <= column < self.columns and 0 <= row < self.rows
        return self.cells[row * self.columns + column] if inside else 0

    def is_wall(self, column, row):
        if not (0 <= column < self.columns and 0 <= row < self.rows):
            return True
        return self.walls.getPixel(column, row) != 0

    def under(self, box):
        """The tiles that a box covers"""
        left, top, w, h = box
        if w <= 0 or h <= 0:
            return []
        edge = 1e-6     # touching a tile isn't being on it
        return [(column, row)
                for row in range(math.floor((top + edge) / self.size), math.floor((top + h - edge) / self.size) + 1)
                for column in range(math.floor((left + edge) / self.size), math.floor((left + w - edge) / self.size) + 1)]

    def walls_in(self, box):
        return [place for place in self.under(box) if self.is_wall(*place)]

    def wall_in(self, box):
        return any(self.is_wall(*place) for place in self.under(box))

    def draw(self, target):
        if self.picture is None:
            self.picture = Image(self.columns * self.size, self.rows * self.size)
            for row in range(self.rows):
                for column in range(self.columns):
                    self.paint(column, row)
        target.surface.blit(self.picture.surface, (-rt.camera.x, -rt.camera.y))

    def paint(self, column, row):
        tile = self.tile(column, row)
        if tile:
            if tile.width > self.size or tile.height > self.size:   # only its corner fits
                whole, tile = tile, Image(self.size, self.size)
                tile.drawImage(whole, 0, 0)
            self.picture.drawTransparentImage(tile, column * self.size, row * self.size)


class _ColorMap(_Tilemap):
    """The maps of older games: a picture, where each color is a kind of tile."""

    def __init__(self, picture, size):
        self.columns, self.rows, self.size = picture.width, picture.height, size
        self.cells = bytearray(picture.pixels())
        self.picture = None

    def look(self, color):
        """(picture, is it a wall) of a color. Without a picture it is just the color."""
        if color not in rt.tile_colors:
            plain = Image(self.size, self.size)
            plain.fill(color)
            rt.tile_colors[color] = (plain, False)
        return rt.tile_colors[color]

    def tile(self, column, row):
        return self.look(self.index(column, row))[0]

    def is_wall(self, column, row):
        if not (0 <= column < self.columns and 0 <= row < self.rows):
            return True
        return self.look(self.index(column, row))[1]

    def kind(self, picture):
        return next((c for c, (tile, _) in rt.tile_colors.items() if tile.equals(picture)), -1)


class tiles:
    @staticmethod
    def createTilemap(data, walls, pictures, size):
        return _Tilemap(data, walls, pictures, size)

    @staticmethod
    def setCurrentTilemap(tilemap):
        rt.map = tilemap

    setTilemap = setCurrentTilemap

    @staticmethod
    def getTileLocation(column, row):
        return _Location(int(column), int(row))

    @staticmethod
    def getTileImage(where):
        return rt.map.tile(where.column, where.row) if rt.map else Image(0, 0)

    tileImageAtLocation = getTileImage

    @staticmethod
    def getTileAt(column, row):
        return rt.map.tile(int(column), int(row)) if rt.map else Image(0, 0)

    @staticmethod
    def getTilesByType(tile):
        return rt.map.places(rt.map.kind(tile)) if rt.map and tile else []

    @staticmethod
    def getRandomTileByType(tile):
        return mc_pick(tiles.getTilesByType(tile))

    @staticmethod
    def placeOnTile(s, where):
        if s and where:
            s.x, s.y = where.x, where.y

    @staticmethod
    def placeOnRandomTile(s, tile):
        tiles.placeOnTile(s, tiles.getRandomTileByType(tile))

    @staticmethod
    def setTileAt(where, tile):
        if rt.map and where and tile:
            rt.map.put(where.column, where.row, rt.map.kind(tile))

    @staticmethod
    def setWallAt(where, on):
        rt.map.walls.setPixel(where.column, where.row, 2 if on else 0)

    @staticmethod
    def tileAtLocationEquals(where, tile):
        here = rt.map.tile(where.column, where.row) if rt.map else None
        return here is not None and tile is not None and here.equals(tile)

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
    def onHitWall(kind, handler):
        rt.wall_hits.append((kind, handler))

    @staticmethod
    def setTileMapLevel(tilemap):
        rt.map = tilemap

    @staticmethod
    def setTileMap(picture, size=TileScale.Sixteen):
        rt.map = _ColorMap(picture, size)

    @staticmethod
    def setTile(color, tile, wall=False):
        rt.tile_colors[color] = (tile, bool(wall))
        if rt.map:
            rt.map.picture = None

    @staticmethod
    def getTile(column, row):
        return _Location(int(column), int(row))

    @staticmethod
    def getTilesByType(color):
        return rt.map.places(color) if rt.map else []

    @staticmethod
    def setTileAt(where, color):
        if rt.map:
            rt.map.put(where.column, where.row, color)

    @staticmethod
    def place(where, s):
        tiles.placeOnTile(s, where)

    @staticmethod
    def placeOnRandomTile(s, color):
        tiles.placeOnTile(s, mc_pick(scene.getTilesByType(color)))

    @staticmethod
    def onHitTile(kind, color, handler):
        rt.color_hits.append((kind, color, handler))

    @staticmethod
    def cameraShake(size=4, ms=500):
        rt.shake = (_now(), ms, size) if size > 0 and ms > 0 else None

    @staticmethod
    def cameraLeft():
        return rt.camera.x

    @staticmethod
    def cameraTop():
        return rt.camera.y

    @staticmethod
    def cameraProperty(which):
        x, y = rt.camera.x, rt.camera.y
        return (x + W // 2, y + H // 2, x, x + W, y, y + H)[which]

    @staticmethod
    def backgroundColor():
        return rt.background

    @staticmethod
    def backgroundImage():
        if rt.background_image is None:
            rt.background_image = Image(W, H)
        return rt.background_image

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


class CameraProperty:
    X, Y, Left, Right, Top, Bottom = range(6)


def _shaking():
    """How far a shaking camera is from where it should be"""
    if not rt.shake:
        return 0, 0
    started, ms, size = rt.shake
    done = (_now() - started) / ms
    if done >= 1:
        rt.shake = None
        return 0, 0
    if done >= 0.75:
        size *= 1 - done
    return int(random.random() * size), int(random.random() * size)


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
    x, y = rt.camera.x, rt.camera.y
    shake_x, shake_y = _shaking()
    rt.camera.x, rt.camera.y = x + shake_x, y + shake_y
    layers = [(s.z, s.order, s.draw) for s in rt.sprites]
    layers += [(s.effect.z, s.order, s.draw) for s in rt.sources]
    layers += [(z, order, functools.partial(_draw_with_camera, draw)) for z, order, draw in rt.renderables]
    if rt.map:
        layers.append((-1, 0, rt.map.draw))
    layers.append((100, 0, _draw_info))
    for _, _, draw in sorted(layers, key=lambda layer: layer[:2]):
        draw(screen)
    rt.camera.x, rt.camera.y = x, y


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
    if rt.countdown is not None and rt.show_countdown:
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
    if rt.dialog_frame:
        _picture_frame(target, rt.dialog_frame, x, y, w, h)
        return
    target.fillRect(x, y, w, h, 15)
    target.fillRect(x + 1, y + 1, w - 2, h - 2, 1)
    target.drawRect(x + 3, y + 3, w - 6, h - 6, 12)


def _picture_frame(target, picture, x, y, w, h):
    """A game's own frame: a picture of 3 by 3 parts. The middle ones repeat."""
    part = max(1, picture.width // 3)
    inside = Image(w, h)
    for top in range(0, h, part):
        row = 0 if top == 0 else 1
        for left in range(0, w, part):
            inside.surface.blit(picture.surface, (left, top), ((0 if left == 0 else 1) * part, row * part, part, part))
    for left in range(0, w, part):
        inside.surface.blit(picture.surface, (left, h - part), ((0 if left == 0 else 1) * part, 2 * part, part, part))
    for top in range(0, h, part):
        row = 0 if top == 0 else 1
        inside.surface.blit(picture.surface, (w - part, top), (2 * part, row * part, part, part))
    inside.surface.blit(picture.surface, (w - part, h - part), (2 * part, 2 * part, part, part))
    target.drawTransparentImage(inside, x, y)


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
    class ScoringType:
        HighScore, LowScore, None_ = range(3)

    @staticmethod
    def onPaint(draw):
        rt.renderables.append((-20, rt.next_order(), lambda target, camera: draw()))

    @staticmethod
    def onShade(draw):
        rt.renderables.append((80, rt.next_order(), lambda target, camera: draw()))

    @staticmethod
    def setDialogFrame(picture):
        rt.dialog_frame = picture

    @staticmethod
    def setDialogCursor(picture):
        rt.dialog_cursor = picture

    @staticmethod
    def setDialogTextColor(c):
        rt.dialog_color = c

    @staticmethod
    def setGameOverEffect(win, effect):
        pass        # the game stops under the game over message

    @staticmethod
    def setGameOverPlayable(win, sound, loop=False):
        rt.over_sounds[bool(win)] = (sound, music.PlaybackMode.LoopingInBackground if loop else music.PlaybackMode.InBackground)

    @staticmethod
    def waitAnyButton():
        controller.anyButton.pauseUntil(ControllerButtonEvent.Pressed)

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
    def over(win=False, effect=None):
        game.gameOver(win)

    @staticmethod
    def gameOver(win):
        title = rt.over_messages.get(bool(win)) or ("YOU WIN!" if win else "GAME OVER!")
        old, score = info.highScore(), rt.score
        info.saveHighScore()
        music.stopAllSounds()
        music.play(*rt.over_sounds.get(bool(win), (music.powerUp if win else music.wawawawaa, music.PlaybackMode.InBackground)))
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
                target.printCenter(line, top + 7 + i * 10, rt.dialog_color)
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
                target.print(line, x + 6, y + 7 + i * 10, rt.dialog_color)
            if rt.dialog_cursor:
                cursor = rt.dialog_cursor
                target.drawTransparentImage(cursor, x + w - cursor.width - 2, y + h - cursor.height - 2)
            elif _clock() % 0.8 < 0.55:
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
    def hasScore():
        return rt.score is not None

    @staticmethod
    def setScore(n):
        before, rt.score = info.score(), n
        _reached(rt.on_score, before, n)

    @staticmethod
    def changeScoreBy(n):
        info.setScore(info.score() + n)

    @staticmethod
    def onScore(score, handler):
        rt.on_score.append((score, handler))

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
    def changeCountdownBy(seconds):
        rt.countdown = max(_now(), (_now() if rt.countdown is None else rt.countdown) + seconds * 1000)

    @staticmethod
    def countdown():
        return 0 if rt.countdown is None else max(0, rt.countdown - _now()) / 1000

    @staticmethod
    def showCountdown(on):
        rt.show_countdown = on

    @staticmethod
    def onCountdownEnd(handler):
        rt.countdown_end = handler


def _reached(handlers, before, now):
    """Run what a game wants to do at a score, when the score gets there or passes it."""
    for score, handler in handlers:
        if before < score <= now or before > score >= now:
            _start(handler)


class _PlayerInfo:
    """The score and lives of player 2, 3 or 4. Player 1's are in info."""

    def __init__(self, number):
        self.number = number
        self._score = self._life = self._zero = None
        self._on_score = []

    def score(self):
        self._score = self._score or 0
        return self._score

    def setScore(self, n):
        before, self._score = self.score(), n
        _reached(self._on_score, before, n)

    def onScore(self, score, handler):
        self._on_score.append((score, handler))

    def changeScoreBy(self, n):
        self.setScore(self.score() + n)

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


class SoundExpressionPlayMode:
    UntilDone, InBackground = range(2)


class Sounds:
    PowerUp, PowerDown, JumpUp, JumpDown, BaDing, Wawawawaa, MagicWand, Siren = range(8)


class BeatFraction:
    Whole, Half, Quarter, Eighth, Sixteenth, Double, Breve, Triplet = 1, 2, 4, 8, 16, 32, 64, 128


class Note:
    C = C4 = 262
    CSharp = CSharp4 = 277
    D = D4 = 294
    Eb = Eb4 = 311
    E = E4 = 330
    F = F4 = 349
    FSharp = FSharp4 = 370
    G = G4 = 392
    GSharp = GSharp4 = 415
    A = A4 = 440
    Bb = Bb4 = 466
    B = B4 = 494
    C3, CSharp3, D3, Eb3, E3, F3, FSharp3, G3, GSharp3, A3, Bb3, B3 = 131, 139, 147, 156, 165, 175, 185, 196, 208, 220, 233, 247
    C5, CSharp5, D5, Eb5, E5, F5, FSharp5, G5, GSharp5, A5, Bb5, B5 = 523, 555, 587, 622, 659, 698, 740, 784, 831, 880, 932, 988


RATE = 22050


class _Playable:
    """Notes in a row: (wave, start pitch, end pitch, start volume, end volume, ms)"""

    def __init__(self, notes):
        self.notes = tuple(notes)

    def ms(self):
        return sum(n[5] for n in self.notes)


def _samples(notes):
    """The sound of notes in a row, as numbers from -1 to 1"""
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
    return numpy.concatenate(parts) if parts else None


def _sound(samples):
    return pygame.mixer.Sound(buffer=(samples * 13000).astype(numpy.int16).tobytes())


@functools.lru_cache(maxsize=256)
def _wave(notes):
    samples = _samples(notes)
    return None if samples is None else _sound(samples)


# MakeCode's numbers for the sounds of instruments and melodies
_WAVES = {1: WaveShape.Triangle, 2: WaveShape.Sawtooth, 3: WaveShape.Sine, 4: WaveShape.Noise, 5: WaveShape.Noise,
          16: WaveShape.Noise, 17: WaveShape.Noise, 18: WaveShape.Noise}


def _note_pitch(key):
    """How high a note is, counted in semitones from the C of octave 1"""
    return 32.703 * 2 ** (key / 12)


class _Melody(_Playable):
    """MakeCode's melodies, such as "~15 e3:3 r:1 d#:3-200". After a note comes
    its octave, :beats and -tempo. ~ picks the sound, @ is how it swells and
    fades (attack, decay, sustain, release) and !300,50^900 is a pitch, how
    long it lasts and the pitch it slides to."""

    def __init__(self, text):
        super().__init__(self.read(text))
        self.channel = None

    @staticmethod
    def read(text):
        octave, beats, tempo, wave, ms = 4, 4, 120, 1, 0
        attack, decay, sustain, release = 0, 0, 255, 0
        notes = []
        for word in text.split():
            match = re.match(r"([a-gA-GrR]?)([#b]?)(\d*)([#b]?)", word)
            letter, sharp, digits, later = match.groups()
            sharp = sharp or later
            octave = int(digits) if letter and digits else octave
            pitch = slide = None
            for mark, value in re.findall(r"([:\-~@!^,])(\d+)", word[match.end():] if letter else word):
                n = int(value)
                if mark == ":":
                    beats, ms = max(1, min(16, n)), 0
                elif mark == "-":
                    tempo = max(1, n)
                elif mark == "~":
                    wave = n
                elif mark == "!":
                    pitch = n
                elif mark == "^":
                    slide = n
                elif mark == "," and pitch is not None:
                    ms = n
            found = re.search(r"@(\d+),(\d+),(\d+),(\d+)", word)
            if found:
                attack, decay, sustain, release = map(int, found.groups())
                sustain = min(255, sustain)
            length = ms or beats * (15000 // tempo)
            if letter and letter in "rR":
                notes.append((WaveShape.Triangle, 100, 100, 0, 0, length))
                continue
            if letter:
                pitch = _note_pitch({"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[letter.lower()]
                                    + (sharp == "#") - (sharp == "b") + (octave - 1) * 12)
            if pitch is None:
                continue
            slide = slide or pitch
            shape, whole, at = _WAVES.get(wave, WaveShape.Square), length + release, 0
            for part, low, high in ((attack, 0, 255), (decay, 255, sustain), (length - attack - decay, sustain, sustain),
                                    (release, sustain, 0)):
                if part > 0:
                    f0, f1 = (pitch + (slide - pitch) * x / whole for x in (at, at + part))
                    notes.append((shape, f0, f1, low, high, part))
                    at += part
        return notes

    def start(self, volume, loop):
        self.stop()
        self.channel = _start_sound(self, volume, loop)

    def play(self, volume=255):
        self.start(volume, False)

    def loop(self, volume=255):
        self.start(volume, True)

    def playUntilDone(self, volume=255):
        self.start(volume, False)
        pause(self.ms())

    def stop(self):
        if self.channel:
            self.channel.stop()
            self.channel = None


class _Song(_Playable):
    """A song from the asset editor: several instruments and a drum kit"""

    def __init__(self, data):
        data = bytes(data)

        def number(at):
            return data[at] | data[at + 1] << 8
        self.tick = 60000 / max(1, number(1)) / max(1, data[4])
        self.length = data[3] * data[5] * data[4] * self.tick
        self.parts, self.sound = [], None      # parts: (when, notes)
        at = 7
        for _ in range(data[6]):
            drums, size = data[at + 1], number(at + 2)
            info, events = data[at + 4:at + 4 + size], at + 4 + size
            kit = self.read_drums(info) if drums else None
            note, end = events + 2, events + 2 + number(events)
            while note < end:
                start, stop, count = number(note), number(note + 2), data[note + 4]
                for value in data[note + 5:note + 5 + count]:
                    value &= 63     # the other bits are how the note is written, flat or sharp
                    if not drums:
                        notes = self.play_instrument(info, value, (stop - start) * self.tick)
                    elif value < len(kit):
                        notes = kit[value]
                    else:
                        continue
                    self.parts.append((start * self.tick, notes))
                note += 5 + count
            at = end
        super().__init__([])

    @staticmethod
    def read_drums(info):
        kit, at = [], 0
        while at < len(info):
            steps, pitch, volume = info[at], info[at + 1] | info[at + 2] << 8, info[at + 3] | info[at + 4] << 8
            notes, at = [], at + 5
            for _ in range(steps):
                f, v, ms = (info[at + i] | info[at + i + 1] << 8 for i in (1, 3, 5))
                notes.append((_WAVES.get(info[at], WaveShape.Square), pitch, f, volume / 4, v / 4, ms))
                pitch, volume, at = f, v, at + 7
            kit.append(tuple(notes))
        return kit

    @staticmethod
    def play_instrument(info, key, gate):
        attack, decay, sustain, release, loud = (info[i] | info[i + 1] << 8 for i in range(1, 11, 2))
        shape = _WAVES.get(info[0], WaveShape.Square)
        pitch = _note_pitch(key - 1 + (info[27] - 2) * 12)
        loud /= 4
        level = loud * sustain / 1024

        def volume(ms):
            if ms < attack:
                return loud * ms / attack
            return loud - (loud - level) * (ms - attack) / decay if ms < attack + decay else level
        times = sorted({0, min(attack, gate), min(attack + decay, gate), gate})
        notes = [(shape, pitch, pitch, volume(a), volume(b), b - a) for a, b in zip(times, times[1:])]
        if release:
            notes.append((shape, pitch, pitch, volume(gate), 0, release))
        return tuple(notes)

    def ms(self):
        return self.length

    def mix(self):
        """Put it all together. It takes a moment, so it is done while the game goes on."""
        size = int(RATE * self.length / 1000)
        whole, made = numpy.zeros(size), {}
        for when, notes in self.parts:
            if notes not in made:
                made[notes] = _samples(notes)
            samples, start = made[notes], int(RATE * when / 1000)
            if samples is not None and start < size:
                samples = samples[:size - start]
                whole[start:start + len(samples)] += samples
        # As loud as other sounds, unless there's so much at once that it wouldn't fit.
        loudest = numpy.abs(whole).max() if size else 0
        self.sound = _sound(numpy.clip(whole * max(0.5, min(1, 2 / max(loudest, 1e-9))), -2, 2))


_songs = {}


class _MusicLevel:
    """How loud songs are, which the player chooses in the pause menu. It's kept with the game's saves."""
    LEVELS = {"OFF": 0, "QUIET": 0.5, "NORMAL": 1, "LOUD": 2}
    name = "NORMAL"
    playing = None      # (channel, its sound, how loud the game wants it)

    @staticmethod
    def _file():
        return Path(os.environ["ARCADE_SAVE_DIR"]) / "music.txt" if "ARCADE_SAVE_DIR" in os.environ else None

    @classmethod
    def load(cls):
        try:
            name = cls._file().read_text().strip()
        except (AttributeError, OSError, ValueError):
            name = ""
        cls.name = name if name in cls.LEVELS else "NORMAL"

    @classmethod
    def change(cls, by):
        names = list(cls.LEVELS)
        cls.name = names[(names.index(cls.name) + by) % len(names)]
        try:
            cls._file().write_text(cls.name)
        except (AttributeError, OSError):
            pass        # it still works until the game ends
        if cls.playing and cls.playing[0].get_sound() is cls.playing[1]:
            cls.apply()
            cls.playing[0].unpause()        # so you can hear it in the pause menu

    @classmethod
    def apply(cls):
        channel, _, volume = cls.playing
        channel.set_volume(min(1, volume * cls.LEVELS[cls.name]))


def _start_sound(sound, volume=255, loop=False):
    """Play on a free channel, if there is sound. Gives the channel."""
    if not numpy or not pygame.mixer.get_init():
        return None
    if isinstance(sound, _Song):
        if sound.sound is None:
            stops = music.stops

            def later():
                sound.mix()
                while _pausing:
                    time.sleep(0.05)
                if music.stops == stops:
                    _start_sound(sound, volume, loop)
            threading.Thread(target=later, daemon=True).start()
            return None
        made = sound.sound
    else:
        made = _wave(sound.notes)
    channel = pygame.mixer.find_channel() if made else None
    if channel:
        volume = music.level / 255 * min(255, volume) / 255
        channel.set_volume(volume)
        if isinstance(sound, _Song):
            _MusicLevel.playing = channel, made, volume
            _MusicLevel.apply()
        channel.play(made, loops=-1 if loop else 0)
    return channel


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


class music:
    class PlaybackMode:
        UntilDone, InBackground, LoopingInBackground = range(3)

    level = 128
    stops = 0       # counts, so a song that is still being made knows it was stopped
    tone = None
    Melody = _Melody
    baDing = _Melody("b5:1 e6:3")
    wawawawaa = _Melody("~15 e3:3 r:1 d#:3 r:1 d:4 r:1 c#:8")
    jumpUp = _Melody("c5:1 d e f g")
    jumpDown = _Melody("g5:1 f e d c")
    powerUp = _Melody("g4:1 c5 e g:2 e:1 g:3")
    powerDown = _Melody("g5:1 d# c g4:2 b:1 c5:3")
    magicWand = _Melody("F#6:1-300 G# A# B C7# D# F F# G# A# B:6")
    siren = _Melody("a4 d5 a4 d5 a4 d5")
    pewPew = _Melody("!1200,200^50")
    knock = _Melody("~4 @0,0,255,150 !300,1 !211,1")
    footstep = _Melody("~4 @0,0,60,50 !200,1")
    thump = _Melody("~4 @0,0,255,150 !100,1")
    smallCrash = _Melody("~4 @10,490,0,1 !800,1")
    bigCrash = _Melody("~4 @10,990,0,1 !400,1")
    zapped = _Melody("~16 @10,490,0,0 !1600,500^1")
    buzzer = _Melody("~16 @10,0,255,250 !2000,300")
    sonar = _Melody("~16 @10,1500,0,0 !200,1 !200,1500^190")
    spooky = _Melody("~16 @700,1300,0,0 !100,1 ~18 !108,2000")
    beamUp = _Melody("~18 @10,1500,0,0 !200,1500^4000")

    @staticmethod
    def createSong(data):
        if bytes(data) not in _songs:
            _songs[bytes(data)] = _Song(data)
        return _songs[bytes(data)]

    @staticmethod
    def playSoundEffect(sound, mode):
        music.play(sound, mode)

    @staticmethod
    def playTone(frequency, ms):
        if music.tone:
            music.tone.stop()
        # 0 means until the next tone
        music.tone = _start_sound(music.tonePlayable(frequency, ms or 500), 255, not ms)
        if 0 < ms <= 2000:
            pause(ms)

    @staticmethod
    def ringTone(frequency):
        music.playTone(frequency, 0)

    @staticmethod
    def playMelody(notes, tempo):
        music.play(music.stringPlayable(notes, tempo), music.PlaybackMode.UntilDone)

    @staticmethod
    def playSound(notes):
        music.stopAllSounds()
        _start_sound(_Melody(notes))

    @staticmethod
    def playSoundUntilDone(notes):
        music.stopAllSounds()
        music.play(_Melody(notes), music.PlaybackMode.UntilDone)

    @staticmethod
    def sounds(name):
        return ("g4:1 c5 e g:2 e:1 g:3", "g5:1 d# c g4:2 b:1 c5:3", "c5:1 d e f g", "g5:1 f e d c", "b5:1 e6:3",
                "e3:3 r:1 d#:3 r:1 d:4 r:1 c#:8", "F#6:1-300 G# A# B C7# D# F F# G# A# B:6", "a4 d5 a4 d5 a4 d5")[name]

    @staticmethod
    def rest(ms):
        pause(ms)

    @staticmethod
    def beat(fraction=BeatFraction.Whole):
        times = {BeatFraction.Double: 2, BeatFraction.Breve: 4, BeatFraction.Triplet: 1 / 3}.get(fraction, 1 / fraction)
        return int(60000 / rt.tempo * times)

    @staticmethod
    def tempo():
        return rt.tempo

    @staticmethod
    def setTempo(tempo):
        if tempo > 0:
            rt.tempo = max(1, tempo)

    @staticmethod
    def changeTempoBy(change):
        music.setTempo(rt.tempo + change)

    @staticmethod
    def volume():
        return music.level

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
        music.level = max(0, min(255, volume))

    @staticmethod
    def stopAllSounds():
        music.stops += 1
        if pygame.mixer.get_init():
            pygame.mixer.stop()

    @staticmethod
    def play(sound, mode):
        _start_sound(sound, 255, mode == music.PlaybackMode.LoopingInBackground)
        if mode == music.PlaybackMode.UntilDone:
            pause(sound.ms())


# ------------------------------------------------------------ the main loop

def _update(dt):
    for player in _controllers:
        player.move()
    _move_sprites(dt)
    makecode_animation.update(dt * 1000)
    makecode_effects.update(dt * 1000)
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
    display.fill((_Palette.shown or _Palette.colors)[0])
    display.blit(_Palette.on_screen(), (0, 0))
    pygame.display.flip()


_pausing = False


def _pause_menu(display, controls, own_menu=False):
    """Freeze the game and ask what to do. Leaving sets controls.quit.

    own_menu: the game does something with the menu button too. True if that was chosen.
    """
    global _paused, _pausing
    _pausing = True
    opened = time.monotonic()
    if pygame.mixer.get_init():
        pygame.mixer.pause()
    # Music is only there in games that have songs.
    options = ("RESUME", *(["GAME MENU"] if own_menu else []), "RESTART", *(["MUSIC"] if _songs else []), "EXIT GAME")
    height = 27 + 15 * len(options)
    top = (H - height) // 2
    behind, row, choice = screen.surface.copy(), 0, None
    while choice is None and not controls.quit:
        time.sleep(FRAME)
        controls.update(pygame.event.get())
        row = (row + controls.pressed("down") - controls.pressed("up")) % len(options)
        if controls.pressed("b") or controls.pressed("menu"):
            choice = "RESUME"
        elif options[row] == "MUSIC":
            by = controls.pressed("right") + controls.pressed("a") - controls.pressed("left")
            if by:
                _MusicLevel.change(by)
        elif controls.pressed("a"):
            choice = options[row]
        screen.surface.blit(behind, (0, 0))
        _frame(screen, 30, top, 100, height)
        screen.printCenter("PAUSED", top + 8, 15)
        for i, option in enumerate(options):
            if i == row:
                screen.fillRect(36, top + 21 + i * 15, 88, 13, 15)
            text = f"MUSIC {_MusicLevel.name}" if option == "MUSIC" else option
            screen.printCenter(text, top + 24 + i * 15, 1 if i == row else 15)
        _show(display)
    # The button that chose shouldn't also do something in the game.
    while choice != "EXIT GAME" and not controls.quit and any(controls.held(b.name) for b in controller.buttons):
        time.sleep(FRAME)
        controls.update(pygame.event.get())
    screen.surface.blit(behind, (0, 0))
    if pygame.mixer.get_init():
        pygame.mixer.unpause()
    _paused += time.monotonic() - opened
    _pausing = False
    if choice == "EXIT GAME":
        controls.quit = True
    elif choice == "RESTART":
        raise _Reset()
    return choice == "GAME MENU"


class _Moving:
    """Joy-Cons that are tilted and swung. Only looks at the sensors in games that ask."""
    NAMES = ("hasMotion", "center", "lean", "lift", "heading", "turned", "turnSpeed", "stroke")

    def __init__(self):
        self.motion = self.controls = None
        self.together, self.last = True, 0

    def start(self, controls, together, wanted):
        """At every start of the game. The sensors stay open when it restarts."""
        self.controls, self.together, self.last = controls, together, 0
        if wanted and not self.motion:
            self.motion = Motion(controls)

    def update(self):
        if self.motion:
            self.motion.update()
            for i, player in enumerate(self.controls.players):
                if any(player.pressed(a) for a in ("up", "down", "left", "right", "a", "b", "x", "y", "l", "r")):
                    self.last = i

    def arm(self, player):
        """The Joy-Con of a player, or None. In a game for one, that's the one that pressed something last."""
        if not self.motion or not self.motion.arms:
            return None
        if not self.together:
            return self.motion.of(self.controls.players[int(player)])
        if player:
            return None
        return self.motion.of(self.controls.players[self.last]) or next(iter(self.motion.arms), None)

    def stop(self):
        if self.motion:
            self.motion.close()
            self.motion = None


_moving = _Moving()


def _extras(controls):
    """What MakeCode doesn't have. A game can ask for it with a namespace ArcadeBox of its own,
    whose functions do nothing in MakeCode and are replaced by these."""
    def with_arm(use, otherwise=0):
        def ask(player):
            arm = _moving.arm(player)
            return use(arm) if arm else otherwise
        return ask

    return {
        "ArcadeBox_held": lambda player, button: controls.players[int(player)].held(button),
        "ArcadeBox_has": lambda player, button: controls.players[int(player)].has(button),
        "ArcadeBox_upright": lambda on: setattr(controls, "upright", bool(on)),
        "ArcadeBox_hasMotion": with_arm(lambda arm: True, False),
        "ArcadeBox_center": with_arm(lambda arm: arm.center(), None),
        "ArcadeBox_lean": with_arm(lambda arm: arm.tilt[0]),
        "ArcadeBox_lift": with_arm(lambda arm: arm.tilt[1]),
        "ArcadeBox_heading": with_arm(lambda arm: arm.heading),
        "ArcadeBox_turned": with_arm(lambda arm: arm.turned),
        "ArcadeBox_turnSpeed": with_arm(lambda arm: arm.speed),
        "ArcadeBox_stroke": with_arm(lambda arm: max((s.degrees / max(s.seconds, 0.01) for s in arm.strokes), default=0)),
    }


def _play(folder, files, display, controls):
    """One go at the game, until it restarts or the player leaves."""
    global rt, screen, _alive, _woken
    rt = _Runtime()
    _Palette.shown = None
    rt.dialog_closed = False
    rt.others = [_PlayerInfo(n) for n in (2, 3, 4)]
    for player in _controllers:
        player.clear()
    screen = Image(W, H)
    names = {k: v for k, v in globals().items() if not k.startswith("_") and k not in PRIVATE}
    names["__name__"], names["screen"] = "game", screen
    code = "\n".join((folder / f).read_text(encoding="utf-8") for f in files)
    # In a game for one, any controller will do.
    together = not re.search(r"\bcontroller\.player[234]\b", code)
    controls.upright = False
    _moving.start(controls, together, re.search(rf"\bArcadeBox_({'|'.join(_moving.NAMES)})\b", code))
    extras = _extras(controls)

    def load():
        for file in files:
            path = folder / file
            exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), names)
            for name, does in extras.items():
                if name in names:
                    names[name] = does
    _start(load)
    cover = Path(os.environ["ARCADE_SAVE_DIR"]) / "cover.png" if "ARCADE_SAVE_DIR" in os.environ else None

    next_frame = _clock()
    while not controls.quit:
        _alive = time.monotonic()
        now = _clock()
        if now < next_frame:
            _run_tasks()
            wake = min([t.until for t in rt.tasks] + [next_frame])
            time.sleep(max(0, min(wake, next_frame) - _clock(), 0.001))
            continue
        next_frame = max(next_frame + FRAME, now)

        controls.update(pygame.event.get())
        # A game can use the menu button itself, but there's always this menu first, with the way out.
        own_menu = [p for p in _controllers if any(p.menu.handlers.values())]
        if controls.pressed("menu") or _woken:
            _woken = False      # after sleeping it's paused, so nobody has to be quick
            if _pause_menu(display, controls, bool(own_menu)):
                for down in (True, False):
                    for player in own_menu:
                        player.menu.update(down, events=rt.dialog is None)
            continue
        _moving.update()
        for player, pressing in zip(_controllers, controls.players):
            if together and player is controller:
                pressing = controls
            for button in player.buttons:
                down = pressing.held(button.name) or pressing.pressed(button.name)
                button.update(down, events=rt.dialog is None)
            player.anyButton.update(any(b.down for b in player.buttons[:-1]), events=rt.dialog is None)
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
PRIVATE = set("""game_shown makecode_animation makecode_effects base64 functools json math os random re signal struct sys threading time types Path pygame makecode_font Controls Motion numpy W H FRAME
RATE DEFAULT_PALETTE Font PRIVATE run rt screen annotations parseColor""".split())


# These use what is above.
import makecode_animation   # noqa: E402
import makecode_effects     # noqa: E402
from makecode_animation import animation    # noqa: E402,F401
from makecode_effects import effects        # noqa: E402,F401


def run(folder, files, title="", palette=None):
    """Play a converted game."""
    folder = Path(folder)
    _Palette.use(palette)
    pygame.mixer.pre_init(RATE, -16, 1, 512, allowedchanges=0)     # or the pitch could be wrong
    pygame.init()
    if pygame.mixer.get_init():
        pygame.mixer.set_num_channels(24)
    display = pygame.display.set_mode((W, H), pygame.SCALED | pygame.FULLSCREEN)
    game_shown.tell()
    pygame.display.set_caption(title)
    pygame.mouse.set_visible(False)
    controls = Controls()
    if hasattr(signal, "SIGCONT"):
        signal.signal(signal.SIGCONT, _wake_up)
    _MusicLevel.load()
    try:
        while not controls.quit:
            try:
                _play(folder, files, display, controls)
            except _Reset:
                music.stopAllSounds()
                music.level = 128
            _stop_tasks()
    finally:
        _moving.stop()
        pygame.quit()

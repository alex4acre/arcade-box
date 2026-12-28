"""How Arcade Box looks: colors, letters, icons and soft shapes.

Screens are laid out on 640x360. Everything is drawn K times as big, so it's sharp on a TV.
"""
from pathlib import Path

import pygame

K = 2
ART = Path(__file__).resolve().parent / "art"
BG, TOP = (13, 15, 24), (30, 34, 54)
PANEL, LINE = (29, 33, 49), (48, 54, 78)
TEXT, DIM, ACCENT, GOOD, BAD = (244, 245, 250), (158, 165, 188), (255, 200, 72), (92, 216, 146), (255, 122, 112)
SIZES = {18: ("Medium", 11.5), 22: ("Medium", 13.5), 26: ("Medium", 15), 34: ("SemiBold", 21), 90: ("SemiBold", 62)}
ICONS = {
    "games": 0xEA28, "controller": 0xE338, "sound": 0xE050, "wifi": 0xE63E, "sleep": 0xEF44, "pi": 0xE322,
    "exit": 0xE9BA, "power": 0xE8AC, "more": 0xE5CC, "back": 0xE5C4, "play": 0xE037, "download": 0xE2C4,
    "update": 0xE8D7, "done": 0xE86C, "no": 0xE14B, "lock": 0xE897, "info": 0xE88E, "problem": 0xE001, "again": 0xE5D5}
_kept = {}      # drawn before: fonts, icons and corners


def keep(key, make):
    if key not in _kept:
        if len(_kept) > 1500:
            _kept.clear()
        _kept[key] = make()
    return _kept[key]


def forget():
    """The fonts end with pygame.font."""
    _kept.clear()


class Letters:
    """One size of text. size() is in layout units, and render() makes real pixels."""

    def __init__(self, size):
        weight, points = SIZES[size]
        self.font = pygame.font.Font(str(ART / f"Poppins-{weight}.ttf"), round(points * K))
        self.other = pygame.font.Font(None, round(size * K * 0.95))     # knows more alphabets
        self.key, self.line = size, size * 0.68
        self.known = {}

    def _font(self, text):
        for c in text:
            if c not in self.known:
                self.known[c] = self.font.metrics(c)[0] is not None
        return self.font if all(self.known[c] for c in text) else self.other

    def size(self, text):
        return keep((self.key, "size", text), lambda: self._font(text).size(text)[0] / K), self.line

    def render(self, text, smooth, color):
        return keep((self.key, text, tuple(color)), lambda: self._font(text).render(text, True, color))

    def lift(self, text):
        """From the top of the picture to the middle of its capital letters, in real pixels."""
        def find():
            font = self._font(text)
            return font.get_ascent() - font.metrics("H")[0][3] / 2
        return keep((self.key, "lift", text), find)


def _corner(radius, color, width):
    """A round shape in soft pixels, to cut the corners from."""
    size = radius * 2
    big = pygame.Surface((size * 4, size * 4), pygame.SRCALPHA)
    big.fill((*color[:3], 0))       # or the edges get dark
    pygame.draw.circle(big, color, (size * 2, size * 2), size * 2, width * 4)
    return pygame.transform.smoothscale(big, (size, size))


class Painter:
    """Draws on a surface in layout units."""

    def __init__(self, surface):
        self.surface = surface

    def rect(self, color, box, radius=0, width=0):
        """Rounded, and filled unless there's a width."""
        s, (x, y, w, h) = self.surface, [round(v * K) for v in box]
        r, line = min(round(radius * K), w // 2, h // 2), round(width * K)
        if not r:
            return pygame.draw.rect(s, color, (x, y, w, h), line)
        circle = keep(("corner", r, tuple(color), line), lambda: _corner(r, color, line))
        for cx, cy, part in ((x, y, (0, 0)), (x + w - r, y, (r, 0)), (x, y + h - r, (0, r)), (x + w - r, y + h - r, (r, r))):
            s.blit(circle, (cx, cy), (*part, r, r))
        if line:
            for part in ((x + r, y, w - 2 * r, line), (x + r, y + h - line, w - 2 * r, line),
                         (x, y + r, line, h - 2 * r), (x + w - line, y + r, line, h - 2 * r)):
                s.fill(color, part)
        else:
            s.fill(color, (x + r, y, w - 2 * r, h))
            s.fill(color, (x, y + r, r, h - 2 * r))
            s.fill(color, (x + w - r, y + r, r, h - 2 * r))

    def circle(self, color, at, size, width=0):
        self.rect(color, (at[0] - size, at[1] - size, size * 2, size * 2), size, width)

    def line(self, color, start, end, width=1):
        pygame.draw.line(self.surface, color, [v * K for v in start], [v * K for v in end], round(width * K))

    def blit(self, picture, at):
        self.surface.blit(picture, (round(at[0] * K), round(at[1] * K)))

    def text(self, letters, text, x, middle, color, side="left"):
        """x is its left, center or right, and middle that of the capital letters."""
        image = letters.render(text, True, color)
        left = x * K - image.get_width() * {"left": 0, "center": 0.5, "right": 1}[side]
        self.surface.blit(image, (round(left), round(middle * K - letters.lift(text))))
        return image.get_width() / K

    def icon(self, name, x, y, size, color):
        """x and y are its middle."""
        def make():
            font = keep(("icons", size), lambda: pygame.font.Font(str(ART / "MaterialIcons.otf"), round(size * K)))
            image = font.render(chr(ICONS[name]), True, color)
            return image.subsurface(image.get_bounding_rect())
        image = keep(("icon", name, size, tuple(color)), make)
        self.surface.blit(image, (round(x * K - image.get_width() / 2), round(y * K - image.get_height() / 2)))

    def switch(self, on, x, y):
        """x is its right side, y its middle."""
        self.rect(GOOD if on else LINE, (x - 30, y - 8, 30, 16), 8)
        self.circle(TEXT if on else DIM, (x - 8 if on else x - 22, y), 6)


def background(size, picture=None):
    """Dark, with a hint of light at the top: the colors of a game's picture, if there is one."""
    small = pygame.Surface((64, 36))
    if picture:
        few = pygame.transform.smoothscale(picture.convert_alpha(), (6, 4))
        flat = pygame.Surface((6, 4))
        flat.blit(few, (0, 0))
        small = pygame.transform.smoothscale(flat, (64, 36))
        small.fill((105, 105, 105), special_flags=pygame.BLEND_RGB_MULT)
        shade = 0.9
    else:
        small.fill(TOP)
        shade = 1.0
    for y in range(36):
        left = max(0.0, 1 - y / 27) * shade
        row = small.subsurface((0, y, 64, 1))
        row.fill([int(255 * left)] * 3, special_flags=pygame.BLEND_RGB_MULT)
        row.fill([int(c * (1 - left)) for c in BG], special_flags=pygame.BLEND_RGB_ADD)
    return pygame.transform.smoothscale(small, size).convert()


def shadow(size, spread):
    """Soft, for behind something of this size. Real pixels."""
    w, h = size[0] + spread * 2, size[1] + spread * 2
    small = pygame.Surface((w // 8, h // 8), pygame.SRCALPHA)
    edge = spread // 8
    for i in range(edge + 1):
        pygame.draw.rect(small, (0, 0, 0, int(150 * ((i + 1) / (edge + 1)) ** 2)),
                         small.get_rect().inflate(-2 * i, -2 * i), border_radius=edge + 3)
    return pygame.transform.smoothscale(small, (w, h))

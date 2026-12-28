"""The games screen: a shelf of big pictures for every place games come from."""
import colorsys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import pygame

from . import github, icons
from .look import K, Painter
from .platforms import PLATFORMS

CARD = (208 * K, 156 * K)       # the chosen game, in real pixels. The others are smaller
SMALL = 0.62
STEP = 200              # from the chosen game to the next
NEXT = 154              # and on from there


@dataclass
class Entry:
    """A game on a shelf: on GitHub, on this machine, or both."""
    remote: object = None
    installed: object = None

    @property
    def id(self):
        return (self.installed or self.remote).id

    @property
    def name(self):
        return self.installed.manifest.name if self.installed else self.remote.name

    @property
    def about(self):
        return self.installed.manifest.description if self.installed else self.remote.description

    @property
    def type(self):
        return self.installed.manifest.type if self.installed else self.remote.type

    @property
    def newer(self):
        return bool(self.installed and self.remote and self.installed.version != self.remote.version)

    @property
    def supported(self):
        return self.type in PLATFORMS

    def pictures(self):
        """Files to try, the best first."""
        found = []
        if self.installed and self.installed.manifest.image:
            found.append(self.installed.cover)
        if self.remote and self.remote.cover:
            found.append(Path(self.remote.cover))
        found += [icons.icon_file(g.id, g.version) for g in (self.remote, self.installed) if g]
        if self.installed:
            found.append(self.installed.cover)      # MakeCode games photograph themselves
        return found


@dataclass
class Shelf:
    key: str
    title: str
    entries: list = field(default_factory=list)


def build(sources, installed):
    """A shelf for each source, and one for installed games that aren't from any of them."""
    here = {g.id: g for g in installed}
    shelves, seen = [], set()
    for source in sources:
        entries = [Entry(g, here.get(g.id)) for g in github.cached_games(source)]
        seen.update(e.id for e in entries)
        shelves.append(Shelf(source, source.split("/")[-1], entries))
    rest = [Entry(None, g) for g in installed if g.id not in seen]
    if rest:
        shelves.append(Shelf("", "On this Pi", rest))
    return shelves


def backdrop(name):
    """A calm color of its own for every game, lighter at the top."""
    hue = zlib.crc32(name.encode()) % 360 / 360
    card = pygame.Surface(CARD)
    for y in range(CARD[1]):
        color = colorsys.hsv_to_rgb(hue, 0.55, 0.62 - 0.34 * y / CARD[1])
        card.fill([int(c * 255) for c in color], (0, y, CARD[0], 1))
    return card


def make_card(name, picture, font):
    """The game's picture, filling the card or standing on a colored one."""
    card = backdrop(name)
    w, h = picture.get_size() if picture else (0, 0)
    if picture and max(w, h) <= 64:     # a sprite: whole steps keep its pixels square
        times = max(1, min((CARD[0] - 24 * K) // w, (CARD[1] - 16 * K) // h))
        big = pygame.transform.scale(picture, (w * times, h * times))
        shadow = pygame.Surface((max(8, big.get_width() * 3 // 4), 12 * K), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow, (0, 0, 0, 70), shadow.get_rect())
        bottom = (CARD[1] + big.get_height()) // 2
        card.blit(shadow, ((CARD[0] - shadow.get_width()) // 2, min(bottom - 6 * K, CARD[1] - 12 * K)))
        card.blit(big, ((CARD[0] - big.get_width()) // 2, bottom - big.get_height()))
    elif picture:
        scale = max(CARD[0] / w, CARD[1] / h)
        size = (max(CARD[0], round(w * scale)), max(CARD[1], round(h * scale)))
        big = pygame.transform.smoothscale(picture.convert_alpha(), size)
        card.blit(big, ((CARD[0] - size[0]) // 2, (CARD[1] - size[1]) // 2))
    else:
        letters = "".join(w[0] for w in name.split()[:2]).upper() or "?"
        image = font.render(letters, True, (255, 255, 255))
        card.blit(image, ((CARD[0] - image.get_width()) // 2, (CARD[1] - image.get_height()) // 2))
    # Rounded corners
    mask = pygame.Surface(CARD, pygame.SRCALPHA)
    Painter(mask).rect((255, 255, 255, 255), (0, 0, CARD[0] / K, CARD[1] / K), 11)
    card = card.convert_alpha()
    card.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return card


def place(away):
    """Where a card goes that's this far from the middle: (x from the middle, size)"""
    near = min(1, abs(away))
    x = STEP * near + NEXT * max(0, abs(away) - 1)
    return (x if away > 0 else -x), 1 - (1 - SMALL) * near

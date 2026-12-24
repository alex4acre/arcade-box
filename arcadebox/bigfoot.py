"""Bigfoot walks while Arcade Box is busy. Drawn small, then made bigger, so he looks like a game."""
import math

import pygame

W, H, SCALE = 56, 66, 3     # drawn small, shown bigger
STEPS = 12                  # pictures in one walk
STEP_TIME = 1.1             # seconds for two steps
FAR, FUR, LIGHT, FACE, EYE = (62, 42, 34), (106, 70, 46), (138, 96, 62), (186, 142, 108), (20, 14, 14)
FLOOR = 60

_steps = []


def _limb(picture, color, points, widths):
    """An arm or leg: thick lines with round ends"""
    for (x0, y0), (x1, y1), r0, r1 in zip(points, points[1:], widths, widths[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0)))
        for i in range(n + 1):
            t = i / n
            pygame.draw.circle(picture, color, (round(x0 + (x1 - x0) * t), round(y0 + (y1 - y0) * t)), round(r0 + (r1 - r0) * t))


def _bend(start, angle, bend, upper, lower):
    """Where a limb's middle and end are. Angle 0 hangs straight down, and more is ahead."""
    x, y = start
    mid = x + math.sin(angle) * upper, y + math.cos(angle) * upper
    return [start, mid, (mid[0] + math.sin(angle + bend) * lower, mid[1] + math.cos(angle + bend) * lower)]


def _leg(picture, color, hip, turn):
    # A foot slides back along the ground, then lifts and swings ahead.
    lifted = max(0, math.cos(turn))
    points = _bend(hip, 0.5 * math.sin(turn) + 0.12 + 0.2 * lifted, -0.25 - 0.75 * lifted, 11, 11)
    _limb(picture, color, points, (5, 4, 3))
    x, y = points[2]
    y = min(round(y), FLOOR - 3)
    pygame.draw.ellipse(picture, color, (round(x) - 3, y - 1, 12, 5))


def _draw_step(turn):
    picture = pygame.Surface((W, H), pygame.SRCALPHA)
    bob = round(abs(math.sin(turn)) * 1.6)
    hip, shoulder = (24, 37 + bob), (28, 20 + bob)
    _limb(picture, FAR, _bend(shoulder, 0.75 * math.sin(turn), 0.35, 12, 12), (4, 3, 3))
    _leg(picture, FAR, (hip[0] + 1, hip[1]), turn + math.pi)
    # a heavy back that leans ahead, with the head low on the shoulders
    _limb(picture, FUR, [hip, (24, 28 + bob), (28, 19 + bob)], (7, 9, 8))
    _limb(picture, FUR, [(31, 14 + bob), (33, 10 + bob)], (7, 6))
    pygame.draw.polygon(picture, FUR, [(28, 8 + bob), (31, 2 + bob), (36, 5 + bob)])
    pygame.draw.rect(picture, FACE, (36, 8 + bob, 4, 7))
    pygame.draw.rect(picture, FACE, (39, 11 + bob, 2, 2))       # nose
    pygame.draw.rect(picture, FUR, (35, 7 + bob, 6, 2))         # brow
    picture.set_at((37, 9 + bob), EYE)
    picture.set_at((38, 9 + bob), EYE)
    pygame.draw.line(picture, EYE, (37, 14 + bob), (39, 14 + bob))
    _leg(picture, FUR, hip, turn)
    _limb(picture, LIGHT, _bend((27, 21 + bob), 0.75 * math.sin(turn + math.pi), 0.35, 12, 12), (4, 3, 3))
    for x, y in ((17, 26), (16, 31), (20, 34), (19, 22), (30, 31), (28, 36)):      # tufts
        pygame.draw.line(picture, LIGHT, (x, y + bob), (x - 1, y + 2 + bob))
    return picture


def walking(now):
    """How he looks at this moment, with nothing around him."""
    if not _steps:
        for i in range(STEPS):
            step = _draw_step(2 * math.pi * i / STEPS)
            _steps.append(pygame.transform.scale(step, (W * SCALE, H * SCALE)))
    return _steps[int(now / STEP_TIME * STEPS) % STEPS]

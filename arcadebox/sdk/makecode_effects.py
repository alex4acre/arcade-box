"""MakeCode Arcade's effects: confetti, fire, bubbles, screen effects and so on.

Follows pxt-common-packages (libs/game/particleeffects.ts and effects.ts),
Copyright (c) Microsoft Corporation, MIT License. See LICENSE-MAKECODE.txt.
"""
import math
import random

import makecode as mc

MOST_SOURCES = 50       # as in the browser

# Small pictures. "f" becomes the particle's color.
HEART = """. f . f .
           f . f . f
           f . . . f
           . f . f .
           . . f . ."""
SMILE = """. f . f .
           . f . f .
           . . . . .
           f . . . f
           . f f f ."""
RING = """. f f f .
          f . . . f
          f . . . f
          f . . . f
          . f f f ."""
CONFETTI = ["f", "f\nf", "f f", "f f\nf .", "f f\n. f"]
SNOW = ["f", "f\nf"]
BUBBLES = ["f", "f f", "f f\nf f", "f f f\nf . f\nf f f", ". f f .\nf . . f\nf . . f\n. f f .",
           ". f f f .\nf . . . f\nf . . . f\n. f f f ."]
STARS = ["f", "f . f\n. f .\nf . f", ". f .\nf f f\n. f ."]
CLOUDS = ["""
    . . . . . . . . . . f f f . . .
    . . . . . . . . . f f 9 f f . .
    . f f f . f f f . f 9 9 9 f f .
    f f 1 f f f 1 f f f 1 1 1 9 f f
    f 1 9 1 9 9 1 9 9 1 1 1 1 9 9 f
    f 9 1 9 9 1 9 1 1 9 1 1 1 1 1 f
    f f 1 1 1 1 1 1 1 1 1 1 1 1 1 f
    . f 1 1 1 1 9 9 1 f f f 1 1 1 f
    . f 1 f f f 9 f f f . f f 1 f f
    . f f f . f f f . . . . f f f .""", """
    . . . . . f f f f f . .
    . . f f . f 1 1 1 f f .
    f f f 1 f f 9 9 1 1 f .
    f 9 9 1 1 1 1 1 9 9 f f
    . f 1 9 9 1 9 1 1 1 1 f
    f 1 f f f 1 1 1 1 9 9 f
    f f f . f f f f 9 f f f
    . . . . . . . f f f . .""", """
    . f f f .
    f 1 9 1 f
    f 9 1 1 f
    f f 1 f f
    . f f f .""", """
    . . . . . f f f f f f .
    . . . f f f 1 1 1 1 f f
    . f f f 1 9 1 1 9 1 1 f
    f f 1 1 9 1 1 1 9 1 1 f
    f 1 1 9 1 1 1 9 1 1 1 f
    f f 1 9 1 1 1 1 1 1 1 f
    . f f 1 1 1 1 1 1 1 f f
    . . f f f f f f f f f ."""]
_stamps = {}


def _stamp(target, shape, color, x, y):
    if (shape, color) not in _stamps:
        picture = mc.img(shape)
        if color != 15:
            picture.replace(15, color)
        _stamps[shape, color] = picture
    target.drawTransparentImage(_stamps[shape, color], math.floor(x), math.floor(y))


class _Particle:
    def __init__(self, x, y, life, vx=0, vy=0, color=1, shape=None):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.life, self.color, self.shape = life, color, shape


class _Screen:
    """The middle of the screen, for effects that fill it."""
    width, height, image, vx, gone = mc.W, mc.H, None, 0, False
    x = property(lambda self: mc.rt.camera.x + mc.W / 2)
    y = property(lambda self: mc.rt.camera.y + mc.H / 2)


class _Source:
    """Makes particles around a sprite or the screen, and moves and draws them."""

    def __init__(self, effect, anchor, per_second, ms, relative):
        self.effect, self.anchor, self.relative = effect, anchor, relative
        self.period = 1000 / per_second
        self.left = ms          # None goes on until it is stopped
        self.timer, self.making = 0, True
        self.particles, self.order = [], mc.rt.next_order()
        self.make = effect.maker(anchor)

    def update(self, ms):
        """False when it is finished."""
        if self.left is None and self.anchor.gone:
            self.left = 750
        if self.left is not None:
            self.left -= ms
            self.making = self.making and self.left > 0
        self.timer -= ms
        while self.timer < 0 and self.making:
            self.timer += self.period
            particle = self.make()
            if particle:
                self.particles.insert(0, particle)
        dt, (ax, ay) = ms / 1000, self.effect.pull
        for i, p in enumerate(self.particles):
            p.life -= ms
            p.vx += ax * dt
            p.vy += ay * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
            if self.effect.change:
                self.effect.change(self.particles, i)
        self.particles = [p for p in self.particles if p.life > 0]
        return self.making or bool(self.particles)

    def draw(self, target):
        left, top = (0, 0) if self.relative else (mc.rt.camera.x, mc.rt.camera.y)
        for p in self.particles:
            color = p.color(p) if callable(p.color) else p.color
            if p.shape is None:
                target.setPixel(math.floor(p.x - left), math.floor(p.y - top), color)
            else:
                shape = random.choice(p.shape) if isinstance(p.shape, list) else p.shape
                _stamp(target, shape, color, p.x - left, p.y - top)


class _Effect:
    def __init__(self, per_second, ms, maker, pull=(0, 0), change=None, z=0, screen_rate=None):
        self.per_second, self.ms, self.maker = per_second, ms, maker
        self.pull, self.change, self.z, self.screen_rate = pull, change, z, screen_rate

    def _begin(self, anchor, per_second, ms, relative=False):
        sources = mc.rt.sources
        if len(sources) >= MOST_SOURCES:
            # the oldest goes, but effects that fill the screen go last
            sources.remove(next((s for s in sources if not isinstance(s.anchor, _Screen)), sources[0]))
        source = _Source(self, anchor, per_second, ms, relative)
        sources.append(source)
        return source

    def start(self, sprite, ms=None, per_second=None):
        self._begin(sprite, per_second or self.per_second, (ms if ms > 0 else self.ms) if ms else None,
                    mc.SpriteFlag.RelativeToCamera in sprite.flags)

    def startScreenEffect(self, ms=None, per_second=None):
        source = mc.rt.screen_effects.get(self)
        if source and source.making:
            if ms:
                source.left = ms
            return
        mc.rt.screen_effects[self] = self._begin(_Screen(), per_second or self.screen_rate, ms or None)

    def endScreenEffect(self):
        source = mc.rt.screen_effects.pop(self, None)
        if source:
            source.making = False

    def destroy(self, sprite, ms=None):
        """How a sprite looks when it is destroyed with this effect."""
        self._begin(sprite, self.per_second, ms or None, mc.SpriteFlag.RelativeToCamera in sprite.flags)
        sprite.lifespan = ms or self.ms / 4
        effects.dissolve.applyTo(sprite)


class _NoEffect(_Effect):
    def __init__(self):
        super().__init__(1, 0, None, screen_rate=1)

    def _begin(self, *_):
        return None


class _ImageEffect:
    """Changes a picture a little at a time."""

    def __init__(self, delay, change):
        self.delay, self.change = delay, change

    def applyTo(self, sprite):
        picture = sprite.image.clone()
        self.change(picture)
        sprite.setImage(picture)

    def startScreenEffect(self, times=None, delay=None):
        if not mc.rt.background_image:
            return

        def run():
            for _ in range(int(times or 15)):
                self.change(mc.scene.backgroundImage())
                mc.pause(delay or self.delay)
        mc.control.runInParallel(run)


# ------------------------------------------------------------ what each effect makes

def _direction(speed, middle, arc):
    angle = math.radians(middle - arc / 2 + random.uniform(0, arc))
    return math.sin(angle) * speed, math.cos(angle) * speed


def _spray(speed, middle, arc, color, life):
    def maker(anchor):
        def make():
            vx, vy = _direction(speed, middle, arc)
            return _Particle(anchor.x, anchor.y, life, vx, vy, color() if callable(color) else color)
        return make
    return maker


def _trail(anchor):
    def make():
        w, h = anchor.width // 2, anchor.height // 2
        return _Particle(anchor.x + random.uniform(-w / 2, w / 2), anchor.y + random.uniform(-h / 2, h / 2),
                         random.uniform(250, 1000), color=random.randint(1, 15))
    return make


def _shapes(shapes, speed, life, wide_life=None, color=None):
    def maker(anchor):
        low, high = wide_life if wide_life and anchor.width > 50 else life

        def make():
            vx, vy = _direction(speed, 0, 90)
            return _Particle(anchor.x + random.uniform(-0.5, 0.5) * anchor.width - 2,
                             anchor.y - anchor.height / 2 + random.uniform(0, 16), random.uniform(low, high), vx, vy,
                             color() if color else random.randint(1, 14), shapes)
        return make
    return maker


def _snow(anchor):
    def make():
        vx, vy = _direction(40, 0, 90)
        return _Particle(anchor.x + random.uniform(-0.5, 0.5) * anchor.width, anchor.y + random.uniform(-0.5, 0.5) * anchor.height,
                         random.uniform(200, 1200 if anchor.width > 50 else 700), vx, vy,
                         1 if random.random() < 0.8 else 9, SNOW)
    return make


def _fire(anchor):
    def make():
        angle, r = random.uniform(0, 2 * math.pi), random.uniform(2, 5)
        return _Particle(anchor.x + math.cos(angle) * r, anchor.y + math.sin(angle) * r, 1500,
                         random.uniform(-5, 5), random.uniform(0, 10), random.choice((2, 2, 4, 5)))
    return make


def _fire_change(particles, i):
    if i + 1 < len(particles) and random.random() < 0.3:
        particles[i].vx, particles[i].vy = particles[i + 1].vx, particles[i + 1].vy


def _radial(radius, speed, colors, life):
    def maker(anchor):
        turn = [0]

        def make():
            turn[0] = (turn[0] + 1) % 100
            angle = turn[0] * math.pi / 50
            ahead = (turn[0] + random.randint(0, 10)) * math.pi / 50
            r = radius // 2
            return _Particle(anchor.x + math.cos(angle) * r, anchor.y + math.sin(angle) * r, random.uniform(*life),
                             math.sin(ahead) * speed, -math.cos(ahead) * speed, random.choice(colors))
        return make
    return maker


def _ash(kept, life, eats):
    def maker(anchor):
        colors = []
        if anchor.image:
            picture = anchor.image.clone()
            for x in range(picture.width):
                for y in range(picture.height):
                    c = picture.getPixel(x, y)
                    if c and random.random() < kept:
                        colors.append(c)
                        picture.setPixel(x, y, 0)
            if eats:
                anchor.setImage(picture)
        random.shuffle(colors)

        def make():
            if not colors:
                return None
            h = anchor.height / 2
            return _Particle(anchor.x + random.uniform(-0.5, 0.5) * anchor.width,
                             anchor.y - h + random.uniform(0, h) + random.uniform(h / 2, h), random.uniform(*life),
                             -anchor.vx / 4, random.uniform(-150, -50), colors.pop())
        return make
    return maker


def _bubbles(anchor):
    low = 2000 if anchor.width > 50 else 500

    def make():
        color = 9 if random.random() < 0.9 else random.choice((6, 8))
        return _Particle(anchor.x + random.uniform(-0.5, 0.5) * anchor.width, anchor.y + anchor.height / 2 - random.uniform(0, 8),
                         random.uniform(low, low * 2.5), random.uniform(-10, 10), random.uniform(-30, -5), color,
                         BUBBLES[0 if random.random() < 0.8 else 2])
    return make


def _bubble_change(particles, i):
    bubble = particles[i]
    if random.random() < 0.03:      # some grow or shrink
        size = BUBBLES.index(bubble.shape) + random.choice((-1, 1))
        bubble.shape = BUBBLES[max(0, min(len(BUBBLES) - 1, size))]
    if random.random() < 0.04:
        bubble.vx = -bubble.vx


def _stars(anchor):
    def make():
        color = next((c for i, c in enumerate((1, 3, 5, 9)) if random.random() < 0.8 - i * 0.1), 12)
        speed = random.uniform(15, 25)
        return _Particle(anchor.x + random.uniform(-0.5, 0.5) * anchor.width, anchor.y - anchor.height / 2,
                         (mc.H + 20) / speed * 1000, 0, speed, color, STARS[0 if random.random() < 0.85 else random.randint(1, 2)])
    return make


def _clouds(anchor):
    def make():
        speed = random.uniform(8, 12)
        return _Particle(anchor.x + anchor.width / 2, anchor.y + random.uniform(-0.5, 0.5) * anchor.height,
                         (mc.W + 30) / speed * 1000, -speed, 0, 15, random.choice(CLOUDS))
    return make


def _dissolve(picture):
    for _ in range(picture.width * picture.height // 32):
        picture.drawRect(random.randint(0, picture.width), random.randint(0, picture.height),
                         random.randint(1, 3), random.randint(1, 3), 0)


def _melt(picture):
    if picture.height < 3:
        return
    for _ in range(picture.width * picture.height // 32):
        x, y = random.randint(0, picture.width - 1), random.randint(0, picture.height - 3)
        c = picture.getPixel(x, y)
        picture.setPixel(x, y + 1, c)
        picture.setPixel(x, y + 2, c)


def _slash(picture):
    for _ in range(12):
        length, across = random.randint(5, 50), random.random() < 0.5
        x = random.randint(0, max(0, picture.width - (length if across else 1)))
        y = random.randint(0, max(0, picture.height - (3 if across else length)))
        picture.drawLine(x, y, x + length * across, y + length * (not across), 1)


def _splatter(picture):
    for _ in range(12):
        picture.fillCircle(random.randint(0, picture.width), random.randint(0, picture.height), random.randint(2, 5), 1)


def update(ms):
    mc.rt.sources = [s for s in list(mc.rt.sources) if s.update(ms)]


class effects:
    spray = _Effect(20, 2000, _spray(100, 0, 120, 1, 500))
    trail = _Effect(20, 4000, _trail)
    fountain = _Effect(20, 3000, _spray(40, 180, 90, lambda: random.choice((8, 9)), 1500), pull=(0, 40))
    confetti = _Effect(10, 4000, _shapes(CONFETTI, 30, (1000, 4500)), screen_rate=40)
    hearts = _Effect(5, 2000, _shapes([HEART], 90, (150, 850), (1000, 2000)), screen_rate=20)
    smiles = _Effect(5, 1500, _shapes([SMILE], 50, (150, 850), (1250, 2500)), screen_rate=25)
    rings = _Effect(5, 1000, _shapes([RING], 40, (150, 850)))
    fire = _Effect(50, 5000, _fire, pull=(0, -20), change=_fire_change, z=20)
    warmRadial = _Effect(30, 2500, _radial(0, 30, (2, 3, 4, 5), (200, 1500)))
    coolRadial = _Effect(30, 2000, _radial(0, 30, (6, 7, 8, 9, 10), (200, 1500)))
    halo = _Effect(70, 3000, _radial(30, 40, (4, 4, 5), (200, 350)))
    ashes = _Effect(60, 2000, _ash(0.2, (300, 700), False), pull=(0, 500))
    disintegrate = _Effect(60, 1250, _ash(0.3, (200, 500), True), pull=(0, 750))
    blizzard = _Effect(15, 3000, _snow, pull=(-300, -100), screen_rate=50)
    bubbles = _Effect(15, 5000, _bubbles, change=_bubble_change, screen_rate=40)
    starField = _Effect(2, 5000, _stars, screen_rate=5)
    clouds = _Effect(0.5, 5000, _clouds, z=-2, screen_rate=1.5)
    none = _NoEffect()

    dissolve = _ImageEffect(100, _dissolve)
    melt = _ImageEffect(125, _melt)
    slash = _ImageEffect(125, _slash)
    splatter = _ImageEffect(125, _splatter)

    @staticmethod
    def clearParticles(sprite):
        for source in mc.rt.sources:
            if source.anchor is sprite:
                source.making, source.left = False, 0

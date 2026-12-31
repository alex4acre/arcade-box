"""One set of controls for every game: keyboard, Joy-Con or any gamepad.

    from arcade_input import Controls

    controls = Controls()
    while not controls.quit:
        controls.update(pygame.event.get())
        player_x += controls.x * speed      # -1, 0 or 1
        if controls.pressed("a"):           # just pressed this frame
            jump()

Buttons are "up", "down", "left", "right", "a", "b" and "menu". Many controllers,
Joy-Cons included, also have "x", "y", "l" and "r", but not all, so games should
work without them: controls.has("x") says whether it was set up.

controls listens to every controller at once. For two players, ask each one:

    one, two = controls.players[0], controls.players[1]
    two.x, two.y, two.pressed("a"), two.held("b")
    two.connected                           # is there a second controller?

For games you play by swinging a Joy-Con, see arcade_motion.py. If it's held upright
instead of sideways, set controls.upright = True, so the stick and buttons fit that.

On a keyboard, player 2 moves with I J K L, and U and O are A and B.
Arcade Box makes this file available to every game it starts.
"""
import json
import os
import time

# SDL can join a left and a right Joy-Con into one big controller. Here each is
# its own. This has to be set before pygame looks for controllers.
os.environ.setdefault("SDL_JOYSTICK_HIDAPI_COMBINE_JOY_CONS", "0")

import pygame  # noqa: E402

ACTIONS = ("up", "down", "left", "right", "a", "b", "menu")
EXTRAS = ("x", "y", "l", "r")       # nice to have

KEYS = {
    "up": (pygame.K_UP, pygame.K_w),
    "down": (pygame.K_DOWN, pygame.K_s),
    "left": (pygame.K_LEFT, pygame.K_a),
    "right": (pygame.K_RIGHT, pygame.K_d),
    "a": (pygame.K_z, pygame.K_SPACE, pygame.K_RETURN),
    "b": (pygame.K_x, pygame.K_BACKSPACE),
    "menu": (pygame.K_TAB,),
    "x": (pygame.K_c,),
    "y": (pygame.K_v,),
    "l": (pygame.K_q,),
    "r": (pygame.K_e,),
}

PLAYERS = 4
KEYS_2 = {
    "up": (pygame.K_i,),
    "down": (pygame.K_k,),
    "left": (pygame.K_j,),
    "right": (pygame.K_l,),
    "a": (pygame.K_u,),
    "b": (pygame.K_o,),
    "x": (pygame.K_n,),
    "y": (pygame.K_m,),
    "l": (pygame.K_y,),
    "r": (pygame.K_p,),
}

# Used until a controller has been through "Controller setup".
DEFAULT_MAPPING = {
    "up": ["axis", 1, -1],
    "down": ["axis", 1, 1],
    "left": ["axis", 0, -1],
    "right": ["axis", 0, 1],
    "a": ["button", 0],
    "b": ["button", 1],
}

# A Joy-Con reports itself as if it were upright. These are for holding it
# sideways, SL and SR on top, with A and B where the Switch puts them.
JOYCON_LEFT = {
    "up": ["axis", 0, 1], "down": ["axis", 0, -1], "left": ["axis", 1, -1], "right": ["axis", 1, 1],
    "a": ["button", 8], "b": ["button", 9], "x": ["button", 10], "y": ["button", 7],
    "l": ["button", 2], "r": ["button", 4], "menu": ["button", 5],      # menu is -
}
JOYCON_RIGHT = {
    "up": ["axis", 0, -1], "down": ["axis", 0, 1], "left": ["axis", 1, 1], "right": ["axis", 1, -1],
    "a": ["button", 2], "b": ["button", 1], "x": ["button", 3], "y": ["button", 0],
    "l": ["button", 4], "r": ["button", 6], "menu": ["button", 8],      # menu is +
}

# Held upright instead, like a spray can or a bat, for games that say so with controls.upright.
# Every button stays the one it is in the menus and other games. Only the stick is turned, and L
# is the long button at the top (L or R), and R the trigger under it (ZL or ZR).
UPRIGHT_STICK = {"up": ["axis", 1, -1], "down": ["axis", 1, 1], "left": ["axis", 0, -1], "right": ["axis", 0, 1]}
UPRIGHT = {"left": {**UPRIGHT_STICK, "l": ["button", 1], "r": ["button", 3]},
           "right": {**UPRIGHT_STICK, "l": ["button", 5], "r": ["button", 7]}}

STICK_THRESHOLD = 0.5


def load_mappings(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def is_sensor(name):
    """Is this a motion sensor, going by its name? "... IMU" or "... (IMU)", depending on the kernel."""
    name = name.lower()
    return "imu" in name.replace("(", " ").replace(")", " ").split() or "motion sensor" in name


def open_sticks():
    """Every connected controller, leaving out motion sensors."""
    sticks = []
    for i in range(pygame.joystick.get_count()):
        try:
            stick = pygame.joystick.Joystick(i)
            name = stick.get_name()
        except pygame.error:
            continue
        if not is_sensor(name):
            sticks.append(stick)
    return sticks


def built_in(stick):
    """The buttons of a controller Arcade Box knows already, or None."""
    guid = stick.get_guid()
    # Maker 057e is Nintendo. An h near the end means SDL reads it by itself,
    # which numbers the buttons differently, and so would another count.
    if guid[8:12] == "7e05" and guid[28:30] != "68" and stick.get_numbuttons() == 11:
        return {"0620": JOYCON_LEFT, "0720": JOYCON_RIGHT}.get(guid[16:20])
    return None


def side_of(stick):
    """Whether it's a "left" or a "right" Joy-Con, or None."""
    return {id(JOYCON_LEFT): "left", id(JOYCON_RIGHT): "right"}.get(id(built_in(stick)))


def input_active(stick, source):
    """Is this one input (a button, stick direction or d-pad) pushed?"""
    try:
        kind, index = source[0], source[1]
        if kind == "button":
            return bool(stick.get_button(index))
        if kind == "axis":
            return stick.get_axis(index) * source[2] > STICK_THRESHOLD
        if kind == "hat":
            return stick.get_hat(index)[source[2]] == source[3]
    except (pygame.error, IndexError, TypeError):
        pass
    return False


class Buttons:
    """What one player is pressing."""

    def __init__(self):
        self.stick = None
        self._extras = set()    # which of the extra buttons this controller has
        self._held = set()
        self._pressed = set()

    def _set(self, held, tapped, first):
        # A button still down from the previous screen isn't a new press.
        self._pressed = set() if first else (held - self._held) | tapped
        self._held = held

    @property
    def connected(self):
        return self.stick is not None

    def has(self, action):
        return action in ACTIONS or action in self._extras

    def pressed(self, action):
        return action in self._pressed

    def held(self, action):
        return action in self._held

    @property
    def x(self):
        return ("right" in self._held) - ("left" in self._held)

    @property
    def y(self):
        return ("down" in self._held) - ("up" in self._held)


def _identity(stick):
    get = getattr(stick, "get_instance_id", None)
    return get() if get else id(stick)


class Controls(Buttons):
    """Everybody's buttons together, and each player's in players."""

    def __init__(self, mapping_file=None, escape_quits=True):
        super().__init__()
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        self.mapping_file = mapping_file or os.environ.get("ARCADE_CONTROLS_FILE")
        self.escape_quits = escape_quits
        self._upright = False
        self.quit = False
        self.players = [Buttons() for _ in range(PLAYERS)]
        self._kinds = [None] * PLAYERS      # the kind of controller each player had last
        self._first = True
        self.changed = False                # was anything pressed or let go this time?
        self._last_held = [set()] * (PLAYERS + 1)
        self._active_file = os.environ.get("ARCADE_ACTIVE_FILE")
        self._active_at = None
        self._tell_active()
        self.reload()

    def _tell_active(self):
        """Let Arcade Box know someone is playing, so it doesn't go to sleep."""
        now = time.monotonic()
        if self._active_file and (self._active_at is None or now - self._active_at > 3):
            self._active_at = now
            try:
                with open(self._active_file, "w") as f:
                    f.write(str(now))
            except OSError:
                pass

    still_playing = _tell_active        # for players who do something else than pressing buttons

    @property
    def upright(self):
        """Set it to True in a game where Joy-Cons are held upright. Other controllers don't change."""
        return self._upright

    @upright.setter
    def upright(self, on):
        if on != self._upright:
            self._upright = on
            self.wait_for_release()
            self._seat()

    def reload(self):
        """Look again for controllers and their saved setup."""
        self.mappings = load_mappings(self.mapping_file)
        self.sticks = open_sticks()
        self._seat()

    def _seat(self):
        """Give each controller to a player. Nobody moves up when one drops out."""
        here = {_identity(s): s for s in self.sticks}
        for player in self.players:
            player.stick = here.pop(_identity(player.stick), None) if player.stick else None
        # Player 1's choice goes first, then controllers that have been set up.
        chosen = self.mappings.get("player1")
        new = sorted(here.values(), key=lambda s: (s.get_guid() != chosen, not self.knows(s)))
        for stick in new:
            free = [i for i, p in enumerate(self.players) if not p.stick]
            if not free:
                break
            seat = next((i for i in free if self._kinds[i] == stick.get_guid()), free[0])
            self.players[seat].stick = stick
            self._kinds[seat] = stick.get_guid()
        for player in self.players:
            player._extras = {a for a in EXTRAS if a in self.mapping_for(player.stick)} if player.stick else set()
        self._extras = set().union(*(p._extras for p in self.players))

    def wait_for_release(self):
        """Ignore anything held down right now until it's pressed again."""
        self._first = True

    def mapping_for(self, stick):
        mapping = self.mappings.get(stick.get_guid()) or built_in(stick) or DEFAULT_MAPPING
        side = side_of(stick) if self._upright else None
        if not side:
            return mapping
        # Something of their own on the shoulder buttons stays there
        taken = [source for action, source in mapping.items() if action in ("a", "b", "x", "y", "menu")]
        return {**mapping, **{a: source for a, source in UPRIGHT[side].items() if source not in taken}}

    def knows(self, stick):
        """Is it ready to use, without Controller setup?"""
        return stick.get_guid() in self.mappings or built_in(stick) is not None

    def update(self, events, keyboard=True):
        tapped, tapped_2 = set(), set()
        for event in events:
            if event.type == pygame.QUIT:
                self.quit = True
            elif event.type == pygame.KEYDOWN and keyboard:
                if event.key == pygame.K_ESCAPE:
                    if self.escape_quits:
                        self.quit = True
                    else:
                        tapped.add("b")
                tapped.update(a for a, keys in KEYS.items() if event.key in keys)
                tapped_2.update(a for a, keys in KEYS_2.items() if event.key in keys)
            elif event.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
                self.reload()

        keys_1, keys_2 = set(), set()
        if keyboard:
            state = pygame.key.get_pressed()
            keys_1 = {a for a, keys in KEYS.items() if any(state[k] for k in keys)}
            keys_2 = {a for a, keys in KEYS_2.items() if any(state[k] for k in keys)}
        by_stick = {_identity(s): self._stick_held(s) for s in self.sticks}
        self._set(keys_1.union(*by_stick.values()), tapped, self._first)
        for i, player in enumerate(self.players):
            held = set(by_stick.get(_identity(player.stick), ())) if player.stick else set()
            if i < 2:
                held |= (keys_1, keys_2)[i]
            player._set(held, (tapped, tapped_2)[i] if i < 2 else set(), self._first)
        self._first = False
        # Not while something just stays down: that's a drifting stick, or a controller lying on a button.
        held = [self._held, *(p._held for p in self.players)]
        self.changed = held != self._last_held or bool(tapped or tapped_2)
        self._last_held = held
        if self.changed:
            self._tell_active()

    def _stick_held(self, stick):
        held = {a for a, source in self.mapping_for(stick).items() if input_active(stick, source)}
        if stick.get_guid() not in self.mappings and not (self._upright and side_of(stick)):
            held |= self._default_dpad(stick)
        return held

    @staticmethod
    def _default_dpad(stick):
        if not stick.get_numhats():
            return set()
        x, y = stick.get_hat(0)
        names = {(-1, 0): "left", (1, 0): "right"}.get((x, 0)), {1: "up", -1: "down"}.get(y)
        return {n for n in names if n}

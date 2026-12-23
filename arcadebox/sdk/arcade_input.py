"""One set of controls for every game: keyboard, Joy-Con or any gamepad.

    from arcade_input import Controls

    controls = Controls()
    while not controls.quit:
        controls.update(pygame.event.get())
        player_x += controls.x * speed      # -1, 0 or 1
        if controls.pressed("a"):           # just pressed this frame
            jump()

Buttons are "up", "down", "left", "right", "a", "b" and "menu".
Arcade Box makes this file available to every game it starts.
"""
import json
import os

import pygame

ACTIONS = ("up", "down", "left", "right", "a", "b", "menu")

KEYS = {
    "up": (pygame.K_UP, pygame.K_w),
    "down": (pygame.K_DOWN, pygame.K_s),
    "left": (pygame.K_LEFT, pygame.K_a),
    "right": (pygame.K_RIGHT, pygame.K_d),
    "a": (pygame.K_z, pygame.K_SPACE, pygame.K_RETURN),
    "b": (pygame.K_x, pygame.K_BACKSPACE),
    "menu": (pygame.K_TAB,),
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

STICK_THRESHOLD = 0.5


def load_mappings(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def open_sticks():
    """Every connected controller, leaving out motion sensors."""
    sticks = []
    for i in range(pygame.joystick.get_count()):
        try:
            stick = pygame.joystick.Joystick(i)
            name = stick.get_name().lower()
        except pygame.error:
            continue
        if "imu" not in name.split() and "motion sensor" not in name:
            sticks.append(stick)
    return sticks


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


class Controls:
    def __init__(self, mapping_file=None, escape_quits=True):
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        self.mapping_file = mapping_file or os.environ.get("ARCADE_CONTROLS_FILE")
        self.escape_quits = escape_quits
        self.quit = False
        self._held = set()
        self._pressed = set()
        self._first = True
        self.reload()

    def reload(self):
        """Look again for controllers and their saved setup."""
        self.mappings = load_mappings(self.mapping_file)
        self.sticks = open_sticks()

    def wait_for_release(self):
        """Ignore anything held down right now until it's pressed again."""
        self._first = True

    def mapping_for(self, stick):
        return self.mappings.get(stick.get_guid(), DEFAULT_MAPPING)

    def update(self, events, keyboard=True):
        tapped = set()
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
            elif event.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
                self.reload()

        held = set()
        if keyboard:
            state = pygame.key.get_pressed()
            held.update(a for a, keys in KEYS.items() if any(state[k] for k in keys))
        for stick in self.sticks:
            mapping = self.mapping_for(stick)
            held.update(a for a, source in mapping.items() if input_active(stick, source))
            if stick.get_guid() not in self.mappings:
                held.update(self._default_dpad(stick))

        # A button still down from the previous screen isn't a new press.
        self._pressed = set() if self._first else (held - self._held) | tapped
        self._held = held
        self._first = False

    @staticmethod
    def _default_dpad(stick):
        if not stick.get_numhats():
            return set()
        x, y = stick.get_hat(0)
        names = {(-1, 0): "left", (1, 0): "right"}.get((x, 0)), {1: "up", -1: "down"}.get(y)
        return {n for n in names if n}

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

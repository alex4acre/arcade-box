"""The Arcade Box screens. Laid out on 640x360 and drawn sharper, see look.py."""
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime

import pygame

from . import (account, bigfoot, bluetooth, button, github, health, icons, joycon, library, look, music, shelves, sound, system,
               tv, wifi)
from .look import ACCENT, BAD, BG, DIM, GOOD, K, LINE, PANEL, TEXT
from .paths import APP_DIR, controls_file, data_dir, read_json, write_json
from .platforms import PLATFORMS
from .play import play
from .sdk.arcade_input import ACTIONS, EXTRAS, Controls, built_in, input_active, load_mappings, side_of
from .sdk.arcade_motion import Counter, Motion

W, H = 640, 360
CHECK_EVERY = 6 * 60 * 60     # seconds between looks for a new Arcade Box
UPDATE_ASLEEP_AFTER, UPDATE_ASLEEP_EVERY = 60, 3 * 60 * 60    # and the same while asleep
CHECK_GAMES_EVERY = 60 * 60   # and for new versions of the games
ROWS, ROW_H, LIST_TOP = 8, 30, 60
INTERNET = "Wi-Fi and updates"
ROW_ICONS = {"Games": "games", "Controllers": "controller", "Sound": "sound", INTERNET: "wifi",
             "Sleep, TV and start": "sleep", "This Pi": "pi", "Exit to desktop": "exit", "Shut down": "power"}
FASTEST = 600       # degrees per second, at the end of the bar in Stroke test
FIND_AFTER = 20         # seconds without any controller, before looking for a new one
FIND_AFTER_KEY = 5 * 60     # and when there's a keyboard to use
LOOK_EVERY = 20         # seconds between short looks for another one, in the menus
LOOK_AFTER = 3          # seconds without a button before one, because controllers may lag during it
QUIET = 0.25        # seconds between pictures while nothing happens
LETTERS = ["abcdefghij", "klmnopqrst", "uvwxyz-", "0123456789"]
SLEEP_TIMES = (5, 10, 15, 30, 60)   # minutes
WAKING = (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.JOYBUTTONDOWN, pygame.JOYDEVICEADDED)
TV_TEST_WAIT = 20       # seconds
SOUND_REPAIRS = (20, 60, 240)      # seconds without the saved output, before trying to bring it back
TV_AWAY = 60        # seconds after the TV went to something else
TV_QUIET = 12       # seconds in which a TV that is turning off may say all kinds of things
HOLD_TO_SLEEP = 3       # seconds with MENU down
MAX_SOURCES = 6         # other people, as many as fit in the menu
# For passwords, one page at a time
PAGES = [["abcdefghij", "klmnopqrst", "uvwxyz-_.@", "0123456789"],
         ["ABCDEFGHIJ", "KLMNOPQRST", "UVWXYZ-_.@", "0123456789"],
         ["!\"#$%&'()*", "+,-./:;<=>", "?@[\\]^_`{|", "}~ "]]
SETUP_STEPS = {
    "up": "Push UP", "down": "Push DOWN", "left": "Push LEFT", "right": "Push RIGHT",
    "a": "Press the button for A (choose, main action)",
    "b": "Press the button for B (back, second action)",
    "menu": "Press the button for MENU (pause and exit games)",
    "x": "Extra button X?", "y": "Extra button Y?",
    "l": "Left shoulder button (L or SL)?", "r": "Right shoulder button (R or SR)?",
}


class Job:
    """Slow work, such as downloads, done without freezing the screen."""

    def __init__(self, work, done):
        self.done = done
        self.text = "Working..."
        self.since = time.monotonic()
        self.results = queue.Queue()
        threading.Thread(target=self._run, args=(work,), daemon=True).start()

    def _run(self, work):
        try:
            self.results.put((work(self._progress), ""))
        except (github.GitHubError, bluetooth.BluetoothError, sound.SoundError, system.PowerError,
                wifi.WifiError, account.AccountError) as e:
            self.results.put((None, str(e)))
        except Exception as e:  # Show it instead of waiting forever.
            self.results.put((None, f"Something went wrong: {e}"))

    def _progress(self, text):
        self.text = text


class SleepUpdate(Job):
    """Looks for a new version, and installs it if nobody has come back by then."""

    def __init__(self):
        self.installing, self.awake = threading.Event(), threading.Event()
        super().__init__(self._update, None)

    def _update(self, progress):
        if not system.update_ready():
            return False, ""
        self.installing.set()       # before looking at awake, and wake_up() does it the other way around
        if self.awake.is_set():
            return False, ""
        return system.update_app(progress)


class App:
    def __init__(self, windowed=False):
        self.windowed = windowed
        self.running = True
        self.restart = False
        self.in_system = False  # or else on the games screen
        self.row = 0            # in System
        self.category = None    # the part of System that's open
        self.shelf_key = None   # the shelf that's showing
        self.picks = {}         # the chosen game on each shelf: (id, place)
        self.slide = 0.0        # the pictures glide to the chosen game
        self.drop = 0.0         # and to another shelf
        self.finding_pictures = None
        self.more_pictures = False
        self.message = ("", TEXT)
        self.job = None
        self.dialog = None      # (title, [(label, action), ...])
        self.dialog_row = 0
        self.typing = None      # the GitHub name or password while it's being typed
        self.adding = False     # is it somebody else's name being typed?
        self.use_password = None    # what to do with it, if it's a password
        self.typing_title = ""      # for a Wi-Fi password, which shows while it's typed
        self.page = 0
        self.pi = system.pi_updates()
        self.cursor = [0, 0]
        self.repeat_at = 0
        self.skipped = set()    # controllers whose setup was skipped
        self.covers = {}
        self.drawn_at = self.lively_at = 0
        self.said = None        # the message on the screen
        self.dimmed = None      # the screen behind Bigfoot: (job, picture)
        self.update_ready = False
        self.check_at = 0
        self.bluetooth = "", 1  # what bluetooth.status() last said
        self.bluetooth_at = 0
        self.wifi, self.wifi_at = None, 0       # what wifi.status() last said
        self.networks = None    # the list of Wi-Fi networks, while it's open
        self.hdmi_missing = False
        self.sound = [], ""     # what sound.status() last said
        self.looking = None     # a quiet look for new versions of the games
        self.look_at = time.monotonic() + CHECK_GAMES_EVERY
        self.music_at = time.monotonic() + 10   # or sooner, once the sound is set up
        self.music_again = False
        settings = read_json(self.settings_file(), {})
        self.user = settings.get("github_user") or system.guess_github_user()
        others = settings.get("sources")
        self.others = [s for s in others if isinstance(s, str) and github.valid_source(s)][:MAX_SOURCES] \
            if isinstance(others, list) else []
        saved = settings.get("sound")
        self.saved_sound = saved if isinstance(saved, dict) else None
        self.sleep_on = settings.get("sleep") is not False
        self.tv_on = settings.get("wake_tv") is not False
        self.auto_update = settings.get("auto_update") is not False     # see rescue.py
        self.tv_problem = ""    # from the last time
        self.tv_waking = None
        self.tv_off = settings.get("tv_off") is not False
        self.tv_off_problem = ""
        self.tv = tv.Watcher()      # what the TV shows
        self.tv.follow = settings.get("follow_tv") is not False
        self.tv_quiet_until = 0
        self.health = health.Monitor()
        self.show_health = False
        self.finder = None          # looks for a new controller when there's none
        self.find_at = self.find_seen = 0
        self.another_at = time.monotonic() + LOOK_EVERY
        self.find_before = set()    # the controllers that were there when it began
        self.motion = None          # the stroke test, while it's open
        self.viewing = None         # whose buttons Controller setup shows
        self.view_custom = False
        self.power_problem = ""
        self.button = button.Button(self.button_held)
        self.pressed_at = time.monotonic()
        self.someone_here = False   # has a button been pressed since the start?
        after = settings.get("sleep_after")
        self.sleep_after = after if after in SLEEP_TIMES else 15
        level = settings.get("music")
        self.music = level if level in music.LEVELS else "Quiet"
        self.asleep = None      # since when
        self.menu_since = None  # MENU is down on the games screen
        self.nap = None         # the black screen in front of a game
        self.disconnect = False # controllers, once their buttons are up
        self.sleep_update = None
        self.sleep_update_at = 0
        self.settled_at = 0     # until then, controllers showing up doesn't mean someone's there
        self.active_at = self.frame_at = time.monotonic()
        self.sound_looking = None
        self.expect_sound()
        threading.Thread(target=self.wait_for_bluetooth, daemon=True).start()
        library.recover()
        self.reload_games()
        self.open_screen()
        if os.environ.pop("ARCADE_ASLEEP", ""):     # updated in its sleep
            self.fall_asleep()
            self.asleep -= 60       # without the text
            self.settled_at = time.monotonic() + 5
            self.look_at = 0        # for new games, once it's awake

    # --- setup -------------------------------------------------------------

    @staticmethod
    def settings_file():
        return data_dir() / "settings.json"

    def open_screen(self):
        # A window that pops up mustn't send this one, or a game, to the background.
        os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
        pygame.display.init()
        pygame.font.init()
        pygame.joystick.init()
        flags = pygame.SCALED | (0 if self.windowed else pygame.FULLSCREEN)
        # Smooth when the TV has more pixels. Not for the games: they get sharp ones.
        os.environ["PYGAME_FORCE_SCALE"] = "photo"
        self.screen = pygame.display.set_mode((W * K, H * K), flags)
        del os.environ["PYGAME_FORCE_SCALE"]
        look.forget()
        self.paint = look.Painter(self.screen)
        self.plain = look.background((W * K, H * K))
        self.lights = {}        # backgrounds in the colors of a game
        self.light, self.light_before, self.light_at = None, None, 0
        self.card_shadow = look.shadow(shelves.CARD, 48)
        pygame.display.set_caption("Arcade Box")
        pygame.mouse.set_visible(self.windowed)
        # The desktop doesn't notice controllers, so it could switch the TV off while someone plays.
        pygame.display.set_allow_screensaver(False)
        self.fonts = {size: look.Letters(size) for size in look.SIZES}
        self.controls = Controls(controls_file(), escape_quits=False)
        self.clock = pygame.time.Clock()

    def reload_games(self):
        self.games = library.installed_games()
        self.remote = github.all_cached_games(self.sources())
        self.shelves = shelves.build(self.sources(), self.games)
        self.find_pictures()

    def find_pictures(self):
        """In the background. The cards change as soon as they're found."""
        self.more_pictures = bool(self.finding_pictures and self.finding_pictures.is_alive())
        if self.more_pictures:
            return      # until that's done
        # An update can have another picture, so what's on GitHub counts.
        games = {g.id: g for g in self.games + self.remote}.values()
        missing = [g for g in games if not icons.icon_file(g.id, g.version).exists()]
        if missing:
            self.finding_pictures = threading.Thread(target=icons.find_missing, args=(missing,), daemon=True)
            self.finding_pictures.start()

    @property
    def shelf(self):
        return next((s for s in self.shelves if s.key == self.shelf_key), self.shelves[0] if self.shelves else None)

    def pick(self):
        """Which game on this shelf is chosen. Stays on the same one when the list changes."""
        shelf = self.shelf
        if not shelf or not shelf.entries:
            return 0
        gid, place = self.picks.get(shelf.key, ("", 0))
        return next((i for i, e in enumerate(shelf.entries) if e.id == gid), min(place, len(shelf.entries) - 1))

    def go_to(self, place):
        self.picks[self.shelf.key] = self.shelf.entries[place].id, place

    def sources(self):
        """Everywhere to look for games."""
        return ([self.user] if self.user else []) + self.others

    def save_settings(self):
        write_json(self.settings_file(), {"github_user": self.user, "sources": self.others, "sound": self.saved_sound,
                                          "sleep": self.sleep_on, "sleep_after": self.sleep_after,
                                          "music": self.music, "wake_tv": self.tv_on,
                                          "tv_off": self.tv_off, "follow_tv": self.tv.follow,
                                          "auto_update": self.auto_update})

    def save_sound(self, result):
        """Remember it here, because the Pi can forget after a restart or when the TV was off."""
        self.sound, self.sound_lost = result, False
        now = next((o for o in result[0] if o.chosen), None)
        if now:
            self.saved_sound = {"id": now.id, "name": now.name, "volume": now.volume}
            self.save_settings()

    def restore_sound(self):
        """Quietly go back to the saved sound before a game."""
        saved = self.saved_sound

        def work():
            try:
                if self.saved_sound is saved and sound.restore(saved, False):
                    self.music_again = True     # in case it plays on another output
            except sound.SoundError:
                pass
        if saved:
            threading.Thread(target=work, daemon=True).start()

    def expect_sound(self):
        """The saved output may have gone, or come back, while nobody looked."""
        self.sound_lost, self.sound_lost_at, self.sound_at = True, time.monotonic(), 0
        self.sound_repairs = list(SOUND_REPAIRS)

    def keep_sound(self, playing=False):
        """HDMI sound comes and goes with the TV. Go back to it, with its volume, as soon as it's there."""
        now, saved = time.monotonic(), self.saved_sound
        if not saved or now < self.sound_at or self.sound_looking and self.sound_looking.is_alive():
            return
        self.sound_at = now + (2 if self.sound_lost and now - self.sound_lost_at < 60 else 10)
        repair = bool(self.sound_lost and not playing and self.sound_repairs and
                      now - self.sound_lost_at > self.sound_repairs[0])
        if repair:
            self.sound_repairs.pop(0)

        def look():
            try:
                if not sound.find(saved, sound.outputs()):
                    if not self.sound_lost:
                        self.expect_sound()
                    elif repair and "HDMI" in str(saved.get("name")) and sound.screen_connected():
                        sound.look_again()
                elif self.sound_lost and self.saved_sound is saved and not self.job:
                    self.sound_lost = not sound.restore(saved, True)
                    self.music_again = True
            except sound.SoundError:
                pass
        self.sound_looking = threading.Thread(target=look, daemon=True)
        self.sound_looking.start()

    # --- drawing -----------------------------------------------------------

    def text(self, text, x, y, size=22, color=TEXT, width=None, center=False, side="left"):
        font = self.fonts[size]
        if width and font.size(text)[0] > width:
            while text and font.size(text + "...")[0] > width:
                text = text[:-1]
            text = text.rstrip() + "..."
        return self.paint.text(font, text, x, y + size * 0.34, color, "center" if center else side)

    def split(self, text, width, size):
        """Lines that fit."""
        lines = [""]
        for word in text.split():
            if lines[-1] and self.fonts[size].size(f"{lines[-1]} {word}")[0] > width:
                lines.append("")
            lines[-1] = f"{lines[-1]} {word}".strip()
        return lines

    def wrapped(self, text, x, y, width, size=18, color=DIM, lines=5, center=False):
        for line in self.split(text, width, size)[:lines] if text else []:
            self.text(line, x, y, size, color, width, center)
            y += size
        return y

    def card(self, entry):
        """The game's big picture, from the best file there is."""
        for path in entry.pictures():
            try:
                info = path.stat()
            except OSError:
                continue
            key = (str(path), info.st_mtime, entry.name)
            if info.st_size and key not in self.covers:
                try:
                    self.covers[key] = shelves.make_card(entry.name, pygame.image.load(str(path)), self.fonts[90])
                except (pygame.error, OSError, ValueError):
                    self.covers[key] = None
            if self.covers.get(key):
                return self.covers[key]
        if entry.name not in self.covers:
            self.covers[entry.name] = shelves.make_card(entry.name, None, self.fonts[90])
        return self.covers[entry.name]

    def draw(self):
        self.drawn_at = time.monotonic()
        if self.finding():
            return self.draw_adding(self.finder.text, alone=True)
        page = self.typing is not None or self.viewing or self.show_health or self.motion
        games = not (page or self.in_system)
        if not games:
            self.screen.blit(self.plain, (0, 0))
        if self.typing is not None:
            self.draw_typing()
        elif self.viewing:
            self.draw_mapping()
        elif self.show_health:
            self.draw_health()
        elif self.motion:
            self.draw_strokes()
        elif self.in_system:
            self.draw_system()
        else:
            self.draw_shelf()
        if not page:
            self.draw_corner()
        hints = self.hints()
        if self.dialog:
            self.draw_dialog()
        message, color = self.message
        waited = time.monotonic() - self.job.since if self.job else 0
        if self.job and waited >= 0.25:     # don't flash up for something quick
            self.draw_working(self.job.text, waited)
        elif not self.job:
            if message:
                self.draw_message(message, color)
            self.draw_hints(hints)
        self.said = self.message
        pygame.display.flip()

    def draw_corner(self):
        """The time, and whether there's an update."""
        x = W - 28 - self.text(datetime.now().strftime("%I:%M").lstrip("0"), W - 28, 24, 22, DIM, side="right")
        if self.update_ready:
            width = self.fonts[18].size("Update ready")[0] + 36
            self.paint.rect(ACCENT, (x - width - 14, 20, width, 22), 11)
            self.paint.icon("update", x - width, 31, 14, BG)
            self.text("Update ready", x - width + 12, 25, 18, BG)

    def draw_message(self, message, color):
        icon = "problem" if color == BAD else "done" if color == GOOD else "info"
        small = self.fonts[22].size(message)[0] > W - 120
        lines = self.split(message, W - 130, 18 if small else 22)[:3]
        width = max(self.fonts[18 if small else 22].size(line)[0] for line in lines) + 58
        height = 18 + 16 * len(lines) if small else 32
        box = ((W - width) / 2, H - 38 - height, width, height)
        self.paint.rect(LINE, box, 10)
        self.paint.icon(icon, box[0] + 21, box[1] + height / 2, 17, ACCENT if color == TEXT else color)
        for i, line in enumerate(lines):
            size = 18 if small else 22
            self.text(line, box[0] + 40, box[1] + height / 2 + (i * 2 - len(lines) + 1) * 8 - size * 0.34, size)

    def draw_hints(self, hints):
        """Every button as it looks, with what it does."""
        x, y = 28, H - 18
        for key, what in hints:
            width = max(16, self.fonts[18].size(key)[0] + 10)
            self.paint.rect(DIM, (x, y - 8, width, 16), 8)
            self.text(key, x + width / 2, y - 18 * 0.34, 18, BG, center=True)
            x += width + 6
            x += self.text(what, x, y - 18 * 0.34, 18, DIM) + 18
        return x

    def draw_working(self, text, waited):
        """Bigfoot walks until the work is done."""
        behind = self.job or "game"
        if not self.dimmed or self.dimmed[0] is not behind:
            self.screen.fill((38, 38, 38), special_flags=pygame.BLEND_RGB_MULT)
            self.dimmed = behind, self.screen.copy()
        else:
            self.screen.blit(self.dimmed[1], (0, 0))
        picture = bigfoot.walking(waited)
        big = look.keep(("bigfoot", id(picture)), lambda: pygame.transform.scale(picture, [v * K for v in picture.get_size()]))
        self.paint.blit(big, ((W - picture.get_width()) / 2, 72))
        self.wrapped(text, W // 2, 296, W - 100, 26, TEXT, lines=3, center=True)

    def hints(self):
        """[(button, what it does)]"""
        if self.typing is not None:
            return [("A", "Type"), ("B", "Delete"), ("Esc", "Cancel")]
        if self.dialog:
            return [("A", "Choose"), ("B", "Cancel")]
        if self.show_health:
            return [("B", "Back")]
        if self.motion:
            return [("A", "Start again"), ("B", "Back")]
        if self.viewing:
            _, standard, custom = self.viewed()
            return ([("Stick", "Standard or custom")] if standard else []) + [("A", "Use this" if not self.view_custom else "Use or change" if custom else "Set up buttons"), ("B", "Back")]
        if self.in_system:
            return [("A", "Choose"), ("B", "Back"), ("MENU", "Games")]
        return [("A", "Choose"), ("B", "Find new games"), ("MENU", "System"), ("Hold MENU", "Sleep")]

    def draw_list(self, rows, width):
        """rows: [(label, note, note color, label color)]. Scrolls to keep the choice in view."""
        row, left = self.row, 20
        icons = any(label in ROW_ICONS for label, *_ in rows)
        top = max(0, min(row - ROWS // 2, len(rows) - ROWS))
        for i, (label, note, color, *shade) in enumerate(rows[top:top + ROWS], top):
            y, ink = LIST_TOP + (i - top) * ROW_H, shade[0] if shade else TEXT
            middle, right = y + ROW_H / 2, left + width - 14
            if i == row:
                self.paint.rect(LINE, (left, y + 1, width, ROW_H - 2), 9)
                self.paint.rect(ACCENT, (left, y + 8, 3, ROW_H - 16), 1.5)
            x = left + 16
            if label.startswith("< "):
                label, note = label[2:], ""
                self.paint.icon("back", x + 8, middle, 17, DIM)
                x += 26
            elif icons:
                self.paint.icon(ROW_ICONS.get(label, "info"), x + 8, middle, 18, ACCENT if i == row else DIM)
                x += 30
            if note.endswith(">"):
                note = note[:-1].strip()
                self.paint.icon("more", right - 3, middle, 18, DIM)
                right -= 16
            if note in ("On", "Off"):
                self.paint.switch(note == "On", right, middle)
                right -= 40
            elif note:
                right -= self.text(note, right, middle - 22 * 0.34, 22, ACCENT if color == ACCENT and i == row else DIM,
                                   side="right") + 12
            self.text(label, x, middle - 26 * 0.34, 26, ink, right - x)
        if len(rows) > ROWS:
            tall = ROWS * ROW_H
            self.paint.rect(PANEL, (W - 12, LIST_TOP, 4, tall), 2)
            self.paint.rect(DIM, (W - 12, LIST_TOP + tall * top / len(rows), 4, tall * ROWS / len(rows)), 2)

    def draw_empty(self, title, about):
        self.paint.icon("games", W / 2, 124, 54, LINE)
        self.text(title, W // 2, 168, 34, TEXT, center=True)
        self.text(about, W // 2, 202, 22, DIM, center=True)

    def smaller(self, card, size):
        """The same card, further away. Made once, in a few sizes, because the Pi is slow."""
        step = round((1 - size) / (1 - shelves.SMALL) * 8)
        if not step:
            return card
        key = (id(card), step)      # cards are never thrown away, so an id stays theirs
        if key not in self.covers:
            size = 1 - (1 - shelves.SMALL) * step / 8
            small = pygame.transform.smoothscale(card, (int(card.get_width() * size), int(card.get_height() * size)))
            shade = 255 - 12 * step
            small.fill((shade, shade, shade, 255), special_flags=pygame.BLEND_RGBA_MULT)
            self.covers[key] = small
        return self.covers[key]

    def draw_light(self, entry):
        """The background takes on the colors of the chosen game, once it's in the middle."""
        now, card = time.monotonic(), self.card(entry) if entry else None
        key = id(card) if card else None
        if key != self.light and self.slide == (self.pick() if entry else self.slide):
            self.light_before, self.light, self.light_at = self.light, key, now
            if card and key not in self.lights:
                while len(self.lights) > 5:     # each takes some memory
                    self.lights.pop(next(k for k in self.lights if k != self.light_before))
                self.lights[key] = look.background((W * K, H * K), card)
        here = self.lights.get(self.light, self.plain)
        before, part = self.lights.get(self.light_before, self.plain), min(1, (now - self.light_at) / 0.35)
        self.screen.blit(here if part == 1 else before, (0, 0))
        if part < 1:
            self.lively_at = now
            here.set_alpha(int(255 * part))
            self.screen.blit(here, (0, 0))
            here.set_alpha(None)

    def draw_shelf(self):
        shelf = self.shelf
        self.draw_light(shelf.entries[self.pick()] if shelf and shelf.entries else None)
        if not shelf:
            return self.draw_empty("Whose games?", "Press A to set your GitHub name.")
        self.text(shelf.title, 28, 22, 34, TEXT, 380)
        if len(self.shelves) > 1:       # up and down go to the others
            here, count = self.shelves.index(shelf), len(self.shelves)
            y = 148 - (count * 12 + 8) / 2
            for i in range(count):
                tall = 16 if i == here else 6
                self.paint.rect(TEXT if i == here else LINE, (W - 16, y, 6, tall), 3)
                y += tall + 6
        if not shelf.entries:
            return self.draw_empty("No games here yet", "Press A to look on GitHub.")
        pick = self.pick()
        self.slide += (pick - self.slide) * 0.35
        if abs(pick - self.slide) < 0.01:
            self.slide = pick
        self.drop = self.drop * 0.55 if abs(self.drop) > 1 else 0
        if self.drop or self.slide != pick:
            self.lively_at = time.monotonic()
        middle, (wide, tall) = 146 + self.drop, (v / K for v in shelves.CARD)
        for i in sorted(range(len(shelf.entries)), key=lambda i: -abs(i - self.slide)):     # the chosen one on top
            x, size = shelves.place(i - self.slide)
            if abs(x) > W // 2 + wide:
                continue
            card = self.card(shelf.entries[i])
            if size < 1:
                card = self.smaller(card, size)
            w, h = (v / K for v in card.get_size())
            at = W / 2 + x - w / 2, middle - h / 2
            if i == pick:
                if size > 0.98:
                    self.paint.blit(self.card_shadow, (at[0] - 24, at[1] - 16))
                self.paint.rect(TEXT, (at[0] - 5, at[1] - 5, w + 10, h + 10), 15, 2)
            self.paint.blit(card, at)
        entry = shelf.entries[pick]
        self.text(entry.name, W // 2, 238, 34, TEXT, W - 60, center=True)
        note, color = self.status(entry)
        icon = {"Ready to play": "play", "Update available": "update", "Not installed yet": "download"}.get(note, "no")
        width = self.fonts[22].size(note)[0]
        self.paint.icon(icon, W / 2 - width / 2 - 3, 272, 16, color)
        self.text(note, W / 2 + 9, 272 - 22 * 0.34, 22, color, center=True)
        self.wrapped(entry.about, W // 2, 289, W - 140, 18, DIM, lines=2, center=True)

    @staticmethod
    def kind(name):
        return PLATFORMS[name].label if name in PLATFORMS else name

    @staticmethod
    def status(entry):
        if not entry.supported:
            return "Not supported yet", DIM
        if entry.newer:
            return "Update available", ACCENT
        return ("Ready to play", GOOD) if entry.installed else ("Not installed yet", ACCENT)

    def system_rows(self):
        """What the System screen lists now: the categories, or what's in one."""
        if self.networks is not None:
            return [("< Back", "Wi-Fi", self.leave_category),
                    *((n.name, self.network_note(n), lambda n=n: self.choose_network(n)) for n in self.networks),
                    ("Look again", "", self.find_networks)]
        if self.category:
            return [("< Back", self.category, self.leave_category), *self.categories()[self.category][1]]
        return [
            *((name, f"{note}  >".strip(), lambda n=name: self.open_category(n))
              for name, (note, _) in self.categories().items()),
            ("This Pi", f"{self.health_note()}  >".strip(), self.open_health),
            ("Exit to desktop", "", self.close),
            ("Shut down", "", self.choose_power),
        ]

    def categories(self):
        """{name: (note, rows)}"""
        found = [o.name for o in self.sound[0] if o.chosen]
        playing = sum(p.connected for p in self.controls.players)
        updates = [self.wifi_row(), ("Update and restart", "Downloaded" if self.update_ready else "", self.update_app),
                   ("Update automatically", "On" if self.auto_update else "Off", self.toggle_auto_update)]
        if self.pi:
            updates.append(("Automatic Pi updates", "On" if self.pi.on else "Off", self.toggle_pi_updates))
            if self.pi.on:
                updates.append(("Restart if an update needs it", "4 AM" if self.pi.restart else "Never",
                                self.toggle_pi_restart))
                updates.append(("Pi updates last ran", self.pi.last or "Not yet", self.about_pi_updates))
        return {
            "Games": (self.user, [
                ("GitHub name", self.user or "not set", self.edit_name),
                *([("Private games", "Signed in", self.ask_sign_out) if account.signed_in() else
                   ("Private games", "Sign in to GitHub", self.sign_in)] if account.CLIENT_ID else []),
                ("Other people's games", str(len(self.others) or "None"), self.choose_sources)]),
            "Controllers": (f"{playing or 'None'} connected", [
                *self.bluetooth_rows(), ("Controller setup", "", self.choose_setup), *self.player_rows(),
                ("Stroke test", "", self.open_strokes),
                *((self.battery_name(b), "Charging" if b.charging else f"Battery: {health.WORDS[b.level].lower()}",
                   self.open_health) for b in self.health.batteries)]),
            "Sound": (found[0] if found else "", self.sound_rows()),
            INTERNET: ("Update ready" if self.update_ready else updates[0][1], updates),
            "Sleep, TV and start": (f"Sleeps after {self.sleep_after} min" if self.sleep_on else "", [
                ("Sleep mode", "On" if self.sleep_on else "Off", self.toggle_sleep),
                ("Go to sleep after", f"{self.sleep_after} minutes", self.change_sleep) if self.sleep_on else
                ("Go to sleep after", "Off", lambda: self.say("Turn on Sleep mode first."), DIM),
                ("Sleep now", "", self.sleep_now),
                *self.tv_rows(),
                ("Start when the Pi turns on", "On" if system.autostart_on() else "Off", self.toggle_autostart)]),
        }

    def open_category(self, name):
        self.category, self.row = name, 1
        self.say("")

    def leave_category(self):
        if self.networks is not None:
            self.networks, self.row = None, 1
            return self.say("")
        if self.category:
            self.row = list(self.categories()).index(self.category)
        self.category = None
        self.say("")

    def toggle_sleep(self):
        self.sleep_on = not self.sleep_on
        self.save_settings()
        self.say(f"The screen goes black after {self.sleep_after} minutes without a button. Any button wakes it."
                 if self.sleep_on else "It stays on until you turn it off.", GOOD)

    def change_sleep(self):
        self.sleep_after = SLEEP_TIMES[(SLEEP_TIMES.index(self.sleep_after) + 1) % len(SLEEP_TIMES)]
        self.save_settings()

    def fall_asleep(self):
        """Black screen, and as little work as possible, until someone presses a button."""
        music.stop()
        self.close_strokes()
        self.stop_finding()
        self.asleep = time.monotonic()
        self.sleep_update_at = self.asleep + UPDATE_ASLEEP_AFTER
        self.say("")
        self.controls.wait_for_release()
        self.disconnect = self.tv.quiet = True

    def sleep_now(self):
        """Somebody chose to, so they see this screen, and the TV can go off as well."""
        self.fall_asleep()
        self.turn_tv_off()

    def turn_tv_off(self):
        if not self.tv_off or not tv.devices() or self.tv.showing is False:
            return

        def work():
            self.tv_off_problem = tv.turn_off()
        self.tv_waking = None       # turn_off() ends that
        self.tv_quiet_until = time.monotonic() + TV_QUIET
        threading.Thread(target=work, daemon=True).start()

    def button_held(self):
        """The power button, for long enough. On the button's own thread, so it also works if this one hangs."""
        self.message = ("Shutting down. Unplug the Pi when its green light stops blinking.", ACCENT)
        try:
            system.power_off()
        except system.PowerError as e:
            self.power_problem = str(e)

    def check_button(self):
        """A short press sleeps or wakes."""
        if self.power_problem:
            self.say(self.power_problem, BAD)
            self.power_problem = ""
        held = self.button.held()
        if held > 0.6 and not self.asleep:
            left = button.HOLD - held
            self.active_at = time.monotonic()
            self.say(f"Keep holding to shut down... {int(left) + 1}" if left > 0 else "Shutting down...", ACCENT)
        elif self.message[0].startswith("Keep holding to shut"):
            self.say("")
        if self.button.pressed():
            if self.asleep:
                self.wake_up()
            elif not self.job:
                self.sleep_now()

    def tv_chose_us(self, since):
        """Has somebody gone to the Pi's input with the TV's remote since then?"""
        at = self.tv.selected_at
        return self.tv.follow and at is not None and at > max(since, self.tv_quiet_until)

    def tv_is_away(self, pressed_at):
        """Is the TV off or on something else, and nobody playing?"""
        self.tv.used(pressed_at)
        away = self.tv.away_at
        return bool(self.tv.follow and self.sleep_on and away is not None
                    and time.monotonic() - max(away, pressed_at) >= TV_AWAY)

    def doze(self, events):
        settling = time.monotonic() < self.settled_at
        if any(e.type in WAKING and not (settling and e.type == pygame.JOYDEVICEADDED) for e in events) \
                or any(self.controls.pressed(b) for b in ACTIONS + EXTRAS):
            return self.wake_up()
        if self.tv_chose_us(self.asleep):
            return self.wake_up(by_tv=True)
        holding = any(self.controls.held(b) for b in ACTIONS + EXTRAS)
        if self.disconnect and (not holding or time.monotonic() - self.asleep > 20):
            # Otherwise their batteries run down. A button connects them again, so not while one is still down.
            self.disconnect = False
            threading.Thread(target=bluetooth.disconnect_controllers, daemon=True).start()
        self.screen.fill((0, 0, 0))
        if time.monotonic() - self.asleep < 6:
            self.text("Sleeping. Press a button to wake up.", W // 2, H // 2 - 10, 22, DIM, center=True)
        pygame.display.flip()
        self.clock.tick(8)

    def wake_up(self, by_tv=False):
        self.asleep, self.someone_here = None, True
        self.active_at = self.pressed_at = time.monotonic()
        self.tv.quiet = False
        self.expect_sound()
        if not by_tv:       # then it's on and shows this already
            self.tv.forget()
            self.wake_tv()
        self.controls.wait_for_release()    # this button was only for waking up
        update, self.sleep_update = self.sleep_update, None
        if update:
            update.awake.set()
            if update.installing.is_set():      # too late to stop, so Bigfoot walks until it's done
                update.done, update.since = self.updated, time.monotonic()
                self.job, self.silent = update, False

    def update_asleep(self):
        """New versions install while nobody is playing."""
        if self.sleep_update:
            try:
                (restart, _), _ = self.sleep_update.results.get_nowait()
            except queue.Empty:
                return
            except TypeError:       # it went wrong, so try again later
                restart = False
            self.sleep_update = None
            if restart:
                self.restart, self.running = True, False
        elif self.auto_update and time.monotonic() >= self.sleep_update_at:
            self.sleep_update_at = time.monotonic() + UPDATE_ASLEEP_EVERY
            self.sleep_update = SleepUpdate()

    def rest(self, events):
        """Go to sleep after a while without anybody."""
        now = time.monotonic()
        # A long time since the last frame means a game was running.
        if self.job or now - self.frame_at > 2 or any(e.type in WAKING for e in events) \
                or self.controls.changed:
            self.active_at = now
        self.frame_at = now
        if self.controls.changed and any(self.controls.held(b) for b in ACTIONS + EXTRAS if b != "menu"):
            self.pressed_at = now
        # Not at the start itself: the Pi may restart at night, for an update or after a power cut.
        if not self.someone_here and (any(e.type in (pygame.KEYDOWN, pygame.JOYBUTTONDOWN) for e in events)
                                      or any(self.controls.held(b) for b in ACTIONS + EXTRAS)):
            self.someone_here = True
            self.wake_tv()
        if self.sleep_on and now - self.active_at >= self.sleep_after * 60 \
                or not self.job and self.tv_is_away(self.pressed_at):
            self.fall_asleep()

    def toggle_auto_update(self):
        self.auto_update = not self.auto_update
        self.save_settings()
        self.say("New versions install while Arcade Box sleeps, and when the Pi starts."
                 if self.auto_update else "Arcade Box only updates when you choose Update and restart.", GOOD)

    def wake_tv(self):
        """Turn the TV on and to the Pi, if it was off or on something else."""
        def work():
            self.tv_problem = tv.wake()
        if self.tv_on and tv.devices() and not (self.tv_waking and self.tv_waking.is_alive()):
            self.tv_waking = threading.Thread(target=work, daemon=True)
            self.tv_waking.start()

    def toggle_tv(self):
        self.tv_on, self.tv_problem = not self.tv_on, ""
        self.save_settings()
        self.say("Waking the Pi also turns the TV on, if HDMI-CEC is on in the TV's settings. "
                 "Press A here again to test it." if self.tv_on else "The TV is left alone.", GOOD)

    def toggle_tv_off(self):
        self.tv_off, self.tv_off_problem = not self.tv_off, ""
        self.save_settings()
        self.say("Holding MENU to sleep, or Sleep now, also turns the TV off." if self.tv_off else
                 "The TV stays on when you put Arcade Box to sleep.", GOOD)

    def toggle_follow(self):
        self.tv.follow = not self.tv.follow
        self.tv.forget()
        self.save_settings()
        self.say("It sleeps a minute after the TV is off or shows something else, and wakes up when you pick "
                 "its input." if self.tv.follow else "It doesn't matter what the TV shows.", GOOD)

    def tv_said(self):
        self.open_dialog("What the TV said, newest first", [
            (f"{at}  {text}", lambda: None) for at, text in self.tv.heard[:5]] + [("Close", lambda: None)])
        self.say("" if self.tv.heard else "Nothing yet. Pick another input on the TV and come back.")

    def tv_rows(self):
        if not tv.devices():
            return [self.tv_row()]
        rows = [self.tv_row(),
                ("Turn the TV off too", "Didn't work" if self.tv_off_problem else "On" if self.tv_off else "Off",
                 self.toggle_tv_off),
                ("Sleep and wake with the TV", "On" if self.tv.follow else "Off", self.toggle_follow)]
        if self.tv.follow:
            rows.append(("What the TV said", "", self.tv_said))
        return rows

    def tv_row(self):
        if not tv.devices():
            return ("Wake the TV too", "Not available", lambda: self.say(tv.wake()), DIM)
        if not self.tv_on:
            return ("Wake the TV too", "Off", self.toggle_tv)

        def choose():
            self.open_dialog("Wake the TV too", [
                ("Test it", self.test_tv), ("Turn this off", self.toggle_tv), ("Cancel", lambda: None)])
            if self.tv_problem:
                self.say(self.tv_problem, BAD)
        return ("Wake the TV too", "Didn't work" if self.tv_problem else "On", choose)

    def test_tv(self):
        def work(progress):
            for left in range(TV_TEST_WAIT, 0, -1):
                progress(f"Turn the TV off with its remote now. The Pi turns it on in {left}...")
                time.sleep(1)
            progress("Waking the TV...")
            return tv.wake()

        def done(problem):
            self.tv_problem = problem
            self.say(problem or "The TV got the message. If it still didn't turn on, look for a setting on the TV "
                     "that lets devices turn it on.", BAD if problem else GOOD)
        self.start_job(work, done)

    # --- Wi-Fi

    def wifi_row(self):
        now = self.wifi
        if not now:
            return "Wi-Fi", "Looking...", self.find_networks
        if now.problem:
            return "Wi-Fi", "Cable" if now.cable else "Not available", lambda: self.say(now.problem), DIM
        if not now.on:
            return "Wi-Fi", "Off", self.turn_on_wifi
        return "Wi-Fi", now.name[:28] or ("Cable" if now.cable else "Not connected"), self.find_networks

    @staticmethod
    def network_note(network):
        return "Connected" if network.now else ("Saved   " if network.saved else "" if network.security else
                                                "No password   ") + network.strength

    def turn_on_wifi(self):
        def work(progress):
            progress("Turning on Wi-Fi...")
            wifi.turn_on()
            time.sleep(4)       # it needs a moment before it sees any networks
        self.start_job(work, lambda _: self.find_networks())

    def find_networks(self):
        def work(progress):
            progress("Looking for Wi-Fi networks...")
            now = wifi.status()
            return now, wifi.networks() if now.on and not now.problem else []

        def done(result):
            self.wifi, found = result
            if self.wifi.problem or not self.wifi.on:
                return self.say(self.wifi.problem or "Wi-Fi is off. Press A to turn it on.", BAD)
            self.networks, self.row = found, 1
            if not found:
                self.say("No networks found. Move the Pi closer to the Wi-Fi box, and look again.", BAD)
        self.start_job(work, done)

    def choose_network(self, network):
        if network.now:
            return self.say(f"The Pi is on {network.name} now.")
        if network.needs_account:
            return self.say("This one wants a user name too. Set it up in the desktop's network menu.", BAD)
        if network.saved:
            return self.open_dialog(network.name, [
                ("Connect", lambda: self.connect_wifi(network)),
                ("Type a new password", lambda: self.type_wifi_password(network)),
                ("Forget this network", lambda: self.forget_network(network)), ("Cancel", lambda: None)])
        if network.security:
            return self.type_wifi_password(network)
        self.open_dialog(f"{network.name}: no password", [
            ("Connect", lambda: self.connect_wifi(network)), ("Cancel", lambda: None)])

    def type_wifi_password(self, network, title="", start=""):
        def use(password):
            if not password:
                return self.say("")
            if len(password) < 8 and "WPA" in network.security:
                return self.type_wifi_password(network, "It has at least 8 letters", password)
            self.connect_wifi(network, password)
        self.ask_password(use, title or f"Password for {network.name}", start)

    def connect_wifi(self, network, password=None):
        def work(progress):
            progress(f"Connecting to {network.name}...")
            try:
                note, wrong = wifi.connect(network, password), False
            except wifi.WrongPassword:
                note, wrong = "", True
            return note, wrong, wifi.status()

        def done(result):
            note, wrong, self.wifi = result
            if wrong:       # what was typed stays, because it's a lot of work to type
                return self.type_wifi_password(network, "Couldn't connect. Is this right?", password or "")
            self.networks, self.row = None, 1
            self.check_at = self.look_at = 0        # there may be news
            self.say(f"Connected to {network.name}. {note}".strip(), BAD if note else GOOD)
        self.start_job(work, done)

    def forget_network(self, network):
        def done(_):
            network.saved = []
            self.say(f"Forgot {network.name}.", GOOD)
        self.start_job(lambda progress: wifi.forget(network), done)

    def choose_power(self):
        def go(restart):
            text = "Restarting the Pi..." if restart else "Turning off. Unplug the Pi when its green light stops blinking."

            def work(progress):
                progress(text)
                system.power_off(restart)
                time.sleep(90)      # Bigfoot walks until the lights go out
            self.start_job(work, lambda _: self.say("The Pi is still on. Something may be holding it up.", BAD))

        self.open_dialog("Turn off the Pi?", [
            ("Shut down", lambda: go(False)), ("Restart", lambda: go(True)), ("Cancel", lambda: None)])

    def bluetooth_rows(self):
        """Greyed out when they can't work. A then says why."""
        problem, paired = self.bluetooth
        add = ("Add a controller", "Bluetooth", self.add_controller)
        remove = ("Remove a controller", "", self.remove_controller)
        if problem:
            add = ("Add a controller", "Not available", lambda: self.say(problem), DIM)
        if problem or not paired:
            why = problem or "There are no paired Bluetooth controllers."
            remove = ("Remove a controller", "Not available" if problem else "None paired",
                      lambda: self.say(why), DIM)
        return [add, remove]

    def sound_rows(self):
        found, problem = self.sound
        tune = ("Menu music", self.music, self.change_music)
        missing = self.missing_sound()
        waiting = missing and missing is self.saved_sound
        if not found and missing and problem:
            return [("Sound comes out of", f"{missing['name']} is missing", self.find_sound, DIM), tune]
        if not found:
            return [tune, ("Sound", "Not available" if problem else "", lambda: self.say(problem or "Looking..."), DIM)]
        now = next((o for o in found if o.chosen), None)
        rows = [("Sound comes out of", (f"{now.name} for now" if waiting else now.name) if now else "Choose", self.choose_sound)]
        if now:
            rows.append(("Volume  (A: louder)", "Muted" if now.muted else f"{now.volume}%", self.change_volume))
        return [*rows, tune]

    def change_music(self):
        levels = list(music.LEVELS)
        self.music = levels[(levels.index(self.music) + 1) % len(levels)]
        music.set_level(self.music)
        self.save_settings()

    def choose_sound(self):
        def pick(output):
            def work(progress):
                progress(f"Playing three notes on: {output.name}")
                sound.choose(output)
                sound.chime()
                return sound.status()

            def done(result):
                self.save_sound(result)
                self.say(f"Did you hear three notes from {output.name}? If not, choose another, or turn that up.", GOOD)
            self.start_job(work, done, silent=True)

        missing = self.missing_sound()
        self.open_dialog("Where should the sound come out?", [
            (o.name + ("  (now)" if o.chosen else ""), lambda o=o: pick(o)) for o in self.sound[0][:5]]
            + ([(f"{missing['name']}: look again", self.find_sound)] if missing else [])
            + [("Cancel", lambda: None)])

    def missing_sound(self):
        """An output to look for: the saved one, or else HDMI if it could be there."""
        saved, found = self.saved_sound, self.sound[0]
        if saved and saved.get("name") and not sound.find(saved, found):
            return saved
        return {"name": "TV (HDMI)"} if self.hdmi_missing else None

    def find_sound(self):
        """Usually it's gone because the TV was off when the Pi looked."""
        wanted = self.missing_sound() or {"name": "TV (HDMI)"}

        def work(progress):
            progress(f"Looking for {wanted['name']}...")
            sound.look_again()
            for _ in range(5):
                if sound.restore(wanted, True):
                    sound.chime()
                    return sound.status(), ""
                time.sleep(1)
            return sound.status(), sound.why_no_hdmi() if "HDMI" in wanted["name"] else f"{wanted['name']} isn't there."

        def done(result):
            found, problem = result
            if problem:
                self.sound = found
                return self.say(problem, BAD)
            self.hdmi_missing = False
            self.save_sound(found)
            self.say(f"Did you hear three notes from {wanted['name']}? It's saved.", GOOD)
        self.start_job(work, done, silent=True)

    def change_volume(self):
        output = next((o for o in self.sound[0] if o.chosen), None)
        if not output:
            return
        percent = output.volume if output.muted and output.volume else sound.next_volume(output.volume)

        def work(progress):
            progress(f"Volume {percent}%")
            sound.set_volume(output, percent)
            sound.chime()
            return sound.status()

        def done(result):
            if self.saved_sound and not sound.find(self.saved_sound, [output]):
                self.sound = result     # just for now, so the saved one stays saved
            else:
                self.save_sound(result)
        self.start_job(work, done, silent=True)

    def player_rows(self):
        """Who is player 1, once there are two controllers."""
        one, two = self.controls.players[:2]
        if not two.connected or not one.connected:
            return []
        return [("Player 1  (A: swap)", one.stick.get_name()[:32], self.swap_players)]

    def swap_players(self):
        sticks = [p.stick for p in self.controls.players if p.connected]
        other = next((s for s in sticks[1:] if s.get_guid() != sticks[0].get_guid()), None)
        if other is None:
            return self.say("These two look the same to Arcade Box. Swap by trading controllers.")
        mappings = load_mappings(controls_file())
        mappings["player1"] = other.get_guid()
        write_json(controls_file(), mappings)
        self.controls = Controls(controls_file(), escape_quits=False)
        one, two = self.controls.players[:2]
        self.say(f"Player 1: {one.stick.get_name()}.  Player 2: {two.stick.get_name()}.", GOOD)

    def draw_system(self):
        self.text("Wi-Fi networks" if self.networks is not None else self.category or "System", 28, 22, 34)
        self.draw_list([(label, note, *(shade * 2 or (ACCENT, TEXT)))
                        for label, note, _, *shade in self.system_rows()], 600)

    # --- how the Pi is doing -----------------------------------------------

    def health_note(self):
        degrees = self.health.latest("temperature")
        weak = health.power()
        return weak[0] if weak and weak[1] else f"{degrees:.0f}\u00b0C" if degrees is not None else ""

    def open_health(self):
        self.say("")
        self.health.look()
        self.show_health = True

    def battery_name(self, battery):
        """With the player, if it can only be one."""
        def product(stick):
            guid = stick.get_guid()
            return guid[18:20] + guid[16:18]        # it's stored back to front
        same = [i for i, p in enumerate(self.controls.players) if p.connected and product(p.stick) == battery.product]
        return battery.name + (f" (player {same[0] + 1})" if len(same) == 1 else "")

    def open_strokes(self):
        self.say("")
        self.motion, self.last_strokes = Motion(), {}

    def close_strokes(self):
        """The sensors are only read while somebody looks: a swing never wakes Arcade Box."""
        if self.motion:
            self.motion.close()
            self.motion = None

    def handle_strokes(self, again, leave):
        if leave:
            return self.close_strokes()
        self.motion.update()
        for arm in self.motion.arms:
            if again:
                arm.count = 0
                arm.center()
                self.last_strokes.clear()
            if arm.strokes:
                self.last_strokes[arm.side] = arm.strokes[-1]
                self.active_at = self.pressed_at = time.monotonic()     # that's playing too

    def draw_strokes(self):
        self.text("Stroke test", 28, 22, 34)
        self.text("Wrist straps on, and room around you!", 28, 54, 18, DIM)
        for i, side in enumerate(("left", "right")):
            x, arm = 28 + i * 298, self.motion.left if side == "left" else self.motion.right
            self.paint.rect(PANEL, (x, 80, 286, 206), 12)
            if arm and arm.swinging:
                self.paint.rect(ACCENT, (x, 80, 286, 206), 12, 2)
            self.text(f"{side.capitalize()} arm", x + 143, 92, 22, TEXT if arm else DIM, center=True)
            if not arm:
                connected = any(side_of(s) == side for s in self.controls.sticks)
                self.wrapped("This user of the Pi may not read its motion sensor." if self.motion.refused else
                             "It's connected, but the Pi doesn't show its motion sensor." if connected else
                             f"Press a button on the {side} Joy-Con to connect it.", x + 143, 160, 220, 22, center=True)
                continue
            self.text(str(arm.count), x + 143, 136, 90, ACCENT if arm.swinging else TEXT, center=True)
            # How fast it turns now, with a mark where a stroke begins
            self.paint.rect(LINE, (x + 20, 218, 246, 10), 5)
            part = min(1, arm.speed / FASTEST)
            if part > 0.04:
                self.paint.rect(GOOD if arm.speed > Counter.START else DIM, (x + 20, 218, 246 * part, 10), 5)
            self.paint.rect(TEXT, (x + 20 + 246 * Counter.START / FASTEST, 214, 2, 18))
            last = self.last_strokes.get(side)
            self.text(f"{last.degrees:.0f}\u00b0 in {last.seconds:.1f} seconds" if last else "Swing it like you're swimming",
                      x + 143, 238, 22, center=True)
            seconds = max(1, time.monotonic() - arm.since)
            lean, lift = arm.tilt
            self.text(f"Lean {round(lean):+d}\u00b0   Lift {round(lift):+d}\u00b0   {arm.samples / seconds:.0f} readings/s", x + 143, 262, 18, DIM, center=True)

    def draw_health(self):
        self.text("This Pi", 28, 22, 34)
        free, weak = health.storage(), health.power()
        x = 28
        for fact, color in ((f"On for {health.time_on()}" if health.time_on() else "", TEXT),
                            (f"{free:.0f} GB free for games" if free is not None else "", TEXT),
                            ("" if weak is None else weak[0] or "Power supply is good", BAD if weak and weak[1] else TEXT)):
            if fact:
                x += self.text(fact, x, 54, 18, DIM if color == TEXT else color) + 22

        ram, now = health.memory(), time.monotonic()
        degrees = self.health.latest("temperature")
        how = "" if degrees is None else "too hot" if degrees >= health.HOT else "warm" if degrees >= health.WARM else "fine"
        for i, (title, what, low, high, unit, more, limit) in enumerate((
                ("Temperature", "temperature", 30, 90, "\u00b0C", how, health.HOT),
                ("Processor use", "busy", 0, 100, "%", "", None),
                ("Free memory", "free", 0, 100, "%", f"{ram[0]:.0f} of {ram[1]:.0f} MB" if ram else "", None))):
            x, width = 32 + i * 202, 172
            value = self.health.latest(what)
            self.paint.rect(PANEL, (x - 8, 80, width + 16, 146), 12)
            self.text(title, x, 88, 18, DIM)
            shown = f"{value:.0f}{unit}" if value is not None else "Not known"
            self.text(shown, x, 104, 26, TEXT)
            self.text(more, x + self.fonts[26].size(shown)[0] + 8, 110, 18, BAD if more == "too hot" else DIM)
            points = [(s.at, getattr(s, what)) for s in self.health.samples if now - s.at < health.KEEP]
            self.paint.blit(health.plot((width - 26, 70), points, low, high, now, limit), (x, 132))
            self.text(str(high), x + width - 22, 128, 18, DIM)
            self.text(str(low), x + width - 22, 194, 18, DIM)
            self.text("30 min ago", x, 208, 18, DIM)
            self.text("now", x + width - 50, 208, 18, DIM)

        self.text("Controller batteries", 28, 238, 18, DIM)
        if not self.health.batteries:
            self.text("No connected controller says how full it is.", 28, 258, 22, TEXT)
        for i, battery in enumerate(self.health.batteries[:4]):
            x, y = 28 + i % 2 * 300, 258 + i // 2 * 28
            color = BAD if battery.level < 2 else GOOD
            self.paint.rect(DIM, (x, y, 40, 18), 5, 1.5)
            self.paint.rect(DIM, (x + 41, y + 5, 2.5, 8), 1)
            for n in range(battery.level):
                self.paint.rect(color, (x + 4 + n * 8, y + 4, 7, 10), 1.5)
            word = "Charging" if battery.charging else health.WORDS[battery.level]
            self.text(f"{self.battery_name(battery)}: {word}", x + 52, y + 1, 22, TEXT, 250)

    def draw_dialog(self):
        title, options = self.dialog
        self.screen.fill((95, 95, 95), special_flags=pygame.BLEND_RGB_MULT)
        height = 58 + len(options) * 33
        x, y = 140, (H - height) / 2 - 6
        self.paint.rect(PANEL, (x, y, 360, height), 16)
        self.text(title, W // 2, y + 17, 26, TEXT, 330, center=True)
        for i, (label, _) in enumerate(options):
            top, chosen = y + 44 + i * 33, i == self.dialog_row
            if chosen:
                self.paint.rect(ACCENT, (x + 14, top, 332, 30), 9)
            self.text(label, W // 2, top + 15 - 22 * 0.34, 22, BG if chosen else TEXT, 316, center=True)

    def draw_typing(self):
        self.text(self.typing_title or "Your Pi's password" if self.use_password else "Their name, or name/repository" if self.adding
                  else "GitHub name", W // 2, 24, 34, TEXT, W - 40, center=True)
        self.paint.rect(PANEL, (120, 58, 396, 36), 10)
        self.paint.rect(ACCENT, (120, 58, 396, 36), 10, 1)
        shown = "\u2022" * min(len(self.typing), 30) if self.use_password and not self.typing_title else self.typing
        while self.fonts[26].size(shown)[0] > 366:      # the end is what's being typed
            shown = shown[1:]
        x = 132 + self.text(shown, 132, 76 - 26 * 0.34, 26)
        self.paint.rect(ACCENT, (x + 2, 67, 1.5, 18))
        for r, keys in enumerate(self.keys()):
            for c, char in enumerate(keys):
                x, y, w = 120 + c * 40, 104 + r * 36, 396 if len(keys) == 1 else 36
                on = self.cursor == [r, c]
                self.paint.rect(ACCENT if on else PANEL, (x, y, w, 32), 8)
                self.text("space" if char == " " else char, x + w / 2, y + 16 - 26 * 0.34, 18 if char == " " else 26,
                          BG if on else TEXT, center=True)

    # --- actions -----------------------------------------------------------

    def play_music(self):
        """Keeps the menu music going, unless there's a reason not to."""
        if self.music_again:
            self.music_again, self.music_at = False, 0
            music.stop()
        if time.monotonic() >= self.music_at and not (self.job and self.silent):
            music.play(self.music)

    def say(self, text, color=TEXT):
        self.message = (text, color)

    def start_job(self, work, done, silent=False):
        """silent: no music meanwhile, because the job plays something itself"""
        self.message = ("", TEXT)
        self.silent = silent
        if silent:
            music.stop()
        self.job = Job(work, done)

    def refresh(self):
        sources = self.sources()
        if not sources:
            return self.say("Set your GitHub name in System > Games first.", BAD)
        self.look_at = time.monotonic() + CHECK_GAMES_EVERY

        def done(problem):
            self.reload_games()
            if problem:
                return self.say(problem, BAD)
            self.say(f"Found {len(self.remote)} game{'' if len(self.remote) == 1 else 's'}.", GOOD)
        self.start_job(lambda progress: github.find_all_games(sources, progress), done)

    def choose_sources(self):
        """Whose games to list, besides your own."""
        options = [(name, lambda n=name: self.open_dialog(n, [
            ("Keep", self.choose_sources),
            ("Remove from the list", lambda: self.remove_source(n))])) for name in self.others]
        if len(self.others) < MAX_SOURCES:
            options.append(("+ Add a name", self.type_source))
        self.open_dialog("Other people's games", options + [("Done", lambda: None)])

    def sign_in(self):
        """Shows a code to type on GitHub's site, and waits until that's done."""
        self.start_job(lambda progress: account.start(), self.show_code)

    def show_code(self, code):
        stop = threading.Event()
        job = Job(lambda progress: account.wait(code, stop), None)
        picture = pygame.image.load(str(APP_DIR / "arcadebox" / "sign_in.png"))
        picture = pygame.transform.scale(picture, [v * 5 * K for v in picture.get_size()])
        while job.results.empty() and not stop.is_set():
            self.controls.update(pygame.event.get())
            if self.controls.quit:
                self.running = False
            if self.controls.pressed("b") or not self.running:
                stop.set()
            self.screen.blit(self.plain, (0, 0))
            self.text("See your private games", 40, 28, 34)
            self.paint.rect((255, 255, 255), (36, 80, picture.get_width() / K + 8, picture.get_height() / K + 8), 12)
            self.paint.blit(picture, (40, 84))
            for i, (text, size, color) in enumerate((
                    ("1. Scan this with a phone, or go to", 22, TEXT), (account.DEVICE_PAGE, 26, ACCENT),
                    ("2. Sign in there and type this code:", 22, TEXT))):
                self.text(text, 256, 90 + i * 32, size, color)
            self.text(code.text, 256, 190, 90 if self.fonts[90].size(code.text)[0] < W - 270 else 34, ACCENT)
            self.text("Arcade Box can only read what you choose, never change it.", 256, 262, 18, DIM)
            self.draw_hints([("B", "Stop")])
            pygame.display.flip()
            self.clock.tick(30)
        self.controls.wait_for_release()
        self.active_at = time.monotonic()
        if stop.is_set():
            return self.say("")
        _, error = job.results.get()
        if error:
            return self.say(error, BAD)
        if self.user:
            return self.refresh()
        self.say("You're signed in. Now set your GitHub name.", GOOD)

    def ask_sign_out(self):
        def leave():
            account.sign_out()
            self.say("Signed out. Private games you installed stay, but don't get updates.", GOOD)
        self.open_dialog("Private games", [("Stay signed in", lambda: None), ("Sign out", leave)])

    def remove_source(self, name):
        self.others.remove(name)
        self.save_settings()
        self.reload_games()
        self.say(f"{name} is off the list. Games you installed stay.", GOOD)

    def type_source(self):
        self.say("A GitHub name lists all their games. name/repository lists just one.")
        self.typing, self.cursor, self.adding = "", [0, 0], True

    def add_source(self, name):
        def add():
            def done(problem):
                games = github.cached_games(name)
                if problem and not games:
                    return self.say(problem, BAD)
                self.others.append(name)
                self.save_settings()
                self.reload_games()
                self.say(problem or f"{name}: {len(games)} game{'' if len(games) == 1 else 's'} found."
                         f"{' Press Up or Down on the games screen to get there.' if games else ''}", BAD if problem else GOOD)

            def look(progress):
                try:
                    github.find_games(name, progress, everything=False)
                except github.GitHubError as e:
                    return str(e)       # there may still be some games
                return ""
            self.start_job(look, done)

        # Games are programs, so this is the moment to think about it.
        self.open_dialog(f"Do you trust {name.split('/')[0]}?", [
            ("No", lambda: None),
            ("Yes, their games may run on this Pi", add)])

    def install(self, game):
        def done(_):
            self.reload_games()
            self.say(f"{game.name} is ready to play.", GOOD)
        self.start_job(lambda progress: github.download_and_install(game, progress), done)

    def play(self, game):
        """Start a game. After an update, some have to be converted again first."""
        platform = PLATFORMS.get(game.manifest.type)
        if not platform or platform.ready(game.folder):
            return self.start_game(game)

        def convert(progress):
            progress(f"Getting {game.manifest.name} ready...")
            try:
                platform.build(game.folder, game.manifest)
            except ValueError as e:
                return str(e)
            return ""

        def done(problem):
            if problem:
                return self.say(f"{game.manifest.name} can't start: {problem}", BAD)
            self.start_game(game)
        self.start_job(convert, done)

    def start_game(self, game):
        started = time.monotonic()
        self.stop_finding()         # nothing may make the controllers lag now
        self.dimmed = None
        self.screen.blit(self.plain, (0, 0))
        music.stop()
        self.restore_sound()        # the TV may have been off for a while

        def starting():
            """Keep the window up, so the desktop doesn't show while the game starts."""
            if pygame.display.get_init():
                pygame.event.get()
                self.draw_working(f"Starting {game.manifest.name}...", time.monotonic() - started)
                pygame.display.flip()

        self.say("")
        menu_drawn = False

        def playing(seconds, running):
            """The window stays open behind the game, so the desktop doesn't show when that ends."""
            nonlocal menu_drawn
            self.sleep_in_game(running)
            self.keep_sound(playing=True)
            if pygame.display.get_init():
                pygame.event.get()          # or the desktop thinks Arcade Box hangs
                if seconds > 2 and not menu_drawn:
                    menu_drawn = True       # what's there at once when the game ends
                    self.draw()

        starting()
        if pygame.display.get_driver() in ("KMSDRM", "kmsdrm", "fbcon", "directfb"):
            pygame.display.quit()       # Without a desktop, only one program can have the screen.
        try:
            error = play(game.id, game.folder, game.manifest, starting, playing)
        finally:
            if self.nap:
                self.nap.kill()
                self.nap.wait()
                self.nap = None
            if not pygame.display.get_init():
                self.open_screen()
            else:       # controllers may have come or gone, and buttons may still be down
                pygame.event.get()
                self.controls = Controls(controls_file(), escape_quits=False)
            self.pressed_at = time.monotonic()
            self.controls.wait_for_release()    # MENU may still be down from leaving the game
        if error:
            self.say(f"{game.manifest.name} stopped: {error}", BAD)
        self.draw()

    def sleep_in_game(self, running):
        """After a while without buttons, freeze the game behind a black screen. It goes on where it was."""
        pressed = self.button.pressed()
        if self.nap:
            by_tv = self.tv_chose_us(self.nap_at)
            if by_tv or pressed or self.nap.poll() is not None:
                self.nap.kill()
                self.nap.wait()
                self.nap, self.tv.quiet = None, False
                running.thaw()
                if not by_tv:
                    self.tv.forget()
                    self.wake_tv()
                self.expect_sound()
            return
        idle = running.idle()       # 0 if the game doesn't tell, and then it's never put to sleep
        if pygame.display.get_init() and (pressed or self.sleep_on and (
                idle >= self.sleep_after * 60 or idle and self.tv_is_away(time.monotonic() - idle))):
            try:
                self.nap = subprocess.Popen([sys.executable, "-m", "arcadebox.blackout"], cwd=APP_DIR, env={
                    **os.environ, "SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS": "1"})
            except OSError:
                return
            running.freeze()
            self.nap_at, self.tv.quiet = time.monotonic(), True
            if pressed:
                self.turn_tv_off()
            threading.Thread(target=bluetooth.disconnect_controllers, daemon=True).start()

    def open_dialog(self, title, options):
        self.dialog, self.dialog_row = (title, options), 0

    def game_options(self, entry):
        """What can be done with the chosen game."""
        game, options = entry.installed, []
        if not entry.supported:
            return self.say(f"{self.kind(entry.type)} games aren't supported yet.", BAD)
        if game:
            options.append(("Play", lambda: self.play(game)))
        if entry.newer:
            options.append(("Update", lambda: self.install(entry.remote)))
        if game:
            options.append(("Uninstall", lambda: self.ask_remove(game)))
        else:
            options.append(("Install", lambda: self.install(entry.remote)))
        self.say("")
        self.open_dialog(entry.name, options + [("Cancel", lambda: None)])

    def ask_remove(self, game):
        self.open_dialog(f"Uninstall {game.manifest.name}?", [
            ("Cancel", lambda: None), ("Uninstall (keeps high scores)", lambda: self.remove(game))])

    def remove(self, game):
        library.remove(game.id)
        self.reload_games()
        self.say(f"{game.manifest.name} is uninstalled. Its high scores are kept.")

    def edit_name(self):
        self.typing, self.cursor = self.user, [0, 0]

    def ask_password(self, use, title="", start=""):
        """title: for a password that may show on the screen"""
        self.say("")
        self.typing, self.cursor, self.page, self.use_password = start, [0, 0], 0, use
        self.typing_title = title

    def stop_typing(self):
        self.typing = self.use_password = None
        self.adding = False
        self.controls.wait_for_release()

    def keys(self):
        """The on-screen keyboard, as rows of keys."""
        if not self.use_password:
            letters = LETTERS[:2] + ["uvwxyz-_./"] + LETTERS[3:] if self.adding else LETTERS
            return [list(row) for row in letters] + [["Done"]]
        following = ("Capitals", "Symbols", "Small letters")[self.page]
        return [list(row) for row in PAGES[self.page]] + [[following], ["Cancel" if self.typing_title and not self.typing else "Done"]]

    def finish_typing(self):
        if self.use_password:
            use, password = self.use_password, self.typing
            self.stop_typing()
            return use(password)
        if self.adding:
            name = github.clean_source(self.typing)
            if name and not github.valid_source(name):
                return self.say("Type a GitHub name, or name/repository.", BAD)
            self.stop_typing()
            self.say("")
            if name.lower() in [s.lower() for s in self.sources()]:
                return self.say(f"{name} is already on the list.")
            return self.add_source(name) if name else None
        name = self.typing.strip()
        if name and not github.valid_user(name):
            return self.say("GitHub names only use letters, numbers and dashes.", BAD)
        self.stop_typing()
        if name != self.user:
            self.user = name
            self.save_settings()
            self.reload_games()
        self.say("")

    def toggle_autostart(self):
        try:
            system.set_autostart(not system.autostart_on())
        except OSError as e:
            self.say(f"Couldn't change that: {e.strerror}", BAD)

    def toggle_pi_updates(self):
        self.change_pi_updates(not self.pi.on, self.pi.restart)

    def toggle_pi_restart(self):
        self.change_pi_updates(True, not self.pi.restart)

    def about_pi_updates(self):
        self.say("They run about once a day, even when Arcade Box is closed.")

    def change_pi_updates(self, on, restart):
        def done(result):
            worked, text = result
            self.pi = system.pi_updates()
            self.say(text, GOOD if worked else BAD)

        def change(password=None):
            def work(progress):
                progress("Setting up Pi updates. This can take a few minutes..." if on else "Changing Pi updates...")
                return system.set_pi_updates(on, restart, password)
            self.start_job(work, done)

        def checked(needed):
            self.ask_password(change) if needed else change()
        self.start_job(lambda progress: system.needs_password(), checked)

    def update_app(self):
        self.start_job(system.update_app, self.updated)

    def updated(self, result):
        restart, text = result
        if restart:
            self.restart, self.running = True, False
        self.say(text)

    def check_for_update(self):
        """Look for a new version now and then, without holding anything up."""
        if time.monotonic() < self.check_at:
            return
        self.check_at = time.monotonic() + CHECK_EVERY

        def look():
            self.update_ready = system.update_ready()
        threading.Thread(target=look, daemon=True).start()

    @staticmethod
    def wait_for_bluetooth():
        """Just after the Pi starts, Bluetooth may not be there yet."""
        for _ in range(20):
            if bluetooth.let_controllers_back():
                return
            time.sleep(3)

    def check_bluetooth(self):
        """Keep System up to date with what Bluetooth can do."""
        if not self.in_system or time.monotonic() < self.bluetooth_at:
            return
        self.bluetooth_at = time.monotonic() + 3

        def look():
            self.bluetooth = bluetooth.status()
            if time.monotonic() >= self.wifi_at and not self.job:
                self.wifi_at = time.monotonic() + 15
                found = wifi.status()
                if not self.job:
                    self.wifi = found
            if not self.job:        # or it could undo what was just chosen
                self.sound = sound.status()
                self.hdmi_missing = sound.hdmi_missing(self.sound[0])
        threading.Thread(target=look, daemon=True).start()

    def check_for_games(self):
        """The same for the games. Says nothing, so being offline is no bother."""
        if self.more_pictures and not self.finding_pictures.is_alive():
            self.find_pictures()
        if self.looking:
            if self.looking.results.empty():
                return
            self.looking = None
            self.reload_games()
        elif self.sources() and time.monotonic() >= self.look_at:
            self.look_at = time.monotonic() + CHECK_GAMES_EVERY
            sources = self.sources()
            self.looking = Job(lambda progress: github.find_all_games(sources), None)

    def close(self):
        self.running = False

    # --- controller setup --------------------------------------------------

    def add_controller(self):
        """Pair a Bluetooth controller that has never been here before."""
        before = {s.get_instance_id() for s in self.controls.sticks}
        stop = threading.Event()
        job = Job(lambda progress: bluetooth.add_controller(progress, stop), None)
        while job.results.empty():
            events = pygame.event.get()
            self.controls.update(events)
            if self.controls.quit:
                self.running = False
            if self.controls.pressed("b") or not self.running:
                stop.set()
                job.text = "Stopping..."
            self.draw_adding("Stopping..." if stop.is_set() else job.text)
            self.clock.tick(30)
        name, error = job.results.get()
        self.controller_added(name, error, before)

    def controller_added(self, name, error="", before=()):
        """Get a controller that was just paired ready to play. before: the ones that were there already."""
        # The Pi's own Bluetooth menu announces every pairing in a box that only
        # a mouse or keyboard can close. A new window goes in front of it.
        if self.running:
            pygame.display.quit()
            self.open_screen()
        self.controls.wait_for_release()
        if error or not name:
            return self.say(error or "Stopped looking for a controller.", BAD if error else TEXT)
        # The Pi needs a moment before a connected controller can be used.
        until = time.monotonic() + 8
        while self.running and time.monotonic() < until:
            self.controls.update(pygame.event.get())
            if self.controls.quit:
                self.running = False
            new = [s for s in self.controls.sticks if s.get_instance_id() not in before]
            if new and self.controls.knows(new[0]):
                return self.say(f"{name} is connected and ready to play.", GOOD)
            if new:
                return self.setup_controller(new[0])
            self.draw_adding(f"{name} is connected. Getting it ready...")
            self.clock.tick(30)
        self.say(f"{name} is connected. Press a button on it to set it up.", GOOD)

    def finding(self):
        """Is it showing how to add a controller, because there is none?"""
        return bool(self.finder and not self.finder.quick and self.finder.useful and not self.finder.stop.is_set() and not self.job)

    def stop_finding(self):
        if self.finder:
            self.finder.stop.set()

    def find_controller(self, events):
        """Without any controller nobody can choose Add a controller, so look for one after a while."""
        now = time.monotonic()
        if now - self.find_seen > 2:        # it slept, or a game was running
            self.find_at = now + FIND_AFTER
        self.find_seen = now
        finder = self.finder
        if finder and finder.found:
            self.finder = None
            return self.controller_added(finder.found, before=self.find_before)
        if self.look_for_another(now) or finder and finder.quick:
            return
        if self.controls.sticks:
            self.find_at = now + FIND_AFTER
        elif any(e.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN) for e in events):
            self.find_at = now + FIND_AFTER_KEY
        if now < self.find_at and not (finder and finder.connecting):
            self.stop_finding()
        if finder and finder.stop.is_set():
            if not finder.thread.is_alive():
                self.finder = None
        elif not finder and now >= self.find_at and not self.job:
            self.find_before = set()
            self.finder = bluetooth.Finder()

    def look_for_another(self, now):
        """A short look now and then, so another controller only has to go into pairing mode. Returns whether it began."""
        finder = self.finder
        if self.controls.changed or self.job or self.dialog or self.motion or self.viewing or self.typing is not None:
            self.another_at = max(self.another_at, now + LOOK_AFTER)
            if finder and finder.quick and not finder.connecting:
                finder.stop.set()
        if finder and finder.quick:
            if finder.connecting and self.message[0] != finder.text:
                self.say(finder.text)
            if not finder.thread.is_alive() and not finder.found:
                self.finder, self.another_at = None, now + LOOK_EVERY
                if finder.tried:
                    self.say(finder.text, BAD)
        elif not finder and 0 < len(self.controls.sticks) < len(self.controls.players) and now >= self.another_at:
            self.find_before = {s.get_instance_id() for s in self.controls.sticks}
            self.finder = bluetooth.Finder(quick=True)
            return True
        return False

    def remove_controller(self):
        def choose(found):
            if not found:
                return self.say("There are no paired Bluetooth controllers.")
            more = found[5:]        # as many as fit
            self.open_dialog("Remove which controller?", [
                (name + ("  (connected)" if connected else ""), lambda p=path, n=name: sure(p, n))
                for path, name, connected in found[:5]] + [("Cancel", lambda: None)])
            if more:
                self.say(f"And {len(more)} more. Remove some to see them.")

        def sure(path, name):
            self.open_dialog(f"Remove {name}?", [
                ("Cancel", lambda: None),
                ("Remove", lambda: self.start_job(
                    lambda progress: bluetooth.remove_controller(path),
                    lambda _: self.say(f"{name} is removed. Add it again any time.", GOOD)))])

        self.start_job(lambda progress: bluetooth.paired_controllers(), choose)

    def draw_adding(self, status, alone=False):
        self.screen.blit(self.plain, (0, 0))
        self.text("Add a controller", 28, 22, 34)
        self.paint.rect(PANEL, (28, 66, W - 56, 138), 12)
        for i, (what, how) in enumerate((
                ("Joy-Con", "Hold the tiny round button between SL and SR"),
                ("Switch Pro", "Hold the small round button on top"),
                ("PlayStation", "Hold SHARE (or CREATE) and the PS button"),
                ("Xbox, 8BitDo", "Hold the pairing button"))):
            self.text(what, 48, 84 + i * 30, 22, TEXT)
            self.text(how, 176, 84 + i * 30, 22, DIM, 420)
        self.text("Keep holding until its lights run back and forth or blink fast.", W // 2, 218, 22, TEXT, center=True)
        self.text(status, W // 2, 258, 26, ACCENT, 600, center=True)
        if alone:
            self.text("Used one here before? Just press a button on it.", W // 2, 298, 22, DIM, center=True)
        else:
            self.draw_hints([("B", "Stop")])
        pygame.display.flip()

    def choose_setup(self):
        """Show what the buttons of the controller that chose this do."""
        sticks = self.controls.sticks
        stick = next((s for s in sticks if "a" in self.controls._stick_held(s)), sticks[0] if sticks else None)
        if not stick:
            return self.setup_controller()      # says what to do
        self.say("")
        self.look_at_mapping(stick)

    def look_at_mapping(self, stick):
        self.viewing = stick.get_guid()
        self.view_custom = self.viewing in self.controls.mappings or not built_in(stick)

    def viewed(self):
        """(controller, its own standard buttons, the custom ones), as far as they are there."""
        stick = next((s for s in self.controls.sticks if s.get_guid() == self.viewing), None)
        if not stick:
            return None, None, None
        mappings = self.controls.mappings
        return stick, built_in(stick), mappings.get(self.viewing) or mappings.get("saved", {}).get(self.viewing)

    def use_mapping(self, custom):
        """Change between standard and custom. The custom buttons are kept."""
        mappings = load_mappings(controls_file())
        saved = mappings.setdefault("saved", {})
        if custom and self.viewing in saved:
            mappings[self.viewing] = saved.pop(self.viewing)
        elif not custom and self.viewing in mappings:
            saved[self.viewing] = mappings.pop(self.viewing)
        write_json(controls_file(), mappings)
        self.viewing = None
        self.end_setup([], f"The {'custom' if custom else 'standard'} buttons are in use.", GOOD)
        self.controls.wait_for_release()

    def handle_mapping(self, x, y, a, b):
        stick, standard, custom = self.viewed()
        if not stick or b or self.controls.pressed("menu"):
            self.viewing = None
            return self.say("" if stick else "That controller is gone.")
        kinds = list(dict.fromkeys(s.get_guid() for s in self.controls.sticks))
        if y and len(kinds) > 1:
            guid = kinds[(kinds.index(self.viewing) + y) % len(kinds)]
            return self.look_at_mapping(next(s for s in self.controls.sticks if s.get_guid() == guid))
        if x and standard:
            self.view_custom = not self.view_custom
        elif a and not self.view_custom:
            self.use_mapping(False)
        elif a and custom:
            self.open_dialog("Custom buttons", [
                ("Use these", lambda: self.use_mapping(True)),
                ("Choose every button again", self.setup_viewed), ("Cancel", lambda: None)])
        elif a:
            self.setup_viewed()

    def setup_viewed(self):
        """Afterwards the picture shows how it turned out."""
        self.setup_controller(self.viewed()[0])
        self.view_custom = True

    def draw_mapping(self):
        stick, standard, custom = self.viewed()
        self.text("Controller setup", 28, 22, 34)
        if not stick:
            return
        self.text(stick.get_name(), W - 28, 30, 18, DIM, 300, side="right")
        in_use = self.viewing in self.controls.mappings
        tabs = [("Standard", False), ("Custom", True)] if standard else [("Your buttons", True)]
        for i, (name, is_custom) in enumerate(tabs):
            x = W // 2 + (i * 2 - len(tabs) + 1) * 100
            chosen = is_custom == self.view_custom
            self.paint.rect(ACCENT if chosen else PANEL, (x - 94, 66, 188, 28), 14)
            self.text(name + ("  (in use)" if is_custom == in_use else ""), x, 80 - 22 * 0.34, 22, BG if chosen else DIM, center=True)
        mapping = custom if self.view_custom else standard
        if not mapping:
            self.text("There are no custom buttons yet.", W // 2, 176, 26, TEXT, center=True)
            self.text("Press A to choose what every button does.", W // 2, 206, 22, DIM, center=True)
        elif standard:
            self.paint.blit(joycon.picture(stick, mapping, self.fonts), ((W - joycon.W) // 2, 104))
            self.text("Hold it sideways, with the stick on the left.", W // 2, 299, 18, DIM, center=True)
        else:
            for i, action in enumerate(a for a in ACTIONS + EXTRAS if a in mapping):
                x, y = 130 + i // 6 * 220, 116 + i % 6 * 28
                color = GOOD if input_active(stick, mapping[action]) else TEXT
                self.text(action.upper(), x, y, 22, color)
                self.text(joycon.describe(mapping[action]), x + 72, y, 22, DIM if color == TEXT else GOOD)

    def setup_controller(self, stick=None):
        """Ask for each control in turn, and remember the answers."""
        sticks = [stick] if stick else self.controls.sticks
        if not sticks:
            return self.say("No controller found. Choose Add a controller first.", BAD)
        rest = {s.get_guid(): self.snapshot(s) for s in sticks}
        mapping, chosen = {}, None
        finished = False
        for action in ACTIONS + EXTRAS:
            if finished:
                break
            wait_until = time.monotonic() + 20
            released = False
            while action not in mapping and not finished:
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False
                    if (event.type == pygame.QUIT or event.type == pygame.JOYDEVICEREMOVED
                            or event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                        return self.end_setup(sticks, "Controller setup cancelled.")
                if time.monotonic() > wait_until and action in EXTRAS:
                    finished = True
                    break
                if time.monotonic() > wait_until:
                    return self.end_setup(sticks, "Controller setup timed out.")
                active = [(s, i) for s in ([chosen] if chosen else sticks)
                          for i in self.moved(s, rest[s.get_guid()])]
                if not active:
                    released = True
                elif released:
                    s, source = active[0]
                    if action in EXTRAS and source == mapping["a"]:
                        finished = True
                    elif source not in mapping.values():
                        chosen = s
                        mapping[action] = source
                self.draw_setup(action, chosen or sticks[0], wait_until - time.monotonic())
                self.clock.tick(30)
        mappings = load_mappings(controls_file())
        mappings[chosen.get_guid()] = mapping
        mappings.get("saved", {}).pop(chosen.get_guid(), None)
        write_json(controls_file(), mappings)
        self.end_setup([], "Controller ready!", GOOD)

    def end_setup(self, skipped, text, color=TEXT):
        self.skipped.update(s.get_guid() for s in skipped)
        self.controls = Controls(controls_file(), escape_quits=False)
        self.say(text, color)

    @staticmethod
    def snapshot(stick):
        return [stick.get_axis(i) for i in range(stick.get_numaxes())]

    @staticmethod
    def moved(stick, rest):
        found = [["button", i] for i in range(stick.get_numbuttons()) if stick.get_button(i)]
        for i in range(stick.get_numhats()):
            hat = stick.get_hat(i)
            found += [["hat", i, n, hat[n]] for n in (0, 1) if hat[n]]
        # Some triggers rest at -1, so look for movement, not position.
        for i, start in enumerate(rest):
            value = stick.get_axis(i)
            if abs(value - start) > 0.6 and abs(value) > 0.5:
                found.append(["axis", i, 1 if value > 0 else -1])
        return found

    def draw_setup(self, action, stick, seconds):
        self.screen.blit(self.plain, (0, 0))
        self.text("Controller setup", W // 2, 50, 34, TEXT, center=True)
        self.text(stick.get_name(), W // 2, 84, 22, DIM, 600, center=True)
        self.text(SETUP_STEPS[action], W // 2, 150, 34, ACCENT, 620, center=True)
        steps = ACTIONS + EXTRAS
        if action in EXTRAS:
            self.text("Don't have one? Press A to finish.", W // 2, 224, 22, TEXT, center=True)
        self.text(f"Step {steps.index(action) + 1} of {len(steps)}", W // 2, 200, 22, DIM, center=True)
        self.text(f"Hold the controller the way you'll play. Skips in {max(0, int(seconds))} seconds, or press Esc.",
                  W // 2, 320, 18, DIM, center=True)
        pygame.display.flip()

    def new_controller(self):
        """An unknown controller that someone is pressing a button on."""
        for stick in self.controls.sticks:
            guid = stick.get_guid()
            if not self.controls.knows(stick) and guid not in self.skipped:
                if any(stick.get_button(i) for i in range(stick.get_numbuttons())):
                    return stick
        return None

    # --- input -------------------------------------------------------------

    def step(self):
        """(x, y) moves, repeating while a direction is held."""
        c, now = self.controls, time.monotonic()
        x = c.pressed("right") - c.pressed("left")
        y = c.pressed("down") - c.pressed("up")
        if x or y:
            self.repeat_at = now + 0.4
        elif (c.x or c.y) and now >= self.repeat_at:
            self.repeat_at, x, y = now + (0.1 if c.y else 0.2), c.x, c.y
        return x, y

    def handle(self, events):
        if self.typing is not None:
            return self.handle_typing(events)
        x, y = self.step()
        a, b = self.controls.pressed("a"), self.controls.pressed("b")
        if self.dialog:
            options = self.dialog[1]
            self.dialog_row = (self.dialog_row + y) % len(options)
            if b or a:
                self.dialog = None
            if a and not b:
                options[self.dialog_row][1]()
            return
        if self.show_health:
            if a or b or self.controls.pressed("menu"):
                self.show_health = False
            return
        if self.motion:
            return self.handle_strokes(a, b or self.controls.pressed("menu"))
        if self.viewing:
            return self.handle_mapping(x, y, a, b)
        if self.controls.pressed("menu"):
            if self.in_system:
                return self.switch_screen()
            self.menu_since = time.monotonic()
        if self.menu_since is not None:
            return self.hold_menu()
        if self.in_system:
            rows = self.system_rows()
            self.row = max(0, min(self.row + y, len(rows) - 1))
            if a:
                rows[self.row][2]()
            elif b and self.category:
                self.leave_category()
            elif b:
                self.switch_screen()
        else:
            self.handle_shelf(x, y, a, b)

    def hold_menu(self):
        """On the games screen: a short press opens System, and holding it goes to sleep."""
        held = time.monotonic() - self.menu_since
        if not self.controls.held("menu"):
            self.menu_since = None
            self.switch_screen()
        elif held >= HOLD_TO_SLEEP:
            self.menu_since = None
            self.sleep_now()
        elif held > 0.6:
            self.say(f"Keep holding to sleep... {int(HOLD_TO_SLEEP - held) + 1}")

    def switch_screen(self):
        """Between the games and System."""
        self.in_system, self.category, self.networks, self.row = not self.in_system, None, None, 0
        if self.in_system:
            self.pi = system.pi_updates()
        self.say("")

    def handle_shelf(self, x, y, a, b):
        shelf = self.shelf
        if not shelf:
            if a:
                self.edit_name()
            return
        if y and len(self.shelves) > 1:
            self.shelf_key = self.shelves[(self.shelves.index(shelf) + y) % len(self.shelves)].key
            self.slide, self.drop = self.pick(), y * 70
            return self.say("")
        if x and shelf.entries:
            self.go_to((self.pick() + x) % len(shelf.entries))
            return self.say("")
        if b or a and not shelf.entries:
            self.refresh()
        elif a:
            self.go_to(self.pick())     # so it stays chosen if the list changes
            self.game_options(shelf.entries[self.pick()])

    def handle_typing(self, events):
        for event in events:
            if event.type != pygame.KEYDOWN:
                continue
            if event.key == pygame.K_RETURN:
                return self.finish_typing()
            if event.key == pygame.K_ESCAPE:
                self.stop_typing()
                return self.say("")
            if event.key == pygame.K_BACKSPACE:
                self.typing = self.typing[:-1]
            elif self.use_password:
                if event.unicode.isprintable():
                    self.typing = (self.typing + event.unicode)[:200]
            elif event.unicode.isascii() and (event.unicode.isalnum() or event.unicode == "-"
                                              or self.adding and event.unicode and event.unicode in "_./:"):
                self.typing = (self.typing + event.unicode)[:self.longest()]
        x, y = self.step()
        rows = self.keys()
        r = (self.cursor[0] + y) % len(rows)
        c = min(self.cursor[1], len(rows[r]) - 1)
        self.cursor = [r, (c + x) % len(rows[r])]
        if self.controls.pressed("b"):
            self.typing = self.typing[:-1]
        elif self.controls.pressed("a"):
            key = rows[r][self.cursor[1]]
            if key in ("Done", "Cancel"):
                self.finish_typing()
            elif len(key) > 1:
                self.page = (self.page + 1) % len(PAGES)
            else:
                self.typing = (self.typing + key)[:self.longest()]

    def longest(self):
        return 200 if self.use_password or self.adding else 39

    def frame(self):
        events = pygame.event.get()
        self.controls.update(events, keyboard=self.typing is None)
        if self.controls.quit:
            self.running = False
            return
        self.check_button()
        if not self.asleep:
            self.rest(events)
        if self.asleep:
            return self.doze(events)
        was_finding = self.finding()
        self.find_controller(events)
        if self.job:
            try:
                result, error = self.job.results.get_nowait()
            except queue.Empty:
                pass
            else:
                job, self.job = self.job, None
                if error:
                    self.reload_games()
                    self.say(error, BAD)
                else:
                    job.done(result)
        elif not was_finding:       # what closes that screen does nothing else
            stick = self.new_controller()
            if stick:
                self.setup_controller(stick)
            else:
                self.handle(events)
        if self.lively(events):
            self.draw()
        self.clock.tick(30)

    def lively(self, events):
        """Is there something new to see? Drawing the same again would only keep the Pi warm."""
        now = time.monotonic()
        if events or self.controls.changed or self.controls.x or self.controls.y:
            self.lively_at = now
        return bool(self.job or self.viewing or self.motion or now - self.lively_at < 0.5 or now - self.drawn_at >= QUIET
                    or self.message is not self.said)

    def run(self):
        self.tv.start()
        self.health.start()
        if self.user and not self.asleep:
            self.refresh()
        while self.running:
            if self.asleep:
                self.update_asleep()
            if not self.job and not self.asleep:
                self.check_for_update()
                self.check_bluetooth()
                self.check_for_games()
            if not self.asleep:
                self.keep_sound()
                self.play_music()
            self.frame()
        pygame.quit()
        if self.restart:
            if self.asleep:
                os.environ["ARCADE_ASLEEP"] = "1"
            system.restart()

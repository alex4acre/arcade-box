"""The music in the menu. tools/make_menu_music.py made it."""
import time
from pathlib import Path

import pygame

TUNE = Path(__file__).resolve().parent / "menu.ogg"
LEVELS = {"Quiet": 0.2, "Medium": 0.4, "Loud": 0.8, "Off": 0}
TRY_AGAIN = 5       # seconds. Just after the Pi starts, there may be no sound yet

_playing = False
_try_at = 0


def play(level):
    """Call it as often as you like: it does nothing if the music already plays."""
    global _playing, _try_at
    if _playing or not LEVELS[level] or time.monotonic() < _try_at:
        return
    _try_at = time.monotonic() + TRY_AGAIN
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init(44100, -16, 2, 2048)
        pygame.mixer.music.load(str(TUNE))
        pygame.mixer.music.set_volume(LEVELS[level])
        pygame.mixer.music.play(-1, fade_ms=2000)
        _playing = True
    except pygame.error:
        stop()


def set_level(level):
    if not LEVELS[level]:
        stop()
    elif _playing:
        pygame.mixer.music.set_volume(LEVELS[level])


def stop():
    """Also lets go of the sound, because games need it."""
    global _playing, _try_at
    _playing, _try_at = False, 0 if _playing else _try_at
    if pygame.mixer.get_init():
        pygame.mixer.music.stop()
        pygame.mixer.quit()

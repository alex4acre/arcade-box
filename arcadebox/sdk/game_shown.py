"""Lets Arcade Box know that a game's window is open. Until then, Arcade Box
keeps its own window up, so the desktop doesn't show while a game starts.

Also runs Pygame games: python3 game_shown.py <the game's main file>
"""
import os
import sys


def tell():
    path = os.environ.pop("ARCADE_SHOWN_FILE", None)
    if path:
        open(path, "w").close()


def main():
    import runpy

    import pygame
    set_mode = pygame.display.set_mode

    def set_mode_and_tell(*args, **kwargs):
        screen = set_mode(*args, **kwargs)
        tell()
        return screen
    pygame.display.set_mode = set_mode_and_tell
    # From here on it's as if the game was started by itself.
    del sys.argv[0]
    sys.path[0] = os.path.dirname(os.path.abspath(sys.argv[0]))
    runpy.run_path(sys.argv[0], run_name="__main__")


if __name__ == "__main__":
    main()

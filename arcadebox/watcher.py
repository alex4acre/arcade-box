"""Runs beside a game. Exits with code 10 once MENU is held for 2 seconds."""
import os
import sys
import time

import pygame

from .sdk.arcade_input import Controls

HOLD_SECONDS = 2


def main():
    parent = os.getppid()
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    controls = Controls()
    since = None
    while os.getppid() == parent and not controls.quit:
        controls.update(pygame.event.get(), keyboard=False)
        if not controls.held("menu"):
            since = None
        elif since is None:
            since = time.monotonic()
        elif time.monotonic() - since >= HOLD_SECONDS:
            return 10
        time.sleep(0.05)
    return 0


if __name__ == "__main__":
    sys.exit(main())

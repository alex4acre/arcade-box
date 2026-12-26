"""A black screen in front of a game that sleeps. Ends when someone presses a button.

It's a program of its own, so the game's window and Arcade Box's stay as they are behind it.
"""
import os
import time

import pygame

SETTLE = 1.5    # seconds in which controllers that were there all along show up, and buttons that were down already
TEXT_TIME = 6


def main():
    parent = os.getppid()
    pygame.display.init()
    pygame.font.init()
    pygame.joystick.init()
    screen = pygame.display.set_mode((640, 360), pygame.SCALED | pygame.FULLSCREEN)
    pygame.display.set_caption("Arcade Box")
    pygame.mouse.set_visible(False)
    text = pygame.font.Font(None, 22).render("Sleeping. Press a button to go on playing.", True, (160, 168, 196))
    started = time.monotonic()
    sticks = []     # they only send events while something holds on to them
    while os.getppid() == parent:
        awake = time.monotonic() - started
        for event in pygame.event.get():
            if event.type == pygame.JOYDEVICEADDED:
                sticks.append(pygame.joystick.Joystick(event.device_index))
                if awake > SETTLE:
                    return
            elif event.type == pygame.QUIT or awake > SETTLE and event.type in (
                    pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.JOYBUTTONDOWN):
                return
        screen.fill((0, 0, 0))
        if awake < TEXT_TIME:
            screen.blit(text, text.get_rect(center=(320, 180)))
        pygame.display.flip()
        time.sleep(0.12)


if __name__ == "__main__":
    main()

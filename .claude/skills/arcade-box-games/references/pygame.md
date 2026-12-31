# Pygame games

Contents: the project, a start, controls, pausing and sleeping, what the Pi has, porting a web game.

## The project

`game.json` in the game's folder:

```json
{
  "name": "My Game",
  "description": "What you do in it.",
  "type": "pygame",
  "main": "main.py",
  "image": "cover.png"
}
```

Only `name` is required, but the cover (png, jpg or bmp) and the description are what
people choose by. A 4:3 or 16:9 picture from the game works well.

`games/firefly-catch` in the Arcade Box repository is a complete example with two
players, a title, a high score and a `settings.py` the kids can change. Read it first.
It's older than the pause menu below, so it doesn't have one.

## A start

```python
import os
from pathlib import Path

import pygame
from arcade_input import Controls       # Arcade Box provides this. Don't copy it into the game

pygame.init()
screen = pygame.display.set_mode((320, 180), pygame.SCALED | pygame.FULLSCREEN)
pygame.mouse.set_visible(False)
clock = pygame.time.Clock()
controls = Controls()
save_file = Path(os.environ.get("ARCADE_SAVE_DIR", ".")) / "best.txt"
x, y = 160, 90

while not controls.quit:
    controls.update(pygame.event.get())
    x += controls.x * 3
    y += controls.y * 3
    if controls.pressed("a"):
        x, y = 160, 90
    screen.fill((20, 30, 60))
    pygame.draw.circle(screen, (255, 200, 0), (x, y), 8)
    pygame.display.flip()
    clock.tick(60)
```

`pygame.SCALED` lets the game draw a small picture that fills the TV. That's what
keeps it fast. Don't draw at 1920 x 1080.

## Controls

- `controls.pressed("a")`: just now. `controls.held("a")`: still down.
  `controls.x` and `controls.y` are -1, 0 or 1.
- Buttons: `up down left right a b menu x y l r`. Check `controls.has("x")` before
  showing or needing the last four.
- Two players: `controls.players[0]` and `[1]` have the same functions each, and
  `connected`. A keyboard also plays both (arrows with Z and X, IJKL with U and O),
  so don't make player 2 depend on `connected`. Let them join by moving.
- Call `controls.update` exactly once a frame, in every loop, dialogs and title
  screens too, and leave every loop when `controls.quit` is set. A loop that
  forgets it can't be left.
- Don't read `pygame.joystick` or the keyboard yourself. `Controls` knows how each
  Joy-Con is held and set up. For swinging and tilting it, see `motion.md`.
- For a game where it's held upright instead of sideways, set `controls.upright = True` after making `controls`.
- `Controls` also tells Arcade Box that somebody is playing. A game without it never sleeps.

## Pausing, sleeping and leaving

Arcade Box has no pause menu for Pygame games, so give each game one, on MENU
(`controls.pressed("menu")`). Holding MENU for 2 seconds always leaves, but nobody can see that on the
screen. A frozen game goes on in the middle of the action, so pause then as well:

```python
def pause(screen, clock, controls, font):
    """Returns "resume", "restart" or "exit"."""
    options, row, behind = ["Resume", "Restart", "Exit game"], 0, screen.copy()
    pygame.mixer.get_init() and pygame.mixer.pause()
    choice = None
    while not choice and not controls.quit:
        controls.update(pygame.event.get())
        row = (row + controls.pressed("down") - controls.pressed("up")) % len(options)
        if controls.pressed("b") or controls.pressed("menu"):
            choice = "resume"
        elif controls.pressed("a"):
            choice = options[row].split()[0].lower()
        screen.blit(behind, (0, 0))
        pygame.draw.rect(screen, (20, 24, 44), (90, 45, 140, 90), border_radius=6)
        for i, text in enumerate(options):
            image = font.render(text, True, (255, 200, 60) if i == row else (200, 205, 220))
            screen.blit(image, image.get_rect(center=(160, 65 + i * 25)))
        pygame.display.flip()
        clock.tick(60)
    pygame.mixer.get_init() and pygame.mixer.unpause()
    clock.tick()                    # the time in here doesn't count
    return choice or "exit"


# in the game loop
passed = clock.tick(60)             # milliseconds
if controls.pressed("menu") or passed > 5000:       # or it just woke up
    choice = pause(screen, clock, controls, font)
    ...                             # "restart": start over, "exit": leave the loop
game_time += min(passed, 100)
```

- Count time by adding up `min(passed, 100)`, as above. `pygame.time.get_ticks()`, `time.time()` and
  `pygame.time.set_timer` keep going while the game is frozen, so timers will have run out.
- To exit, leave the loop and let the program end. An exit code that isn't 0 shows up as a crash.
- When MENU is held, the game gets SIGTERM and 3 seconds. Don't count on saving then.

## What the Pi has

Raspberry Pi OS: take Python 3.11 and Pygame 2.1 as the newest you can count on, plus numpy.
Nothing else gets installed, so no `pip` packages and no pygame-ce features. Guard
sound: `if pygame.mixer.get_init():`, because without an output there's no mixer.
Prefer `.ogg` or `.wav` files, or make short sounds with numpy.

Speed: `convert()` or `convert_alpha()` every picture after loading, render text
once and keep it, and draw a background once into a Surface. Avoid big alpha
blends, `smoothscale` and `rotate` on every frame.

## Porting a web game

Keep the rules and the levels, and rewrite the drawing and controls:

- Copy level data to a JSON file unchanged, and keep the original's tests or
  solver working on the new version, so the port is known to play the same.
- Turn mouse and touch into a cursor or a selection that moves with the stick.
- Map each key to stick, A or B first, then X, Y, L and R as shortcuts. If there are
  too many actions, make a small menu.
- `localStorage` becomes a file in `ARCADE_SAVE_DIR`, Web Audio becomes sounds made
  once at the start, and `requestAnimationFrame` becomes the `clock.tick` loop.
- Keep the web version in its repository if the user still wants it. `game.json`
  can sit beside it.

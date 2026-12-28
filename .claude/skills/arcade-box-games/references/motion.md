# Motion: games played by swinging a Joy-Con

Pygame games only. The MakeCode converter has no accelerometer.

Arcade Box reads the motion sensors and counts strokes with `arcade_motion`, which it provides like `arcade_input`.
**The numbers for what counts as a stroke haven't been tuned with real arms**, and it was built from the source of the Linux
driver (`hid-nintendo`, kernels 6.1 and 6.12) without a Joy-Con at hand.

## Try it on the Pi before building the game

1. Ask the user to update Arcade Box, connect both Joy-Cons, and open **System > Controllers > Stroke test**. It shows each
   arm's strokes, how far and long the last one was, and how many readings come a second (about 200 is expected).
2. Ask what they see for slow, normal and wild strokes, for each kid, and when walking about. Is every stroke counted once?
3. To tune with real numbers, a keyboard and a terminal are needed on the Pi, in Arcade Box's folder:
   `python3 -m arcadebox.sdk.arcade_motion swings.csv` saves every reading until Ctrl+C.
4. Change `Counter` in `arcadebox/sdk/arcade_motion.py` if it's off, so every game gets it. Keep a short recording as a test.

## In a game

```python
from arcade_input import Controls
try:
    from arcade_motion import Motion
except ImportError:
    Motion = None                           # an older Arcade Box: say that it needs an update

controls = Controls()
motion = Motion(controls)                   # give it controls, or strokes don't keep Arcade Box awake

# every frame, in every loop, menus too
controls.update(pygame.event.get())
motion.update()
for arm in (motion.left, motion.right):     # None while that Joy-Con isn't connected
    if arm:
        for stroke in arm.strokes:          # the ones that ended since the last frame
            push(arm.side, stroke.degrees, stroke.seconds)
```

- `arm.speed`: how fast it turns now, in degrees a second, for showing a moving arm. `arm.swinging`: in the middle of a stroke.
- `arm.accel` in g and `arm.gyro` in degrees a second, as `[x, y, z]`: X points to the triggers (ZL/ZR), Y to the left, Z up out of
  the buttons. Lying still, `accel` reads 1 g: that's gravity, and it tells the tilt while the hand is calm.
- `motion.of(controls.players[0])`: the arm of one player, for one Joy-Con each. `None` when two players both
  hold a left one or both a right one, because those can't be told apart. Say so on the screen.
- A stroke is only known when it ends. For something that has to react at once, use `arm.swinging` or `arm.speed`.
- It feels movement, not position. Adding up acceleration to find where a hand is drifts away within a second.

## Rules

- **Strokes keep Arcade Box awake, and only a button wakes it.** The user asked for exactly that. `Motion` does it. Don't
  make motion press buttons, and don't read it anywhere that decides about waking.
- `update()` throws away what happened while the game was asleep, or not calling it for a second.
- **Two Joy-Cons are two players** in `Controls`, in the order they connected. A swimmer with one in each hand is both of them:
  use `motion.left` and `motion.right`, and `controls` itself (everybody together) for the buttons.
- **The stick's directions are for a sideways Joy-Con.** Held upright, in a swimming hand, they're turned. For menus, say to hold
  it sideways, or let A do everything during a race.
- When an arm becomes `None` in the middle of a race, pause and say which Joy-Con is missing.
- Have buttons as another way to play (L and R for the arms). `check_game.py` can't swing, so it's also how to test the game.
- Before playing, show: wrist straps on, room around you. Never in or near real water.

## Swim strokes

A stroke is counted when the turning speed goes over one line, falls below a lower one, and it turned far enough in between.
It doesn't matter how the Joy-Con is held. What to expect:

- The arm coming back forward may count as a second stroke. Look at that first in Stroke test. If the pull and the return can't be
  told apart, count two as one.
- Freestyle is left and right in turn, butterfly both within about 0.15 seconds. Breaststroke is hard to tell from butterfly.
- Kids find out quickly that small, fast swings work too. Reward `stroke.degrees` and a steady rhythm over speed.
- Smaller arms swing differently. A few practice strokes before the race can set the numbers for each player.

Ideas talked about with the user: strokes left and right push forward, a steady rhythm goes faster, wild flailing tires you
out, tilting steers, and a button dives. None of it is decided. Two Joy-Cons per swimmer means one swimmer at a time with
one pair. With one Joy-Con each, two can race with one arm.

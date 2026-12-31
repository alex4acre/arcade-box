# Motion: games played by swinging a Joy-Con

The examples are for Pygame. MakeCode games get the same through a namespace `ArcadeBox`: see `makecode.md`.

Arcade Box reads the motion sensors and counts strokes with `arcade_motion`, which it provides like `arcade_input`.
It works on the user's Pi. The first numbers missed slow strokes there, so now it goes by how far the hand turned. **The new
numbers in `Counter` were only tried with made-up swings.**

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
- A stroke is only known when it ends, which takes seconds for a slow one. Move the swimmer a little during it with
  `arm.turned` (degrees so far in this stroke) or `arm.speed`, or the game feels like it doesn't notice.
- It feels movement, not position. Adding up acceleration to find where a hand is drifts away within a second.

## Slow and careful: carrying, balancing, steering

Don't use strokes for this: they ignore slow movement on purpose. Use the tilt, which follows how the Joy-Con turns and
is corrected by gravity, so it's quick, steady and never drifts.

```python
arm.center()                    # how it's held now is straight. When the player presses A to pick something up
lean, lift = arm.tilt           # degrees. Leaning right is +, lifting the end with the triggers is +
if abs(lean) < 3:
    lean = 0                    # a small dead zone, because nobody holds still
sofa_x += lean / 30 * speed     # gentle near the middle
```

- Don't center at the press of a button: the hand is still moving. Wait until `arm.speed` was low for a moment.
- Any way of holding it works after `center()`. Do it again every time something is picked up, and let a button do it too.
- Good up to about 60 degrees each way. It follows at once, and holds still during a jolt.
- The tilt can't tell pointing left and right (like a compass). `arm.heading` does: degrees to the right since `center()`. It adds
  up small mistakes, so let a button center it. Nothing can tell where or how high a hand is.
- **Aiming at the screen:** across from `heading`, and up and down from the tilt. People expect the aim to follow the hand, not
  sideways tilting. Hands hold a Joy-Con turned by up to 60 degrees, so "up" comes out diagonal: ask for aiming up once at the start.
- Tilting more than 10 degrees keeps Arcade Box awake, but only in a game that reads `arm.tilt`. Don't work with `arm.accel` yourself.
- Two people carrying together: `motion.of(player)` for each, or `motion.left` and `motion.right`.
- Which way is + hasn't been checked on a real Joy-Con. Look at Lean and Lift in Stroke test (A centers it) before relying on it.

## Rules

- **Strokes keep Arcade Box awake, and only a button wakes it.** The user asked for exactly that. `Motion` does it. Don't
  make motion press buttons, and don't read it anywhere that decides about waking.
- `update()` throws away what happened while the game was asleep, or not calling it for a second.
- **Two Joy-Cons are two players** in `Controls`, in the order they connected. A swimmer with one in each hand is both of them:
  use `motion.left` and `motion.right`, and `controls` itself (everybody together) for the buttons.
- **The stick's directions are for a sideways Joy-Con.** If it's held upright, set `controls.upright = True` (`ArcadeBox.upright(true)`
  in MakeCode). Then the stick fits. The buttons stay the ones they are in the menus.
- When an arm becomes `None` in the middle of a race, pause and say which Joy-Con is missing.
- Have buttons as another way to play (L and R for the arms). `check_game.py` can't swing, so it's also how to test the game.
- Before playing, show: wrist straps on, room around you. Never in or near real water.

## Swim strokes

A stroke is counted when the hand turned at least 80 degrees from where it began, within 5 seconds, and then stops, comes
back, or has gone all the way around. It doesn't matter how the Joy-Con is held, and shaking adds up to nothing. What to expect:

- Slow strokes count like fast ones. Use `stroke.degrees / stroke.seconds` to push gently for a slow one.
- The arm coming back forward may count as a second stroke. Look at that first in Stroke test. If the pull and the return can't be
  told apart, count two as one.
- Freestyle is left and right in turn, butterfly both within about 0.15 seconds. Breaststroke is hard to tell from butterfly.
- Kids find out quickly what's the least that counts. Reward `stroke.degrees` and a steady rhythm over speed.
- Smaller arms swing differently. A few practice strokes before the race can set the numbers for each player.

Ideas talked about with the user: strokes left and right push forward, a steady rhythm goes faster, wild flailing tires you
out, tilting steers, and a button dives. None of it is decided. Two Joy-Cons per swimmer means one swimmer at a time with
one pair. With one Joy-Con each, two can race with one arm.

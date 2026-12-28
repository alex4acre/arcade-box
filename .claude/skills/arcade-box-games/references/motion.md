# Motion: games played by swinging a Joy-Con

**Nothing here has been tried on the user's Pi.** The facts about the sensor come from the source of the Linux
driver (`hid-nintendo`, kernels 6.1 and 6.12). The stroke counter was only tried with made-up numbers.

Arcade Box doesn't support motion yet: `Controls` reads only buttons and the stick, and the MakeCode converter has no
accelerometer. So a motion game is a **Pygame** game, and it needs an addition to Arcade Box first.

## Start with a test, not the game

1. Have the user run `scripts/joycon_motion.py` on the Pi with both Joy-Cons connected. It answers what can't be
   known here: is the sensor there, may the user read it, how many readings come a second (about 200 is expected), and
   do two Joy-Cons keep up over the Pi's Bluetooth?
2. Record real strokes with `--record`: each kid, each arm, slow and wild, and also walking about and just
   holding it. Tune with those files and keep a few short ones as tests.
3. Only then build the game.

The user plays from the couch without a keyboard. A test screen in Arcade Box (under **Controllers**) that shows both
arms live and counts strokes is easier for them than the script in a terminal, and lets the kids help.

## What the sensor gives

| | |
|---|---|
| Where | Its own input device next to the buttons: `/dev/input/eventN` |
| Name | Ends in `IMU` on kernel 6.1 and `(IMU)` on 6.12, for example `Nintendo Switch Left Joy-Con IMU` |
| Acceleration | `ABS_X/Y/Z`, 4096 is 1 g, up to 8 g. Lying still it reads 1 g: that's gravity |
| Turning | `ABS_RX/RY/RZ`, 14247 is 1 degree a second, up to about 2000 |
| How often | 3 readings together about every 15 ms, about 200 a second |
| Directions | X points to the triggers (ZL/ZR), Y to the left, Z up out of the buttons. The same for the left and right one |

- Pygame 2.1 has no functions for it. Read the device with plain Python, as `joycon_motion.py` does. Don't add `python3-evdev`
  without asking: Arcade Box installs nothing by itself.
- It feels movement, not position. Adding up acceleration to find where a hand is drifts away within a second.
  Count and measure swings instead. Tilt is reliable only while the hand is calm.
- Only values that changed are sent, so remember the others.
- The buttons and the sensor of one Joy-Con share an address (`U: Uniq=` in `/proc/bus/input/devices`). Pygame doesn't
  tell the address, so with one left and one right, match by side. Two left ones can't be told apart that way.

## Traps in Arcade Box

- **Sleep.** Only buttons and the stick count as playing. A game that's only swung falls asleep in the middle of a race.
  A real stroke has to call `Controls._tell_active()`, but a Joy-Con lying on the couch or being carried must not,
  or the Pi never sleeps.
- **After sleeping** the game was frozen and old readings are waiting. Throw them away and start the counter again.
- **The sensor as a player.** `open_sticks()` leaves out names with the word `imu`, but `(IMU)` with brackets gets past it.
  On a newer kernel, if pygame lists the sensor, it could take a player's seat. Fix that with a test before anything else.
- **Two Joy-Cons are two players.** `players[0]` and `players[1]` are in the order they connected, not left and right.
  A swimmer with one in each hand is both. Find the side with the sensor's name.
- **Buttons are named for a sideways Joy-Con.** In a swimming hand it's held upright, so the stick's directions are turned.
  Go back to holding it sideways for menus, or let any button do during the race.
- Dropping out: reading gives `OSError` when a Joy-Con disconnects. Pause and say which arm is missing.

## Where it belongs

In `arcadebox/sdk/arcade_input.py`, so every game can use it and Arcade Box handles the traps once. For example
`controls.players[0].motion`, `None` when there's no sensor, with the readings since the last `update()`. Open the
sensors only when a game asks, so other games don't pay for about 400 readings a second in Python. Measure that on the Pi.
Publish Arcade Box before the game. The game should say so clearly when `motion` isn't there, and
have buttons as another way to play (L and R for the arms): also the only way to test it here with `check_game.py`.

## Counting swim strokes

`Strokes` in `joycon_motion.py` is a start: total turning speed goes over one line, falls below a lower one, and it
turned far enough in between. It doesn't care how the Joy-Con is held, which suits kids. Expect to change:

- Coming back forward may count as a second stroke. Decide with recordings if the pull and the return
  can be told apart. If not, count both and halve it.
- Freestyle is left and right in turn, butterfly both within about 0.15 s. Breaststroke is hard to tell from butterfly.
- Kids find out quickly that flicking a wrist works. Ask for more degrees, or reward a steady rhythm over speed.
- Smaller arms swing differently. A few practice strokes before the race can set the numbers for each player.

Ideas talked about with the user: strokes left and right push forward, a steady rhythm goes faster, wild flailing tires you
out, tilting steers, and a button dives. None of it is decided. Two Joy-Cons per swimmer means one swimmer at
a time with one pair. With one Joy-Con each, two can race with one arm.

**Safety on the screen before playing:** wrist straps on, room around you, and never in or near real water.

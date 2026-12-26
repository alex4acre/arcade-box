# Next build

Ideas that are agreed on but not built yet.

## Power button

A push button that springs back, between pin 5 (GPIO3) and pin 6 (ground).

- Pi shut down: a press starts it. The Pi does this by itself.
- Short press: put Arcade Box to sleep, or wake it. Same as holding MENU, TV included.
- Long press: shut the Pi down safely, also when Arcade Box hangs or a game is open.
- Don't also use `dtoverlay=gpio-shutdown`, because then a short press shuts down too.

## Status light (idea, not decided)

An LED with a 330 ohm resistor from pin 11 (GPIO17) to pin 9 (ground).

- On: awake. Slowly fading: asleep. Blinking: starting, updating or shutting down. Off: safe to unplug.

## Handheld

A second Arcade Box with its own screen. First only the screen and the spare Pi, powered from
the wall. If the size and picture are good, the battery and the printed case.

- Screen: 4.3 inch, 800x480, DSI ribbon cable. Must list the Pi 3B+. MakeCode games fit at 4x.
- Case: rails so the Joy-Cons slide on and come off. Air holes. Measure the real screen first.
- Power: a protected battery and a board that charges it and gives a steady 5 V at about 3 A.
  Roughly 2 to 3 hours from 5,000 mAh, to be measured. The power button is a must here,
  because a sleeping Pi still uses the battery.
- Sound: a small amplifier and speaker.
- Arcade Box: an "attached" mode with both Joy-Cons upright as one controller, menus that
  fill 800x480, and a battery warning if the board can tell.

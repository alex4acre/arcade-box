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

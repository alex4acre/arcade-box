# Arcade Box itself

Contents: what happens around a game, the screens, where things are, how it should feel, trying it, publishing.

Read `README.md` for what every setting does, `NEXT.md` for what the user wants to build next, and
the last commits for why things are as they are. Update those two when something changes, and
this skill too if games are affected.

## What happens around a game

1. **Starting.** Arcade Box's window stays up behind the game until the game's own window is there
   (`sdk/game_shown.py`), so the desktop never shows. The menu music stops and the chosen sound output is put back.
2. **Playing.** The game is a process of its own (`play.py`). `watcher.py` runs beside it and ends it when
   MENU is held for 2 seconds. That has to work in every kind of game, however broken.
3. **Activity.** `Controls` touches the file in `ARCADE_ACTIVE_FILE` when something is pressed or let go. No file
   means nobody knows, so that game is never put to sleep.
4. **Sleeping.** The process is stopped (SIGSTOP), `blackout.py` shows black in front, and the controllers are
   disconnected. A button ends the black screen, and SIGCONT lets the game go on.
5. **Ending.** Exit code 0 goes back to the games. Anything else shows the last line of `logs/<game>.log`.

A new kind of game (a class in `platforms.py`) needs all five: a sign that its window is open, a way out with
MENU, a sign of activity, no trouble with being frozen, and a readable error.

## The screens

- **Games**: Left/Right a game, Up/Down whose games, A what to do with it, B look for new games,
  MENU opens System, held for 3 seconds sleeps.
- Without any controller for 20 seconds, it looks for a new one by itself (`bluetooth.Finder`), until it sleeps.
  With one connected, the menus take short looks for another when nobody presses anything. Never in a game: controllers lag then.
- **System**: Games, Controllers, Sound, Wi-Fi and updates, Sleep TV and start, This Pi, Exit to desktop, Shut down. That's 8
  rows, all that fits, so **Shut down** stays visible. A new setting goes inside a category.
- `App` in `app.py` lays screens out on 640 x 360 and `look.py` draws them twice as sharp, with its own fonts, icons and rounded
  shapes. Use `self.text`, `self.paint` and the colors there, not `pygame.draw`. Buttons are shown by `hints()`.
- A setting is a row `(label, note, action[, color])` in `categories()`. Slow work goes
  through `start_job`, which shows Bigfoot. Messages go through `say`, choices through `open_dialog`.

## Where things are

| File in `arcadebox/` | What it does |
|---|---|
| `app.py`, `shelves.py`, `icons.py`, `music.py` | The screens, the games on them, their pictures, the menu music |
| `play.py`, `watcher.py`, `blackout.py` | Running a game, leaving it, sleeping in it |
| `sdk/arcade_input.py`, `joycon.py` | Controllers and their buttons, and the picture in Controller setup |
| `sdk/arcade_motion.py` | Swinging a Joy-Con, for games and **Controllers > Stroke test**. Keeps it awake, but never wakes it |
| `bluetooth.py`, `sound.py`, `tv.py` | Pairing, sound outputs, the TV over HDMI (CEC) |
| `github.py`, `library.py`, `platforms.py` | Finding, installing and starting games |
| `health.py` | Temperature, processor, memory, power and batteries |
| `account.py` | Signing in to GitHub for private games |
| `button.py` | The power button on GPIO3. Does nothing when there isn't one |
| `wifi.py` | Finding and joining Wi-Fi networks, with `nmcli` |
| `system.py`, `rescue.py`, `run.sh` | Updates, restarting, and updating before the app opens |

Settings, saves and logs are in `~/.local/share/arcade-box`. `ARCADE_BOX_HOME` moves that, for testing.

## How it should feel

- Everything works from the couch with one Joy-Con: no keyboard, mouse or terminal, and no desktop showing.
- Something that isn't available is gray and says why when chosen.
- Buttons count for more than guesses. The TV doesn't tell everything, so what it says never stops somebody who is playing.
- What the user chose is kept. A TV that's off, or a controller that's gone, doesn't change a setting.
- Text is short and plain, for a family. No technical words on the screen.
- The Pi is slow and its SD card wears out: nothing heavy in the draw loop, and no writing all the time.
- It must run with Python 3.11 and Pygame 2.1.3, and install nothing without the user agreeing.

## Trying it

- `./run.sh` for the app, `./run.sh --play path/to/game` for one game.
- `python3 -m pytest` runs all tests. A real window (`xvfb-run`) shows more than a dummy one. Things around windows,
  such as sleeping or starting a game, need a try with a window manager: the tests alone missed problems there.
- The TV, Bluetooth and sound of the Pi can't be tried elsewhere. Say so, and tell the user what to try. The logs
  `tv.log`, `tv-off.log`, `tv-heard.log` and `sound.log` are there for when it doesn't work.

## Publishing

See the end of `extending.md`. The Pi installs new versions from `main` by itself while it sleeps, so ask before pushing.

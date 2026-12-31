---
name: arcade-box-games
description: "Build, port, fix or check games for Arcade Box, the user's Raspberry Pi game launcher that installs games from their GitHub (alex4acre/arcade-box) and plays MakeCode Arcade and Pygame games with Joy-Cons. Use this whenever the user wants to make or change a game for their arcade, Pi, TV or Joy-Cons, mentions Arcade Box, MakeCode Arcade, pxt.json, Santa Dash, Cryptid Clash, Poppy's Adventure, Tank Town or Brick Bro, asks why a game doesn't show up, won't install, 'can't convert' or crashes on the Pi, or wants the converter to support something new. Use it for motion games too: swimming, swinging, tilting or shaking a Joy-Con. Use it too for changes to Arcade Box itself: its menus, controllers, sound, sleep, TV or updates. Also use it when they ask for 'a game' for the kids without saying what it should run on, before choosing a web page or another engine."
---

# Games for Arcade Box

Arcade Box runs on a Raspberry Pi 3B+ connected to a TV. It lists the games in
the user's public GitHub repositories, installs one with a button, and plays it
with Joy-Cons. There's no keyboard, mouse or browser in front of the player.

It runs two kinds of games:

| | MakeCode Arcade | Pygame |
|---|---|---|
| Written in | TypeScript or blocks | Python |
| Marked by | `pxt.json` | `game.json` |
| Screen | 160 x 120, 16 colors | your choice, 320 x 180 is a good one |
| Good for | kids who want to open and change it at arcade.makecode.com, handhelds | more colors, resolution or control, ports of web games |
| Read | `references/makecode.md` | `references/pygame.md` |

A web page game (HTML, canvas), Godot or Unity game won't show up at all. A
browser is too slow on this Pi, so port the game to one of these two. If the
user hasn't said which and it isn't clear from what they have, MakeCode suits
games the kids will edit, and Pygame suits everything else.

To change Arcade Box itself, or to know what happens around a game (starting, sleeping,
the TV, updates), read `references/arcade-box.md`.

For a game played by moving the Joy-Con, read `references/motion.md` first. Both kinds of games can count strokes
(swimming, swinging), follow slow tilting (carrying, balancing, aiming) and have the Joy-Con held upright (a spray can, a
bat). Have the user try the movement in **System > Controllers > Stroke test** on the Pi before building a game on it.

## Don't shrink the game to fit

MakeCode games are converted to Python by Arcade Box's own converter. It covers a
lot, but not all of MakeCode. The user wants the converter to grow rather
than have games held back by it. So design the game that's actually wanted, and
when something isn't supported, decide like this:

1. **Another way to write it, with the same result for the player**, such as
   `const a = p[0]` instead of `const [a] = p`: just write it that way.
2. **It would change the game** (a missing block, effect, extension, sound):
   extend the converter. Read `references/extending.md`. Most additions are one
   declaration, one Python function and one test.
3. **It's big** (a whole extension, online multiplayer) or can't run on a
   Pi 3B+: tell the user what it would take and let them choose. Don't quietly
   leave the feature out.

The limits of the Pi and the controllers are real, though. Those are below.

## Workflow

1. Read the reference for the kind of game. For the exact list of what the
   converter supports, read `arcadebox/makecode/api.d.ts` in Arcade Box itself.
   It's newer than anything written here.
2. Build the game.
3. Run the checker. It uses the newest Arcade Box to install the game as the
   Pi would, then plays it with random buttons:

   ```
   python3 <this skill>/scripts/check_game.py path/to/game --keys "1:a,3:right:1,5:a"
   ```

   It needs `pygame` and `numpy` from pip, `git`, Node.js for MakeCode games, and
   github.com and registry.npmjs.org. `--keys` plays a script of your own. Write
   one that gets past the title screen and into each part of the game. `--help`
   explains the rest.
4. Look at the pictures it saves. Passing only means nothing crashed. Check that
   text fits, colors are right, and the game gets where you meant.
5. Put the game on its repository's default branch when the user agrees (see below).

Random buttons find crashes, not everything. Also play through each menu,
feature and ending with `--keys`, the pause menu included (`5:menu`, which random runs don't press): a hint button nobody pressed is where a crash
hides. And say plainly what was only tested here and not on the Pi.

## What every game needs

**Controls.** A sideways Joy-Con has a stick, A, B, X, Y, L and R (its SL and SR)
and one menu button (- or +). Rules that follow from that:

- Everything must work with the stick, A and B. Other controllers may not have X,
  Y, L and R, so use those only as shortcuts, and check that they exist.
- A is yes or the main action. B is back or the second action.
- MENU is for pausing and leaving. Holding it for 2 seconds leaves any game. See **Menus** below.
- No typing, mouse or touch. For names, let players pick letters with the stick.
- Say on the screen what the buttons do, with the letters on the buttons.
- Up to four players each get their own Joy-Con. Others may drop out or join late. Three or four at once hasn't been
  tried on the Pi, and motion can't tell two left or two right Joy-Cons apart.

**Menus.** Every game needs a way to pause and a visible way out:

| | MakeCode | Pygame |
|---|---|---|
| Pressing MENU | Arcade Box shows its own pause menu: Resume, Restart, Music (if there are songs), Exit game. Don't build another one for those | Nothing happens unless the game does it. Build a pause menu with at least Resume and Exit. `references/pygame.md` has one |
| The game's own menu | `controller.menu.onEvent` still works, but players reach it through **Game menu** in Arcade Box's, one press further. Offer it with B too, if B is free | Add to the pause menu |
| After sleeping | The pause menu opens by itself | The game goes on at once, so open the pause menu if a lot of time has passed |

Menus work with the stick and A, B goes back, and the choice that loses something isn't first.

**Sleep.** When nobody has pressed anything for a while (5 minutes or more), or a minute after the TV goes off or to
something else, Arcade Box freezes the game behind a black screen, maybe for hours. Any button
goes on at the same spot. The game doesn't get a warning, so it has to cope:

- Save when something is earned, not only at the end or on the way out. The Pi may be turned off meanwhile.
- Don't press buttons for the player or make them hold one for minutes: only pressing and letting go
  counts as playing. A long story scene should ask for a button now and then.
- Don't use the date or the time of day for anything that matters in the game.

**The TV.** People sit a few meters away. Use big text and strong contrast, keep
important things off the outer edge, and don't rely on color alone.

**Speed.** The Pi 3B+ can easily be ten times slower than the computer you test
on. Prepare pictures once instead of on every frame, keep per-pixel loops out
of the game loop, and split long searches up with pauses. The checker prints the
work per frame. More than about 3 ms here is a warning.

**Saves.** Only through `settings` (MakeCode) or the `ARCADE_SAVE_DIR` folder
(Pygame). Updates replace the game's own folder.

## Getting it onto the Pi

- The repository has to be **public**, or allowed under **System > Games > Private games**, and the game on its **default branch**.
  Work on another branch doesn't reach the Pi. Arcade Box itself has to stay public, or it
  can't update. Never make a repository public without asking: it publishes everything in it.
- `game.json` or `pxt.json` can be at the top, or up to three folders down
  (`games/my-game/pxt.json`). A repository can hold several games, but a game can't be
  inside another game's folder.
- Don't commit someone else's art, music or characters unless their license allows it.
- Then the user presses B on the games screen to look again right away
  (otherwise it looks once an hour). A changed game shows **Update available**; A gives the choice.
- Give the game a picture for the games screen: `icon.png` next to `pxt.json` or `game.json`,
  either a sprite of its hero (up to 64x64, see-through background) or a 4:3 screenshot. Without
  one, Arcade Box picks the best sprite in a MakeCode game's code. A game drawn only with
  rectangles has none, so it shows its initials until it's been played.
- If the game needs a new Arcade Box, the user has to do **System > Wi-Fi and updates > Update and
  restart** first. Tell them.

## When a game doesn't show up or work

| What they see | Look at |
|---|---|
| Not on the games screen | Public? Default branch? `game.json` or `pxt.json` valid, and not too deep? For MakeCode: `main.ts` in `files`, and `arcade` as the target? |
| "it uses things Arcade Box can't convert yet" | The message names file and line. Follow "Don't shrink the game to fit" |
| Stops while playing | The checker, then the log on the Pi: `~/.local/share/arcade-box/logs/` |
| Never falls asleep | A Pygame game that doesn't use `Controls`. Or a drifting stick: **System > Controllers > Controller setup** shows what's pressed in green |
| Timers ran out, or something died, during sleep | It counts with a clock that kept going. See `references/pygame.md` |
| Worked here, not there | Is the Pi's Arcade Box up to date? Is the game? Compare with the published branch, not a local copy that may be old |

Fix the cause in the right repository: the game's own mistake in the game, a gap
in the converter in Arcade Box.

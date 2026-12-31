# Arcade Box

A game launcher for Raspberry Pi and other Linux computers. Browse the games
on your GitHub, install them, and play them with a Joy-Con, any gamepad or a
keyboard.

Every game is a big picture. **Left/Right** chooses a game and **Up/Down** goes to
someone else's games. **A** shows what you can do with it: Play, Update, Install or
Uninstall (which keeps high scores). **MENU** opens **System**, with the settings, and MENU again goes back. Hold MENU for 3
seconds on the games screen to go to sleep.

## Set up

On the Pi, in a terminal:

```
git clone https://github.com/alex4acre/arcade-box
cd arcade-box
./install.sh
./run.sh
```

**Update ready** appears at the top of the screen when there's a new version.
By then it's downloaded already. Choose **System > Wi-Fi and updates > Update and restart** to install
it with anything it needs, and start it. If your Pi asks for a password for `sudo`, Arcade Box tells
you to run `./install.sh` in a terminal to finish.

It also updates by itself: every few hours while it sleeps, and the first time it
opens after the Pi starts, before anything else. So if a version ever won't open,
turn the Pi off and on: once the fix is on GitHub, that installs it. Any button skips
the look. For this, turn on **System > Sleep, TV and start > Start when the Pi turns
on**. **System > Wi-Fi and updates > Update automatically** turns both off.

**System > Games > Private games** signs in to GitHub, so games in your private repositories show
up too. The TV shows a code to type on GitHub's site with a phone. Arcade Box can only read the
repositories you choose, never change them. Games run as the same user of the Pi, so a game could
read that sign-in too: only install games you trust. See [Setting up the sign-in](#setting-up-the-sign-in).

**System > Games > Other people's games** adds up to six more places to look: a GitHub
name for all of someone's games, or `name/repository` for one. Their MakeCode
and Pygame games then get a row of their own on the games screen.

The Pi downloads from **public** repositories without any GitHub login, and from private ones
once you sign in. Arcade Box's own repository has to stay public, or it can't update.

To pair a new Bluetooth controller, choose **System > Controllers > Add a controller** and
hold its pairing button until the lights run. On a Joy-Con that's the tiny round
button between SL and SR. Add two Joy-Cons one at a time. When there's
no controller at all, that screen opens by itself after 20 seconds and keeps looking, so the very
first one doesn't need a keyboard either. With one connected, the menus take a short look every 20
seconds, so another only has to go into pairing mode. Never during a game: searching makes controllers lag. After that, pressing a button on a
paired controller reconnects it, also after the Pi restarts. The Pi can't wake a
sleeping controller by itself. **System > Controllers > Remove a controller** unpairs one.

**System > Controllers > Stroke test** counts how often you swing each Joy-Con and shows how it's
tilted, for games you play by moving. Swinging one in such a game keeps Arcade Box awake, but only a button wakes it up.

**System > Sleep, TV and start** turns the screen black after a while without a
button, and lets Bluetooth controllers sleep too. Any button on a controller or
the keyboard wakes it, though a Bluetooth controller needs a few seconds. The Pi
and the TV stay on. During a game it does the
same: the game freezes, and goes on where it was. MakeCode games then show their pause
menu. Pygame games only sleep if they use `Controls`.

The TV settings there need HDMI-CEC, which is often off in the TV's own settings,
and called Anynet+, SimpLink or Bravia Sync on some:

- **Wake the TV too**: waking Arcade Box also turns the TV on and to the Pi's input. So does
  the first button after the Pi starts. **Test it** says what the TV answered. If the TV
  turns on but doesn't go to the Pi, look for "1-touch play" in its CEC settings.
- **Turn the TV off too**: holding MENU to sleep, or **Sleep now**, also turns the TV off. Not
  when Arcade Box falls asleep by itself, because someone may be watching something else.
- **Sleep and wake with the TV**: it sleeps a minute after the TV is turned off or shows
  something else, also during a game, and wakes when you pick its input with the TV's
  remote. **What the TV said** shows what it knows. Not every TV says everything. Pressing buttons
  keeps Arcade Box awake, whatever the TV says.

The details are in `tv.log`, `tv-off.log` and `tv-heard.log` in
`~/.local/share/arcade-box/logs/`.

Joy-Cons work straight away, held sideways with SL and SR on top. A and B are
the right and bottom buttons, X and Y the top and left ones, and the menu button
is **-** or **+**. The first time you press a button on any other controller,
Arcade Box asks you to press each control once. Hold the controller the way you'll play. You can redo
this in **System > Controllers > Controller setup**. For a Joy-Con it shows a picture of what every
button does, with the standard buttons and your own next to each other. Left and Right switch
between them, A uses the one you see, and your own are kept if you go back to standard.

**System > Sound > Sound comes out of** picks the TV or the headphone jack, and plays
three notes so you know it works. Your choice is saved: if the TV was
off and HDMI is missing, the sound goes back to it by itself. If HDMI isn't in the list, choose **TV (HDMI):
look again** there, with the TV on; `~/.local/share/arcade-box/logs/sound.log` has the details. **Volume** is just below it, and so is **Menu
music**: Quiet, Medium, Loud or Off. It stops while you play. MakeCode games
with songs also have **Music** in their pause menu.

**System > Wi-Fi and updates > Wi-Fi** lists the networks in reach, and A joins one. Type its
password with the controller or a keyboard. The Pi remembers it, so next time it connects by
itself. If a new network doesn't work, it goes back to the one it was on. Networks that want a
user name too, or a web page to sign in, need the desktop.

**System > Wi-Fi and updates > Automatic Pi updates** keeps the operating system up to date. The
Pi installs updates by itself about once a day, with Debian's
`unattended-upgrades`, even when Arcade Box is closed. You can choose whether it
restarts at 4 AM when an update needs that. If your Pi wants a password, Arcade
Box asks for it each time you change this, passes it to `sudo` and forgets it.
You can add a power button that springs back, between pin 5 (GPIO3) and pin 6 (ground). A short
press sleeps or wakes, also during a game. Holding it for 3 seconds shuts the Pi down safely, and a
press starts it again. Without one, nothing changes. It doesn't work together with I2C, which uses
the same pin and is off unless you turned it on.

Turn the Pi off with **System > Shut down** rather than pulling the plug, in case
it's in the middle of an update. The same menu can restart it.

**System > This Pi** shows how long it has been on, the space left for games, whether the power
supply is strong enough, and the temperature, processor use and free memory of the last half
hour. At 80 degrees the Pi slows itself down. Below that is how full the controllers'
batteries are, if they say so. A Joy-Con only knows five steps, not a percentage.

## Controls

| | Keyboard | Controller |
|---|---|---|
| Move | Arrows or WASD | Stick or d-pad |
| A: choose, main action | Z, Space or Enter | A |
| B: back, second action | X or Backspace | B |
| MENU: System, on the games screen | Tab | - or +, or your MENU button |
| Pause menu, with **Music**, **Exit game** and the game's own menu if it has one (MakeCode games) | Tab | Press MENU |
| Leave any game | Esc (in games that use `Controls`) | Hold MENU for 2 seconds |

### Two players

Add both Joy-Cons, one at a time. **System > Controllers > Player 1** shows who is player 1, and swaps them. In menus and games for one player, every
controller works.

Controller setup also asks for X, Y and the shoulder buttons (SL and SR on a
sideways Joy-Con). Games can use them as shortcuts. Press A to leave them out.
A controller set up before these existed needs **Controller setup** once more.

On a keyboard, player 2 moves with I J K L, and U and O are A and B. X, Y, L
and R are C, V, Q, E for player 1 and N, M, Y, P for player 2. To try it,
play Firefly Catch: player 2 joins by moving.

## Make a game

A game is a folder with a `game.json` in it. It can be a whole repository, or
a folder inside one, such as `games/my-game/`.

```json
{
  "name": "My Game",
  "description": "What you do in it.",
  "type": "pygame",
  "main": "main.py",
  "image": "cover.png"
}
```

The picture on the games screen is `image` from `game.json`, or else a file named
`icon.png` or `cover.png` next to it. Without one, a MakeCode game gets the sprite
that looks most like its hero, or a screenshot once it's been played. Small sprites
(up to 64x64, see-through background) stand on a colored card. Anything bigger fills
the card, which is 4:3.

Only `name` is required. `main.py` can start like this:

```python
import pygame
from arcade_input import Controls

pygame.init()
screen = pygame.display.set_mode((320, 180), pygame.SCALED | pygame.FULLSCREEN)
clock = pygame.time.Clock()
controls = Controls()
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

For two players, use `controls.players[0]` and `controls.players[1]`. Each has
`x`, `y`, `pressed("a")` and `held("a")` of its own, and `connected`. The extra
buttons are `"x"`, `"y"`, `"l"` and `"r"`; check `has("x")` first.

Try it without installing it: `./run.sh --play path/to/my-game`

Save high scores in the folder named by the `ARCADE_SAVE_DIR` environment
variable. They survive updates and removing the game. See
`games/firefly-catch` for a complete example; its `settings.py` is a good
place to start changing things.

When you push a change to GitHub, the game shows **Update available** within
an hour. Press B there to check right away. If
the new version has a typing mistake that Python can spot, Arcade Box says
which line and keeps the old version.

### With Claude

`.claude/skills/arcade-box-games` is a skill that teaches Claude how to make games
for Arcade Box and how to extend the converter. Its checker also works by itself. It
installs a game as the Pi would, presses random buttons and saves screenshots:

`python3 .claude/skills/arcade-box-games/scripts/check_game.py path/to/my-game`

To use it for games in other repositories, add this repository as a plugin marketplace, or run this in
Claude Code: `/plugin install arcade-box-games --marketplace alex4acre/arcade-box`

## MakeCode Arcade games

Arcade Box finds MakeCode Arcade projects on your GitHub by their `pxt.json`.
They don't need a `game.json` or any other changes. **Install** converts the
TypeScript to Python on the Pi, and the game runs on Pygame, without a browser.
The first install also downloads Microsoft's TypeScript compiler (about 12 MB).

A, B, the arrows and saves work as in MakeCode, and the Python it makes is in
the installed game's `_pygame` folder if you want to read it.

Not everything in MakeCode is covered. If a game uses something that isn't,
the install stops and names it, with the file and line.

- **Works:** pictures, tiles, maps, animations and songs from the asset editor,
  the built-in gallery, effects, movement along a path, and the color maps of
  older games. Two players work with the **player 2** blocks in Controller and
  Info (`controller.player2`, `info.player2`).
- **Known gaps:** extensions (many games on GitHub use them), the Multiplayer
  blocks (`mp`), `game.askForNumber`, `game.askForString` and `game.pushScene`.
- Sounds are close to MakeCode's, not identical.

`arcadebox/makecode/api.d.ts` lists what works. To add something, declare it
there and write it in `arcadebox/sdk/makecode.py`. The gallery's pictures and
songs are Microsoft's (MIT License, see `arcadebox/sdk/LICENSE-MAKECODE.txt`).
`arcadebox/makecode/make_gallery.py` collects them.

MakeCode has no X, Y, L or R. A game can still use them on Arcade Box by adding
this. In MakeCode it does nothing, and Arcade Box fills it in. Player 1 is 0.

```ts
namespace ArcadeBox {
    export function has(player: number, button: string): boolean { return false }
    export function held(player: number, button: string): boolean { return false }
}
```

The same way, a game can use how a Joy-Con is tilted and swung, and have it held upright instead of
sideways: `upright`, `hasMotion`, `center`, `lean`, `lift`, `turned`, `turnSpeed` and `stroke`. They're explained in
`.claude/skills/arcade-box-games/references/makecode.md`.

**Games are programs that run on your computer.** Only use GitHub names you trust.

## Adding other platforms

`arcadebox/platforms.py` holds one small class for each kind of game. Add a
class there for TIC-80 and so on, and games choose it with `"type"`.

## Files and tests

Games, saves, settings and error logs are in `~/.local/share/arcade-box`.

Run the tests with `python3 -m pytest` (needs `pytest` and a display, or
`xvfb-run`).

## Setting up the sign-in

This copy is registered already. For a copy of your own, register it with GitHub once:

1. On GitHub, open **Settings > Developer settings > GitHub Apps > New GitHub App**.
2. Give it a name, and this repository's address as the homepage.
3. Tick **Enable Device Flow**, and untick **Active** under Webhook.
4. Under **Repository permissions**, set **Contents** to **Read-only**. Leave the rest alone.
5. Choose **Only on this account** and create it. Or **Any account**, to also play games from
   somebody else's private repositories, see below.
6. Put its **Client ID** in `CLIENT_ID` in `arcadebox/account.py`. It isn't a secret. Don't make a
   client secret or a private key: Arcade Box doesn't need them.
7. Choose **Install App**, **Only select repositories**, and pick the ones Arcade Box may read.
   You can change that later on GitHub under **Settings > Applications**.

For a game in somebody else's private repository, they add you to it as a collaborator, open the
app's page (`github.com/apps/` and its name) and install it for just that repository. Then add
`name/repository` under **System > Games > Other people's games**. Public ones only need that last step.

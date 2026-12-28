# Extending the MakeCode converter

For the rest of Arcade Box (menus, sleep, TV, sound, controllers), read `arcade-box.md`.

Contents: when, where things are, adding a block, adding language, testing, publishing.

Do this when a game wants something MakeCode has and Arcade Box doesn't. It makes
every later game better, so prefer the general feature over a trick for one game.

## Getting the code

The code is in `alex4acre/arcade-box`, not in the game's repository. You need
to be able to push there: in a cloud session, attach it (`add_repo` with push
access, or ask the user to add it). Start from the newest `main`, and read
`README.md` and the last few commits. If you can't get access, finish the rest of the game and
tell the user exactly what Arcade Box needs, so that another session can add it.

| File in `arcadebox/` | What it does |
|---|---|
| `makecode/api.d.ts` | Declares what games may use. Anything missing is refused with file and line |
| `makecode/convert.js` | Turns TypeScript into Python, using TypeScript's own type checker |
| `sdk/makecode.py` | What converted games run on: sprites, tiles, sound, dialogs, the main loop |
| `sdk/makecode_animation.py`, `sdk/makecode_effects.py` | Animations and particle effects |
| `sdk/arcade_input.py` | Controllers, for both kinds of games |
| `platforms.py` | The kinds of games. A new one (TIC-80...) is a class here |

## Adding a block or function

1. **Find out what MakeCode really does**, from its source rather than from memory: `microsoft/pxt-common-packages`
   (`libs/game`, `libs/screen`, `libs/mixer`...) and `microsoft/pxt-arcade` on
   GitHub. Look at default values, units, rounding, what happens with
   null, and the order of events. Games depend on those.
2. **Declare it** in `api.d.ts`, with MakeCode's own signature.
3. **Write it** in the SDK. A namespace is a Python class with static methods, and names
   match MakeCode's (with `_` after a Python keyword). A test checks that
   everything declared exists.
4. **Test it** in `tests/test_makecode.py`: a small game that saves results with
   `settings.writeString`, compared with what MakeCode gives. See
   `test_things_by_name` for a short example.
5. Update **Known gaps** in Arcade Box's `README.md`, and the lists in this skill's
   `makecode.md`.

`sprites.setDataNumber`, for example, is a dictionary on the sprite, a few declarations
and a test.

An extension that a game depends on is TypeScript itself, and usually MIT licensed.
If it only uses supported blocks, its files can be copied into the game, with its
license, and listed in `files`. That needs no converter change. If many games want
it, build it into Arcade Box instead.

## Adding a piece of the language

`expr()` in `convert.js` returns `[python text, precedence]` and `statement()` emits
lines. `problem(node, "what")` refuses something by name. Rules that keep converted games right:

- **Refuse rather than guess.** Something half-right crashes or misbehaves in the
  middle of a game, which is far worse than a message at install. When you find
  something that converts wrongly and can't fix it, make it a `problem`.
- **Remember where the languages differ.** Python treats `[]` as false and `0 / 0`
  as an error, `%` differs for negative numbers, `/` always gives a fraction,
  a list doesn't return undefined past its end, and a loop's variable is
  shared by functions made inside it. There are helpers for these (`mc_...`).
- **Evaluate everything once**, and in the same order. If text appears twice in the Python, a
  function in it is called twice.
- Run the same code in Node.js and compare the results.

## Testing

- `python3 -m pytest` in Arcade Box (it needs a display, `xvfb-run`, or `SDL_VIDEODRIVER=dummy`
  for `tests/test_makecode.py`). Split it with `-k` to run parts side by side. If
  you can, also use Python 3.11 with pygame 2.1.3, which is close to the Pi.
- The game that wanted it, with your own copy of Arcade Box:
  `check_game.py path/to/game --arcade-box path/to/arcade-box`
- The user's other MakeCode games, the same way. Every installed game is converted
  again after an update, so a change can break one that worked. Use their
  published versions.
- Speed matters more here than in a game: the main loop runs for every game on a Pi 3B+.

## Publishing

The Pi updates itself from `main` of `alex4acre/arcade-box`, so a push there
reaches the user's living room. Run all tests, then ask before pushing, unless the user has
said not to. Publish Arcade Box **before** the game that needs it, and tell the
user: **System > Wi-Fi and updates > Update and restart** first, then B on the games screen.

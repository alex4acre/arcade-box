# MakeCode Arcade games

Contents: the project, what converts, two players and extra buttons, pausing and sleeping, traps, sound.

The game stays a normal MakeCode project, so it can also be opened at
arcade.makecode.com (Import > Import URL) and played on handhelds. Keep it that way:
only use things that exist in MakeCode.

## The project

`pxt.json`, next to the code:

```json
{
    "name": "my-game",
    "description": "What you do in it.",
    "dependencies": { "device": "*" },
    "files": ["levels.ts", "main.ts", "README.md"],
    "targetVersions": { "targetId": "arcade" },
    "supportedTargets": ["arcade"],
    "preferredEditor": "tsprj"
}
```

- `files` has to name every file, `main.ts` included. They share one set of
  names and run in this order, with `main.ts` last. There's no `import`.
  Use namespaces to keep names apart.
- If files from the asset editor are used (`images.g.ts`, `tilemap.g.ts`,
  `*.g.jres`, `assets.json`), list them too.
- The name becomes a title: `my-game` shows as "My Game". The cover is a picture
  of the game after a few seconds, so start with something good to look at.
- Players only see A, B and the stick, so `preferredEditor` can be `blocksprj`
  only if the project really has blocks.

## What converts

The full list is `arcadebox/makecode/api.d.ts` in the Arcade Box repository. If a name isn't there,
the install stops and says so with file and line. In short: sprites, physics,
overlaps, tilemaps and walls, the camera, `info`, `controller`, `game` dialogs,
`scene.createRenderable`, drawing on images, animations, effects, melodies, sound
effects and songs, `settings`, Buffers, `image.setPalette`, the asset editor and
the built-in gallery.

Not supported when this was written: extensions, the `mp` Multiplayer blocks,
`game.askForNumber` and `askForString`, `game.pushScene` and `popScene`,
`sprites.setDataNumber` and its relatives, `settings.writeNumberArray` and
`settings.list`. Those are worth adding when a game wants them.

The language, tried on the converter:

- **Works:** classes, inheritance, getters, `static`, abstract, generics,
  namespaces, enums, closures, template strings, spread in lists and calls,
  default and optional parameters, tuples, objects with functions,
  `{ [key: string]: T }`, `i++` inside a line, `a = b = 1`, `map filter reduce
  find some every forEach`, grouped `case`s, `**`, bit operations.
- **Write it another way:** destructuring, `for (const k in o)`, `?.`, `??`,
  `x = y` inside a condition, `...rest` parameters, `sort` inside a longer line (sort
  first, then use the list), `case`s that run on into the next, `break` in the middle of a
  `case`, `try` and `throw`, `typeof`, `instanceof`, `delete`, `in`, `any` values
  whose fields are used.
- **Not in MakeCode either:** `Map`, `Set`, `JSON`, regular expressions, `Date`,
  `setTimeout`, `async`, `import`.

## Two players and extra buttons

`controller.player2` and `info.player2` work. Merely naming `controller.player2`
in the code gives each Joy-Con its own player. Without it, every controller plays
player 1. `controller.player2.moveSprite(...)` moves the second sprite.

MakeCode has no X, Y, L and R. This gives a game shortcuts on Arcade Box and does nothing in
MakeCode, because Arcade Box replaces the functions. Player 1 is 0:

```ts
namespace ArcadeBox {
    export function has(player: number, button: string): boolean { return false }
    export function held(player: number, button: string): boolean { return false }
}
// in an update: if (ArcadeBox.held(0, "x")) ...      buttons: "x" "y" "l" "r"
```

`held` is true for as long as the button is down, so remember the last state if
one press should count once.

### Tilting and swinging a Joy-Con

The same namespace gives a MakeCode game the motion of a Joy-Con. Read `motion.md` for what the numbers mean. Declare
only what the game uses, each with a body that returns 0 or false. The sensors stay off in games that don't.
Put the namespace in a file of its own, first in `files`, because it's replaced after its file has run.

```ts
namespace ArcadeBox {
    export function hasMotion(player: number): boolean { return false }     // false in MakeCode: use the stick
    export function center(player: number): void { }                        // how it's held now is straight
    export function lean(player: number): number { return 0 }               // degrees, right is +
    export function lift(player: number): number { return 0 }               // degrees, triggers up is +
    export function heading(player: number): number { return 0 }            // degrees it points to the right
    export function turned(player: number): number { return 0 }             // degrees so far in this stroke
    export function turnSpeed(player: number): number { return 0 }          // degrees a second, now
    export function stroke(player: number): number { return 0 }             // average speed of a stroke that just ended, or 0
    export function upright(on: boolean): void { }                          // see below
}
```

`ArcadeBox.upright(true)` at the start is for games where the Joy-Con is held upright, like a can or a bat. The stick
then fits that, and the buttons stay the ones they are in the menus, also when somebody set up their own. `l` is the
long button at the top (L or R), and `r` the trigger under it (ZL or ZR). In a game for one, the motion comes from the
Joy-Con that pressed something last.

## Pausing and sleeping

Arcade Box takes care of both: MENU opens its pause menu, and after sleeping that menu is
open. `game.runtime()`, `pause`, `game.onUpdateInterval` and `info` countdowns leave that time
out, so a game needs nothing for it. Say "MENU: pause" on the title screen if there's room.

## Traps

- Long work (a search, building a level) freezes the picture. Call `pause(1)` now
  and then, and expect other code to run during it.
- Buttons pressed during `game.splash` or `showLongText` belong to the dialog.
- `Math.randomRange` and `randint` include both ends.
- Drawing with `createRenderable` is fine, but redraw complicated pictures into
  an `image.create` once and then draw that.

## Sound

Use `music.play(..., music.PlaybackMode.InBackground)` for effects and
`LoopingInBackground` for songs. Songs from the song editor work. The pause menu
gets a **Music** setting by itself when the game has songs. The sounds are close to
MakeCode's, not identical.

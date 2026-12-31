import base64
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from arcadebox import github, library, makecode
from arcadebox.play import play

PXT = {"name": "my-little-game", "description": "Fun.", "files": ["main.ts", "README.md"],
       "targetVersions": {"targetId": "arcade"}}


@pytest.fixture(scope="session")
def compiler(tmp_path_factory):
    """The real compiler, downloaded once for all the tests."""
    if not shutil.which("node"):
        pytest.skip("needs Node.js")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ARCADE_BOX_HOME", str(tmp_path_factory.mktemp("tools")))
        try:
            return makecode.typescript()
        except ValueError:
            pytest.skip("needs the internet")


@pytest.fixture
def install(compiler, monkeypatch):
    monkeypatch.setattr(makecode, "typescript", lambda: compiler)

    def install(code, version="1", more=None, **pxt):
        pxt = {"files": ["main.ts", "README.md", *(more or {})], **pxt}
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as z:
            z.writestr("r-main/pxt.json", json.dumps({**PXT, **pxt}))
            z.writestr("r-main/main.ts", code)
            for name, text in (more or {}).items():
                z.writestr("r-main/" + name, text)
        buffer.seek(0)
        library.install(buffer, "me/r", "", version)
        return library.installed_games()[0]
    return install


def run(game, home):
    """Play until it stops. Returns (what it saved, its error)."""
    error = play(game.id, game.folder, game.manifest)
    saved = home / "saves" / game.id / "settings.json"
    return json.loads(saved.read_text()) if saved.exists() else {}, error


STOP = "\nlet nothing: Image = null\nnothing.fill(1)\n"

LANGUAGE = """
namespace Tools {
    export let count = 0
    export function add(n: number) { count += n; return count }
    export enum Size { Small = 3, Big }
}
class Animal {
    legs = 4
    constructor(public name: string, protected noise = "...") { }
    speak() { return this.name + " says " + this.noise }
    static make() { return new Animal("Cat", "meow") }
}
class Bird extends Animal {
    constructor() { super("Bird", "tweet"); this.legs = 2 }
    speak() { return super.speak() + "!" }
}
let early = later()             // used before it's written
function later() { return 7 }
function check(name: string, value: any) { settings.writeString(name, "" + value) }
check("early", early)
check("class", Animal.make().speak() + " " + new Bird().speak() + new Bird().legs)
Tools.add(2); Tools.add(3)
check("namespace", Tools.count + Tools.Size.Big)
check("divide", 6 / 2 + "," + 7 / 2 + "," + Math.idiv(-7, 2) + "," + (-7 % 3) + "," + Math.round(-2.5) + "," + Math.round(2.5))
check("bits", (1 << 31) + "," + (-1 >>> 28) + "," + (-9 >> 1) + "," + (2.9 | 0))
let empty: number[] = []
check("truth", (empty ? "yes" : "no") + (!empty ? "yes" : "no") + (null ? 1 : 2))
let total = 0
for (let i = 0; i < 10; i++) { if (i == 3) continue; if (i == 7) break; total += i }
for (let i = 5; i > 0; i -= 2) total += i * 100
let k = 0
do { k++; if (k == 2) continue } while (k < 4)
check("loops", total + "," + k)
const list = [3, 1, 2]
list.sort((a, b) => b - a)
list.insertAt(1, 9)
const near = 2
check("either", list.filter(n => near > 1 ? n < 3 : n > 3).length + "," + list.find(n => near > 1 ? n > 5 : n < 5))
let flags = 6 / 2
const half = flags * 1.5 * 2
flags |= half - 1
check("whole", (half & 8) + "," + flags + "," + (half ^ 1))
check("lists", list.filter(n => n > 1).map(n => n * 2).join("-") + list.indexOf(5) + list.length)
function kind(n: number) {
    switch (n) { case 1: case 2: return "low"; case 3: { return "three" } default: return "high" }
}
check("switch", kind(2) + kind(3) + kind(4))
let calls: (() => number)[] = []
for (let i = 0; i < 3; i++) { const twice = i * 2; calls.push(() => twice + i) }
check("closures", calls.map(c => c()).join(","))
let max = 5, len = 6            // Python has functions with these names
check("names", Math.max(max, len) + `${max}${"abc".charAt(1)}` + "hello".substr(1, 3))
const same = max == 5 == true
check("compare", same)
"""


def test_language(install, home):
    saved, error = run(install(LANGUAGE + STOP), home)
    assert saved == {
        "early": "7", "class": "Cat says meow Bird says tweet!2", "namespace": "9",
        "divide": "3,3.5,-3,-1,-2,3", "bits": "-2147483648,15,-5,2", "truth": "yesno2",
        "loops": "918,4", "either": "2,9", "whole": "8,11,8", "lists": "6-18-4-14", "switch": "lowthreehigh", "closures": "0,3,6",
        "names": "65bell", "compare": "true"}
    assert "NoneType" in error


GAME = """
let log = ""
const dot = img`
    1 1
    1 1
`
const a = sprites.create(dot, SpriteKind.Player)
const b = sprites.create(dot, SpriteKind.Enemy)
b.x = a.x + 12
a.vx = 100
sprites.onDestroyed(SpriteKind.Enemy, () => { log += "gone " })
sprites.onOverlap(SpriteKind.Player, SpriteKind.Enemy, (me, other) => { other.destroy(); info.changeScoreBy(3) })
control.runInParallel(() => { pause(20); log += "side " })
pause(400)
music.play(music.melodyPlayable(music.baDing), music.PlaybackMode.UntilDone)
settings.writeString("log", log + info.score())
settings.writeNumber("walls", 0)
const map = tiles.createTilemap(hex`0a00080000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000`,
    img`
        . . . . . . . . . .
        . . . . . . . . . .
        . . . . 2 . . . . .
        . . . . . . . . . .
        . . . . . . . . . .
        . . . . . . . . . .
        . . . . . . . . . .
        . . . . . . . . . .
    `, [img`.`], TileScale.Sixteen)
tiles.setCurrentTilemap(map)
tiles.placeOnTile(a, tiles.getTileLocation(1, 2))
pause(600)
settings.writeNumber("walls", a.right)
"""


def test_sprites_walls_and_waiting(install, home):
    saved, _ = run(install(GAME + STOP), home)
    assert saved == {"log": "side gone 3", "walls": 64}


def test_manifest_comes_from_pxt_json(install):
    game = install("let x = 1")
    assert (game.manifest.name, game.manifest.type) == ("My Little Game", "makecode")


@pytest.mark.parametrize("code, problem", [
    ("let s = sprites.create(assets.image`hero`)", r'image "hero".*main.ts line 1'),
    ("\nmultiplayer.start()", r"multiplayer.*line 2"),
    ("let x = 1\nlet s = sprites.create(img`1`)\ns.fly()", r"s.fly \(main.ts line 3\)"),
    ("let x = (", r"line 1"),
    ("const a: Image = null\nconst b = a?.width", r"a\?\.width.*line 2"),
    ("const a: Image = null\na?.fill(1)", r"a\?\.fill.*line 2"),
    ("const a = new Map<string, number>()", r"Map.*line 1"),
    ("let a = 1, b = 2\nlabel: while (true) { break label }", "line 2"),
])
def test_unsupported_things_are_named(install, code, problem):
    install("let x = 1")
    with pytest.raises(ValueError, match=problem):
        install(code, version="2")
    assert library.installed_games()[0].version == "1"


def test_extensions_are_named(install):
    needs = {"device": "*", "arcade-carnival": "github:x/y"}
    install("let x = 1", dependencies=needs)        # it isn't used
    with pytest.raises(ValueError, match='"arcade-carnival" extension'):
        install("carnival.start()", dependencies=needs)


# What the asset editor makes: a picture of 2 x 3, two animation frames, a map of 4 x 3
# where the bottom row is wall, and tiles whose pixels are only in the .jres file.
PICTURES = """
namespace myImages {
    helpers._registerFactory("image", function(name: string) {
        switch(helpers.stringTrim(name)) {
            case "image1":
            case "my hero": return img`
                1 2
                3 .
                . 4
            `;
        }
        return null;
    })
    helpers._registerFactory("animation", function(name: string) {
        switch(helpers.stringTrim(name)) {
            case "walk": return [img`5`, img`6 6`];
        }
        return null;
    })
}
"""
TILEMAP = """
namespace myTiles {
    //% fixedInstance jres blockIdentity=images._tile
    export const transparency16 = image.ofBuffer(hex``);
    //% fixedInstance jres blockIdentity=images._tile
    export const brick = image.ofBuffer(hex``);
    helpers._registerFactory("tilemap", function(name: string) {
        switch(helpers.stringTrim(name)) {
            case "level": return tiles.createTilemap(hex`04000300010000000000000002020202`, img`
                . . . .
                . . . .
                2 2 2 2
            `, [myTiles.transparency16, sprites.castle.tileGrass1, myTiles.brick], TileScale.Sixteen);
        }
        return null;
    })
    helpers._registerFactory("tile", function(name: string) {
        switch(helpers.stringTrim(name)) { case "brick": return brick; }
        return null;
    })
}
"""


def tile(color):
    return base64.b64encode(bytes([0x87, 4, 16, 0, 16, 0, 0, 0]) + bytes([color * 17]) * 128).decode()


ASSETS = {"images.g.ts": PICTURES, "tilemap.g.ts": TILEMAP, "tilemap.g.jres": json.dumps({
    "*": {"namespace": "myTiles", "mimeType": "image/x-mkcd-f4", "dataEncoding": "base64"},
    "transparency16": {"data": tile(0), "mimeType": "image/x-mkcd-f4", "tilemapTile": True},
    "brick": {"data": tile(7), "mimeType": "image/x-mkcd-f4", "tilemapTile": True}})}
CHECK = """function check(name: string, value: any) { settings.writeString(name, "" + value) }
"""


def test_asset_editor(install, home):
    code = CHECK + """
let hero = sprites.create(assets.image`my hero`, SpriteKind.Player)
check("picture", [hero.width, hero.height, hero.image.getPixel(1, 0), hero.image.getPixel(0, 1), hero.image.getPixel(1, 2)].join())
tiles.setCurrentTilemap(tilemap`level`)
check("tile", tiles.getTileImage(tiles.getTileLocation(2, 2)).getPixel(5, 5) + "," + assets.tile`brick`.equals(myTiles.brick))
tiles.placeOnRandomTile(hero, sprites.castle.tileGrass1)
check("start", hero.x + "," + hero.y)
let walls = 0, steps = 0, seen = ""
scene.onHitWall(SpriteKind.Player, function (s, where) { walls++; check("wall", where.row + "," + s.vy) })
scene.onOverlapTile(SpriteKind.Player, myTiles.transparency16, function (s, where) { steps++ })
hero.vy = 60
pause(700)
check("fell", hero.bottom + "," + hero.isHittingTile(CollisionDirection.Bottom) + "," + walls + "," + (steps > 0))
tiles.setTileAt(tiles.getTileLocation(3, 0), myTiles.brick)
check("bricks", tiles.getTilesByType(myTiles.brick).length)
animation.runImageAnimation(hero, assets.animation`walk`, 100, true)
for (let i = 0; i < 12; i++) { pause(70); seen += hero.width }
check("animation", seen.indexOf("12") >= 0 || seen.indexOf("21") >= 0)
""" + STOP
    saved, _ = run(install(code, more=ASSETS), home)
    assert {k: str(v).lower() for k, v in saved.items()} == {
        "picture": "2,3,2,3,4", "tile": "7,true", "start": "8,8", "wall": "2,60", "fell": "32,true,1,true",
        "bricks": "5", "animation": "true"}


def test_things_by_name(install, home):
    code = CHECK + """
interface Point { x: number, y: number }
const seen: { [key: string]: boolean } = {}
seen[[0, 1, 2].join("")] = true
check("seen", (seen["012"] ? "yes " : "no ") + (seen["12"] ? "yes" : "no"))
const count: { [key: string]: number } = {}
for (const word of ["a", "class", "a"]) count[word] = (count[word] || 0) + 1
count["a"] += 5
check("count", count["a"] + "," + count["class"])
const names: { [id: number]: string } = {}
names[7] = "seven"
names[4 / 2] = "two"
check("number", names[7] + names[2] + (names[3] ? "!" : ""))
const prices: { [key: string]: number } = { "big hat": 12, cat: 3 }
check("prices", prices["big hat"] + prices["cat"])
const p: Point = { x: 1, y: 2 }, q: Point = { x: 1, y: 2 }
interface Maybe { a: number, b?: number }
const maybe: Maybe = { a: 1 }
check("maybe", maybe.b ? "yes" : "no")
check("same", (p == q ? "same" : "different") + p["x"])
const bytes = control.createBuffer(3)
bytes[1] = 9
check("bytes", bytes[1])
"""
    saved, _ = run(install(code + STOP), home)
    assert saved == {"seen": "yes no", "count": "7,1", "number": "seventwo", "prices": "15", "same": "different1", "maybe": "no", "bytes": "9"}


def test_steps_inside_longer_lines(install, home):
    code = CHECK + """
class Counter { n = 5; take() { return this.n-- } }
namespace shared { export let total = 1 }
let rest = 1, log = ""
function useUp() {
    for (let i = 0; i < 4; i++) { if (i > 0 && rest-- > 0) continue; log += i }
    let left = 3, inner = 0
    while (left--) log += "w"
    const bump = () => { log += "b" + ++inner }
    bump()
    bump()
}
useUp()
check("log", log + rest)
const list = [5, 6, 7], c = new Counter()
let at = 0
list[at++] = 1
list[at++] = 2
check("list", list.join("") + at + list[--at] + list[0]++ + ++list[2] + list.join(""))
check("fields", "" + c.take() + c.take() + c.n + shared.total++ + shared.total)
"""
    saved, _ = run(install(code + STOP), home)
    assert saved == {"log": "023wwwb1b2-2", "list": "1272" + "2" + "1" + "8" + "228", "fields": "54312"}


def test_paths_effects_and_songs(install, home):
    code = CHECK + """
let s = sprites.create(sprites.food.smallApple, SpriteKind.Food)
let gone = 0
sprites.onDestroyed(SpriteKind.Food, function (sprite) { gone++ })
s.setPosition(50, 50)
animation.runMovementAnimation(s, "h 20 v -10 L 10 20 q 10 0 10 10 z", 100)
pause(800)
check("path", s.x + "," + s.y)
animation.runMovementAnimation(s, animation.animationPresets(animation.flyToCenter), 200)
pause(1300)
check("center", s.x + "," + s.y)
effects.confetti.startScreenEffect(100)
s.startEffect(effects.fire)
scene.cameraShake(4, 100)
s.destroy(effects.disintegrate, 300)
check("leaving", gone)
pause(500)
check("left", gone)
let chaser = sprites.create(img`1`), prey = sprites.create(img`1`)
prey.setPosition(100, 60)
chaser.setPosition(20, 60)
chaser.follow(prey, 100)
pause(1500)
check("follow", Math.abs(chaser.x - 100) < 4)
music.play(sprites.songs.Happy, music.PlaybackMode.LoopingInBackground)
music.baDing.play()
music.stopAllSounds()
check("done", 1)
""" + STOP
    saved, _ = run(install(code), home)
    assert {k: str(v).lower() for k, v in saved.items()} == {
        "path": "50,50", "center": "80,60", "leaving": "0", "left": "1", "follow": "true", "done": "1"}


def test_songs_made_by_the_game(install, home):
    """A song can be put together in code, as bytes in a buffer."""
    code = CHECK + """
let b = control.createBuffer(4)
b[0] = 300; b[1] = 7.9; b[2] = -1; b[9] = 5
check("bytes", b[0] + "," + b[1] + "," + b[2] + "," + b[3] + "," + b[9] + "," + b.length)
b.setNumber(NumberFormat.Int16LE, 2, -2)
check("numbers", b.getNumber(NumberFormat.Int16LE, 2) + "," + b.getNumber(NumberFormat.UInt16BE, 2) + "," + b.toHex())
check("joined", b.slice(1, 2).concat(Buffer.fromArray([1, 2])).toHex() + "," + Buffer.concat([b, hex`0a0b`]).length)
const voice = [1, 4, 0, 90, 0, 188, 2, 40, 0, 132, 3]
while (voice.length < 27) voice.push(0)
voice.push(3)
let song = [0, 120, 0, 4, 2, 1, 1, 0, 0, 28, 0].concat(voice).concat([6, 0, 0, 0, 2, 0, 1, 22])
const data = control.createBuffer(song.length)
for (let i = 0; i < song.length; i++) data[i] = song[i]
music.play(music.createSong(data), music.PlaybackMode.UntilDone)
check("waited", Math.round(game.runtime() / 1000))
""" + STOP
    saved, _ = run(install(code), home)
    assert {k: str(v) for k, v in saved.items()} == {
        "bytes": "44,7,255,0,0,4", "numbers": "-2,65279,2c07feff", "joined": "07fe0102,6", "waited": "2"}


def test_music_setting(install, home):
    """Songs can be made louder or turned off in the pause menu, and it's remembered."""
    game = install("music.play(sprites.songs.Happy, music.PlaybackMode.LoopingInBackground)\nmusic.setVolume(100)")
    (game.folder / "main.py").write_text(PAUSED.replace("sys.argv[1]", "'_pygame'").replace('["main', '["_gallery.py", "main') % {
        60: "menu", 80: "down", 85: "down", 90: "right", 100: "b", 130: "menu", 140: "down", 145: "down", 150: "left", 155: "left",
        165: "left"})
    game.manifest.type, game.manifest.main = "pygame", "main.py"
    _, error = run(game, home)
    assert error == "" and (home / "saves" / game.id / "music.txt").read_text() == "OFF"


def test_older_maps(install, home):
    code = CHECK + """
scene.setTileMap(img`
    . . . 5
    . . . .
    2 2 2 2
`)
scene.setTile(2, sprites.castle.tilePath5, true)
let s = sprites.create(img`1 1`, SpriteKind.Player)
scene.placeOnRandomTile(s, 5)
check("start", s.x + "," + s.y)
scene.onHitTile(SpriteKind.Player, 2, function (sprite) { check("hit", sprite.y) })
s.ay = 200
pause(800)
check("stands", s.bottom + "," + s.vy)
let list: string[] = []
list[2] = "c"
check("list", list.length + "," + (list[7] ? "yes" : "no") + "," + 1 / (list.length - 3))
""" + STOP
    saved, _ = run(install(code), home)
    assert saved.pop("hit") is not None
    assert {k: str(v) for k, v in saved.items()} == {"start": "56,8", "stands": "32,0", "list": "3,no,Infinity"}


DECLARED = """
const ts = require(process.argv[1]), names = []
const file = ts.createSourceFile("a.d.ts", require("fs").readFileSync(process.argv[2], "utf8"), 99, true)
function go(n, path) {
    const add = m => m.name && names.push([...path, ...(n.name ? [n.name.text] : []), m.name.text].join("."))
    if (ts.isModuleDeclaration(n)) n.body.statements.forEach(s => go(s, [...path, n.name.text]))
    else if (ts.isVariableStatement(n)) n.declarationList.declarations.forEach(d => names.push([...path, d.name.text].join(".")))
    else if (ts.isFunctionDeclaration(n)) names.push([...path, n.name.text].join("."))
    else if (ts.isEnumDeclaration(n) || ts.isClassDeclaration(n)) n.members.forEach(add)
}
file.statements.forEach(s => go(s, []))
console.log(names.join("\\n"))
"""


def test_everything_declared_exists(compiler):
    """What the converter lets a game use has to be there when it plays."""
    declared = subprocess.run(["node", "-e", DECLARED, str(compiler), str(Path(makecode.__file__).with_name("api.d.ts"))],
                              capture_output=True, text=True, check=True).stdout.split()
    # the converter turns these into something else
    declared = [n for n in declared if not n.startswith(("Math.", "assets.", "tilemap")) and n not in ("parseInt", "parseFloat", "screen")]
    look = ("import sys, makecode\nfor name in sys.stdin.read().split():\n    thing = makecode\n"
            "    for part in name.split('.'):\n"
            "        thing = getattr(thing, part, None) if hasattr(thing, part) else getattr(thing, part + '_', None)\n"
            "        if thing is None:\n            print(name)\n            break\n")
    sdk = Path(makecode.__file__).parents[1] / "sdk"
    missing = subprocess.run([sys.executable, "-c", look], input="\n".join(declared), capture_output=True, text=True, check=True,
                             env={**os.environ, "PYTHONPATH": str(sdk), "PYGAME_HIDE_SUPPORT_PROMPT": "1"}).stdout
    assert len(declared) > 300 and missing == ""


def test_no_node_says_what_to_do(install, monkeypatch):
    monkeypatch.setattr(makecode.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="install.sh"):
        install("let x = 1")


def test_games_are_converted_again_after_an_update(install, monkeypatch):
    game = install("let x = 1")
    monkeypatch.setattr(makecode, "converter_version", lambda: "newer")
    makecode.MakeCodePlatform().command(game.folder, game.manifest)
    assert json.loads((game.folder / "_pygame" / "build.json").read_text())["converter"] == "newer"


def test_github_finds_arcade_projects_only(monkeypatch):
    files = {"pxt.json": PXT, "bit/pxt.json": {**PXT, "targetVersions": {"targetId": "microbit"}}}

    def scan(path):
        tree = {"sha": "v1", "tree": [{"path": path, "type": "blob", "sha": "x"}, {"path": "bit", "type": "tree", "sha": "y"}]}
        monkeypatch.setattr(github, "fetch", lambda url, limit=0: json.dumps(tree if "/git/trees/" in url else files[path]).encode())
        return github.scan_repo({"full_name": "me/r", "default_branch": "main", "size": 1})
    [game] = scan("pxt.json")
    assert (game.name, game.type, game.folder) == ("My Little Game", "makecode", "")
    assert scan("bit/pxt.json") == []


def test_game_changes_the_colors(install, tmp_path):
    game = install("""
image.setPalette(hex`000000 112233 445566`)
scene.setBackgroundColor(1)
const pic = image.create(2, 1)
pic.setPixel(0, 0, 2)
const copy = pic.clone()
""")
    code = """
import pygame, sys
sys.path.insert(0, sys.argv[1])
import makecode as m
m.screen = m.Image(m.W, m.H)
import builtins
vars(builtins).update({k: v for k, v in vars(m).items() if not k.startswith('_')})     # as the player does
import main
assert main.copy.getPixel(0, 0) == 2, "pictures keep their color numbers"
m.screen.fill(1)
m.screen.setPixel(5, 5, 2)
m.screen.setPixel(6, 6, 7)
seen = m._Palette.on_screen()
got = [tuple(seen.get_at(p))[:3] for p in ((0, 0), (5, 5), (6, 6))]
assert got == [(0x11, 0x22, 0x33), (0x44, 0x55, 0x66), m._Palette.colors[7]], got
print("same")
"""
    from arcadebox import play
    sdk = Path(play.__file__).parent / "sdk"
    result = subprocess.run([sys.executable, "-c", code, str(game.folder / "_pygame")], capture_output=True, text=True,
                            env={**os.environ, "PYTHONPATH": str(sdk), "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"})
    assert "same" in result.stdout, result.stderr


TWO = """
import sys
import makecode as m
from arcade_input import Controls

class Fake(Controls):
    n = 0
    def update(self, events):
        self.n += 1
        self.players[0]._held = {"right"} if self.n > 5 else set()
        self.players[1]._held = {"left", "a", "x"} if self.n > 5 else set()
        self.players[1]._extras = {"x"}
        self._held = self.players[0]._held | self.players[1]._held
        if self.n > 60:
            self.quit = True
m.Controls = Fake
m.run("_pygame", ["main.py"])
"""


@pytest.mark.parametrize("two", [True, False])
def test_two_players(install, home, two):
    game = install("""
        let one = sprites.create(image.create(4, 4), SpriteKind.Player)
        controller.moveSprite(one, 60, 0)
        controller.A.onEvent(ControllerButtonEvent.Pressed, () => { settings.writeNumber("a1", 1) })
        game.onUpdate(() => { settings.writeNumber("x1", one.x) })
    """ + ("""
        let two = sprites.create(image.create(4, 4), SpriteKind.Player)
        controller.player2.moveSprite(two, 60, 0)
        controller.player2.onButtonEvent(ControllerButton.A, ControllerButtonEvent.Pressed, () => {
            settings.writeNumber("a2", 1)
            info.player2.changeLifeBy(-3)
        })
        info.player1.setScore(4)
        info.player2.setScore(12)
        info.player2.onLifeZero(() => { settings.writeNumber("out", info.player2.score()) })
        namespace ArcadeBox {
            export function has(player: number, button: string): boolean { return false }
            export function held(player: number, button: string): boolean { return false }
        }
        game.onUpdate(() => {
            settings.writeNumber("x2", two.x)
            settings.writeString("extra", ArcadeBox.has(0, "x") + "," + ArcadeBox.has(1, "x") + "," + ArcadeBox.held(1, "x"))
        })
    """ if two else ""))
    (game.folder / "main.py").write_text(TWO)
    game.manifest.type, game.manifest.main = "pygame", "main.py"
    saved, error = run(game, home)
    assert error == ""
    if two:
        assert saved["x1"] > 90 and saved["x2"] < 70 and saved["a2"] == 1 and "a1" not in saved
        assert saved["out"] == 12 and saved["extra"] == "false,true,true"
    else:
        assert saved["a1"] == 1, "any controller plays a game for one"


def test_blit(install, home):
    """Stretching a part of a picture, over the edges and with holes."""
    game = install("""
        const from = image.create(3, 2)     // 1 0 3
        from.setPixel(0, 0, 1)              // 4 5 6
        from.setPixel(2, 0, 3)
        from.fillRect(0, 1, 1, 1, 4)
        from.fillRect(1, 1, 1, 1, 5)
        from.fillRect(2, 1, 1, 1, 6)
        function look(on: Image) {
            let s = ""
            for (let y = 0; y < on.height; y++) for (let x = 0; x < on.width; x++) s += on.getPixel(x, y)
            return s
        }
        function fresh() { const on = image.create(4, 4); on.fill(9); return on }
        const twice = fresh()
        twice.blit(0, 0, 4, 4, from, 1, 0, 2, 2, true, false)
        settings.writeString("twice", look(twice))
        const solid = fresh()
        solid.blit(-2, 1, 6, 2, from, 0, 0, 3, 2, false, false)
        settings.writeString("solid", look(solid))
        const near = fresh()
        near.blit(-1000, -3000, 3000, 4000, from, 0, 0, 3, 2, true, false)
        settings.writeString("near", look(near))
        const empty = image.create(4, 4)
        settings.writeString("check", empty.blit(0, 0, 3, 2, from, 0, 0, 3, 2, true, true) + "," + near.blit(0, 0, 3, 2, from, 0, 0, 3, 2, true, true))
    """ + STOP)
    saved, _ = run(game, home)
    assert saved["twice"] == "9933" "9933" "5566" "5566"
    assert saved["solid"] == "9999" "0033" "5566" "9999"
    assert saved["near"] == "5" * 16
    assert saved["check"] == "false,true"


MOVING = """
import types
import arcade_motion, makecode as m
from arcade_input import Controls

class FakeMotion:
    def __init__(self, controls):
        self.arms, self.n = [], 0
        self.arm = types.SimpleNamespace(tilt=(12.5, -30.0), heading=8.0, turned=70.0, speed=400.0, strokes=[], center=self.center)
    def center(self):
        self.arm.tilt = (0.0, 0.0)
    def update(self):
        self.n += 1
        self.arms = [self.arm] if self.n > 10 else []
        self.arm.strokes = [arcade_motion.Stroke(90, 0.3)] if self.n == 20 else []
    def of(self, player):
        return None
    def close(self):
        print("closed")
class Fake(Controls):
    n = 0
    def update(self, events):
        self.n += 1
        if self.n > 60:
            assert self.upright
            self.quit = True
m.Controls, m.Motion = Fake, FakeMotion
m.run("_pygame", ["main.py"])
"""


def test_moving_a_joycon(install, home):
    game = install("""
        namespace ArcadeBox {
            export function upright(on: boolean): void { }
            export function hasMotion(player: number): boolean { return false }
            export function center(player: number): void { }
            export function lean(player: number): number { return 0 }
            export function lift(player: number): number { return 0 }
            export function heading(player: number): number { return 0 }
            export function turned(player: number): number { return 0 }
            export function turnSpeed(player: number): number { return 0 }
            export function stroke(player: number): number { return 0 }
        }
        let frames = 0
        let seen = ""
        game.onUpdate(() => {
            frames++
            if (frames == 2) { ArcadeBox.upright(true); settings.writeString("without", ArcadeBox.hasMotion(0) + "," + ArcadeBox.lean(0)) }
            if (frames == 15) {
                seen = ArcadeBox.hasMotion(0) + "," + ArcadeBox.lean(0) + "," + ArcadeBox.lift(0) + "," + ArcadeBox.turned(0) + "," + ArcadeBox.turnSpeed(0) + "," + ArcadeBox.heading(0)
                settings.writeString("with", seen)
                ArcadeBox.center(0)
                settings.writeNumber("centered", ArcadeBox.lean(0))
            }
            if (ArcadeBox.stroke(0) > 0) settings.writeNumber("stroke", ArcadeBox.stroke(0))
        })
    """)
    (game.folder / "main.py").write_text(MOVING)
    game.manifest.type, game.manifest.main = "pygame", "main.py"
    saved, error = run(game, home)
    assert error == ""
    assert saved["without"] == "false,0" and saved["with"] == "true,12.5,-30,70,400,8"
    assert saved["centered"] == 0 and round(saved["stroke"]) == 300


PAUSED = """
import sys, types
import pygame, makecode as m
from arcade_input import Controls

presses = %r    # the button to press at each pause menu, then what comes next
class Fake(Controls):
    n = 0
    def update(self, events):
        self.n += 1
        self._pressed = self._held = {presses[self.n]} if self.n in presses else set()
        if self.n > 400:
            self.quit = True
m.Controls = Fake
m.run(sys.argv[1], ["main.py"])
"""


def test_frozen_time_does_not_count(install, home):
    """Arcade Box freezes a game while everybody is away."""
    game = install("""
        game.onUpdate(() => { settings.writeNumber("time", game.runtime()) })
        controller.A.onEvent(ControllerButtonEvent.Pressed, () => { settings.writeNumber("a", 1) })
    """)
    (game.folder / "main.py").write_text(PAUSED.replace("sys.argv[1]", "'_pygame'").replace("> 400", "> 200") % {
        n: "a" for n in range(150, 156, 2)})
    game.manifest.type, game.manifest.main = "pygame", "main.py"
    froze = []

    def playing(seconds, running):
        if not froze and seconds > 1:
            running.freeze()
            froze.append(seconds)
        elif len(froze) == 1 and seconds > froze[0] + 4:
            running.thaw()
            froze.append(seconds)
    assert play(game.id, game.folder, game.manifest, playing=playing) == "" and len(froze) == 2
    saved = json.loads((home / "saves" / game.id / "settings.json").read_text())
    assert 1000 < saved["time"] < 5000
    assert froze[1] - froze[0] > 4


def test_a_game_with_its_own_menu_can_still_be_left(install, home):
    """Brick Bro's own menu had no way out."""
    code = """
        settings.writeNumber("runs", settings.exists("runs") ? settings.readNumber("runs") + 1 : 1)
        let opened = 0
        controller.menu.onEvent(ControllerButtonEvent.Pressed, () => { opened++; settings.writeNumber("opened", opened) })
        game.onUpdate(() => { settings.writeNumber("time", game.runtime()) })
    """
    for name, then, opened, early in (
            ("game's own", {80: "down", 90: "a"}, "1", False),
            ("resume", {80: "a"}, None, False),
            ("exit", {80: "up", 90: "a"}, None, True)):
        game = install(code)
        for old in (home / "saves" / game.id).glob("*"):
            old.unlink()
        (game.folder / "main.py").write_text(PAUSED.replace("sys.argv[1]", "'_pygame'") % {20: "menu", **then})
        game.manifest.type, game.manifest.main = "pygame", "main.py"
        saved, error = run(game, home)
        assert not error and (str(saved["opened"]) if "opened" in saved else None) == opened, name
        assert (float(saved["time"]) < 1500) == early, name


@pytest.mark.parametrize("then, runs, stops_at", [
    ({}, 1, None),                                              # still paused
    ({80: "b"}, 1, None),                                       # resume
    ({80: "down", 90: "a"}, 2, None),                           # restart
    ({80: "up", 90: "a"}, 1, "early"),                          # exit
])
def test_pause_menu(install, home, tmp_path, then, runs, stops_at):
    game = install("""
        settings.writeNumber("runs", settings.exists("runs") ? settings.readNumber("runs") + 1 : 1)
        game.onUpdate(() => { settings.writeNumber("time", game.runtime()) })
        controller.B.onEvent(ControllerButtonEvent.Pressed, () => { settings.writeNumber("b", 1) })
    """)
    (game.folder / "main.py").write_text(PAUSED % {20: "menu", **then})
    game.manifest.type, game.manifest.main = "pygame", "main.py"
    (game.folder / "main.py").write_text((game.folder / "main.py").read_text().replace("sys.argv[1]", "'_pygame'"))
    saved, error = run(game, home)
    assert error == "" and saved["runs"] == runs and "b" not in saved
    if then == {}:
        assert saved["time"] < 1500         # the clock stood still
    elif not stops_at:
        assert saved["time"] > 4000

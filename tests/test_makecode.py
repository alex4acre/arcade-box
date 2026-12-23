import io
import json
import shutil
import zipfile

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

    def install(code, version="1", **pxt):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as z:
            z.writestr("r-main/pxt.json", json.dumps({**PXT, **pxt}))
            z.writestr("r-main/main.ts", code)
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
        "loops": "918,4", "lists": "6-18-4-14", "switch": "lowthreehigh", "closures": "0,3,6",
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
    ("let s = sprites.create(assets.image`hero`)", r"assets.image \(main.ts line 1\)"),
    ("\nmultiplayer.start()", r"multiplayer.*line 2"),
    ("let x = 1\nlet s = sprites.create(img`1`)\ns.fly()", r"s.fly \(main.ts line 3\)"),
    ("let x = (", r"line 1"),
    ("let a = 1, b = 2\nlabel: while (true) { break label }", "line 2"),
])
def test_unsupported_things_are_named(install, code, problem):
    install("let x = 1")
    with pytest.raises(ValueError, match=problem):
        install(code, version="2")
    assert library.installed_games()[0].version == "1"


def test_extensions_are_named(install):
    with pytest.raises(ValueError, match='"arcade-carnival" extension'):
        install("let x = 1", dependencies={"device": "*", "arcade-carnival": "github:x/y"})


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

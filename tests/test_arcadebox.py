import base64
import errno
import io
import json
import math
import random
import os
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile
from types import SimpleNamespace

import pygame
import pytest

from arcadebox import account, app as app_module, button, wifi
from arcadebox import bluetooth, github, health, library, rescue, sound, system, tv
from arcadebox import joycon as joycon_picture
from arcadebox.app import App
from arcadebox.paths import controls_file
from arcadebox.platforms import PLATFORMS
from arcadebox.play import play
from arcadebox.sdk import arcade_input, arcade_motion
from arcadebox.sdk.arcade_input import ACTIONS, EXTRAS, Controls, built_in

GOOD = {"name": "Good Game", "type": "pygame"}


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in files.items():
            z.writestr("repo-main/" + name, data if isinstance(data, str) else json.dumps(data))
    buffer.seek(0)
    return buffer


def install(files, folder="", version="1"):
    return library.install(make_zip(files), "me/repo", folder, version)


# --- library ---------------------------------------------------------------

def test_install_update_remove():
    gid = install({"game.json": GOOD, "main.py": "x = 1"})
    assert [(g.id, g.version) for g in library.installed_games()] == [(gid, "1")]
    install({"game.json": GOOD, "main.py": "x = 2"}, version="2")
    [game] = library.installed_games()
    assert game.version == "2" and (game.folder / "main.py").read_text() == "x = 2"
    library.remove(gid)
    assert library.installed_games() == []


def test_only_the_games_folder_is_installed():
    install({"games/a/game.json": GOOD, "games/a/main.py": "", "games/ab/x.py": "", "y.py": ""}, "games/a")
    [game] = library.installed_games()
    assert sorted(p.name for p in game.folder.iterdir()) == ["game.json", "main.py"]


@pytest.mark.parametrize("files, problem", [
    ({"game.json": GOOD, "main.py": "def oops(:"}, "line 1"),
    ({"game.json": GOOD}, "main.py is missing"),
    ({"main.py": ""}, "game.json is missing"),
    ({"game.json": "{nope", "main.py": ""}, "valid JSON"),
    ({"game.json": {"name": "M", "type": "tic80"}, "main.py": ""}, "aren't supported yet"),
    ({"game.json": {"name": "M", "main": "../../evil.py"}, "main.py": ""}, "outside"),
])
def test_bad_update_keeps_old_version(files, problem):
    install({"game.json": GOOD, "main.py": "x = 1"})
    with pytest.raises(ValueError, match=problem):
        install(files, version="2")
    [game] = library.installed_games()
    assert game.version == "1"
    assert len(list(library.games_dir().iterdir())) == 1


def test_zip_cannot_write_outside(home):
    install({"game.json": GOOD, "main.py": "", "../../../evil.py": "x"})
    assert not list(home.parent.rglob("evil.py"))


def test_recover_after_power_cut():
    gid = install({"game.json": GOOD, "main.py": ""})
    (library.games_dir() / gid).rename(library.games_dir() / f".old-{gid}")
    (library.games_dir() / ".new-half").mkdir()
    library.recover()
    assert [p.name for p in library.games_dir().iterdir()] == [gid]


# --- GitHub ----------------------------------------------------------------

class FakeGitHub:
    def __init__(self, monkeypatch):
        self.calls, self.fail = [], None
        self.files = {"games/a/game.json": GOOD, "games/a/main.py": "x = 1", "other.txt": "hi"}
        self.repo = {"full_name": "me/repo", "name": "repo", "default_branch": "main",
                     "private": False, "size": 5, "pushed_at": "t1"}
        self.version = "v1"
        monkeypatch.setattr(github, "open_url", self.open_url)

    def open_url(self, url):
        self.calls.append(url)
        if self.fail and self.fail in url:
            raise github.GitHubError("Can't reach GitHub.")
        if "/users/" in url:
            data = [self.repo]
        elif "/git/trees/" in url:
            data = {"sha": "root", "tree": [{"path": p, "type": "blob", "sha": p} for p in self.files]
                    + [{"path": "games", "type": "tree", "sha": "g"},
                       {"path": "games/a", "type": "tree", "sha": self.version}]}
        elif "codeload" in url:
            return make_zip(self.files)
        else:
            path = url.split("/main/")[1]
            if path not in self.files:
                raise github.NotFound("GitHub couldn't find that.")
            data = self.files[path]
        return io.BytesIO(json.dumps(data).encode())


def test_find_install_and_update(monkeypatch):
    fake = FakeGitHub(monkeypatch)
    [game] = github.find_games("me")
    assert (game.name, game.folder, game.version) == ("Good Game", "games/a", "v1")
    assert github.download_and_install(game) == library.installed_games()[0].id

    fake.calls.clear()
    github.find_games("me")
    assert len(fake.calls) == 1, "unchanged repositories come from the cache"

    fake.repo["pushed_at"], fake.version = "t2", "v2"
    [game] = github.find_games("me")
    assert game.version == "v2" != library.installed_games()[0].version


def test_new_repositories(monkeypatch):
    fake = FakeGitHub(monkeypatch)
    fake.repo["size"] = 0
    assert [g.name for g in github.find_games("me")] == ["Good Game"], "GitHub says 0 for a while"

    def nothing_there(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 409, "Conflict", {}, None)
    monkeypatch.undo()
    monkeypatch.setattr(urllib.request, "urlopen", nothing_there)
    assert github.scan_repo(fake.repo) == []


def test_sources():
    clean = github.clean_source
    assert clean(" https://github.com/Some-One/a.game/tree/main ") == "Some-One/a.game"
    assert clean("someone/game.git") == "someone/game" and clean("someone/") == "someone"
    assert all(map(github.valid_source, ["a", "a/b", "a/b.c_d-e"]))
    assert not any(map(github.valid_source, ["", "/b", "a/", "a/..", "a/b/c", "a/b?c", "a b/c"]))


def test_other_peoples_games(app, stick, monkeypatch):
    fake = FakeGitHub(monkeypatch)
    real = fake.open_url
    names = {"them": "Theirs", "one": "Just One"}

    def open_url(url):
        for name, title in names.items():
            repo = {**fake.repo, "full_name": f"{name}/repo", "language": "TypeScript"}
            if f"/users/{name}/" in url:
                work = {**repo, "full_name": f"{name}/work", "name": "work", "language": "C++"}
                return io.BytesIO(json.dumps([repo, work]).encode())
            if url.endswith(f"/repos/{name}/repo"):
                return io.BytesIO(json.dumps(repo).encode())
            assert f"{name}/work" not in url, "not worth a lookup"
            if f"/{name}/repo/main/" in url:
                return io.BytesIO(json.dumps({"name": title}).encode())
        if "nobody" in url:
            raise github.GitHubError("GitHub couldn't find that. Is the name right?")
        return real(url)
    monkeypatch.setattr(github, "open_url", open_url)

    def add(text, answer=1):
        app.choose_sources()
        next(act for label, act in app.dialog[1] if label.startswith("+"))()
        app.typing = text
        app.finish_typing()
        if app.dialog and "trust" in app.dialog[0]:
            app.dialog[1][answer][1]()
        app.dialog = None
        finish_job(app)

    app.refresh()
    finish_job(app)
    add("them", answer=0)
    assert app.others == [] and len(app.remote) == 1, "said no"
    add("them")
    assert app.others == ["them"] and "1 game found" in app.message[0]
    add("https://github.com/one/repo")
    add("Them")
    assert "already" in app.message[0]
    add("nobody")
    assert "couldn't find" in app.message[0]
    assert app.others == ["them", "one/repo"]
    assert sorted(g.name for g in app.remote) == ["Good Game", "Just One", "Theirs"]
    assert App(windowed=True).others == app.others, "remembered"

    # One of them being gone doesn't hide the others.
    names.pop("them")
    monkeypatch.setattr(github, "open_url", lambda url: (_ for _ in ()).throw(github.GitHubError("gone"))
                        if "/users/them/" in url else open_url(url))
    app.refresh()
    finish_job(app)
    assert app.message[0] == "them: gone" and len(app.remote) == 3
    app.remove_source("them")
    assert sorted(g.name for g in app.remote) == ["Good Game", "Just One"]


def test_offline_keeps_cached_list(monkeypatch):
    fake = FakeGitHub(monkeypatch)
    github.find_games("me")
    fake.repo["pushed_at"], fake.fail = "t2", "/git/trees/"
    with pytest.raises(github.GitHubError):
        github.find_games("me")
    assert [g.name for g in github.cached_games("ME")] == ["Good Game"]


def test_game_inside_a_game_is_not_listed():
    blobs = ["game.json", "levels/game.json"]
    tree = {"sha": "r", "tree": [{"path": p, "type": "blob", "sha": "s"} for p in blobs]}
    assert github.game_folders(tree) == {"": "r"}


def test_user_names():
    assert github.valid_user("some-one1")
    assert not any(map(github.valid_user, ["", "-a", "a/b", "a b", "a?x=1"]))


# --- playing ---------------------------------------------------------------

def run_game(code):
    gid = install({"game.json": GOOD, "main.py": code})
    [game] = library.installed_games()
    return gid, play(gid, game.folder, game.manifest)


def test_play_gives_games_controls_and_a_save_folder(home):
    gid, error = run_game("import os, pathlib, arcade_input\n"
                          "pathlib.Path(os.environ['ARCADE_SAVE_DIR'], 'best.txt').write_text('7')")
    assert error == ""
    library.remove(gid)
    assert (home / "saves" / gid / "best.txt").read_text() == "7"


def test_crash_is_reported():
    assert run_game("raise RuntimeError('boom')")[1] == "RuntimeError: boom"


def test_holding_menu_stops_the_game(monkeypatch):
    import subprocess
    import sys
    from arcadebox import play as module
    monkeypatch.setattr(module, "start_watcher", lambda env: subprocess.Popen(
        [sys.executable, "-c", "import sys, time; time.sleep(0.5); sys.exit(10)"], start_new_session=True))
    start = time.monotonic()
    assert run_game("import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(60)")[1] == ""
    assert time.monotonic() - start < 10


# --- controls --------------------------------------------------------------

class FakeStick:
    def __init__(self, guid="joycon", hats=0):
        self.guid, self.buttons, self.axes, self.hats = guid, [0] * 14, [0.0, 0.0, -1.0], [(0, 0)] * hats

    def get_guid(self): return self.guid
    def get_instance_id(self): return id(self)
    def get_name(self): return "Joy-Con (L)"
    def get_numbuttons(self): return len(self.buttons)
    def get_button(self, i): return self.buttons[i]
    def get_numaxes(self): return len(self.axes)
    def get_axis(self, i): return self.axes[i]
    def get_numhats(self): return len(self.hats)
    def get_hat(self, i): return self.hats[i]


@pytest.fixture
def stick(monkeypatch):
    stick = FakeStick()
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [stick])
    return stick


def test_press_and_hold(stick):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    controls = Controls()
    controls.update([])
    stick.buttons[0], stick.axes[0] = 1, -1.0
    controls.update([])
    assert controls.pressed("a") and controls.held("a") and controls.x == -1
    controls.update([])
    assert not controls.pressed("a") and controls.held("a")


def test_two_players(monkeypatch):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    left, right, new = FakeStick("left"), FakeStick("right"), FakeStick("left")
    sticks = [left, right]
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: list(sticks))
    controls = Controls()
    one, two = controls.players[:2]
    controls.update([])
    right.buttons[0], left.axes[0] = 1, -1.0
    controls.update([])
    assert two.pressed("a") and not two.x and not one.held("a") and one.x == -1
    assert controls.pressed("a") and controls.x == -1, "everybody together"

    # Player 1's controller goes to sleep and comes back.
    sticks[:] = [right]
    controls.update([pygame.event.Event(pygame.JOYDEVICEREMOVED)])
    assert not one.connected and one.x == 0 and two.held("a") and not two.pressed("a")
    sticks[:] = [right, new]
    controls.update([pygame.event.Event(pygame.JOYDEVICEADDED)])
    assert one.stick is new and two.stick is right


def test_two_players_on_a_keyboard(monkeypatch):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [])
    controls = Controls()
    controls.update([])
    controls.update([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_u)])
    assert controls.players[1].pressed("a") and not controls.players[0].pressed("a")
    controls.update([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z)])
    assert controls.players[0].pressed("a") and not controls.players[1].pressed("a")


# --- the app ---------------------------------------------------------------

REAL_WIFI_STATUS = wifi.status


@pytest.fixture
def app(monkeypatch, stick):
    monkeypatch.setattr(system, "guess_github_user", lambda: "me")
    monkeypatch.setattr(system, "pi_updates", lambda: None)
    monkeypatch.setattr(bluetooth, "status", lambda: ("", 1))
    monkeypatch.setattr(bluetooth, "let_controllers_back", lambda: True)
    monkeypatch.setattr(bluetooth, "disconnect_controllers", lambda: None)
    monkeypatch.setattr(tv, "devices", lambda: [])
    monkeypatch.setattr(sound, "status", lambda: ([], "No sound here"))
    monkeypatch.setattr(wifi, "status", lambda: wifi.Status("No Wi-Fi here"))
    monkeypatch.setattr(button, "open_pin", lambda: None)
    FakeGitHub(monkeypatch)
    controls_file().parent.mkdir(exist_ok=True)
    controls_file().write_text(json.dumps({"joycon": {
        "up": ["button", 10], "down": ["button", 11], "left": ["button", 12], "right": ["button", 13],
        "a": ["button", 0], "b": ["button", 1], "menu": ["button", 2]}}))
    app = App(windowed=True)
    app.frame()
    return app


def all_rows(app):
    """Everything in System, whatever category it's in."""
    return [row for _, rows in app.categories().values() for row in rows] + [r for r in app.system_rows() if r[0] not in app.categories()]


def open_row(app, stick, label):
    """Go to it in System like a player would, and press A."""
    app.in_system, app.category = True, next((n for n, (_, rows) in app.categories().items() if label in [r[0] for r in rows]), None)
    app.row = [r[0] for r in app.system_rows()].index(label)
    press(app, stick, 0)


def press(app, stick, button):
    stick.buttons[button] = 1
    app.frame()
    stick.buttons[button] = 0
    app.frame()


def finish_job(app):
    deadline = time.monotonic() + 10
    while app.job and time.monotonic() < deadline:
        app.frame()
    assert not app.job


def test_the_window_stays_until_the_game_has_one(app, monkeypatch):
    install({"game.json": GOOD, "main.py": """
import sys, time, pygame, helper
time.sleep(0.7)
pygame.init()
pygame.display.set_mode((64, 64))
time.sleep(0.5)
assert sys.argv[0].endswith("main.py") and __name__ == "__main__"
""", "helper.py": ""})
    app.reload_games()
    seen, quit = [], pygame.display.quit
    monkeypatch.setattr(app, "draw_working", lambda text, waited: seen.append((text, waited)))
    monkeypatch.setattr(pygame.display, "quit", lambda: seen.append("closed") or quit())
    app.start_game(app.games[0])
    assert "closed" not in seen, "it stays open behind the game, so the desktop doesn't show afterwards"
    assert len(seen) > 5 and seen[0][0] == "Starting Good Game..." and seen[-1][1] > 0.6
    assert app.message[0] == "" and pygame.display.get_init()


def test_converts_again_before_playing(app, monkeypatch):
    """After an update a MakeCode game is converted again, with Bigfoot on the screen."""
    makecode, game = PLATFORMS["makecode"], SimpleNamespace(folder="x", manifest=SimpleNamespace(name="Hop", type="makecode"))
    started, go = [], threading.Event()
    monkeypatch.setattr(app, "start_game", started.append)
    monkeypatch.setattr(makecode, "ready", lambda folder: False)
    monkeypatch.setattr(makecode, "build", lambda folder, manifest: go.wait(10))
    drawn = []
    monkeypatch.setattr(app_module.bigfoot, "walking", lambda now: drawn.append(now) or pygame.Surface((240, 132)))
    app.play(game)
    app.frame()
    assert not drawn and not started        # nothing flashes up for quick work
    app.job.since -= 1
    app.frame()
    assert drawn and not started
    go.set()
    finish_job(app)
    assert started == [game]

    def fail(folder, manifest):
        raise ValueError("no luck")
    monkeypatch.setattr(makecode, "build", fail)
    app.play(game)
    finish_job(app)
    assert "no luck" in app.message[0] and len(started) == 1


def test_whole_trip_with_only_a_controller(app, stick, monkeypatch):
    app.user = "me"
    app.reload_games()
    assert app.shelf.title == "me" and not app.shelf.entries
    press(app, stick, 0)            # look on GitHub
    finish_job(app)
    assert [e.name for e in app.shelf.entries] == ["Good Game"]
    assert app.status(app.shelf.entries[0])[0] == "Not installed yet"
    press(app, stick, 0)
    assert [label for label, _ in app.dialog[1]] == ["Install", "Cancel"]
    press(app, stick, 0)
    finish_job(app)
    assert [g.manifest.name for g in app.games] == ["Good Game"]
    played = []
    monkeypatch.setattr("arcadebox.app.play", lambda *a: played.append(a[0]) or "")
    press(app, stick, 0)
    assert [label for label, _ in app.dialog[1]] == ["Play", "Uninstall", "Cancel"]
    press(app, stick, 0)
    assert len(played) == 1
    app.shelf.entries[0].remote.version = "newer"
    assert app.status(app.shelf.entries[0])[0] == "Update available"
    press(app, stick, 0)
    assert [label for label, _ in app.dialog[1]][:2] == ["Play", "Update"]
    press(app, stick, 11)
    press(app, stick, 11)
    press(app, stick, 0)            # uninstall
    press(app, stick, 0)            # asks first, on Cancel
    assert len(app.games) == 1 and not app.dialog
    press(app, stick, 0)
    press(app, stick, 11)
    press(app, stick, 11)
    press(app, stick, 0)
    press(app, stick, 11)
    press(app, stick, 0)
    assert app.games == [] and len(app.shelf.entries) == 1
    press(app, stick, 2)            # MENU: System
    assert app.in_system
    for _ in range(6):
        press(app, stick, 11)
    press(app, stick, 0)            # exit
    assert not app.running


def remote(name, repo="me/", kind="pygame", version="1"):
    return github.RemoteGame(repo + name, "main", "", version, name, "", kind)


def test_shelves(app, stick, monkeypatch):
    lists = {"me": [remote("a"), remote("b"), remote("c")], "them/x": [remote("x", "them/")], "none": []}
    monkeypatch.setattr(github, "cached_games", lambda source: list(lists[source]))
    install({"game.json": {"name": "Lost"}, "main.py": ""})     # from me/repo, which isn't listed
    app.user, app.others = "me", ["them/x", "none"]
    app.reload_games()
    assert [(s.title, len(s.entries)) for s in app.shelves] == [("me", 3), ("x", 1), ("none", 0), ("On this Pi", 1)]

    def chosen():
        return app.shelf.entries[app.pick()].name
    assert chosen() == "a"
    press(app, stick, 13)
    assert chosen() == "b"
    press(app, stick, 11)
    assert app.shelf.title == "x"
    press(app, stick, 13)
    assert chosen() == "x"
    press(app, stick, 11)
    assert app.shelf.title == "none"
    press(app, stick, 11)
    assert chosen() == "Lost"
    press(app, stick, 11)
    assert chosen() == "b", "remembered, and around the end"
    lists["me"].insert(0, remote("0"))
    app.reload_games()
    assert chosen() == "b", "stays on the same game"
    del lists["me"][2]
    app.reload_games()
    assert chosen() == "a" or chosen() == "c"
    app.go_to(0)
    press(app, stick, 12)
    assert chosen() == "c", "around the end"
    app.others = []
    app.shelf_key = "them/x"
    app.reload_games()
    assert app.shelf.title == "me"
    app.frame()


def test_menu_does_not_open_system_after_leaving_a_game(app, stick, monkeypatch):
    install({"game.json": GOOD, "main.py": ""})
    app.reload_games()

    def leave(*args):
        stick.buttons[2] = 1        # MENU is held to leave
        return ""
    monkeypatch.setattr(app_module, "play", leave)
    app.start_game(app.games[0])
    app.frame()
    app.frame()
    assert not app.in_system
    stick.buttons[2] = 0
    app.frame()
    press(app, stick, 2)
    assert app.in_system


def test_menu_music(app, stick, monkeypatch):
    music, busy = app_module.music, []
    monkeypatch.setattr(music, "_playing", False)
    app.music_at = 0
    app.play_music()
    assert music._playing and pygame.mixer.music.get_busy()
    install({"game.json": GOOD, "main.py": ""})
    app.reload_games()
    monkeypatch.setattr(app_module, "play", lambda *a: busy.append(pygame.mixer.get_init()) or "")
    app.start_game(app.games[0])
    assert busy == [None], "the game gets the sound"
    app.play_music()
    assert music._playing
    app.start_job(lambda progress: time.sleep(0.2), lambda _: None, silent=True)
    app.play_music()
    assert not music._playing
    finish_job(app)
    app.play_music()
    assert music._playing
    for _ in range(3):
        open_row(app, stick, "Menu music")
    assert app.music == "Off" and not music._playing
    app.play_music()
    assert not music._playing and App(windowed=True).music == "Off"
    open_row(app, stick, "Menu music")
    app.play_music()
    app.fall_asleep()
    assert app.music == "Quiet" and not music._playing


ART = """namespace art {
    export const TILE = img`
        %s
    `
    export const SANTA = img`
        %s
    `
}""" % ("\n".join(["1 2 3 4 5 6 7 8 9 a b c"] * 12), "\n".join([". . . . . . . . . . . ."] + [". 2 2 2 5 5 5 8 8 8 8 ."] * 9))


def test_pictures(monkeypatch, app):
    from arcadebox import icons
    files = {"pxt.json": json.dumps({"files": ["main.ts", "art.ts", "../x.ts"]}), "art.ts": ART, "main.ts": "x" * 200000}
    asked = []

    def read(path):
        asked.append(path)
        if path not in files:
            raise FileNotFoundError(path)
        return files[path].encode() if isinstance(files[path], str) else files[path]
    picture = icons.find("makecode", "Santa Dash", read)
    assert picture.get_size() == (10, 9) and picture.get_at((0, 0))[:3] == (255, 33, 33)
    assert "../x.ts" not in asked

    # From the asset editor: two bytes of colors for each column of 8
    data = b"\x87\x04" + bytes([8, 0, 8, 0, 0, 0]) + bytes([0x21, 0x21, 0x35, 0x35] * 8)
    files["pxt.json"] = json.dumps({"files": ["images.g.jres"]})
    files["images.g.jres"] = json.dumps({"*": {"mimeType": "image/x-mkcd-f4"}, "image1": {
        "data": base64.b64encode(data).decode(), "displayName": "hero"}, "bad": {"data": "!"}})
    picture = icons.find("makecode", "Hop", read)
    assert picture.get_size() == (8, 8)
    assert [picture.get_at((0, y))[:3] for y in (0, 1)] == [(255, 255, 255), (255, 33, 33)]

    files["icon.png"] = b"not a picture"
    assert icons.find("makecode", "Hop", read).get_size() == (8, 8)
    buffer = io.BytesIO()
    pygame.image.save(pygame.Surface((30, 20)), buffer, "x.png")
    files["icon.png"] = buffer.getvalue()
    assert icons.find("pygame", "Hop", read).get_size() == (30, 20)
    assert icons.find("pygame", "Hop", lambda path: (_ for _ in ()).throw(FileNotFoundError())) is None

    # One odd game doesn't stop the rest.
    monkeypatch.setattr(github, "fetch_file", lambda game, path: read(path) if "ok" in game.repo else 1 / 0)
    icons.find_missing([remote("odd"), remote("ok")])
    assert icons.icon_file(remote("ok").id, "1").stat().st_size

    # Kept until the game changes. Being offline isn't the same as having none.
    game = remote("hop", version="1")
    monkeypatch.setattr(github, "fetch_file", lambda game, path: (_ for _ in ()).throw(github.GitHubError("offline")))
    icons.find_missing([game])
    assert not icons.icon_file(game.id, "1").exists()
    monkeypatch.setattr(github, "fetch_file", lambda game, path: read(path))
    icons.find_missing([game])
    assert icons.icon_file(game.id, "1").stat().st_size
    del files["icon.png"]
    game.version = "2"
    icons.find_missing([game])
    assert not icons.icon_file(game.id, "1").exists() and icons.icon_file(game.id, "2").stat().st_size == 0
    from arcadebox.shelves import CARD, Entry
    assert app.card(Entry(game)).get_size() == CARD


def test_type_a_name_with_the_controller(app, stick):
    app.in_system, app.user = True, ""
    app.frame()
    open_row(app, stick, "GitHub name")
    press(app, stick, 13)
    press(app, stick, 0)
    assert app.typing == "b"
    press(app, stick, 10)
    press(app, stick, 0)
    assert app.typing is None and app.user == "b"


def test_enter_finishes_typing_without_reopening(app, monkeypatch):
    app.in_system = True
    app.edit_name()
    keys = {pygame.K_RETURN: True}
    monkeypatch.setattr(pygame.key, "get_pressed", lambda: type("K", (), {"__getitem__": lambda s, k: keys.get(k, False)})())
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="\r"))
    app.frame()
    app.frame()
    app.frame()
    assert app.typing is None


def test_controller_setup(app, stick, monkeypatch):
    stick.guid = "sideways"
    script = iter([("axes", 1, -1.0), ("axes", 1, 1.0), ("axes", 0, -1.0), ("axes", 0, 1.0),
                   ("buttons", 3, 1), ("buttons", 3, 1), ("buttons", 5, 1), ("buttons", 8, 1),
                   ("buttons", 9, 1), ("buttons", 3, 1)])      # X, then A to finish
    state = {"n": 0, "undo": None}

    def tick(_):
        state["n"] += 1
        if state["undo"]:
            kind, i = state["undo"]
            getattr(stick, kind)[i] = 0
            state["undo"] = None
        elif state["n"] % 2:
            step = next(script, None)
            if step:
                getattr(stick, step[0])[step[1]] = step[2]
                state["undo"] = step[:2]
    app.clock = type("Clock", (), {"tick": staticmethod(tick)})()
    app.setup_controller()
    saved = json.loads(controls_file().read_text())
    assert saved["sideways"] == {"up": ["axis", 1, -1], "down": ["axis", 1, 1], "left": ["axis", 0, -1],
                                 "right": ["axis", 0, 1], "a": ["button", 3], "b": ["button", 5],
                                 "menu": ["button", 8], "x": ["button", 9]}
    assert app.controls.has("x") and app.controls.players[0].has("x") and not app.controls.has("y")
    assert "joycon" in saved


def test_autostart(app):
    app.toggle_autostart()
    assert "run.sh" in system.autostart_file().read_text()
    app.toggle_autostart()
    assert not system.autostart_on()


# --- updating --------------------------------------------------------------

@pytest.fixture
def checkout(tmp_path, monkeypatch):
    """A copy of Arcade Box that is one version behind. Returns (folder, publish)."""
    def git(folder, *args):
        subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       check=True, capture_output=True)
    source, copy = tmp_path / "source", tmp_path / "copy"
    (source / "arcadebox").mkdir(parents=True)
    git(tmp_path, "init", "-q", "source")

    def publish(app="", install="touch installed"):
        (source / "arcadebox" / "app.py").write_text(app)
        (source / "install.sh").write_text(install)
        git(source, "add", "-A")
        git(source, "commit", "-q", "--allow-empty", "-m", "x")
    publish("old = 1")
    git(tmp_path, "clone", "-q", "source", "copy")
    monkeypatch.setattr(system, "APP_DIR", copy)
    monkeypatch.setattr(system, "missing_packages", lambda: False)
    return copy, publish


def test_update_downloads_installs_and_restarts(checkout):
    copy, publish = checkout
    assert not system.update_ready()
    assert system.update_app() == (False, "Arcade Box is already up to date.")
    publish("new = 1")
    assert system.update_ready()
    assert system.update_app() == (True, "Updated!")
    assert (copy / "installed").exists() and "new" in (copy / "arcadebox" / "app.py").read_text()
    assert not system.update_ready()


def test_update_is_downloaded_before_it_is_installed(checkout):
    copy, publish = checkout
    publish("new = 1")
    assert system.update_ready()
    assert (copy / "arcadebox" / "app.py").read_text() == "old = 1", "not installed yet"
    source = copy.parent / "source"
    source.rename(copy.parent / "gone")     # no internet
    assert system.update_ready()
    assert system.update_app() == (True, "Updated!")
    assert (copy / "arcadebox" / "app.py").read_text() == "new = 1"
    assert not system.update_ready()
    assert system.update_app() == (False, "Couldn't update. Check the internet connection.")


def test_installs_an_even_newer_one(checkout):
    copy, publish = checkout
    publish("new = 1")
    assert system.update_ready()
    publish("newer = 1")
    assert system.update_app() == (True, "Updated!")
    assert (copy / "arcadebox" / "app.py").read_text() == "newer = 1"


def test_update_leaves_changed_files_alone(checkout):
    copy, publish = checkout
    publish("new = 1")
    (copy / "arcadebox" / "app.py").write_text("mine = 1")
    restart, message = system.update_app()
    assert not restart and "changed" in message
    assert (copy / "arcadebox" / "app.py").read_text() == "mine = 1"


def test_broken_update_is_undone(checkout):
    copy, publish = checkout
    publish("def oops(:")
    restart, message = system.update_app()
    assert not restart and "kept" in message
    assert (copy / "arcadebox" / "app.py").read_text() == "old = 1"


def test_update_that_needs_a_password_says_what_to_run(checkout):
    _, publish = checkout
    publish("new = 1", install="exit 1")
    restart, message = system.update_app()
    assert not restart and "install.sh" in message


@pytest.fixture
def rescued(checkout, monkeypatch):
    """Runs the update that comes before the app, on that copy."""
    copy, publish = checkout
    monkeypatch.setattr(rescue, "APP_DIR", copy)
    monkeypatch.setattr(rescue, "ONLINE_WAIT", 0)
    return copy, publish, copy / "arcadebox" / "app.py", lambda: rescue.update(threading.Event())


def test_update_before_the_app(rescued):
    copy, publish, app_file, update = rescued
    assert update() == "up to date"
    publish("new = 1")
    (copy / ".git" / "index.lock").touch()      # the plug was pulled last time
    assert update() == "updated" and app_file.read_text() == "new = 1" and (copy / "installed").exists()
    publish("def oops(:")
    assert "old one was kept" in update() and app_file.read_text() == "new = 1"
    publish("newer = 1", install="exit 1")
    assert "didn't finish" in update() and app_file.read_text() == "newer = 1"


def test_a_version_that_does_not_open_is_replaced(rescued):
    copy, publish, app_file, update = rescued
    app_file.write_text("mine = 1")
    publish("new = 1")
    assert "changed on this Pi" in update() and app_file.read_text() == "mine = 1", "it works, so leave it"
    app_file.write_text("damaged by a power cut(")     # another size, or Python uses its saved copy
    assert update() == "updated" and app_file.read_text() == "new = 1"
    stash = subprocess.run(["git", "-C", str(copy), "stash", "show", "-p"], capture_output=True, text=True).stdout
    assert "damaged by a power cut(" in stash, "nothing is lost"
    app_file.write_text("damaged again(")
    assert update() == "updated" and app_file.read_text() == "new = 1", "also without a newer version"


def test_update_before_the_app_offline(rescued, monkeypatch):
    copy, publish, app_file, update = rescued
    subprocess.run(["git", "-C", str(copy), "remote", "set-url", "origin", str(copy / "gone")], check=True)
    assert "couldn't reach" in update()
    skip = threading.Event()
    skip.set()
    monkeypatch.setattr(rescue, "ONLINE_WAIT", 60)
    assert rescue.update(skip) == "skipped"


def test_only_once_after_the_pi_starts(home, tmp_path, monkeypatch):
    boot = tmp_path / "boot_id"
    monkeypatch.setattr(rescue, "BOOT_ID", boot)
    assert not rescue.first_time(), "not Linux"
    boot.write_text("one")
    assert rescue.first_time() and not rescue.first_time()
    boot.write_text("two")
    seen = []
    monkeypatch.setattr(rescue, "update", lambda skip, say: say("Hi", True) or skip.wait(10) and seen.append("skipped") or "done")
    monkeypatch.setattr(rescue.sys, "argv", ["x", "--windowed"])
    threading.Timer(1, lambda: pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z))).start()
    rescue.main()
    assert seen == ["skipped"] and "done" in (home / "logs" / "start-update.log").read_text()
    boot.write_text("three")
    monkeypatch.setattr(rescue, "show", lambda *a: 1 / 0)
    monkeypatch.setattr(rescue, "update", lambda skip, say: seen.append("no screen") or "done")
    rescue.main()
    assert seen[-1] == "no screen"


def test_update_at_start_setting(app, stick, monkeypatch, tmp_path):
    monkeypatch.setattr(rescue, "BOOT_ID", tmp_path / "boot_id")
    (tmp_path / "boot_id").write_text("one")
    open_row(app, stick, "Update automatically")
    assert not app.auto_update and not rescue.first_time() and not App(windowed=True).auto_update
    open_row(app, stick, "Update automatically")
    assert rescue.first_time()


def test_updates_while_asleep(app, stick, monkeypatch):
    ready, results, go, ran = [False], [(True, "Updated!")], threading.Event(), []
    monkeypatch.setattr(system, "update_ready", lambda: ran.append("look") or ready[0])
    monkeypatch.setattr(system, "update_app", lambda progress: go.wait(10) and ran.append("install") or results[0])

    def sleep():
        app.fall_asleep()
        app.frame()
        app.frame()
        app.update_asleep()
        assert not app.sleep_update, "not at once"
        app.sleep_update_at = 0
        app.update_asleep()

    def settle():
        deadline = time.monotonic() + 5
        while app.sleep_update and time.monotonic() < deadline:
            app.update_asleep()
            app.frame()
    sleep()
    settle()
    app.update_asleep()
    assert ran == ["look"] and app.asleep and app.running and not app.sleep_update, "nothing new, and not again for hours"

    # Somebody comes back during an install, which then didn't work out.
    press(app, stick, 11)
    ready[0], results[0] = True, (False, "Kept the old one")
    sleep()
    assert app.sleep_update.installing.wait(5)
    press(app, stick, 11)
    assert not app.asleep and app.job and app.running
    go.set()
    finish_job(app)
    assert app.running and app.message[0] == "Kept the old one"

    results[0] = (True, "Updated!")
    app.auto_update = False
    sleep()
    assert not app.sleep_update
    app.auto_update = True
    app.update_asleep()
    settle()
    assert app.restart and app.asleep and not app.running
    seen = []
    monkeypatch.setattr(system, "restart", lambda: seen.append(1))
    monkeypatch.setattr(pygame, "quit", lambda: None)
    monkeypatch.setenv("ARCADE_ASLEEP", "")
    app.run()

    again = App(windowed=True)
    assert seen and again.asleep and "ARCADE_ASLEEP" not in app_module.os.environ
    pygame.event.post(pygame.event.Event(pygame.JOYDEVICEADDED, device_index=0))
    again.frame()
    assert again.asleep, "a controller that was there all along"
    assert not any(again.screen.get_at((x, y))[:3] != (0, 0, 0) for x in range(0, 640, 5) for y in range(0, 360, 5))
    again.settled_at = 0
    pygame.event.post(pygame.event.Event(pygame.JOYDEVICEADDED, device_index=0))
    again.frame()
    assert not again.asleep and not App(windowed=True).asleep


def test_nobody_waits_for_an_update_that_has_not_begun(app, stick, monkeypatch):
    go = threading.Event()
    monkeypatch.setattr(system, "update_ready", lambda: go.wait(10))
    monkeypatch.setattr(system, "update_app", lambda progress: 1 / 0)
    app.fall_asleep()
    app.frame()
    app.sleep_update_at = 0
    app.update_asleep()
    update = app.sleep_update
    app.frame()
    press(app, stick, 11)
    assert not app.asleep and not app.job
    go.set()
    assert update.results.get(timeout=5) == ((False, ""), "")


def test_update_alert_and_menu(app, monkeypatch):
    monkeypatch.setattr(system, "update_ready", lambda: True)
    app.check_for_update()
    deadline = time.monotonic() + 5
    while not app.update_ready and time.monotonic() < deadline:
        app.frame()
    [(_, note, action)] = [r for r in all_rows(app) if r[0] == "Update and restart"]
    assert note == "Downloaded"
    monkeypatch.setattr(system, "update_app", lambda progress: (True, "Updated!"))
    action()
    finish_job(app)
    assert app.restart and not app.running


def test_games_are_checked_in_the_background(app, monkeypatch):
    def game(name, version):
        return github.RemoteGame("me/" + name, "main", "", version, name, "", "pygame")

    found = [game("b", "1")]
    monkeypatch.setattr(github, "cached_games", lambda user: list(found))
    looks = []

    def find(user, progress=None, everything=True):
        looks.append(user)
        if len(looks) > 1:
            raise github.GitHubError("offline")
        found[:] = [game("a", "1"), game("b", "2")]
    monkeypatch.setattr(github, "find_games", find)

    def look():
        app.look_at = 0
        app.check_for_games()
        deadline = time.monotonic() + 5
        while app.looking and time.monotonic() < deadline:
            app.frame()
            app.check_for_games()
        assert not app.looking

    app.user = "me"
    app.reload_games()
    app.go_to(0)
    app.check_for_games()
    assert not looks, "not until an hour has passed"
    look()
    assert app.shelf.entries[app.pick()].id == found[1].id, "stays on the same game"
    app.message = ("", app.message[1])
    look()
    app.check_for_games()
    assert len(looks) == 2 and not app.message[0] and app.running


def test_swap_players(app, stick, monkeypatch):
    def players():
        return [r for r in all_rows(app) if r[0].startswith("Player 1")]
    assert not players(), "only with two controllers"
    other = FakeStick("other")
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [stick, other])
    app.controls.reload()
    for expected in (other, stick):
        players()[0][2]()
        assert app.controls.players[0].stick is expected
        app.frame()
    other.guid = stick.guid
    players()[0][2]()
    assert "same" in app.message[0]


# --- Bluetooth -------------------------------------------------------------

class FakeBluetooth:
    """A Pi that can hear a TV and a Joy-Con."""
    adapter = "/org/bluez/hci0"

    def __init__(self, monkeypatch, **joycon):
        self.calls, self.searching = [], False
        self.pi = {"Powered": False, "Discovering": False}
        self.joycon = {"Name": "Joy-Con (R)", "Class": 0x2508, "RSSI": -40, **joycon}
        monkeypatch.setattr(bluetooth, "_busctl", self.busctl)
        monkeypatch.setattr(bluetooth, "_objects", self.objects)
        monkeypatch.setattr(bluetooth, "INPUT_DEVICES", "/nowhere")
        monkeypatch.setattr(bluetooth.shutil, "which", lambda name: None if name == "rfkill" else name)
        monkeypatch.setattr(bluetooth, "_Search", lambda: self)

    def start(self): self.searching = self.pi["Discovering"] = True
    def send(self, *commands): self.pi["Discovering"] = False
    def close(self): self.calls.append("closed")

    def objects(self):
        found = {self.adapter: {"org.bluez.Adapter1": self.pi}}
        if self.searching:
            found["/tv"] = {"org.bluez.Device1": {"Name": "TV", "Class": 0x8043C, "RSSI": -50}}
        if self.joycon and (self.searching or self.joycon.get("Paired")):
            found[self.adapter + "/dev_1"] = {"org.bluez.Device1": dict(self.joycon)}
        return found

    def busctl(self, kind, _, path, interface, what, *args, timeout=0):
        self.calls.append(what)
        if kind == "set-property":
            (self.pi if path == self.adapter else self.joycon)[what] = True
        elif what == "Pair":
            self.joycon["Paired"] = True
        elif what == "Connect" and "Pair" not in self.calls:
            return False, "Failed"          # it only knows its old Switch
        elif what == "Connect":
            self.joycon["Connected"] = True
        elif what == "RemoveDevice":
            self.joycon.pop("Paired")
        return True, ""


@pytest.mark.parametrize("before, calls", [
    ({}, ["Powered", "Trusted", "Pair", "Connect", "closed"]),
    ({"Paired": True}, ["Powered", "Trusted", "Connect", "RemoveDevice", "Trusted", "Pair", "Connect", "closed"]),
])
def test_add_a_controller(monkeypatch, before, calls):
    fake = FakeBluetooth(monkeypatch, **before)
    assert bluetooth.add_controller(lambda text: None, threading.Event(), seconds=9) == "Joy-Con (R)"
    assert fake.calls == calls


def test_controllers_can_come_back_after_a_restart(monkeypatch):
    monkeypatch.setattr(bluetooth.time, "sleep", lambda s: None)
    fake = FakeBluetooth(monkeypatch, Paired=True)      # with the desktop's menu
    assert bluetooth.let_controllers_back()
    assert fake.calls == ["Powered", "Trusted"] and fake.joycon["Trusted"]
    assert bluetooth.let_controllers_back() and len(fake.calls) == 2, "nothing left to do"

    fake = FakeBluetooth(monkeypatch)
    assert bluetooth.let_controllers_back() and not fake.calls, "Bluetooth stays off if there's nothing to come back"
    monkeypatch.setattr(bluetooth, "_objects", lambda: {})
    assert not bluetooth.let_controllers_back(), "the Pi is still starting"

    def not_running():
        raise bluetooth.BluetoothError("Bluetooth isn't running on this Pi.")
    monkeypatch.setattr(bluetooth, "_objects", not_running)
    assert not bluetooth.let_controllers_back(), "try again later"


def test_finder_keeps_looking(monkeypatch):
    monkeypatch.setattr(bluetooth.Finder, "PAUSE", 0.01)
    tries = []

    def add(progress, stop, seconds):
        tries.append(seconds)
        if len(tries) == 1:
            raise bluetooth.BluetoothError("No new controller found.")
        if len(tries) == 2:
            raise ValueError("surprise")
        progress("Found Joy-Con (L). Connecting...")
        return "Joy-Con (L)"
    monkeypatch.setattr(bluetooth, "add_controller", add)
    problems = ["Bluetooth isn't running on this Pi."]      # just after the start
    monkeypatch.setattr(bluetooth, "status", lambda: (problems.pop() if problems else "", 0))
    finder = bluetooth.Finder()
    finder.thread.join(5)
    assert finder.found == "Joy-Con (L)" and len(tries) == 3


@pytest.fixture
def no_controller(app, stick, monkeypatch):
    """Returns (unplugged, a list with every Finder). Nobody has touched it for a while."""
    finders = []

    class Finder(SimpleNamespace):
        def __init__(self, quick=False):
            super().__init__(stop=threading.Event(), text="Searching... 9", found="", useful=True, connecting=False,
                             tried=False, quick=quick, alive=True)
            self.thread = SimpleNamespace(is_alive=lambda: self.alive and not self.stop.is_set())
            finders.append(self)
    monkeypatch.setattr(bluetooth, "Finder", Finder)
    monkeypatch.setattr(pygame.event, "get", lambda *_: [])
    app.controls.sticks = []
    return finders


def test_looks_for_a_controller_when_there_is_none(app, stick, no_controller):
    app.frame()
    assert not no_controller, "not at once: one may be on its way"
    app.find_at = 0
    app.frame()
    [finder] = no_controller
    assert app.finding()
    app.draw()
    app.controls.sticks = [stick]       # one that was here before
    app.frame()
    assert finder.stop.is_set() and not app.finding()
    for _ in range(3):
        app.frame()
    assert app.finder is None and len(no_controller) == 1


def test_short_looks_for_another_controller(app, stick, no_controller, monkeypatch):
    app.controls.sticks = [stick]
    app.another_at = 0
    app.frame()
    [look] = no_controller
    assert look.quick and not app.finding(), "the screen stays as it is"
    stick.buttons[13] = 1
    app.frame()
    assert look.stop.is_set(), "no lag while somebody uses the menus"
    stick.buttons[13] = 0
    app.frame()
    app.frame()
    assert app.finder is None and len(no_controller) == 1 and app.another_at > time.monotonic() + 10
    app.another_at = 0
    app.dialog = ("Sure?", [("No", lambda: None)])
    app.frame()
    app.dialog, app.another_at = None, 0
    assert len(no_controller) == 1
    app.frame()
    look = no_controller[1]
    look.connecting, look.tried, look.text = True, True, "Found Joy-Con (R). Connecting..."
    app.frame()
    assert app.message[0] == look.text and not look.stop.is_set()
    new = FakeStick()
    app.controls.sticks = [stick, new]
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [stick, new])
    look.found, look.connecting, look.alive = "Joy-Con (R)", False, False
    app.frame()
    assert app.message[0] == "Joy-Con (R) is connected and ready to play." and app.finder is None


def test_a_short_look_that_fails(app, stick, no_controller):
    app.controls.sticks = [stick]
    app.another_at = 0
    app.frame()
    look = no_controller[0]
    look.alive, look.text = False, "No new controller found."
    app.say("")
    app.frame()
    assert app.message[0] == "", "nobody asked"
    app.another_at = 0
    app.frame()
    look = no_controller[1]
    look.alive, look.tried, look.text = False, True, "Joy-Con (R) didn't pair."
    app.frame()
    assert app.message[0] == "Joy-Con (R) didn't pair."
    app.controls.sticks = [FakeStick() for _ in range(4)]
    app.another_at = 0
    app.frame()
    assert len(no_controller) == 2, "everybody is here"


def test_a_short_look_leaves_bluetooth_off(monkeypatch):
    fake = FakeBluetooth(monkeypatch)
    look = bluetooth.Finder(quick=True)
    look.thread.join(5)
    assert not look.thread.is_alive() and not look.found and fake.calls == []
    fake.pi["Powered"] = True
    look = bluetooth.Finder(quick=True)
    look.thread.join(9)
    assert look.found == "Joy-Con (R)" and look.tried


def test_found_controller_is_ready(app, stick, no_controller):
    app.find_at = 0
    app.frame()
    [finder] = no_controller
    finder.connecting, app.controls.sticks = True, [stick]
    app.frame()
    assert not finder.stop.is_set(), "it's still pairing that one"
    finder.found, finder.connecting = "Joy-Con (L)", False
    app.frame()
    assert app.finder is None and app.message[0] == "Joy-Con (L) is connected and ready to play."


def test_a_key_stops_looking(app, stick, no_controller, monkeypatch):
    app.find_at = 0
    app.frame()
    before = app.in_system
    monkeypatch.setattr(pygame.event, "get", lambda *_: [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB)])
    app.frame()
    assert no_controller[0].stop.is_set() and app.in_system == before and app.find_at > time.monotonic() + 200


def test_sleeps_while_looking(app, stick, no_controller):
    app.find_at = 0
    app.frame()
    app.active_at = -10 ** 6
    app.frame()
    assert app.asleep and no_controller[0].stop.is_set()
    app.frame()
    assert len(no_controller) == 1


def test_reads_what_real_devices_send(monkeypatch):
    # The maker's data (a{qv}) is what busctl's JSON can't write.
    text = ('a{oa{sa{sv}}} 2 "/org/bluez/hci0" 1 "org.bluez.Adapter1" 2 "Powered" b true "Class" u 0 '
            '"/org/bluez/hci0/dev_1" 1 "org.bluez.Device1" 8 "Name" s "Joy-Con (R)" '
            r'"Alias" s "Ren\303\251e\'s \"pad\"" "Class" u 9480 "Paired" b true "RSSI" n -40 '
            '"UUIDs" as 2 "a" "b" "ManufacturerData" a{qv} 1 1406 ay 3 1 0 3 "Sets" a{o(yb)} 1 "/x" 1 false')
    monkeypatch.setattr(bluetooth, "_busctl", lambda *a, **k: (True, text))
    monkeypatch.setattr(bluetooth.shutil, "which", lambda name: name)
    device = bluetooth._device("/org/bluez/hci0/dev_1")
    assert device["ManufacturerData"] == {1406: [1, 0, 3]} and device["RSSI"] == -40
    assert device["UUIDs"] == ["a", "b"] and device["Sets"] == {"/x": (1, False)}
    assert bluetooth.paired_controllers() == [("/org/bluez/hci0/dev_1", 'Ren\u00e9e\'s "pad"', False)]
    assert bluetooth.status() == ("", 1)
    monkeypatch.setattr(bluetooth, "_busctl", lambda *a, **k: (True, ""))
    assert "couldn't understand" in bluetooth.status()[0]


def test_greyed_out_without_bluetooth(app, stick, monkeypatch):
    monkeypatch.setattr(bluetooth, "add_controller", lambda *a: pytest.fail("tried anyway"))
    monkeypatch.setattr(bluetooth, "status", lambda: ("This Pi has no Bluetooth", 0))
    app.in_system, app.category, app.row = True, "Controllers", 1
    deadline = time.monotonic() + 5
    while not app.bluetooth[0] and time.monotonic() < deadline:
        app.check_bluetooth()
        app.frame()
    assert [r[1] for r in app.categories()["Controllers"][1][:2]] == ["Not available"] * 2
    press(app, stick, 0)
    assert app.message[0] == "This Pi has no Bluetooth"
    app.bluetooth = "", 0
    assert [r[1] for r in app.categories()["Controllers"][1][:2]] == ["Bluetooth", "None paired"]


JOYCONS = {"left": "050000007e0500000620000001800000", "right": "050000007e0500000720000001800000"}


def joycon(side):
    stick = FakeStick(JOYCONS[side])
    stick.buttons, stick.axes = [0] * 11, [0.0, 0.0]
    return stick


# Where the stick really goes when it's pushed on a sideways Joy-Con: the left
# one is turned a quarter to the left, the right one a quarter to the right.
@pytest.mark.parametrize("side, pushes, a, b", [
    ("left", {"up": (1, 0), "down": (-1, 0), "left": (0, -1), "right": (0, 1)}, 8, 9),
    ("right", {"up": (-1, 0), "down": (1, 0), "left": (0, 1), "right": (0, -1)}, 2, 1),
])
def test_joycons_are_sideways(monkeypatch, side, pushes, a, b):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    stick = joycon(side)
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [stick])
    controls = Controls()
    for name, axes in pushes.items():
        stick.axes = list(axes)
        controls.update([])
        assert controls._held == {name}
    stick.axes = [0, 0]
    for button, name in ((a, "a"), (b, "b")):
        stick.buttons = [int(i == button) for i in range(11)]
        controls.update([])
        assert controls._held == {name}
    assert controls.knows(stick) and controls.has("x") and controls.has("r")


@pytest.mark.parametrize("side, a, shoulder, trigger", [("left", 8, 1, 3), ("right", 2, 5, 7)])
def test_joycons_held_upright(monkeypatch, side, a, shoulder, trigger):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    stick, other = joycon(side), FakeStick()
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [stick, other])
    controls = Controls()
    sideways, plain = controls.mapping_for(stick), controls.mapping_for(other)

    def held(button):
        stick.buttons = [int(i == button) for i in range(11)]
        controls.update([])
        return controls._held
    controls.upright = True
    for name, axes in {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}.items():
        stick.axes = list(axes)
        controls.update([])
        assert controls._held == {name}
    stick.axes = [0, 0]
    assert held(a) == {"a"}, "the same button as in the menus"
    assert held(shoulder) == {"l"} and held(trigger) == {"r"}
    assert controls.has("x") and controls.mapping_for(other) == plain

    # Their own setup counts too, also when it uses a shoulder button
    own = {action: source for action, source in sideways.items() if action not in ("l", "r")}
    controls.mappings[stick.get_guid()] = {**own, "a": ["button", 6], "b": ["button", trigger]}
    assert held(6) == {"a"} and held(trigger) == {"b"} and held(shoulder) == {"l"}
    del controls.mappings[stick.get_guid()]
    controls.upright = False
    assert controls.mapping_for(stick) == sideways


def test_look_at_the_buttons(app, monkeypatch):
    """Standard and custom next to each other, and going back keeps the custom ones."""
    stick, guid = joycon("left"), JOYCONS["left"]
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [stick])
    before = json.loads(controls_file().read_text())
    custom = {"a": ["button", 9], "b": ["button", 8], "up": ["axis", 1, 1], "menu": ["button", 0]}
    controls_file().write_text(json.dumps({**before, guid: custom, "player1": "me"}))
    app.controls.reload()

    def push_right():
        stick.axes = [0.0, 1.0]
        app.frame()
        stick.axes = [0.0, 0.0]
        app.frame()

    def on_disk():
        return json.loads(controls_file().read_text())
    app.controls.update([])
    app.choose_setup()
    assert app.view_custom and app.viewed()[2] == custom
    app.view_custom = False
    press(app, stick, 9)                # A, the custom way
    assert not app.viewing and guid not in on_disk() and on_disk()["saved"] == {guid: custom}
    assert app.controls.mapping_for(stick)["a"] == ["button", 8] and on_disk()["player1"] == "me"

    app.choose_setup()
    assert not app.view_custom
    push_right()
    assert app.view_custom
    press(app, stick, 8)                # A, the standard way
    assert app.dialog[1][0][0] == "Use these"
    press(app, stick, 8)
    assert on_disk()[guid] == custom and not on_disk()["saved"] and not app.viewing

    # Never set up: A goes to choosing them, and then the picture shows how it turned out
    controls_file().write_text(json.dumps(before))
    app.controls.reload()
    app.choose_setup()
    push_right()
    setups = []
    monkeypatch.setattr(app, "setup_controller", setups.append)
    press(app, stick, 8)
    assert setups == [stick] and app.viewing and app.view_custom
    press(app, stick, 9)                # B
    assert not app.viewing


def test_a_picture_for_every_controller(app, stick, monkeypatch):
    left, right = joycon("left"), joycon("right")
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [left, right, stick])
    app.controls.reload()
    for s in (left, right):
        plain = joycon_picture.picture(s, built_in(s), app.fonts)
        s.buttons[2] = 1
        assert plain.get_buffer().raw != joycon_picture.picture(s, built_in(s), app.fonts).get_buffer().raw, "lights up"
        s.buttons[2] = 0
        numbers = {source[1] for source in built_in(s).values() if source[0] == "button"}
        assert numbers <= set(joycon_picture.SHAPES[arcade_input.side_of(s)])
        assert {*joycon_picture.SHAPES[arcade_input.side_of(s)], joycon_picture.STICK[arcade_input.side_of(s)]} == set(range(11))
        # Every button and direction in a strange place still draws
        joycon_picture.picture(s, {a: ["button", i] for i, a in enumerate(ACTIONS + EXTRAS[:4])}, app.fonts)
    app.choose_setup()
    seen = []
    for _ in range(3):
        seen.append(app.viewing)
        app.frame()
        press(app, stick, 11)           # down: the next controller
    assert seen == [JOYCONS["left"], JOYCONS["right"], "joycon"] and app.viewing == seen[0]
    assert [joycon_picture.describe(s) for s in (["axis", 1, -1], ["axis", 0, 1], ["hat", 0, 1, 1], ["hat", 0, 0, -1],
            ["button", 2], ["axis", 5, 1])] == ["stick 1 up", "stick 1 right", "d-pad up", "d-pad left", "button 3", "axis 6"]
    app.viewing = "gone"
    app.frame()
    assert not app.viewing


def test_connected_means_it_has_buttons(monkeypatch, tmp_path):
    inputs = tmp_path / "devices"
    inputs.write_text("")
    monkeypatch.setattr(bluetooth, "INPUT_DEVICES", str(inputs))
    device = {"Connected": True, "Address": "AA:BB:CC:00:11:22"}
    assert not bluetooth._works(device)
    inputs.write_text("U: Uniq=aa:bb:cc:00:11:22")
    assert bluetooth._works(device) and not bluetooth._works({**device, "Connected": False})


def test_no_controller_to_add(monkeypatch):
    fake = FakeBluetooth(monkeypatch)
    fake.joycon = None
    with pytest.raises(bluetooth.BluetoothError, match="No new controller"):
        bluetooth.add_controller(lambda text: None, threading.Event(), seconds=1)
    assert fake.calls == ["Powered", "closed"]


def test_add_and_remove_in_settings(app, stick, monkeypatch):
    def choose(label):
        [action] = [r[2] for r in all_rows(app) if r[0] == label]
        action()
    new = FakeStick("brand new")
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: [stick, new])
    setups = []
    monkeypatch.setattr(app, "setup_controller", setups.append)

    def add(progress, stop):
        pygame.event.post(pygame.event.Event(pygame.JOYDEVICEADDED))
        return "Joy-Con (R)"
    monkeypatch.setattr(bluetooth, "add_controller", add)
    choose("Add a controller")
    assert setups == [new], "goes straight on to its setup"

    def cancelled(progress, stop):
        stick.buttons[1] = 1
        assert stop.wait(5), "B stops it"
        stick.buttons[1] = 0
        return ""
    monkeypatch.setattr(bluetooth, "add_controller", cancelled)
    choose("Add a controller")
    assert "Stopped" in app.message[0]

    removed = []
    monkeypatch.setattr(bluetooth, "paired_controllers", lambda: [("/1", "Joy-Con (R)", True)])
    monkeypatch.setattr(bluetooth, "remove_controller", removed.append)
    choose("Remove a controller")
    finish_job(app)
    app.dialog[1][0][1]()
    assert app.dialog[1][0][0] == "Cancel" and not removed, "asks first"
    app.dialog[1][1][1]()
    finish_job(app)
    assert removed == ["/1"] and "removed" in app.message[0]


def test_system_categories(app, stick):
    press(app, stick, 2)        # MENU
    assert app.in_system
    assert len(app.system_rows()) <= app_module.ROWS, "no scrolling to find Shut down"
    press(app, stick, 11)
    press(app, stick, 0)        # Controllers
    assert app.system_rows()[0][:2] == ("< Back", "Controllers") and app.row == 1
    press(app, stick, 1)        # B goes back to where it was
    assert app.category is None and app.system_rows()[app.row][0] == "Controllers"
    press(app, stick, 0)
    press(app, stick, 10)
    press(app, stick, 0)        # and so does < Back
    assert app.category is None and app.row == 1
    press(app, stick, 0)
    press(app, stick, 2)        # to the games
    assert not app.in_system
    press(app, stick, 2)
    assert app.in_system and app.category is None and app.row == 0
    press(app, stick, 1)
    assert not app.in_system, "B goes back too"


def test_sleep(app, stick, monkeypatch):
    now, gone = [1000.0], []
    monkeypatch.setattr(app_module, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: None))
    monkeypatch.setattr(bluetooth, "disconnect_controllers", lambda: gone.append(1))

    draw = app.draw

    def wait(seconds):
        app.draw = lambda: None     # it takes long, thousands of times
        for _ in range(int(seconds)):
            now[0] += 1
            app.frame()
        app.draw = draw
    app.clock = SimpleNamespace(tick=lambda fps: None)
    app.frame()
    assert app.sleep_on and app.sleep_after == 15
    wait(14 * 60)
    press(app, stick, 11)
    wait(14 * 60)
    assert not app.asleep, "a button starts the wait again"
    now[0] += 3600
    app.frame()
    assert not app.asleep, "a game was running"
    wait(15 * 60 + 1)
    assert app.asleep
    wait(10)
    assert not any(app.screen.get_at((x, y))[:3] != (0, 0, 0) for x in range(0, 640, 5) for y in range(0, 360, 5))
    before = app.in_system, app.row
    press(app, stick, 11)
    assert not app.asleep and (app.in_system, app.row) == before, "the button only wakes it"

    app.sleep_on = False
    wait(3700)
    assert not app.asleep
    open_row(app, stick, "Go to sleep after")
    assert "first" in app.message[0]
    open_row(app, stick, "Sleep mode")
    open_row(app, stick, "Go to sleep after")
    assert app.sleep_after == 30
    again = App(windowed=True)
    assert again.sleep_on and again.sleep_after == 30
    open_row(app, stick, "Sleep now")
    app.frame()
    assert app.asleep
    pygame.event.post(pygame.event.Event(pygame.JOYDEVICEADDED, device_index=0))    # a Joy-Con comes back
    app.frame()
    assert not app.asleep
    deadline = time.monotonic() + 5
    while len(gone) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(gone) == 2


class FakeTV:
    """What Linux's CEC driver does, and a TV that says where the Pi is plugged in."""
    def __init__(self, monkeypatch, tmp_path, port=0x2000, hears=True, wakes_on=None):
        self.port, self.hears, self.name, self.sent = port, hears, None, []
        self.starts_up = 0      # seconds before it says it's on
        self.wakes_on, self.power = wakes_on, None if wakes_on is None else 1    # None: it doesn't say
        (tmp_path / "cec0").touch()
        monkeypatch.setattr(tv, "devices", lambda: [str(tmp_path / "cec0")])
        monkeypatch.setattr(tv.time, "sleep", self.sleep)
        monkeypatch.setattr(tv.fcntl, "ioctl", self.ioctl)

    def sleep(self, seconds):
        if seconds and self.hears and self.sent:
            self.port = 0x2000
        if self.power == 2:
            self.starts_up -= seconds
            if self.starts_up <= 0:
                self.power, self.sent = 0, []

    def ioctl(self, fd, request, data, change):
        if request == tv.G_PHYS_ADDR:
            data[:] = struct.pack("=H", self.port)
        elif request in (tv.G_LOG_ADDRS, tv.S_LOG_ADDRS):
            if request == tv.S_LOG_ADDRS:
                assert data[7] == 1 and data[12 + 4:31].startswith(b"Arcade Box") and data[31] == 4 and data[35] == 3
                self.name = 4
            if self.name:
                data[0], data[4:6], data[7] = self.name, struct.pack("=H", 1 << self.name), 1
        elif request == tv.TRANSMIT:
            message = bytes(data[32:32 + data[16]])
            if self.port == tv.NOWHERE and message[0] != 0xF0:
                raise OSError(errno.ENONET, "x")
            if message[1] == 0x8F:
                assert data[48] == 0x90 and message[0] != 0xF0
                if self.power is not None:
                    data[16], data[32:35], data[49] = 3, bytes([4, 0x90, self.power]), 1
                return
            self.sent.append(message.hex())
            if message[1:].hex() == self.wakes_on:
                self.power = 2 if self.starts_up else 0
            data[50] = 1 if self.hears else 4


def test_wake_the_tv(monkeypatch, tmp_path, home):
    fake = FakeTV(monkeypatch, tmp_path)
    assert tv.wake() == "" and fake.sent[:2] == ["4004", "4f822000"] and fake.sent[-1] == "4f822000"
    assert "446d" not in "".join(fake.sent), "only if it says it's off"
    fake = FakeTV(monkeypatch, tmp_path, port=tv.NOWHERE)
    assert tv.wake() == "" and fake.sent[0] == "f004" and fake.sent[-1] == "4f822000", "it says where the Pi is once it's on"
    fake = FakeTV(monkeypatch, tmp_path, hears=False)
    assert "CEC" in tv.wake() and fake.sent.count("4004") == tv.TRIES
    # Each TV has its own way
    for way in ("04", "0d", "446d"):
        fake = FakeTV(monkeypatch, tmp_path, wakes_on=way)
        assert tv.wake() == "" and fake.power == 0 and fake.sent[-2:] == ["4004", "4f822000"]
        assert fake.sent.count("4f822000") > tv.SETTLE // tv.PAUSE, "it says it's on before it listens"
    fake.sent.clear()
    assert tv.wake() == "" and fake.sent == ["4f822000"] * 2, "it was on already"
    fake = FakeTV(monkeypatch, tmp_path, wakes_on="04")
    fake.starts_up = 30
    assert tv.wake() == "" and fake.sent == ["4004", "4f822000"] * 6, "asks for the input once a slow TV is on"
    fake = FakeTV(monkeypatch, tmp_path, wakes_on="never")
    assert "stayed off" in tv.wake()
    assert "TV is off" in (home / "logs" / "tv.log").read_text()

    def refuse(*args):
        raise PermissionError(errno.EACCES, "no")
    monkeypatch.setattr(tv.os, "open", refuse)
    assert "doesn't let" in tv.wake()
    monkeypatch.setattr(tv, "devices", lambda: [])
    assert "can't" in tv.wake()


def test_tv_setting(app, stick, monkeypatch):
    woken, answer = [], [""]

    def row():
        return next(r for r in all_rows(app) if r[0] == "Wake the TV too")

    def settle():
        app.tv_waking.join(5)
    assert row()[1] == "Not available"
    monkeypatch.setattr(tv, "devices", lambda: ["/dev/cec0"])
    monkeypatch.setattr(tv, "wake", lambda: woken.append(1) or answer[0])
    for _ in range(5):
        app.frame()
    assert not woken, "not until someone is there"
    press(app, stick, 11)
    settle()
    press(app, stick, 11)
    assert len(woken) == 1
    answer[0] = "No CEC"
    app.fall_asleep()
    app.frame()
    app.frame()
    press(app, stick, 11)
    settle()
    assert len(woken) == 2 and row()[1] == "Didn't work"
    open_row(app, stick, "Wake the TV too")
    assert app.message[0] == "No CEC"
    monkeypatch.setattr(app_module, "TV_TEST_WAIT", 1)
    answer[0] = ""
    press(app, stick, 0)        # test it
    finish_job(app)
    assert len(woken) == 3 and row()[1] == "On" and "got the message" in app.message[0]
    open_row(app, stick, "Wake the TV too")
    press(app, stick, 11)
    press(app, stick, 0)
    assert not app.tv_on and row()[1] == "Off" and not App(windowed=True).tv_on
    app.fall_asleep()
    app.frame()
    app.frame()
    press(app, stick, 11)
    assert not app.asleep and len(woken) == 3


def test_turn_the_tv_off(monkeypatch, tmp_path, home):
    monkeypatch.setattr(tv, "_off_at", None)
    fake = FakeTV(monkeypatch, tmp_path, wakes_on="04")
    fake.power, real = 0, fake.ioctl

    def ioctl(fd, request, data, change):
        real(fd, request, data, change)
        if request == tv.TRANSMIT and fake.sent and fake.sent[-1] == "4036" and fake.obeys:
            fake.power = 1
    monkeypatch.setattr(tv.fcntl, "ioctl", ioctl)
    fake.obeys = True
    assert tv.turn_off() == "" and fake.sent == ["4036"] and fake.power == 1
    assert tv.wake() == "" and fake.power == 0
    fake.obeys, fake.sent = False, []
    assert "stayed on" in tv.turn_off() and fake.sent == ["4036"] * 3
    assert "TV is on" in (home / "logs" / "tv-off.log").read_text()

    # Putting it to sleep while it's still turning on. The newest wish counts
    fake.power, fake.wakes_on, fake.sent, off = 1, "never", [], []

    def sleep(seconds):
        if seconds == tv.PAUSE and not off:
            off.append(tv._wish())
    monkeypatch.setattr(tv.time, "sleep", sleep)
    monkeypatch.setattr(tv, "_off_at", None)
    assert tv.wake() == "" and fake.sent == ["4004", "4f822000"]


def test_hear_the_tv(monkeypatch, tmp_path, home):
    here, now = 0x2000, [100.0]
    monkeypatch.setattr(tv, "time", SimpleNamespace(monotonic=lambda: now[0], strftime=time.strftime))
    watcher = tv.Watcher()

    def hear(message, here=here):
        return watcher.hear(bytes.fromhex(message), here)
    assert hear("0f8020001000") is None and watcher.showing is False and watcher.away_at == 100
    now[0] += 5
    hear("0f820000")
    assert watcher.away_at == 100 and watcher.selected_at is None
    watcher.used(105)
    assert watcher.showing is False, "only putting the controller down"
    watcher.used(120)
    assert watcher.showing is None and watcher.away_at is None
    assert hear("0f862000") == (15, 0x82, 0x20, 0x00) and watcher.showing and watcher.selected_at == 105
    hear("0f36")
    assert watcher.showing is False and watcher.power == tv.OFF
    hear("0f8010002000")
    assert watcher.showing
    hear("4f36")
    assert watcher.showing, "another box turned off, not the TV"
    hear("0f8010002000", here=0x2100)
    assert watcher.showing is None, "a box between the TV and the Pi"
    assert hear("0f") is None and hear("0f82") is None and hear("04448d"[:4]) is None
    assert hear("048f") == (0, 0x90, 0) and hear("0483aa") == (0, 0, 0x83, 0)
    assert "Shows something else (HDMI 1)" in (home / "logs" / "tv-heard.log").read_text()

    # The whole loop, with a TV that says nothing about being turned off
    monkeypatch.undo()
    monkeypatch.setenv("ARCADE_BOX_HOME", str(home))
    fake, watcher = FakeTV(monkeypatch, tmp_path, wakes_on="04"), tv.Watcher()
    watcher.ASK_EVERY = 0
    fake.power, real, inbox, modes = 0, fake.ioctl, [bytes.fromhex("0f862000")], []

    def ioctl(fd, request, data, change):
        if request == tv.S_MODE:
            modes.append(data[0])
        elif request == tv.RECEIVE:
            message = inbox.pop()
            data[16], data[32:32 + len(message)] = len(message), message
        else:
            real(fd, request, data, change)

    def wait(*args):
        if inbox:
            return [1], [], []
        if watcher.away_at is not None:
            watcher.follow = False
        fake.power = 1
        return [], [], []
    monkeypatch.setattr(tv.fcntl, "ioctl", ioctl)
    monkeypatch.setattr(tv.select, "select", wait)
    fd = tv.os.open(tmp_path / "cec0", tv.os.O_RDWR)
    watcher._listen(fd)
    tv.os.close(fd)
    assert modes == [0x11] and fake.sent == ["4f822000"] and watcher.selected_at
    assert [text for _, text in watcher.heard] == ["Turned off", "Shows Arcade Box"]


def test_sleep_and_wake_with_the_tv(app, stick, monkeypatch):
    did = []
    monkeypatch.setattr(tv, "devices", lambda: ["/dev/cec0"])
    monkeypatch.setattr(tv, "wake", lambda: did.append("on") or "")
    monkeypatch.setattr(tv, "turn_off", lambda: did.append("off") or "")
    app.someone_here = True

    def away(seconds):
        app.tv._shows(False)
        app.tv.away_at -= seconds
        app.pressed_at = app.tv.away_at - 5
    away(app_module.TV_AWAY - 5)
    app.frame()
    assert not app.asleep
    away(app_module.TV_AWAY + 1)
    app.frame()
    assert app.asleep and not did, "whatever they're watching stays on"
    app.frame()
    assert app.asleep
    app.tv._shows(True)
    app.frame()
    assert not app.asleep and not did, "the TV shows it already"

    # Somebody plays, so the TV must have forgotten to say something
    away(app_module.TV_AWAY + 1)
    press(app, stick, 13)
    assert not app.asleep and app.tv.showing is None

    # Chosen by hand, so the TV goes off. What it says while it does that isn't somebody choosing the Pi
    open_row(app, stick, "Sleep now")
    app.tv._shows(True)
    app.frame()
    time.sleep(0.05)
    assert app.asleep and did == ["off"]
    app.tv_quiet_until = 0
    app.frame()
    assert not app.asleep and did == ["off"]
    app.tv._shows(False)
    app.sleep_now()
    time.sleep(0.05)
    assert did == ["off"], "not while they watch something else"
    app.asleep = None
    app.tv.forget()
    app.frame()
    app.tv._note("Shows something else")
    open_row(app, stick, "What the TV said")
    assert "Shows something else" in app.dialog[1][0][0]
    press(app, stick, 0)

    open_row(app, stick, "Turn the TV off too")
    open_row(app, stick, "Sleep and wake with the TV")
    app.sleep_now()
    time.sleep(0.05)
    app.asleep = None
    away(app_module.TV_AWAY + 1)
    app.frame()
    assert did == ["off"] and not app.asleep
    again = App(windowed=True)
    assert not again.tv_off and not again.tv.follow


def test_the_tv_puts_a_game_to_sleep(app, monkeypatch):
    did, naps = [], []

    class Nap:
        def __init__(self, *a, **k):
            naps.append(self)
        poll = wait = lambda self: None
        kill = lambda self: did.append("kill")
    running = SimpleNamespace(idle=lambda: idle[0], freeze=lambda: did.append("freeze"), thaw=lambda: did.append("thaw"))
    monkeypatch.setattr(app_module.subprocess, "Popen", Nap)
    monkeypatch.setattr(app, "wake_tv", lambda: did.append("tv"))
    app.tv._shows(False)
    app.tv.away_at -= 100
    idle = [0]
    app.sleep_in_game(running)
    assert not naps, "it doesn't tell if somebody is playing"
    idle[0] = 90
    app.tv._shows(False)
    app.tv.away_at = time.monotonic() - 95
    app.sleep_in_game(running)      # pressed 5 seconds after the TV changed, so still the same person
    app.sleep_in_game(running)
    assert did == ["freeze"] and app.nap
    app.tv._shows(True)
    app.sleep_in_game(running)
    assert did == ["freeze", "kill", "thaw"] and not app.nap


def test_sleep_in_a_game(app, monkeypatch, tmp_path):
    """It's frozen behind a black screen, and goes on when that ends."""
    ticks = tmp_path / "ticks"
    install({"game.json": GOOD, "main.py": f"""
import time, pygame
from arcade_input import Controls
pygame.init()
pygame.display.set_mode((64, 64))
controls = Controls()
for i in range(60):
    controls.update(pygame.event.get())
    open({str(ticks)!r}, "a").write("x")
    time.sleep(0.05)
"""})
    app.reload_games()
    woken, seen, real = [], [], app.sleep_in_game
    monkeypatch.setattr(app, "wake_tv", lambda: woken.append(1))
    app.sleep_after = 1 / 60

    def sleep_in_game(running):
        real(running)
        if app.nap and not woken:
            seen.append(ticks.stat().st_size)
            if len(seen) == 15:
                assert app.nap.poll() is None
                app.nap.terminate()         # as if somebody pressed a button
        elif woken:
            app.sleep_on = False
    monkeypatch.setattr(app, "sleep_in_game", sleep_in_game)
    app.start_game(app.games[0])
    assert len(set(seen[2:])) == 1, "nothing happens in the game meanwhile"
    assert woken == [1] and ticks.stat().st_size == 60 and app.message[0] == "" and not app.nap


def test_only_games_that_tell_fall_asleep(tmp_path, monkeypatch):
    from arcadebox.play import Running
    now, file = [100.0], tmp_path / "active"
    monkeypatch.setattr("arcadebox.play.time", SimpleNamespace(monotonic=lambda: now[0]))
    running = Running(None, file)
    now[0] += 5000
    assert running.idle() == 0
    monkeypatch.setenv("ARCADE_ACTIVE_FILE", str(file))
    controls = Controls()
    assert running.idle() == 0
    now[0] += 50
    controls.update([])
    assert running.idle() == 50
    controls._active_at -= 10
    controls.update([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z)])
    assert running.idle() == 0


def test_a_stuck_button_is_not_somebody_playing(app, stick, tmp_path, monkeypatch):
    """A drifting stick, or a controller that lies on a button."""
    file = tmp_path / "active"
    monkeypatch.setenv("ARCADE_ACTIVE_FILE", str(file))
    controls = Controls(controls_file())
    controls.update([])

    def told():
        file.unlink(missing_ok=True)
        controls._active_at -= 10
        controls.update([])
        return file.exists()
    assert not told()
    stick.buttons[11] = 1
    assert told() and not told() and controls.held("down")
    stick.buttons[0] = 1
    assert told(), "somebody is playing after all"
    stick.buttons[0] = 0
    assert told() and not told()

    app.frame()     # the menus do the same
    app.active_at -= 3600
    app.frame()
    assert app.asleep


def test_hold_menu_to_sleep(app, stick, monkeypatch):
    now, gone = [1000.0], []
    monkeypatch.setattr(app_module, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: None))
    monkeypatch.setattr(bluetooth, "disconnect_controllers", lambda: gone.append(1))

    def hold(seconds):
        stick.buttons[2] = 1
        for _ in range(int(seconds * 10) + 1):
            app.frame()
            now[0] += 0.1
    app.frame()
    hold(2)
    assert "Keep holding" in app.message[0] and not app.in_system
    stick.buttons[2] = 0
    app.frame()
    assert app.in_system and not app.asleep and not app.message[0], "let go in time"
    hold(5)
    assert not app.asleep and not app.in_system, "in System it only goes back"
    stick.buttons[2] = 0
    app.frame()
    hold(5)
    assert app.asleep and not gone, "a controller that's still held could come right back"
    stick.buttons[2] = 0
    app.frame()
    app.frame()
    deadline = time.monotonic() + 5
    while not gone and time.monotonic() < deadline:
        time.sleep(0.01)
    assert app.asleep and gone == [1]
    press(app, stick, 2)
    assert not app.asleep and not app.in_system
    assert app.draw_hints(app.hints()) <= 640


def test_text_in_other_alphabets(app):
    """Names of Wi-Fi networks and games can have any letter in them."""
    for text in ("Caf\u00e9", "\u041f\u0440\u0438\u0432\u0435\u0442", "\u30b2\u30fc\u30e0 \U0001f355", ""):
        for font in app.fonts.values():
            assert font.render(text, True, (255, 255, 255)).get_width() >= font.size(text)[0] * 2 - 1
        app.networks, app.in_system = [wifi.Network(text, 50, "")], True
        app.say(text * 30)
        app.draw()


def test_draws_less_when_nothing_happens(app, stick, monkeypatch):
    monkeypatch.setattr(pygame.event, "get", lambda *_: [])
    app.say("")
    app.draw()
    app.lively_at = 0
    drawn, draw = [], app.draw
    monkeypatch.setattr(app, "draw", lambda: drawn.append(1) or draw())
    app.clock = SimpleNamespace(tick=lambda fps: None)
    app.drawn_at = time.monotonic() + 100
    app.frame()
    assert not drawn
    stick.buttons[13] = 1
    app.frame()
    assert drawn, "a button shows at once"
    drawn.clear()
    stick.buttons[13], app.lively_at, app.drawn_at = 0, 0, time.monotonic() - 1
    app.frame()
    assert drawn, "the clock goes on"


class FakeSensors:
    """Motion sensors of Joy-Cons, made of named pipes."""

    def __init__(self, folder, monkeypatch):
        self.folder, self.pipes, self.times = folder, {}, {}
        monkeypatch.setattr(arcade_motion, "find", lambda: {
            str(folder / name): {LEFT: "left", RIGHT: "right"}[name] for name in self.pipes})

    def connect(self, name):
        os.mkfifo(self.folder / name)
        self.pipes[name], self.times[name] = os.open(self.folder / name, os.O_RDWR | os.O_NONBLOCK), 2 ** 32 - 500000

    def send(self, name, *events):
        for event in events:
            os.write(self.pipes[name], arcade_motion.EVENT.pack(0, 0, *event))

    def turn(self, name, speeds, axis=3):
        """One reading each, 5 milliseconds apart. It lies on a table: axis 5 turns it there, like a compass."""
        for speed in speeds:
            self.times[name] += 5000
            at = (self.times[name] + 2 ** 31) % 2 ** 32 - 2 ** 31       # 32 bits, like the real one
            self.send(name, (4, 5, at), (3, axis, int(speed * 14247)), (3, 2, 4096), (0, 0, 0))


SWING = [500 * math.sin(math.pi * i / 100) for i in range(101)] + [0] * 40
LEFT, RIGHT = "Nintendo Switch Left Joy-Con IMU", "Joy-Con (R) (IMU)"       # an old kernel and a new one


@pytest.fixture
def sensors(tmp_path, monkeypatch):
    found = FakeSensors(tmp_path, monkeypatch)
    yield found
    for pipe in found.pipes.values():
        os.close(pipe)


def test_finds_motion_sensors(tmp_path, monkeypatch):
    listing = tmp_path / "devices"
    listing.write_text("".join(
        f'I: Bus=0005 Vendor={maker} Product={model} Version=0001\nN: Name="{name}"\nP: Phys=\nU: Uniq=aa:bb\n'
        f'H: Handlers=event{i} js{i} \nB: PROP=40\n\n' for i, (maker, model, name) in enumerate([
            ("057e", "2006", "Joy-Con (L)"), ("057e", "2006", "Joy-Con (L) (IMU)"), ("057e", "2007", "Joy-Con (R) (IMU)"),
            ("057e", "2006", LEFT), ("057e", "2007", "Nintendo Switch Right Joy-Con IMU"),
            ("057e", "2009", "Pro Controller (IMU)"), ("054c", "09cc", "Sony Motion Sensors")])))
    monkeypatch.setattr(arcade_motion, "DEVICES", str(listing))
    assert arcade_motion.find() == {f"/dev/input/event{i + 1}": side for i, side in enumerate(["left", "right"] * 2)}
    monkeypatch.setattr(arcade_motion, "DEVICES", str(tmp_path / "none"))
    assert arcade_motion.find() == {}


def test_motion_sensors_are_no_players(monkeypatch):
    names = ["Joy-Con (L)", LEFT, RIGHT, "Nintendo Switch Left Joy-Con IMU (Grip)", "Pro Controller"]
    monkeypatch.setattr(pygame.joystick, "get_count", lambda: len(names))
    monkeypatch.setattr(pygame.joystick, "Joystick", lambda i: SimpleNamespace(get_name=lambda: names[i]))
    assert [s.get_name() for s in arcade_input.open_sticks()] == [names[0], names[4]]


def test_strokes(sensors):
    sensors.connect(LEFT)
    motion = arcade_motion.Motion()
    motion.update()
    assert motion.left and not motion.right
    sensors.turn(LEFT, SWING)
    motion.update()
    [stroke] = motion.left.strokes
    assert 120 < stroke.degrees < 170 and 0.3 < stroke.seconds < 0.6 and motion.left.accel == [0, 0, 1]
    motion.update()
    assert motion.left.strokes == [] and motion.left.count == 1
    shake = [600 * math.sin(i / 200 * 2 * math.pi * 5) for i in range(400)]
    for other in ([600] * 10 + [0] * 60, [50] * 400, shake + [0] * 60):     # a flick, carrying it, shaking
        for i in range(0, len(other), 50):
            sensors.turn(LEFT, other[i:i + 50])
            motion.update()
    assert motion.left.count == 1
    sensors.send(LEFT, (0, 3, 0), (3, 3, 14247 * 2000), (0, 0, 0))      # some got lost
    motion.update()
    assert motion.left.speed < 10
    sensors.connect(RIGHT)
    motion._looked_at = None
    motion.update()
    assert motion.right
    del sensors.pipes[LEFT]
    motion._looked_at = None
    motion.update()
    assert not motion.left and motion.right
    motion.close()


def tilted(lean, lift):
    """What the sensor feels lying flat, and then turned that much."""
    lean, lift = math.radians(lean), math.radians(lift)
    return (math.sin(lift), math.sin(lean) * math.cos(lift), math.cos(lean) * math.cos(lift))


def test_tilt_follows_slowly_and_precisely():
    tilt = arcade_motion.Tilt()
    assert tilt.degrees() == (0, 0)
    for i in range(2001):       # 20 degrees in 10 seconds
        tilt.add(0.005, tilted(i / 100, 0))
    lean, lift = tilt.degrees()
    assert abs(lean - 20) < 0.5 and abs(lift) < 0.1
    for accel in [(0.5, 2, 3)] * 20:    # a shove
        tilt.add(0.005, accel)
    assert abs(tilt.degrees()[0] - 20) < 0.5
    for _ in range(300):
        tilt.add(0.005, tilted(0, -30))
    lean, lift = tilt.degrees()
    assert abs(lean) < 0.5 and abs(lift + 30) < 0.5
    tilt.center()
    assert tilt.degrees() == pytest.approx((0, 0))


@pytest.mark.parametrize("held", [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, -1), (0.6, 0, 0.8), (0.9, 0.1, 0.2)])
def test_tilt_however_it_is_held(held):
    tilt = arcade_motion.Tilt()
    tilt.add(0.005, held)
    tilt.center()
    up, ways = tilt.up, (tilt._left, tilt._end)
    assert abs(arcade_motion._dot(*ways)) < 1e-9 and all(abs(arcade_motion._dot(up, w)) < 1e-9 for w in ways)
    for i, way in enumerate(ways):
        for _ in range(300):
            tilt.add(0.005, [u * math.cos(0.5) + w * math.sin(0.5) for u, w in zip(up, way)])
        found = tilt.degrees()
        assert abs(found[i] - math.degrees(0.5)) < 0.5 and abs(found[1 - i]) < 0.5


def test_tilt_with_turning_is_quick_and_calm():
    """A shaking hand turns the Joy-Con 40 degrees in a quarter of a second, and keeps it there."""
    def play(use_gyro):
        tilt, before, late, shaky = arcade_motion.Tilt(), tilted(0, 0), 0, 0
        for i in range(600):
            t = i * 0.005
            lean = 40 * min(1, max(0, t - 1) / 0.25)
            up = tilted(lean, 0)
            change = [(b - a) / 0.005 for a, b in zip(before, up)]
            # The turning that moves up like this, and a sensor that's always 1 degree per second off
            gyro = [math.degrees(change[(k + 1) % 3] * up[(k + 2) % 3] - change[(k + 2) % 3] * up[(k + 1) % 3]) + 1 for k in range(3)]
            before = up
            shake = 0.15 * math.sin(2 * math.pi * 4 * t)
            tilt.add(0.005, [up[0], up[1] + shake, up[2]], gyro if use_gyro else None)
            if t > 2:
                shaky = max(shaky, abs(tilt.degrees()[0] - lean))
            elif t > 1.02:
                late = max(late, abs(tilt.degrees()[0] - lean))
        return late, shaky
    late, shaky = play(True)
    assert late < 3 and shaky < 2
    before = play(False)
    assert before[0] > 3 * late and before[1] > shaky


@pytest.mark.parametrize("off", [(1.2, -1, 0.8), (4, -4, 4)])
@pytest.mark.parametrize("up", [(1, 0, 0), (0, 0, 1), (0.9, 0.3, 0.3), (0, -1, 0)])
def test_heading_follows_and_stays(up, off):
    """A shaky hand and a sensor that's a bit off, held in any way."""
    up = arcade_motion._length_one(up)
    heading, real = arcade_motion.Heading(), 0

    def play(seconds, right):
        nonlocal real
        for i in range(int(seconds * 200)):
            speed = right + 6 * math.sin(i * 0.005 * 30)
            heading.add(0.005, [-speed * u + o for u, o in zip(up, off)], up)
            real += right * 0.005
    play(12, 0)
    heading.center()
    for seconds, right in ((0.3, 100), (20, 0), (0.5, -120), (5, 0), (4, 8), (5, 0)):
        play(seconds, right)
        assert abs(heading.degrees - real) < 4, (seconds, right)
    assert abs(real - 2) < 0.1


def test_heading_survives_hard_swings():
    heading = arcade_motion.Heading()

    def play(seconds, speed):
        for _ in range(int(seconds * 200)):
            heading.add(0.005, [-speed + 0.8, 0.8, 0.8], (1, 0, 0))
    play(12, 0)
    heading.center()
    for _ in range(20):         # wind up, swing, and back
        for seconds, degrees in ((0.35, 50), (0.1, 0), (0.18, -110), (0.25, 0), (0.6, 60), (1, 0)):
            play(seconds, degrees / seconds)
    assert abs(heading.degrees) < 4
    play(20, 0)
    assert abs(heading.degrees) < 4, "it doesn't creep away afterwards"


@pytest.mark.parametrize("sways", [1, 2])
@pytest.mark.parametrize("off", [2.5, -2.5])
def test_heading_while_painting(off, sways):
    """Back and forth all the time with a hand that's never still. It may not slip away to one side."""
    heading, t, chance = arcade_motion.Heading(), 0, random.Random(1)

    def hand(t):
        return sum(sways * size * math.sin(t * speed) for speed, size in ((2, 0.2), (4.4, 0.18), (13, 0.12), (33, 0.08)))

    def play(seconds, speed=lambda: 0):
        nonlocal t
        moved = 0
        for _ in range(int(seconds * 200)):
            t += 0.005
            turning = speed() + (hand(t) - hand(t - 0.005)) / 0.005
            heading.add(0.005, [off - turning, off / 2, -off / 2], (1, 0, 0))
            moved += turning * 0.005
        return moved
    play(4)
    heading.center()
    real = at = worst = 0
    for _ in range(60):
        goal = chance.uniform(-22, 22)
        real += play(0.4, lambda: (goal - at) / 0.4) + play(0.6)
        at = goal
        worst = max(worst, abs(heading.degrees - real))
    assert worst < 12


def test_pointing_keeps_it_awake(sensors, monkeypatch):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    sensors.connect(LEFT)
    controls, told = Controls(), []
    controls.still_playing = lambda: told.append(1)
    motion = arcade_motion.Motion(controls)
    motion.update()
    assert motion.left.heading == 0
    sensors.turn(LEFT, [0] * 100)
    motion.update()
    assert not told
    for _ in range(4):          # 40 degrees to the left, slower than a stroke
        sensors.turn(LEFT, [40] * 50, axis=5)
        motion.update()
    assert told and abs(motion.left.heading + 40) < 2
    motion.close()


def test_careful_tilting_keeps_it_awake(sensors, stick, tmp_path, monkeypatch):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    sensors.connect(LEFT)
    controls = Controls()
    told = []
    controls.still_playing = lambda: told.append(1)
    motion = arcade_motion.Motion(controls)

    def hold(lean):
        x, y, z = (int(v * 4096) for v in tilted(lean, 0))
        for i in range(1000):       # no turning in these readings, so gravity needs a while
            sensors.send(LEFT, (3, 0, x), (3, 1, y), (3, 2, z), (0, 0, 0))
            if i % 100 == 99:
                motion.update()
    motion.update()
    hold(0)
    hold(30)
    assert not told, "the game doesn't use it"
    assert abs(motion.left.tilt[0] - 30) < 1
    motion.update()
    told.clear()
    for lean in (30, 31, 30, 32):
        hold(lean)
    assert not told, "it only lies there"
    hold(45)
    assert told
    motion.close()


def count_strokes(speed, seconds):
    counter = arcade_motion.Counter()
    found = [counter.add(0.005, speed(i * 0.005)) for i in range(int(seconds * 200))]
    return [stroke for stroke in found if stroke]


@pytest.mark.parametrize("time_of_one", [0.4, 1, 2, 3])
def test_slow_and_fast_strokes(time_of_one):
    """Half a circle each, with a rest in between."""
    def speed(t):
        t %= time_of_one + 0.5
        return (math.pi / 2 * 180 / time_of_one * math.sin(math.pi * t / time_of_one) if t < time_of_one else 0, 3, -2)
    strokes = count_strokes(speed, (time_of_one + 0.5) * 6)
    assert len(strokes) == 6 and all(130 < s.degrees < 185 and s.seconds <= time_of_one for s in strokes)


@pytest.mark.parametrize("around", [0.8, 2, 4])
def test_windmill_counts_every_turn(around):
    assert len(count_strokes(lambda t: (0, 360 / around, 20), around * 10.2)) == 10


def test_back_and_forth_without_stopping():
    """150 degrees one way, and 150 back. The other directions never stand still."""
    strokes = count_strokes(lambda t: (150 * math.pi / 2 * math.sin(math.pi * t), 40 * math.cos(3 * t), 0), 10.3)
    assert len(strokes) == 10


def test_strokes_from_before_sleeping_are_forgotten(sensors):
    sensors.connect(LEFT)
    motion = arcade_motion.Motion()
    motion.update()
    sensors.turn(LEFT, SWING)
    motion._updated_at -= 60
    motion.update()
    assert motion.left.strokes == [] and motion.left.count == 0
    sensors.turn(LEFT, SWING)
    motion.update()
    assert motion.left.count == 1
    motion.close()


def test_strokes_count_as_playing(sensors, stick, tmp_path, monkeypatch):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    active = tmp_path / "active"
    monkeypatch.setenv("ARCADE_ACTIVE_FILE", str(active))
    sensors.connect(LEFT)
    controls = Controls()
    motion = arcade_motion.Motion(controls)
    motion.update()
    active.unlink()
    controls._active_at = None
    assert motion.left.turned == 0
    sensors.turn(LEFT, [30] * 100)      # it only lies there, or somebody carries it
    motion.update()
    assert not active.exists()
    sensors.turn(LEFT, SWING)
    motion.update()
    assert active.exists()
    motion.close()


def test_whose_arm(sensors, monkeypatch):
    pygame.display.init()
    pygame.display.set_mode((10, 10))
    sticks = [joycon("right"), joycon("left")]
    monkeypatch.setattr("arcadebox.sdk.arcade_input.open_sticks", lambda: sticks)
    sensors.connect(LEFT)
    sensors.connect(RIGHT)
    controls = Controls()
    motion = arcade_motion.Motion(controls)
    motion.update()
    assert [motion.of(p) for p in controls.players] == [motion.right, motion.left, None, None]
    motion.close()


def test_stroke_test(app, stick, sensors, monkeypatch):
    sensors.connect(LEFT)
    open_row(app, stick, "Stroke test")
    app.frame()
    app.active_at = app.pressed_at = 0
    monkeypatch.setattr(app, "sleep_on", False)
    sensors.turn(LEFT, SWING)
    app.frame()
    assert app.motion.left.count == 1 and app.active_at and app.pressed_at, "swinging keeps it awake"
    press(app, stick, 0)
    assert app.motion.left.count == 0
    press(app, stick, 1)
    assert app.motion is None and app.in_system


def test_strokes_dont_wake_it(app, stick, sensors):
    sensors.connect(LEFT)
    open_row(app, stick, "Stroke test")
    app.frame()
    app.fall_asleep()
    assert app.motion is None
    app.settled_at = 0
    for _ in range(3):
        sensors.turn(LEFT, SWING)
        app.frame()
    assert app.asleep
    press(app, stick, 0)
    assert not app.asleep


def test_only_connected_controllers_are_disconnected(monkeypatch):
    fake = FakeBluetooth(monkeypatch, Paired=True)
    bluetooth.disconnect_controllers()
    assert fake.calls == []
    fake.joycon["Connected"] = True
    bluetooth.disconnect_controllers()
    assert fake.calls == ["Disconnect"]


def test_how_the_pi_is_doing(app, stick, monkeypatch, tmp_path):
    def put(path, text):
        path = tmp_path / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    monkeypatch.setattr(health, "SYS", tmp_path / "sys")
    monkeypatch.setattr(health, "PROC", tmp_path / "proc")
    app.health = health.Monitor()
    open_row(app, stick, "This Pi")     # nothing known, as on another computer
    assert app.show_health and health.power() is None and health.time_on() == "" and not app.health.batteries
    press(app, stick, 1)
    assert not app.show_health and app.in_system

    put("proc/stat", "cpu  100 0 100 700 100 0 0 0 0 0\ncpu0 1 2 3")
    app.health.look()
    put("proc/stat", "cpu  175 0 100 725 100 0 0 0 0 0\n")
    put("proc/meminfo", "MemTotal:  1024000 kB\nMemFree: 1 kB\nMemAvailable:  256000 kB\n")
    put("proc/uptime", "273900.5 1.0")
    put("sys/class/thermal/thermal_zone0/temp", "52600\n")
    put("sys/devices/platform/soc/soc:firmware/get_throttled", "50000\n")
    left = "sys/class/power_supply/nintendo_switch_controller_battery_0005:057E:2006.0001/"
    put(left + "device/uevent", "HID_ID=0005:0000057E:00002006\nHID_NAME=Joy-Con (L)\n")
    put(left + "capacity_level", "Low\n")
    put(left + "status", "Discharging\n")
    put("sys/class/power_supply/ps/capacity", "80")
    put("sys/class/power_supply/ps/scope", "Device")
    put("sys/class/power_supply/ps/model_name", "Some pad")
    put("sys/class/power_supply/BAT0/capacity", "50")
    app.health.look()
    assert app.health.samples[-1][1:] == (52.6, 75.0, 25.0)
    assert health.time_on() == "3 days 4 hours" and health.power() == ("Power supply was too weak", False)
    assert [(b.name, health.WORDS[b.level]) for b in app.health.batteries] == [("Left Joy-Con", "Low"), ("Some pad", "Full")]
    put("proc/uptime", "65 1")
    assert health.time_on() == "1 minute"

    stick.guid = JOYCONS["left"]
    assert app.battery_name(app.health.batteries[0]) == "Left Joy-Con (player 1)"
    assert ("Left Joy-Con (player 1)", "Battery: low") in [r[:2] for r in all_rows(app)]
    assert next(r for r in app.system_rows() if r[0] == "This Pi")[1] == "53\u00b0C  >"
    put("sys/devices/platform/soc/soc:firmware/get_throttled", "50005")
    app.open_health()
    app.draw()
    assert "too weak" in app.health_note()


def test_shut_down(app, stick, monkeypatch):
    ran, works = [], []

    def run(command, **kwargs):
        ran.append(" ".join(command))
        return SimpleNamespace(returncode=0 if command[0] in works else 1)
    monkeypatch.setattr(system.subprocess, "run", run)
    monkeypatch.setattr(app_module, "time", SimpleNamespace(monotonic=time.monotonic, sleep=lambda s: None))
    open_row(app, stick, "Shut down")
    assert not ran and "Turn off" in app.dialog[0], "asks first"
    press(app, stick, 1)
    assert not app.dialog and not ran

    open_row(app, stick, "Shut down")
    press(app, stick, 0)
    finish_job(app)
    assert ran == ["systemctl --no-ask-password poweroff", "sudo -n systemctl poweroff"] and "won't let" in app.message[0]
    works.append("systemctl")
    ran.clear()
    open_row(app, stick, "Shut down")
    press(app, stick, 11)
    press(app, stick, 0)
    finish_job(app)
    assert ran == ["systemctl --no-ask-password reboot"]


# --- sound -----------------------------------------------------------------

PACTL = {"info": "Server Name: x\nDefault Sink: alsa_output.platform-bcm2835_audio.stereo-fallback\n", "list": """Sink #0
\tState: IDLE
\tName: alsa_output.platform-bcm2835_audio.stereo-fallback
\tDescription: Built-in Audio Stereo
\tMute: yes
\tVolume: front-left: 26214 /  40% / -23.88 dB,   front-right: 26214 /  40% / -23.88 dB
\t        balance 0.00
\tBase Volume: 65536 / 100% / 0.00 dB
\tProperties:
\t\tdevice.description = "Built-in Audio Stereo"

Sink #1
\tState: SUSPENDED
\tName: alsa_output.platform-3f902000.hdmi.hdmi-stereo
\tDescription: Built-in Audio Digital Stereo (HDMI)
\tMute: no
\tVolume: mono: 0 /   0% / -inf dB
"""}
WPCTL = """PipeWire 'pipewire-0' [1.0.5]
 \u2514\u2500 Clients:
        33. wpctl                               [1.0.5]

Audio
 \u251c\u2500 Devices:
 \u2502      41. Built-in Audio                      [alsa]
 \u2502
 \u251c\u2500 Sinks:
 \u2502      32. Built-in Audio Stereo               [vol: 1.00 MUTED]
 \u2502  *   34. Built-in Audio Digital Stereo (HDMI) [vol: 0.40]
 \u2502
 \u251c\u2500 Sources:
 \u2502  *   50. A microphone                        [vol: 1.00]

Video
 \u2514\u2500 Streams:
"""


def test_sound_outputs(monkeypatch):
    ran = []

    def fake_run(*args):
        ran.append(args)
        return WPCTL if args[0] == "wpctl" else PACTL.get(args[1], "")
    monkeypatch.setattr(sound, "_run", fake_run)
    tools = {"pactl"}
    monkeypatch.setattr(sound.shutil, "which", lambda name: name in tools)
    jack, tv = sound.outputs()
    assert (jack.name, jack.volume, jack.muted, jack.chosen) == ("Headphone jack", 40, True, True)
    assert (tv.name, tv.volume, tv.muted, tv.chosen) == ("TV (HDMI)", 0, False, False)
    ran.clear()
    sound.choose(tv)
    assert ran == [("pactl", "set-default-sink", tv.id), ("pactl", "set-sink-volume", tv.id, "60%"),
                   ("pactl", "set-sink-mute", tv.id, "0")], "not at volume 0"

    tools = {"wpctl"}
    assert [(o.id, o.name, o.volume, o.muted, o.chosen) for o in sound.outputs()] == [
        ("32", "Headphone jack", 100, True, False), ("34", "TV (HDMI)", 40, False, True)]
    tools = set()
    assert sound.status()[0] == [] and "speaker icon" in sound.status()[1]
    assert [sound.next_volume(v) for v in (0, 20, 45, 100, 130)] == [20, 40, 60, 20, 20]


def test_sound_in_settings(app, monkeypatch):
    app.sound = [], "No sound here"
    [_, (_, note, action, _)] = app.sound_rows()
    action()
    assert note == "Not available" and app.message[0] == "No sound here"

    outputs = [sound.Output("jack", "Headphone jack", 40, False, True), sound.Output("tv", "TV (HDMI)", 80, False, False)]
    done = []
    monkeypatch.setattr(sound, "status", lambda: (outputs, ""))
    monkeypatch.setattr(sound, "chime", lambda: done.append("chime"))
    monkeypatch.setattr(sound, "set_volume", lambda output, percent: done.append((output.id, percent)))

    def choose(output):
        done.append(output.id)
        for o in outputs:
            o.chosen = o is output
    monkeypatch.setattr(sound, "choose", choose)
    app.sound = outputs, ""
    assert [r[1] for r in app.sound_rows()] == ["Headphone jack", "40%", "Quiet"]
    app.choose_sound()
    app.dialog[1][1][1]()
    finish_job(app)
    assert done == ["tv", "chime"] and [r[1] for r in app.sound_rows()] == ["TV (HDMI)", "80%", "Quiet"]
    app.change_volume()
    finish_job(app)
    assert done[2:] == [("tv", 100), "chime"]

    # It's remembered, and put back the next time, even if the TV takes a while.
    here, now, repairs = [outputs[0]], [1000.0], []
    monkeypatch.setattr(sound, "outputs", lambda: here)
    monkeypatch.setattr(sound, "status", lambda: (list(here), ""))
    monkeypatch.setattr(sound, "screen_connected", lambda: True)
    monkeypatch.setattr(sound, "look_again", lambda: repairs.append(1))
    monkeypatch.setattr(app_module, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: None))

    def wait(app, seconds):
        for _ in range(seconds):
            now[0] += 1
            app.keep_sound()
            app.sound_looking.join(5)

    def saved():
        return json.loads(app.settings_file().read_text())["sound"]
    outputs[1].volume = 100
    app.save_sound((outputs, ""))
    outputs[0].chosen, outputs[1].chosen, outputs[1].volume, outputs[1].id = True, False, 0, "tv-2"
    done.clear()
    again = App(windowed=True)
    wait(again, 15)
    assert not done and not repairs
    here.append(outputs[1])
    wait(again, 3)
    assert done == ["tv-2"] and outputs[1].volume == 100 and again.music_again
    again.user = "someone-else"
    again.save_settings()
    assert saved()["name"] == "TV (HDMI)"

    # The TV goes off, and somebody makes the headphones louder. The choice is still the TV.
    here.remove(outputs[1])
    outputs[0].chosen, outputs[1].chosen = True, False
    wait(again, 11)
    assert again.sound_lost
    again.sound = list(here), ""
    assert again.sound_rows()[0][1] == "Headphone jack for now"
    again.change_volume()
    finish_job(again)
    assert saved()["name"] == "TV (HDMI)" and saved()["volume"] == 100
    wait(again, 300)
    assert len(repairs) == 3, "not forever"
    done.clear()
    again.choose_sound()
    [again_action] = [act for label, act in again.dialog[1] if "look again" in label]
    again.dialog = None
    again_action()
    finish_job(again)
    assert "HDMI" in again.message[0] and saved()["name"] == "TV (HDMI)" and len(repairs) == 4
    here.append(outputs[1])
    wait(again, 11)
    assert done == ["tv-2"] and not again.sound_lost

    # Changed on the desktop on purpose: left alone while the TV stays there.
    outputs[0].chosen, outputs[1].chosen = True, False
    wait(again, 30)
    assert done == ["tv-2"]
    again.asleep = now[0]
    again.wake_up()
    wait(again, 3)
    assert done == ["tv-2", "tv-2"], "but waking up goes back to what was saved"


CARDS = """Card #0
\tName: alsa_card.platform-bcm2835_audio
\tProfiles:
\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)
\t\toutput:stereo-fallback: Stereo Output (sinks: 1, sources: 0, priority: 5100, available: yes)
\tActive Profile: output:stereo-fallback

Card #1
\tName: alsa_card.platform-3f902000.hdmi
\tProfiles:
\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)
\t\toutput:hdmi-stereo: Digital Stereo (HDMI) Output (sinks: 1, sources: 0, priority: 5900, available: yes)
\t\toutput:hdmi-surround: Digital Surround (HDMI) Output (sinks: 1, sources: 0, priority: 800, available: no)
\tActive Profile: %s
"""


def test_missing_hdmi_sound(app, monkeypatch, home):
    """HDMI isn't in the list, and the headphones were saved. There's still a way back."""
    jack, hdmi = sound.Output("jack", "Headphone jack", 40, False, True), sound.Output("tv", "TV (HDMI)", 80, False, False)
    here, ran, active = [jack], [], ["off"]

    def run(*args):
        ran.append(args)
        if args[1] == "set-card-profile":
            here.append(hdmi)
        return CARDS % active[0]
    monkeypatch.setattr(sound, "_run", run)
    monkeypatch.setattr(sound.shutil, "which", lambda name: name == "pactl")
    monkeypatch.setattr(sound, "outputs", lambda: here)
    monkeypatch.setattr(sound, "status", lambda: (list(here), ""))
    monkeypatch.setattr(sound, "chime", lambda: None)
    monkeypatch.setattr(sound, "choose", lambda output: [setattr(o, "chosen", o is output) for o in here])
    monkeypatch.setattr(sound, "screen_connected", lambda: True)
    monkeypatch.setattr(sound, "cards", lambda: "0 [Headphones]\n1 [vc4hdmi]")
    app.saved_sound = {"id": "jack", "name": "Headphone jack", "volume": 40}
    app.sound, app.hdmi_missing = (list(here), ""), sound.hdmi_missing(here)
    app.choose_sound()
    [look] = [act for label, act in app.dialog[1] if label == "TV (HDMI): look again"]
    app.dialog = None
    look()
    finish_job(app)
    assert ("pactl", "set-card-profile", "alsa_card.platform-3f902000.hdmi", "output:hdmi-stereo") in ran
    assert hdmi.chosen and app.saved_sound["name"] == "TV (HDMI)" and not sound.hdmi_missing(here)
    assert "vc4hdmi" in (home / "logs" / "sound.log").read_text()

    # Switched on already, so it isn't that. Say what to do next.
    active[0] = "output:hdmi-stereo"
    here.remove(hdmi)
    ran.clear()
    monkeypatch.setattr(app_module, "time", SimpleNamespace(monotonic=time.monotonic, sleep=lambda s: None))
    app.find_sound()
    finish_job(app)
    assert not [c for c in ran if c[1] == "set-card-profile"] and "Restart" in app.message[0]
    assert app.saved_sound["name"] == "TV (HDMI)"
    monkeypatch.setattr(sound, "screen_connected", lambda: False)
    assert "TV on?" in sound.why_no_hdmi()


# --- signing in to GitHub --------------------------------------------------

class FakeSite:
    """github.com and api.github.com, for whoever has the right token."""

    def __init__(self, monkeypatch):
        self.asked, self.answers, self.good = [], [], "Bearer t1"
        monkeypatch.setattr(account, "CLIENT_ID", "id1")
        monkeypatch.setattr(urllib.request, "urlopen", self.urlopen)
        self.repo = {"full_name": "Me/hidden", "name": "hidden", "default_branch": "main", "private": True, "pushed_at": "t"}

    def urlopen(self, request, timeout):
        url, login = request.full_url, request.unredirected_hdrs.get("Authorization")
        assert "Authorization" not in request.headers, "that would follow a redirect to another site"
        assert not login or url.startswith("https://api.github.com/")
        self.asked.append((url, login))
        if url.startswith("https://github.com/login/"):
            self.sent = request.data.decode()
            return io.BytesIO(json.dumps(self.answers.pop(0)).encode())
        if login and login != self.good:
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
        if url.endswith("/repos/Else/x"):
            return io.BytesIO(json.dumps({**self.repo, "full_name": "Else/x"}).encode())
        files = {"game.json": json.dumps(GOOD).encode(), "main.py": b"x = 1"}
        for part, answer in (("/user/installations?", {"installations": [{"id": 7}]}),
                             ("/installations/7/", {"repositories": [self.repo, {**self.repo, "full_name": "Else/x"}]}),
                             ("/users/", []), ("/git/trees/", {"sha": "v1", "tree": [
                                 {"path": p, "type": "blob", "sha": p} for p in files]})):
            if part in url:
                return io.BytesIO(json.dumps(answer).encode())
        assert login, "private things need it"
        if "/zipball/" in url:
            return make_zip({"game.json": GOOD, "main.py": "x = 1"})
        return io.BytesIO(files[url.split("/contents/")[1].split("?")[0]])


def test_sign_in_and_private_games(monkeypatch):
    site = FakeSite(monkeypatch)
    assert not account.signed_in() and account.token() == ""
    site.answers = [{"user_code": "AB12-CD34", "device_code": "d", "interval": 0},
                    {"error": "authorization_pending"}, {"access_token": "t1", "refresh_token": "r1", "expires_in": 28800}]
    code = account.start()
    assert code.text == "AB12-CD34" and account.wait(code, threading.Event())
    assert account.signed_in() and account.login_file().stat().st_mode & 0o777 == 0o600
    [game] = github.find_games("me")
    assert game.private and game.repo == "Me/hidden", "not the ones of somebody else"
    for source in ("else", "Else/x"):       # who shared theirs, and one repository of them
        assert [(g.repo, g.private) for g in github.find_games(source, everything=False)] == [("Else/x", True)]
    assert github.download_and_install(game) == library.installed_games()[0].id
    assert not any("raw.githubusercontent" in url or "codeload" in url for url, _ in site.asked)

    # It gets a new token before the old one ends
    account.write_json(account.login_file(), {"token": "t1", "refresh": "r1", "ends": time.time() + 10})
    site.answers, site.good = [{"access_token": "t2", "refresh_token": "r2", "expires_in": 28800}], "Bearer t2"
    assert len(github.find_games("me")) == 1 and account.token() == "t2" and "refresh_token=r1" in site.sent

    site.good = "Bearer somebody took it back"
    with pytest.raises(github.GitHubError, match="Sign in again"):
        github.find_games("me")
    assert not account.signed_in() and account.token() == ""


@pytest.mark.parametrize("answer, words", [
    ({"error": "access_denied"}, "canceled"), ({"error": "expired_token"}, "too old"),
    ({"error": "device_flow_disabled"}, "didn't accept")])
def test_sign_in_that_doesnt_work(monkeypatch, answer, words):
    FakeSite(monkeypatch).answers = [answer]
    with pytest.raises(account.AccountError, match=words):
        account.wait(account.Code("A", "d", 0, time.monotonic() + 9), threading.Event())
    stop = threading.Event()
    stop.set()
    assert account.wait(account.Code("A", "d", 0, 0), stop) is False and not account.signed_in()


def test_sign_in_on_the_tv(app, stick, monkeypatch):
    monkeypatch.setattr(account, "CLIENT_ID", "")
    assert "Private games" not in [r[0] for r in all_rows(app)], "it needs an id from GitHub first"
    monkeypatch.setattr(account, "CLIENT_ID", "id1")
    monkeypatch.setattr(account, "start", lambda: account.Code("AB12-CD34", "d", 0, 0))

    def signed(code, stop):
        time.sleep(0.2)
        account._keep({"access_token": "t1"})
        return True
    monkeypatch.setattr(account, "wait", signed)
    monkeypatch.setattr(github, "private_repos", lambda: [])
    open_row(app, stick, "Private games")
    finish_job(app)
    assert account.signed_in() and "Found" in app.message[0]
    open_row(app, stick, "Private games")
    app.dialog_row = 1
    press(app, stick, 0)
    assert not account.signed_in()


# --- the power button ------------------------------------------------------

@pytest.fixture
def pin(monkeypatch):
    """A pipe instead of the pin. Call it with True for down."""
    end, start = os.pipe()
    state = [False]
    monkeypatch.setattr(button, "is_down", lambda pin: state[0])
    monkeypatch.setattr(button, "HOLD", 0.4)

    def change(down):
        state[0] = down
        os.write(start, struct.pack("QI", 0, button.EVENT_DOWN if down else button.EVENT_UP).ljust(button.EVENT, b"\0"))
    change.end = end
    yield change
    os.close(start)


def test_power_button(pin):
    held = []
    power = button.Button(lambda: held.append(1), pin.end)
    pin(False)      # it was down at the start, from turning the Pi on
    time.sleep(0.05)
    assert not power.pressed()
    pin(True)
    pin(False)      # a contact that bounces
    time.sleep(0.05)
    assert not power.pressed()
    pin(True)
    time.sleep(0.1)
    assert power.held() > 0.05
    pin(False)
    time.sleep(0.05)
    assert power.pressed() and not power.pressed() and not held
    pin(True)
    time.sleep(0.6)
    assert held == [1]
    pin(False)
    time.sleep(0.05)
    assert not power.pressed() and held == [1]


def test_no_power_button():
    assert button.open_pin() is None, "no pins on this computer"
    power = button.Button(lambda: 1 / 0)
    assert not power.pressed() and power.held() == 0


def test_power_button_sleeps_and_shuts_down(app, monkeypatch, pin):
    def refuse():
        raise system.PowerError("No.")
    monkeypatch.setattr(system, "power_off", refuse)
    app.button = button.Button(app.button_held, pin.end)

    def push(seconds):
        pin(True)
        time.sleep(seconds)
        pin(False)
        time.sleep(0.05)
        app.frame()
    push(0.1)
    assert app.asleep
    push(0.1)
    assert not app.asleep
    push(0.6)
    assert app.message[0] == "No." and not app.asleep


# --- Wi-Fi -----------------------------------------------------------------

class FakeNmcli:
    """Answers like the real one, for a house, a neighbour and a cafe."""

    def __init__(self, monkeypatch):
        self.passwords = {"My House: 5G": "correct horse", "Next door": "secret123", "Caf\u00e9": ""}
        self.saved, self.now, self.ran, self.radio = {"old-id": "My House: 5G"}, "old-id", [], "enabled"
        monkeypatch.setattr(wifi, "_nmcli", self)
        monkeypatch.setattr(wifi.shutil, "which", lambda name: "/usr/bin/" + name)

    def __call__(self, *args, timeout=30, typed=""):
        self.ran.append(args)
        text = " ".join(args)
        if text.endswith("DEVICE,TYPE,STATE device"):
            return True, "wlan0:wifi:connected\nlo:loopback:unmanaged\neth0:ethernet:unavailable\n"
        if "wifi list" in text:
            here = self.saved.get(self.now)
            return True, (f"{'*' if here == 'My House: 5G' else ' '}:48:WPA2:My House\\: 5G\n :81:WPA2:My House\\: 5G\n"
                          f"{'*' if here == 'Next door' else ' '}:60:WPA1 WPA2:Next door\n :44::Caf\u00e9\n :90:WPA2:\n"
                          " :30:WPA2 802.1X:School\n")
        if text.endswith("connection show"):
            return True, "".join(f"{uuid}:802-11-wireless\n" for uuid in self.saved) + "x:loopback\n"
        if "wireless.ssid" in text:
            return True, self.saved[args[-1]] + "\n"
        if "CON-UUID" in text:
            return True, self.now + "\n"
        if "connection delete" in text:
            del self.saved[args[-1]]
            return True, ""
        if "connection up" in text:
            self.now = args[-1]
            return True, ""
        if "wifi connect" in text:
            name = args[args.index("connect") + 1]
            assert not self.passwords[name] or self.passwords[name] not in text, "other programs could see it"
            self.now = f"id-{len(self.ran)}"
            self.saved[self.now] = name
            return (True, "") if typed == self.passwords[name] else (False, "Error: Secrets were required, but not provided.")
        if text.endswith("radio wifi"):
            return True, self.radio
        if text == "radio wifi on":
            self.radio = "enabled"
            return True, ""
        return True, "full\n"


def test_wifi_names():
    assert list(wifi._fields(" :81:WPA1 WPA2:My House\\: 5G \\\\ up\n:x\na::b:\n")) == [
        [" ", "81", "WPA1 WPA2", "My House: 5G \\ up"], ["", "x"], ["a", "", "b", ""]]


def test_wifi_networks(monkeypatch):
    nmcli = FakeNmcli(monkeypatch)
    house, door, cafe, school = wifi.networks()
    assert (house.name, house.signal, house.now, house.saved) == ("My House: 5G", 81, True, ["old-id"])
    assert (door.name, door.saved, cafe.security, school.needs_account) == ("Next door", [], "", True)
    assert wifi.status() == wifi.Status(name="My House: 5G")
    with pytest.raises(wifi.WrongPassword):
        wifi.connect(door, "wrong one")
    assert nmcli.saved == {"old-id": "My House: 5G"} and nmcli.now == "old-id", "back to where it was"
    assert wifi.connect(door, "secret123") == "" and wifi.status().name == "Next door"
    assert wifi.connect(cafe) == ""
    nmcli.radio = "disabled"
    assert not wifi.status().on
    wifi.turn_on()
    assert wifi.status().on
    monkeypatch.setattr(wifi.shutil, "which", lambda name: None)
    assert "desktop" in wifi.status().problem


def test_a_refused_wifi_change_isnt_a_wrong_password(monkeypatch):
    def run(command, **_):
        return SimpleNamespace(returncode=1, stdout="", stderr="sudo: a password is required" if command[0] == "sudo"
                               else "Error: Not authorized to control networking.")
    monkeypatch.setattr(wifi.subprocess, "run", run)
    assert wifi._nmcli("connection", "up") == (False, "Error: Not authorized to control networking.")


def test_choosing_a_wifi_network(app, stick, monkeypatch):
    nmcli = FakeNmcli(monkeypatch)
    monkeypatch.setattr(wifi, "status", REAL_WIFI_STATUS)

    def choose(label):
        app.row = next(i for i, r in enumerate(app.system_rows()) if r[0] == label)
        press(app, stick, 0)
        finish_job(app)

    def key(name):
        while not any(name in row for row in app.keys()):
            app.cursor = [4, 0]
            press(app, stick, 0)
        app.cursor = next([r, row.index(name)] for r, row in enumerate(app.keys()) if name in row)
        press(app, stick, 0)

    open_row(app, stick, "Wi-Fi")
    finish_job(app)
    assert [r[:2] for r in app.system_rows()] == [
        ("< Back", "Wi-Fi"), ("My House: 5G", "Connected"), ("Next door", "Good"), ("Caf\u00e9", "No password   Good"),
        ("School", "Weak"), ("Look again", "")]
    choose("My House: 5G")
    assert "now" in app.message[0]
    choose("School")
    assert "user name" in app.message[0]
    choose("Next door")
    key("Cancel")
    assert app.typing is None and app.networks
    choose("Next door")
    key("s")
    key("Done")
    assert app.typing == "s" and "8" in app.typing_title
    app.typing = "secret124"
    key("Done")
    finish_job(app)
    assert app.typing == "secret124" and nmcli.now == "old-id", "only one letter to fix"
    press(app, stick, 1)
    key("3")
    key("Done")
    finish_job(app)
    assert app.message[0] == "Connected to Next door." and app.typing is None and app.networks is None
    assert app.system_rows()[1][:2] == ("Wi-Fi", "Next door") and app.row == 1

    choose("Wi-Fi")
    choose("My House: 5G")
    app.dialog_row = 2      # forget it
    press(app, stick, 0)
    finish_job(app)
    assert list(nmcli.saved.values()) == ["Next door"]
    press(app, stick, 1)
    assert app.networks is None and app.category == app_module.INTERNET
    press(app, stick, 1)
    assert app.category is None


# --- the Pi's own updates --------------------------------------------------

def test_pi_updates_ask_for_a_password(app, stick, monkeypatch):
    state, asked = system.PiUpdates(False, True, ""), []
    monkeypatch.setattr(system, "pi_updates", lambda: state)
    monkeypatch.setattr(system, "needs_password", lambda: True)

    def change(on, restart, password):
        asked.append((on, restart, password))
        if password != "bA!":
            return False, "That password didn't work."
        state.on, state.restart = on, restart
        return True, "ok"
    monkeypatch.setattr(system, "set_pi_updates", change)
    app.pi, app.in_system = state, True

    def choose(label):
        open_row(app, stick, label)
        finish_job(app)

    def key(name):
        while not any(name in row for row in app.keys()):
            app.cursor = [4, 0]
            press(app, stick, 0)
        app.cursor = next([r, row.index(name)] for r, row in enumerate(app.keys()) if name in row)
        press(app, stick, 0)

    choose("Automatic Pi updates")
    assert app.typing == "" and "Automatic Pi updates" in [r[0] for r in all_rows(app)]
    key("Done")
    finish_job(app)
    assert not state.on and "password" in app.message[0]
    choose("Automatic Pi updates")
    for name in ("b", "A", "!", "Done"):
        key(name)
    finish_job(app)
    assert state.on and app.typing is None and app.use_password is None
    monkeypatch.setattr(system, "needs_password", lambda: False)
    monkeypatch.setattr(system, "set_pi_updates", lambda on, restart, password: asked.append(password) or (True, ""))
    choose("Restart if an update needs it")
    assert asked == [(True, True, ""), (True, True, "bA!"), None]


@pytest.mark.parametrize("installed, dump, expected", [
    (False, "", (False, True)),
    (True, 'APT::Periodic::Unattended-Upgrade "1";', (True, False)),
    (True, 'APT::Periodic::Unattended-Upgrade "0";\nUnattended-Upgrade::Automatic-Reboot "false";', (False, False)),
    (True, 'APT::Periodic::Unattended-Upgrade "1";\nUnattended-Upgrade::Automatic-Reboot "true";', (True, True)),
])
def test_reading_pi_updates(tmp_path, monkeypatch, installed, dump, expected):
    monkeypatch.setattr(system, "UNATTENDED", tmp_path if installed else tmp_path / "no")
    monkeypatch.setattr(system, "UPDATED_STAMP", tmp_path / "no")
    monkeypatch.setattr(system.shutil, "which", lambda name: name)
    monkeypatch.setattr(system.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, dump))
    state = system.pi_updates()
    assert (state.on, state.restart, state.last) == (*expected, "")

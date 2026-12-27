#!/usr/bin/env python3
"""Checks that a game will install and run on Arcade Box.

    python3 check_game.py path/to/game [--keys "1:a,2:right:1.5"] [--shots 1,3,6]

It gets the newest Arcade Box, installs the game the way the Pi does, then plays
it without a window: pressing random buttons in a few runs at once, and pressing
--keys in one more. It reports crashes, freezes and how much work a frame is, and
saves one picture with screenshots. The game's own folder isn't changed.

--keys: time:buttons[:how long], in seconds of game time. Buttons are up down
left right a b menu x y l r, joined with + ("3:right+a:0.5"). "2/" in front is player
2 ("4:2/left:1").
"""
import argparse
import ast
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = "https://github.com/alex4acre/arcade-box"
PI_PYTHON = (3, 11)
SHOTS = "1,3,6,10,20,40,80,160"


# --- playing the game, in a process of its own ------------------------------

def play(job):
    import faulthandler
    import time
    real, nap = time.monotonic, time.sleep
    faulthandler.dump_traceback_later(job["seconds"] + 15, exit=True)
    sys.path.insert(0, job["sdk"])
    import pygame
    import arcade_input

    now, frames, begin, shots, starts, stuck = [0.0], [0], [real()], [], [0], [False]
    todo, script = list(job["shots"]), list(job["keys"])
    chance = random.Random(job["seed"])
    random.seed(job["seed"])

    def forward(seconds):
        now[0] += max(seconds, 0.0005)

    class Player(arcade_input.Buttons):
        until = 0

        def __init__(self, n):
            super().__init__()
            self.n = n
            self.stick = object() if n == 0 or n == 1 and job["seed"] % 2 == 0 else None
            # Not every controller has these, so half of the runs go without.
            self._extras = set("xylr") if job["seed"] % 2 == 0 else set()

        def choose(self):
            if job["keys"]:
                return {b for at, who, buttons, long in job["keys"] if who == self.n and at <= now[0] < at + long for b in buttons}
            if now[0] < self.until or self.stick is None:
                return self._held
            self.until = now[0] + chance.choice((0.05, 0.1, 0.1, 0.3, 0.8))
            kind = chance.random()
            move = chance.choice(("left", "right", "up", "down"))
            if kind < 0.45:
                return {move}
            if kind < 0.65:
                return {"a"}
            if kind < 0.75:
                return {move, "a"}
            if kind < 0.83:
                return {"b"}
            if kind < 0.9 and self._extras:
                return {chance.choice("xylr")}
            return set()

    class Controls(Player):
        def __init__(self, *args, **kwargs):
            super().__init__(0)
            self.players = [self, Player(1), Player(2), Player(3)]
            self.quit, self.mappings, self.sticks = False, {}, []
            self.players[0] = Player(0)

        def update(self, events, keyboard=True):
            job["controls"] = True
            self.quit = self.quit or real() - begin[0] > job["seconds"] or any(e.type == pygame.QUIT for e in events)
            for p in self.players:
                p._set(p.choose(), set(), False)
            everyone = set().union(*(p._held for p in self.players))
            self._set(everyone, set(), False)

        def reload(self):
            pass

        def wait_for_release(self):
            pass

    arcade_input.Controls = Controls

    def flip(*_):
        frames[0] += 1
        while todo and now[0] >= todo[0]:
            todo.pop(0)
            shots.append((now[0], pygame.display.get_surface().convert(24)))
        if real() - begin[0] > job["seconds"] + 3:
            stuck[0] = True
            raise SystemExit
    set_mode = pygame.display.set_mode
    pygame.display.set_mode = lambda size=(0, 0), *a, **k: set_mode(size if size[0] else (640, 360))
    pygame.display.flip = pygame.display.update = flip
    pygame.display.toggle_fullscreen = lambda: None

    # The clock belongs to the game: it runs as fast as this computer can.
    class Clock:
        def __init__(self):
            self.last, self.ms = now[0], 0

        def tick(self, fps=0):
            forward(max(0, self.last + (1 / fps if fps else 0) - now[0]))
            self.ms, self.last = round((now[0] - self.last) * 1000), now[0]
            return self.ms

        tick_busy_loop = tick

        def get_time(self):
            return self.ms

        get_rawtime = get_time

        def get_fps(self):
            return 1000 / self.ms if self.ms else 0.0

    error = ""
    try:
        if job["type"] == "makecode":
            import types
            import makecode
            makecode.time = types.SimpleNamespace(monotonic=lambda: now[0], sleep=forward)
            makecode.Controls = Controls
            build = json.loads((Path(job["folder"]) / "_pygame/build.json").read_text(encoding="utf-8"))
            makecode.run(Path(job["folder"]) / "_pygame", build["files"], build["name"], build.get("palette"))
        else:
            import runpy
            pygame.time.Clock = Clock
            pygame.time.get_ticks = lambda: int(now[0] * 1000)
            pygame.time.wait = pygame.time.delay = lambda ms: forward(ms / 1000) or ms
            time.monotonic = time.perf_counter = lambda: now[0]
            start = time.time()
            time.time = lambda: start + now[0]
            time.sleep = forward
            main = Path(job["folder"]) / job["main"]
            sys.argv = [str(main)]
            sys.path[0:0] = [str(main.parent)]
            before = set(sys.modules)
            while True:     # again, if a button left the game early
                try:
                    runpy.run_path(str(main), run_name="__main__")
                except SystemExit as e:
                    if e.code not in (None, 0):
                        raise
                starts[0] += 1
                if job["keys"] or real() - begin[0] > job["seconds"] or starts[0] > 200:
                    break
                for name in set(sys.modules) - before:
                    if str(getattr(sys.modules[name], "__file__", None) or "").startswith(job["folder"]):
                        del sys.modules[name]
    except SystemExit as e:
        if e.code not in (None, 0):
            error = f"It stopped by itself: {e.code}"
    except BaseException:
        import traceback
        # leave out this script's own lines
        error = traceback.format_exc()
    took = real() - begin[0]
    faulthandler.cancel_dump_traceback_later()
    if job["sheet"] and shots:
        w, h = shots[0][1].get_size()
        scale = max(1, 320 // w)
        w, h, across = w * scale, h * scale, min(4, len(shots))
        sheet = pygame.Surface((across * (w + 6), -(-len(shots) // across) * (h + 20)))
        sheet.fill((60, 60, 60))
        pygame.font.init()
        font = pygame.font.Font(None, 18)
        for i, (at, shot) in enumerate(shots):
            x, y = i % across * (w + 6), i // across * (h + 20)
            sheet.blit(font.render(f"{at:.1f} s", True, (255, 255, 255)), (x + 3, y + 2))
            sheet.blit(pygame.transform.scale(shot, (w, h)), (x, y + 16))
        pygame.image.save(sheet, job["sheet"])
    print("RESULT " + json.dumps({"error": error, "frames": frames[0], "game": now[0], "ms": 1000 * took / max(1, frames[0]),
                                  "controls": bool(job.get("controls")), "starts": starts[0], "stuck": stuck[0]}), flush=True)
    os._exit(0)     # the game may have threads that are still waiting


# --- everything before that --------------------------------------------------

def newest_arcade_box(given):
    if given:
        return Path(given).resolve()
    path = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "arcade-box-check"
    if (path / ".git").is_dir():
        if subprocess.run(["git", "-C", path, "pull", "-q", "--ff-only"]).returncode:
            print("! Couldn't update the copy of Arcade Box, so this is an older one:", path)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--depth", "1", REPO, str(path)], check=True)
    return path


def look_over(folder, manifest, problems, notes):
    """What Arcade Box itself wouldn't notice until someone plays."""
    if manifest.type == "pygame":
        if not (folder / manifest.main).is_file():
            problems.append(f'"main" says {manifest.main}, which isn\'t there')
        own = {p.stem for p in folder.rglob("*.py")} | {p.name for p in folder.rglob("*") if p.is_dir()}
        known = set(sys.stdlib_module_names) | own | {"pygame", "numpy", "arcade_input"}
        code = [p.read_text(encoding="utf-8", errors="replace") for p in folder.rglob("*.py")]
        if not any('"menu"' in text or "'menu'" in text for text in code):
            notes.append('no pause menu on MENU (controls.pressed("menu")), so players see no way out')
        for path in sorted(folder.rglob("*.py")):
            try:
                tree = ast.parse(path.read_bytes(), feature_version=PI_PYTHON)
            except SyntaxError as e:
                problems.append(f"{path.relative_to(folder)} line {e.lineno}: {e.msg} (the Pi has Python 3.{PI_PYTHON[1]})")
                continue
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
                for name in names:
                    if name.split(".")[0] not in known:
                        problems.append(f"{path.relative_to(folder)} imports {name}, which isn't on the Pi")
    if manifest.image:
        if Path(manifest.image).suffix.lower() not in (".png", ".jpg", ".jpeg", ".bmp"):
            problems.append(f"the cover {manifest.image} has to be a png, jpg or bmp")
        elif not (folder / manifest.image).is_file():
            problems.append(f"the cover {manifest.image} isn't there")
    elif manifest.type == "pygame":
        notes.append('no cover picture ("image" in game.json)')
    if not manifest.description:
        notes.append("no description, which Arcade Box shows next to the cover")


def parse_keys(text):
    keys = []
    for part in filter(None, text.split(",")):
        at, buttons, *long = part.strip().split(":")
        who, _, buttons = buttons.rpartition("/")
        names = buttons.split("+")
        wrong = [b for b in names if b not in ("up", "down", "left", "right", "a", "b", "menu", "x", "y", "l", "r")]
        if wrong:
            sys.exit(f"--keys: there's no button {wrong[0]!r}")
        keys.append((float(at), int(who or 1) - 1, names, float(long[0]) if long else 0.15))
    return keys


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("game", type=Path)
    parser.add_argument("--keys", default="", help="also play with these buttons")
    parser.add_argument("--shots", default=SHOTS, help="when to take pictures, in seconds of game time")
    parser.add_argument("--seconds", type=float, default=15, help="real time for each run (the game's clock runs faster)")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", type=Path, help="folder for the pictures (default: a new temporary one)")
    parser.add_argument("--arcade-box", help="a copy of Arcade Box to use, for example with your own changes")
    args = parser.parse_args()
    keys = parse_keys(args.keys)
    if not args.game.is_dir():
        sys.exit(f"There's no folder {args.game}")
    os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
    for module in ("pygame", "numpy"):
        try:
            __import__(module)
        except ImportError:
            sys.exit(f"This needs {module}: python3 -m pip install pygame numpy")

    box = newest_arcade_box(args.arcade_box)
    work = Path(tempfile.mkdtemp(prefix="arcade-check-"))
    out = (args.out or work).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("ARCADE_BOX_HOME", str(Path.home() / ".cache" / "arcade-box-check-data"))    # keeps the compiler
    sys.path.insert(0, str(box))
    from arcadebox import library
    from arcadebox.platforms import PLATFORMS

    folder = work / "game"
    shutil.copytree(args.game, folder, ignore=shutil.ignore_patterns(".git", "node_modules", "pxt_modules", "built", "_pygame", "__pycache__"))
    try:
        manifest = library.read_manifest(folder)
    except ValueError as e:
        sys.exit(f"FAILED: {e}")
    if not manifest:
        sys.exit("FAILED: no game.json (Pygame) or pxt.json (MakeCode) in that folder, so Arcade Box won't list it")
    if manifest.type not in PLATFORMS:
        sys.exit(f"FAILED: Arcade Box has no {manifest.type} games, only {', '.join(PLATFORMS)}")
    print(f"{manifest.name} ({manifest.type}), checked with Arcade Box", subprocess.run(
        ["git", "-C", box, "log", "-1", "--format=%h of %cs"], capture_output=True, text=True).stdout.strip() or box)

    problems, notes = [], []
    look_over(folder, manifest, problems, notes)
    if manifest.type == "makecode":     # Arcade Box itself only names the first two
        from arcadebox import makecode
        try:
            made = subprocess.run([shutil.which("node") or "node", str(box / "arcadebox/makecode/convert.js"), str(makecode.typescript()),
                                   str(folder), str(work / "converted")], capture_output=True, text=True)
            problems += [f"can't convert: {p}" for p in json.loads(made.stdout).get("problems") or []]
        except (OSError, ValueError):
            pass    # build() words this better
    if not problems:
        try:
            PLATFORMS[manifest.type].build(folder, manifest)
        except ValueError as e:
            problems.append(str(e))
    if problems:
        print("\nFAILED: it wouldn't install or start.")
        for p in dict.fromkeys(problems):
            print(" -", p)
        sys.exit(1)

    def start(name, seed, script):
        saves = work / f"saves-{name}"
        saves.mkdir()
        job = {"type": manifest.type, "folder": str(folder), "main": manifest.main, "sdk": str(box / "arcadebox/sdk"),
               "seconds": args.seconds, "seed": seed, "keys": script, "sheet": str(out / f"{name}.png"),
               "shots": sorted(float(s) for s in args.shots.split(","))}
        log = open(work / f"{name}.log", "w+")
        return name, log, subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--play", json.dumps(job)], cwd=folder, stdout=log, stderr=log,
            env={**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy", "ARCADE_SAVE_DIR": str(saves),
                 "PYTHONDONTWRITEBYTECODE": "1", "PYGAME_HIDE_SUPPORT_PROMPT": "1"})

    runs = [start(f"random-{n}", n, []) for n in range(1, args.runs + 1)] + ([start("keys", 1, keys)] if keys else [])
    failed, slowest = False, 0
    for name, log, process in runs:
        process.wait()
        log.seek(0)
        text = log.read()
        lines = text.splitlines()
        result = next((json.loads(line[7:]) for line in lines if line.startswith("RESULT ")), None)
        if not result:
            failed = True
            print(f"\n{name}: FROZE or died. The end of its log:\n" + "\n".join(lines[-25:]))
            continue
        if result["frames"] > 300:
            slowest = max(slowest, result["ms"])
        print(f"{name}: {result['frames']} frames, {result['game'] / 60:.1f} minutes of play, {result['ms']:.1f} ms of work a frame")
        if result["error"]:
            failed = True
            print("CRASHED:\n" + "\n".join(result["error"].strip().splitlines()[-14:]))
        elif not result["controls"]:
            failed = True
            print("PROBLEM: it never asked Controls for buttons, so Joy-Cons won't work")
        elif result["stuck"]:
            failed = True
            print("PROBLEM: it kept running after controls.quit was set, so it can't be left normally")
        elif result["starts"] > 20:
            notes.append(f"{name}: the game ended {result['starts']} times. Does it stop by itself, or can B leave it too easily?")
        if (out / f"{name}.png").exists():
            print("  pictures:", out / f"{name}.png")
    for note in dict.fromkeys(notes):
        print("Note:", note)
    if slowest > 3:
        print(f"Note: {slowest:.1f} ms a frame is a lot. A Pi 3B+ can easily be ten times slower than this computer, "
              "and has 33 ms a frame at 30 fps.")
    print("\nFAILED" if failed else "\nPASSED. Look at the pictures before you call it done.")
    sys.exit(failed)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--play"]:
        play(json.loads(sys.argv[2]))
    main()

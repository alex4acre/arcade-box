"""Starts a game, and stops it if someone holds MENU on a controller."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from .paths import APP_DIR, SDK_DIR, controls_file, data_dir
from .platforms import PLATFORMS


def stop(process):
    """Ask nicely first, so the game can save, then insist."""
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGCONT)      # a frozen one can't do anything, not even stop
    except ProcessLookupError:
        return
    for sig, wait in ((signal.SIGTERM, 3), (signal.SIGKILL, 5)):
        try:
            os.killpg(process.pid, sig)
            process.wait(wait)
            return
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


def start_watcher(env):
    env = {**env, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
           "SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS": "1"}
    return subprocess.Popen([sys.executable, "-m", "arcadebox.watcher"], cwd=APP_DIR, env=env,
                            start_new_session=True)


class Running:
    """The game that's being played, for whoever wants to put it to sleep."""

    def __init__(self, process, active_file):
        self.process, self.active_file = process, active_file
        self.last, self.active_at = None, time.monotonic()

    def idle(self):
        """Seconds since a button was pressed. 0 if the game doesn't tell, because it doesn't use Controls."""
        try:
            changed = self.active_file.stat().st_mtime_ns
        except OSError:
            return 0
        if changed != self.last:
            self.last, self.active_at = changed, time.monotonic()
        return time.monotonic() - self.active_at

    def freeze(self):
        """Stop it where it is. It uses no power then, and nothing happens in it."""
        os.killpg(self.process.pid, signal.SIGSTOP)

    def thaw(self):
        os.killpg(self.process.pid, signal.SIGCONT)
        self.active_at = time.monotonic()


START_TIME = 40     # seconds. After that, a game that hasn't said it has a window gets the screen anyway


def play(gid, folder, manifest, starting=lambda: None, playing=lambda seconds, running: None):
    """Run a game until it ends. Returns "" or the end of its error message.

    Calls starting() again and again until the game has a window, and then
    playing(), with how long that window has been there and a Running.
    """
    platform = PLATFORMS.get(manifest.type)
    if platform is None:
        return f"{manifest.type} games aren't supported yet"
    saves, logs = data_dir() / "saves" / gid, data_dir() / "logs"
    saves.mkdir(parents=True, exist_ok=True)
    logs.mkdir(exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(SDK_DIR), env.get("PYTHONPATH")]))
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["ARCADE_SAVE_DIR"] = str(saves)
    env["ARCADE_CONTROLS_FILE"] = str(controls_file())

    try:
        command = platform.command(folder, manifest)
    except ValueError as e:
        return str(e)

    log_path = logs / f"{gid}.log"
    signal_file = data_dir() / "game-shown"
    signal_file.unlink(missing_ok=True)
    env["ARCADE_SHOWN_FILE"] = str(signal_file)
    # Somewhere in memory if possible, because it changes all the time
    active_file = Path(os.environ.get("XDG_RUNTIME_DIR") or data_dir()) / "arcade-box-active"
    active_file.unlink(missing_ok=True)
    give_up = time.monotonic() + START_TIME
    stopped = waiting = False
    shown_at = 0
    with open(log_path, "wb") as log:
        try:
            game = subprocess.Popen(command, cwd=folder, env={**env, "ARCADE_ACTIVE_FILE": str(active_file)},
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            return f"Couldn't start: {e.strerror}"
        watcher, running = None, Running(game, active_file)
        try:
            watcher = start_watcher(env)
            waiting = True
            while game.poll() is None:
                if waiting and (signal_file.exists() or time.monotonic() > give_up):
                    waiting, shown_at = False, time.monotonic()
                if watcher.poll() == 10:
                    stopped = True
                    break
                if waiting:
                    starting()
                else:
                    playing(time.monotonic() - shown_at, running)
                time.sleep(0.03 if waiting else 0.1)
        finally:
            stop(game)
            if watcher:
                stop(watcher)
    if stopped or game.returncode == 0:
        return ""
    lines = log_path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    return lines[-1] if lines else f"It stopped with code {game.returncode}"

"""Starts a game, and stops it if someone holds MENU on a controller."""
import os
import signal
import subprocess
import sys
import time

from .paths import APP_DIR, SDK_DIR, controls_file, data_dir
from .platforms import PLATFORMS


def stop(process):
    """Ask nicely first, so the game can save, then insist."""
    if process.poll() is not None:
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


START_TIME = 40     # seconds. After that, a game that hasn't said it has a window gets the screen anyway


def play(gid, folder, manifest, starting=lambda: None, playing=lambda seconds: None):
    """Run a game until it ends. Returns "" or the end of its error message.

    Calls starting() again and again until the game has a window, and then
    playing(), with how long that window has been there.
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
    give_up = time.monotonic() + START_TIME
    stopped = waiting = False
    shown_at = 0
    with open(log_path, "wb") as log:
        try:
            game = subprocess.Popen(command, cwd=folder, env=env,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            return f"Couldn't start: {e.strerror}"
        watcher = None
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
                    playing(time.monotonic() - shown_at)
                time.sleep(0.03 if waiting else 0.1)
        finally:
            stop(game)
            if watcher:
                stop(watcher)
    if stopped or game.returncode == 0:
        return ""
    lines = log_path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    return lines[-1] if lines else f"It stopped with code {game.returncode}"

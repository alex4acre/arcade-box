"""Updates Arcade Box once after the Pi starts, before the app itself.

So if a version is so broken that it won't open, turning the Pi off and on gets
the fix. For the same reason this uses nothing else from Arcade Box, except
Bigfoot, and does without him if need be. run.sh starts it, and then the app.
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")   # a new one each time Linux starts
ONLINE_WAIT = 30        # seconds. Wi-Fi may need a while


def data_dir():     # as in paths.py
    share = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(os.environ.get("ARCADE_BOX_HOME") or Path(share) / "arcade-box")


def git(*args):
    return ["git", "-C", str(APP_DIR), "-c", "user.name=Arcade Box", "-c", "user.email=arcade-box@localhost", *args]


def run(command, timeout=60, skip=None):
    """(worked, output). Stops early if skip is set."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "ARCADE_SUDO": "sudo -n"}
    process = subprocess.Popen(command, cwd=APP_DIR, env=env, text=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    until = time.monotonic() + timeout
    while True:
        try:
            output, _ = process.communicate(timeout=0.2)
            return process.returncode == 0, output.strip()
        except subprocess.TimeoutExpired:
            if time.monotonic() > until or skip and skip.is_set():
                process.kill()
                process.communicate()
                return False, ""


def first_time():
    """Is this the first start since the Pi was turned on? Also remembers it."""
    try:
        if json.loads((data_dir() / "settings.json").read_text()).get("update_at_start") is False:
            return False
    except (OSError, ValueError, AttributeError):
        pass
    try:
        boot = BOOT_ID.read_text().strip()
    except OSError:
        return False
    note = data_dir() / "last-boot"
    try:
        if note.read_text().strip() == boot:
            return False
    except (OSError, ValueError):
        pass
    try:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(boot)
    except OSError:
        pass
    return True


def works():
    """Can the app at least be loaded?"""
    return run([sys.executable, "-c", "import arcadebox.app"], 120)[0]


def update(skip, say=lambda text, can_skip: None):
    """Get the newest version if there is one. Returns what happened, for the log."""
    say("Looking for a new Arcade Box...", True)
    # Left behind if the plug was pulled during an update. Nothing else uses it this early.
    (APP_DIR / ".git" / "index.lock").unlink(missing_ok=True)
    until = time.monotonic() + ONLINE_WAIT
    while not run(git("fetch", "--quiet"), 60, skip)[0]:
        if skip.is_set() or time.monotonic() > until:
            return "skipped" if skip.is_set() else "couldn't reach GitHub"
        skip.wait(2)
    before = run(git("rev-parse", "HEAD"))[1]
    newest = run(git("rev-parse", "@{upstream}"))[1]
    if not before or not newest:
        return "this isn't a copy from GitHub"
    behind = run(git("rev-list", "--count", "HEAD..@{upstream}"))[1] not in ("", "0")
    if not behind and works():
        return "up to date"

    say("Updating Arcade Box...", False)
    if not behind or not run(git("merge", "--ff-only", "@{upstream}"))[0]:
        # Something was changed or damaged here.
        if works():
            return "files were changed on this Pi, so it wasn't updated"
        # It can't start anyway. Set the changes aside and take what's on GitHub.
        run(git("branch", f"before-rescue-{int(time.time())}"))
        run(git("stash", "push", "--include-untracked"))
        if not run(git("reset", "--hard", newest))[0]:
            return "couldn't be repaired"
    elif not works():
        run(git("reset", "--keep", before))
        return "the new version has a problem, so the old one was kept"
    say("Installing. This can take a few minutes...", False)
    done, _ = run(["sh", str(APP_DIR / "install.sh")], 1800)
    return "updated" if done else "updated, but install.sh didn't finish"


def show(state, skip, busy, windowed):
    """Bigfoot walks until it's done. Any button skips looking, but not installing."""
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    import pygame
    pygame.display.init()
    pygame.font.init()
    pygame.joystick.init()
    screen = pygame.display.set_mode((640, 360), pygame.SCALED | (0 if windowed else pygame.FULLSCREEN))
    pygame.display.set_caption("Arcade Box")
    pygame.mouse.set_visible(windowed)
    fonts = [pygame.font.Font(None, size) for size in (26, 18)]
    sticks, started = [], time.monotonic()
    try:
        from .bigfoot import walking
    except Exception:
        walking = None
    while busy.is_alive():
        for event in pygame.event.get():
            if event.type == pygame.JOYDEVICEADDED:
                sticks.append(pygame.joystick.Joystick(event.device_index))
            elif event.type in (pygame.KEYDOWN, pygame.JOYBUTTONDOWN, pygame.QUIT) and state["can_skip"]:
                skip.set()
        screen.fill((18, 22, 40))
        if walking:
            picture = walking(time.monotonic() - started)
            screen.blit(picture, ((640 - picture.get_width()) // 2, 70))
        for font, text, y, color in ((fonts[0], state["text"], 300, (255, 200, 64)),
                                     (fonts[1], "Any button: skip" if state["can_skip"] else "Leave the Pi on",
                                      332, (160, 168, 196))):
            image = font.render(text, True, color)
            screen.blit(image, ((640 - image.get_width()) // 2, y))
        pygame.display.flip()
        time.sleep(1 / 30)
    pygame.quit()


def main():
    if not first_time():
        return
    skip, state = threading.Event(), {"text": "", "can_skip": True}

    def say(text, can_skip):
        state.update(text=text, can_skip=can_skip)

    def work():
        try:
            result = update(skip, say)
        except Exception as e:
            result = f"went wrong: {e}"
        try:
            (data_dir() / "logs").mkdir(exist_ok=True)
            (data_dir() / "logs" / "start-update.log").write_text(f"{time.ctime()}: {result}\n")
        except OSError:
            pass
    busy = threading.Thread(target=work)
    busy.start()
    try:
        show(state, skip, busy, "--windowed" in sys.argv)
    except Exception:
        pass        # it also works without a picture
    busy.join()


if __name__ == "__main__":
    main()

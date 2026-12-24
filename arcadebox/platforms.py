"""The kinds of games Arcade Box can run.

To add a platform (TIC-80, ...), write a class with the same three
methods and add it to PLATFORMS. A game picks one with "type" in game.json. MakeCode Arcade games
don't need a game.json: their own pxt.json is enough.
"""
import sys

from .makecode import MakeCodePlatform
from .paths import SDK_DIR


class PygamePlatform:
    label = "Pygame"

    def build(self, folder, manifest):
        """Get a downloaded game ready. Raise ValueError if it can't work."""
        for path in sorted(folder.rglob("*.py")):
            name = path.relative_to(folder)
            try:
                compile(path.read_bytes(), str(name), "exec")
            except SyntaxError as e:
                raise ValueError(f"{name} has a mistake on line {e.lineno}: {e.msg}")
            except ValueError as e:
                raise ValueError(f"{name} can't be read: {e}")

    def ready(self, folder):
        """Can it start right away?"""
        return True

    def command(self, folder, manifest):
        return [sys.executable, str(SDK_DIR / "game_shown.py"), str(folder / manifest.main)]


PLATFORMS = {"pygame": PygamePlatform(), "makecode": MakeCodePlatform()}

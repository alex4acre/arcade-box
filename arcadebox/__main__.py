import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from .library import read_manifest


def main():
    parser = argparse.ArgumentParser(prog="arcadebox", description="Browse, install and play your games.")
    parser.add_argument("--windowed", action="store_true", help="run in a window instead of full screen")
    parser.add_argument("--play", metavar="FOLDER", type=Path, help="try a game straight from its folder")
    args = parser.parse_args()
    if args.play:
        from .play import play
        folder = args.play.resolve()
        try:
            manifest = read_manifest(folder)
            if manifest is None:
                raise ValueError("there's no game.json or pxt.json")
        except (OSError, ValueError) as e:
            sys.exit(f"Can't read the game in {folder}: {e}")
        with tempfile.TemporaryDirectory() as temp:
            run_from = folder
            if manifest.type == "makecode":     # convert a copy, not the original
                run_from = Path(temp) / "game"
                shutil.copytree(folder, run_from, ignore=shutil.ignore_patterns(".git", "node_modules", "pxt_modules"))
            error = play(f"dev-{folder.name}", run_from, manifest)
        sys.exit(f"The game stopped: {error}" if error else 0)
    from .app import App
    App(windowed=args.windowed).run()


main()

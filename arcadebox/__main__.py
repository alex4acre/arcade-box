import argparse
import sys
from pathlib import Path

from .library import Manifest


def main():
    parser = argparse.ArgumentParser(prog="arcadebox", description="Browse, install and play your games.")
    parser.add_argument("--windowed", action="store_true", help="run in a window instead of full screen")
    parser.add_argument("--play", metavar="FOLDER", type=Path, help="try a game straight from its folder")
    args = parser.parse_args()
    if args.play:
        from .play import play
        folder = args.play.resolve()
        try:
            manifest = Manifest.parse((folder / "game.json").read_bytes())
        except (OSError, ValueError) as e:
            sys.exit(f"Can't read {folder / 'game.json'}: {e}")
        error = play(f"dev-{folder.name}", folder, manifest)
        sys.exit(f"The game stopped: {error}" if error else 0)
    from .app import App
    App(windowed=args.windowed).run()


main()

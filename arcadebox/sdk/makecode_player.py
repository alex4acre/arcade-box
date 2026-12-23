"""Plays a converted MakeCode game: python3 makecode_player.py <game folder>"""
import json
import sys
from pathlib import Path

import makecode

folder = Path(sys.argv[1])
build = json.loads((folder / "_pygame" / "build.json").read_text(encoding="utf-8"))
makecode.run(folder / "_pygame", build["files"], build["name"], build.get("palette"))

"""Where Arcade Box keeps its files. Nothing is written into the app folder."""
import json
import os
import tempfile
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
SDK_DIR = Path(__file__).resolve().parent / "sdk"


def data_dir():
    override = os.environ.get("ARCADE_BOX_HOME")
    if override:
        base = Path(override)
    else:
        share = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
        base = Path(share) / "arcade-box"
    base.mkdir(parents=True, exist_ok=True)
    return base


def controls_file():
    return data_dir() / "controls.json"


def read_json(path, default):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path, data):
    """Write in one step, so pulling the plug can't leave half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

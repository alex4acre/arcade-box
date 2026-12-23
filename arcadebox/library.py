"""The games on this machine: reading, installing and removing them."""
import json
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import makecode
from .paths import data_dir, read_json, write_json
from .platforms import PLATFORMS

# What describes a game, in the order we look for it
MANIFESTS = ("game.json", "pxt.json")
MAX_UNPACKED = 500 * 1024 * 1024


@dataclass
class Manifest:
    """What a game's game.json, or MakeCode's pxt.json, says."""
    name: str
    description: str
    type: str
    main: str
    image: str

    @classmethod
    def parse(cls, raw, source="game.json"):
        try:
            data = json.loads(raw)
        except ValueError:
            raise ValueError(f"{source} isn't valid JSON")
        if source == "pxt.json":
            if not makecode.is_game(data):
                raise ValueError("this isn't a MakeCode Arcade game")
            data = {"name": makecode.title(str(data.get("name", ""))), "description": data.get("description"),
                    "type": "makecode"}
        if not isinstance(data, dict) or not isinstance(data.get("name"), str):
            raise ValueError('game.json needs a "name"')

        def text(key, default):
            value = data.get(key, default)
            return value if isinstance(value, str) else default

        kind = text("type", "pygame").lower()
        manifest = cls(data["name"].strip()[:60] or "Untitled", text("description", "")[:300],
                       kind,
                       "pxt.json" if kind == "makecode" else text("main", "main.py"), text("image", ""))
        for path in (manifest.main, manifest.image):
            if not inside(path):
                raise ValueError(f"game.json points outside the game's folder: {path}")
        return manifest


def read_manifest(folder):
    """The manifest of a game on this machine, or None if there isn't one."""
    for name in MANIFESTS:
        if (folder / name).is_file():
            return Manifest.parse((folder / name).read_bytes(), name)
    return None


def inside(path):
    p = PurePosixPath(path)
    return not p.is_absolute() and ".." not in p.parts and "\\" not in path


def game_id(repo, folder):
    parts = [repo.replace("/", "--")] + ([folder.replace("/", "--")] if folder else [])
    return re.sub(r"[^a-z0-9._-]", "-", "--".join(parts).lower())


@dataclass
class InstalledGame:
    id: str
    folder: Path
    manifest: Manifest
    version: str

    @property
    def cover(self):
        if self.manifest.image:
            return self.folder / self.manifest.image
        # MakeCode games take a picture of themselves the first time they're played
        return data_dir() / "saves" / self.id / "cover.png"


def games_dir():
    path = data_dir() / "games"
    path.mkdir(exist_ok=True)
    return path


def recover():
    """Finish or undo an install that was cut off, for example by a power cut."""
    for old in games_dir().glob(".old-*"):
        target = games_dir() / old.name[len(".old-"):]
        if target.exists():
            shutil.rmtree(old, ignore_errors=True)
        else:
            old.rename(target)
    for new in games_dir().glob(".new-*"):
        shutil.rmtree(new, ignore_errors=True)


def installed_games():
    games = []
    for path in games_dir().iterdir():
        if path.name.startswith("."):
            continue
        try:
            manifest = read_manifest(path / "files")
        except (OSError, ValueError):
            continue
        if manifest is None:
            continue
        info = read_json(path / "install.json", {})
        games.append(InstalledGame(path.name, path / "files", manifest, info.get("version", "")))
    return sorted(games, key=lambda g: g.manifest.name.lower())


def unpack(archive, folder, target):
    """Unpack one folder of a GitHub zip, whose files all sit in a top folder."""
    prefix = PurePosixPath(folder).parts if folder else ()
    total = 0
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            parts = PurePosixPath(item.filename).parts[1:]
            if item.is_dir() or parts[:len(prefix)] != prefix:
                continue
            rest = parts[len(prefix):]
            if not rest or not inside("/".join(rest)):
                continue
            total += item.file_size
            if total > MAX_UNPACKED:
                raise ValueError("this game is too big")
            out = target.joinpath(*rest)
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)


def install(archive, repo, folder, version):
    """Install from a downloaded zip. The old version stays if anything fails."""
    gid = game_id(repo, folder)
    staging = Path(tempfile.mkdtemp(dir=games_dir(), prefix=".new-"))
    try:
        files = staging / "files"
        files.mkdir()
        try:
            unpack(archive, folder, files)
        except zipfile.BadZipFile:
            raise ValueError("the download was damaged. Try again")
        manifest = read_manifest(files)
        if manifest is None:
            raise ValueError("game.json is missing")
        platform = PLATFORMS.get(manifest.type)
        if platform is None:
            raise ValueError(f"{manifest.type} games aren't supported yet")
        if not (files / manifest.main).is_file():
            raise ValueError(f"{manifest.main} is missing")
        platform.build(files, manifest)
        write_json(staging / "install.json", {"repo": repo, "folder": folder, "version": version})

        target, old = games_dir() / gid, games_dir() / f".old-{gid}"
        shutil.rmtree(old, ignore_errors=True)
        if target.exists():
            target.rename(old)
        try:
            staging.rename(target)
        except OSError:
            if old.exists():
                old.rename(target)
            raise
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return gid


def remove(gid):
    """Remove a game. Its saves and high scores are kept."""
    if any(g.id == gid for g in installed_games()):
        shutil.rmtree(games_dir() / gid)

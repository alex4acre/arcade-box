"""Finds a picture for each game: one it brings along, or else its best sprite."""
import base64
import binascii
import json
import re

import pygame

from . import github, library
from .paths import data_dir

PALETTE = "000000ffffffff2121ff93c4ff8135fff609249ca378dc52003fad87f2ff8e2ec4a4839f5c406ce5cdc491463d000000"
BROUGHT = ("icon.png", "cover.png")
LITERAL = re.compile(r"img\s*`([^`]*)`")
NAME = re.compile(r"(\w+)\s*(?::\s*\w+\s*)?[=:]\s*(?:\w+\()?\s*$")
HEROES = ("hero", "player", "main", "title", "logo", "icon")
MAX_FILES = 6


def icon_file(gid, version):
    """Where a game's picture is kept. It's looked for again when the game changes."""
    return data_dir() / "icons" / f"{gid}@{re.sub(r'[^A-Za-z0-9]', '', version)[:12]}.png"


def find_missing(games):
    """Look for the pictures that aren't here yet. games: RemoteGame or InstalledGame"""
    for game in games:
        target = icon_file(game.id, game.version)
        if target.exists():
            continue
        if isinstance(game, library.InstalledGame):
            kind, read = game.manifest.type, lambda path, g=game: (g.folder / path).read_bytes()
        else:
            kind, read = game.type, lambda path, g=game: github.fetch_file(g, path)
        try:
            picture = find(kind, game_name(game), read)
        except github.GitHubError:
            continue        # offline, so try again later
        except Exception:   # Something odd in one game mustn't cost the others their pictures.
            picture = None
        target.parent.mkdir(exist_ok=True)
        for old in target.parent.glob(f"{game.id}@*.png"):
            old.unlink()
        if picture:
            new = target.with_name("new.png")
            pygame.image.save(picture, str(new))
            new.replace(target)
        else:
            target.touch()      # empty: there isn't any


def game_name(game):
    return game.manifest.name if isinstance(game, library.InstalledGame) else game.name


def find(kind, name, read):
    """The picture, or None. read(path) gives a file, or raises FileNotFoundError."""
    def text(path):
        try:
            return read(path).decode("utf-8", "replace")
        except (FileNotFoundError, IsADirectoryError):
            return ""

    for path in BROUGHT:
        try:
            return load(read(path))
        except (FileNotFoundError, IsADirectoryError, pygame.error):
            pass
    if kind != "makecode":
        return None
    project = parse(text("pxt.json"))
    return best_sprite([(f, text(f)) for f in project_files(project)], project, name)


def load(data):
    import io
    picture = pygame.image.load(io.BytesIO(data))
    if max(picture.get_size()) > 4096:
        raise pygame.error("too big")
    return picture


def parse(raw):
    try:
        found = json.loads(raw)
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def project_files(project):
    """The files most likely to have pictures, best first."""
    listed = project.get("files")
    names = [f for f in (listed if isinstance(listed, list) else [])
             if isinstance(f, str) and f.endswith((".ts", ".jres")) and library.inside(f)]
    return sorted(names, key=lambda f: not re.search(r"art|image|sprite|asset|main|pic", f, re.I))[:MAX_FILES]


def drawn_in_code(source):
    """(name, rows of color numbers) for each img`...`"""
    for match in LITERAL.finditer(source):
        name = NAME.search(source[max(0, match.start() - 80):match.start()])
        rows = [[0 if c == "." else int(c, 16) for c in line if c in ".0123456789abcdefABCDEF"]
                for line in match.group(1).splitlines()]
        yield name.group(1) if name else "", [row for row in rows if row]


def drawn_in_editor(source):
    """The same for the pictures from MakeCode's asset editor."""
    for key, value in parse(source).items():
        if isinstance(value, str):
            value = {"data": value}
        if key == "*" or not isinstance(value, dict) or not isinstance(value.get("data"), str):
            continue
        try:
            data = base64.b64decode(value["data"])
        except (binascii.Error, ValueError):
            continue
        if len(data) < 8 or data[:2] != b"\x87\x04":
            continue
        w, h = data[2] | data[3] << 8, data[4] | data[5] << 8
        tall = (h * 4 + 31) // 32 * 4       # bytes in a column
        if len(data) < 8 + w * tall:
            continue
        yield str(value.get("displayName") or key), [
            [data[8 + x * tall + y // 2] >> (4 if y % 2 else 0) & 15 for x in range(w)] for y in range(h)]


def colors(sources, project):
    chosen = project.get("palette")
    text = PALETTE
    if isinstance(chosen, list) and len(chosen) == 16 and all(re.fullmatch("#[0-9a-fA-F]{6}", str(c)) for c in chosen):
        text = "".join(c[1:] for c in chosen)
    elif any("setPalette" in s for _, s in sources):
        own = re.search(r"hex\s*`\s*([0-9a-fA-F]{96})\s*`", "\n".join(s for _, s in sources))
        text = own.group(1) if own else text
    return [tuple(bytes.fromhex(text[i:i + 6])) for i in range(0, 96, 6)]


def best_sprite(sources, project, title):
    """What the game is most likely about: big, colorful, or named like the game or its hero."""
    words = [w for w in re.split(r"\W+", title.lower()) if len(w) > 3]
    best, best_score = None, 0
    for file, source in sources:
        for name, rows in (drawn_in_editor if file.endswith(".jres") else drawn_in_code)(source):
            width = max(map(len, rows), default=0)
            dots = [c for row in rows for c in row if c]
            if not (8 <= width <= 64 and 8 <= len(rows) <= 64) or len(set(dots)) < 3 or len(dots) < 40:
                continue
            name = name.lower()
            score = min(len(dots), 600) * min(len(set(dots)), 7)
            if len(dots) == width * len(rows):
                score *= 0.4        # full to the edges, so likely a tile
            if any(w in name or len(name) > 3 and name in w for w in words):
                score *= 4
            if any(h in name for h in HEROES):
                score *= 2
            if score > best_score:
                best, best_score = rows, score
    if not best:
        return None
    palette = colors(sources, project)
    picture = pygame.Surface((max(map(len, best)), len(best)), pygame.SRCALPHA)
    for y, row in enumerate(best):
        for x, c in enumerate(row):
            if c:
                picture.set_at((x, y), (*palette[c], 255))
    return picture.subsurface(picture.get_bounding_rect()).copy()

"""Packs MakeCode Arcade's gallery (sprites.castle, sprites.food and so on).

    python3 make_gallery.py <node_modules folder with pxt-arcade's libs/device>

Only needed when MakeCode adds pictures. It writes gallery.json.gz, with the
pictures and songs, and gallery.d.ts, with their names for the converter.
"""
import gzip
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(folder):
    """{"sprites.castle.tileGrass1": base64} and the names of the songs"""
    found, songs = {}, set()
    data = {}
    for path in sorted(folder.rglob("*.jres")):
        entries = json.loads(path.read_text(encoding="utf-8"))
        space = entries.pop("*")["namespace"]
        for name, entry in entries.items():
            data[f"{space}.{name}"] = entry if isinstance(entry, str) else entry.get("data")
    for path in sorted(folder.rglob("*.ts")):
        space = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if m := re.match(r"\s*namespace ([\w.]+)", line):
                space = m[1]
            elif m := re.match(r"\s*export const (\w+) = (image\.ofBuffer|music\.createSong)\(hex``\)", line):
                name = f"{space}.{m[1]}"
                if not data.get(name):
                    raise SystemExit(f"no picture for {name}")
                found[name] = data[name]
                if "Song" in m[2]:
                    songs.add(name)
    return found, songs


def main():
    found, songs = read(Path(sys.argv[1]))
    raw = json.dumps(found, sort_keys=True, separators=(",", ":")).encode()
    (HERE / "gallery.json.gz").write_bytes(gzip.compress(raw, 9, mtime=0))
    spaces = {}
    for name in sorted(found):
        space, _, short = name.rpartition(".")
        spaces.setdefault(space, []).append(f"{short}: {'music.Playable' if name in songs else 'Image'}")
    lines = ["// The names in MakeCode Arcade's gallery. Made by make_gallery.py."]
    lines += [f"declare namespace {space} {{ const {', '.join(names)} }}" for space, names in spaces.items()]
    (HERE / "gallery.d.ts").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(len(found), "pictures and songs")


if __name__ == "__main__":
    main()

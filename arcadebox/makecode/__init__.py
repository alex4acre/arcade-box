"""MakeCode Arcade games: converts them to Python so they can run on Pygame.

convert.js does the converting, with Node.js and Microsoft's TypeScript
compiler. arcadebox/sdk/makecode.py is what the converted games run on.
"""
import base64
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

from ..paths import SDK_DIR, data_dir, write_json

HERE = Path(__file__).resolve().parent
OUT = "_pygame"     # the converted game, inside the game's folder

# This version also runs on the older Node.js that Raspberry Pi OS can have.
TYPESCRIPT = "4.9.5"
TYPESCRIPT_URL = f"https://registry.npmjs.org/typescript/-/typescript-{TYPESCRIPT}.tgz"
TYPESCRIPT_SHA512 = "1FXk9E2Hm+QzZQ7z+McJiHL4NW1F2EzMu9Nq9i3zAaGqibafqYwCVU6WyWAuyQRRzOlxou8xZSyXLEN8oKj24g=="


def is_game(data):
    """Is this pxt.json a MakeCode Arcade game, and not micro:bit or an extension?"""
    if not isinstance(data, dict) or "main.ts" not in (data.get("files") or []):
        return False
    target = data.get("targetVersions")
    return "arcade" in (data.get("supportedTargets") or []) or (
        isinstance(target, dict) and target.get("targetId") == "arcade")


def title(name):
    """MakeCode names are often like "santa-dash"."""
    words = re.sub(r"[-_\s]+", " ", name).split()
    return " ".join(w[:1].upper() + w[1:] for w in words)


def typescript():
    """The compiler, downloaded the first time it's needed."""
    path = data_dir() / "tools" / f"typescript-{TYPESCRIPT}.js"
    if path.is_file():
        return path
    try:
        request = urllib.request.Request(TYPESCRIPT_URL, headers={"User-Agent": "arcade-box"})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read(40 * 1024 * 1024)
    except OSError:
        raise ValueError("the MakeCode converter couldn't be downloaded. Check the internet connection")
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != TYPESCRIPT_SHA512:
        raise ValueError("the MakeCode converter's download was damaged. Try again")
    path.parent.mkdir(exist_ok=True)
    new = path.with_suffix(".new")
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        with tar.extractfile("package/lib/typescript.js") as src, open(new, "wb") as dst:
            shutil.copyfileobj(src, dst)
    new.replace(path)
    return path


def converter_version():
    """Changes when the converter does, so installed games get converted again."""
    parts = [(HERE / name).read_bytes() for name in ("convert.js", "api.d.ts", "gallery.d.ts", "gallery.json.gz")]
    return hashlib.sha256(b"".join(parts)).hexdigest()[:16]


class MakeCodePlatform:
    label = "MakeCode"

    def build(self, folder, manifest):
        node = shutil.which("node") or shutil.which("nodejs")
        if not node:
            raise ValueError("MakeCode games need Node.js. Run ./install.sh in the arcade-box folder")
        try:
            config = json.loads((folder / "pxt.json").read_bytes())
        except (OSError, ValueError):
            raise ValueError("pxt.json is missing or damaged")
        compiler = typescript()
        shutil.rmtree(folder / OUT, ignore_errors=True)
        try:
            run = subprocess.run([node, str(HERE / "convert.js"), str(compiler), str(folder), str(folder / OUT)],
                                 capture_output=True, text=True, encoding="utf-8", timeout=300)
            result = json.loads(run.stdout)
        except subprocess.TimeoutExpired:
            raise ValueError("converting it took too long")
        except (OSError, ValueError):
            lines = run.stderr.strip().splitlines() if "run" in locals() else []
            reason = next((l for l in lines if "Error" in l), "Node.js stopped")
            raise ValueError(f"the converter failed. {reason[:120]}")
        problems = result.get("problems")
        if problems:
            more = f", and {len(problems) - 2} more" if len(problems) > 2 else ""
            raise ValueError("it uses things Arcade Box can't convert yet: " + ", ".join(problems[:2]) + more)
        for name in result["files"]:
            try:
                compile((folder / OUT / name).read_bytes(), name, "exec")
            except SyntaxError as e:
                raise ValueError(f"the converter made a mistake in {name} line {e.lineno}")
        palette = config.get("palette")
        good = isinstance(palette, list) and len(palette) == 16 and all(
            isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in palette)
        write_json(folder / OUT / "build.json", {
            "name": manifest.name, "files": result["files"], "palette": palette if good else None,
            "converter": converter_version()})

    def ready(self, folder):
        """False when it was converted by another version of the converter."""
        try:
            build = json.loads((folder / OUT / "build.json").read_bytes())
        except (OSError, ValueError):
            return False
        return build.get("converter") == converter_version()

    def command(self, folder, manifest):
        if not self.ready(folder):
            self.build(folder, manifest)
        return [sys.executable, str(SDK_DIR / "makecode_player.py"), str(folder)]

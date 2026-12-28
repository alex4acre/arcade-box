"""Finds games in people's GitHub repositories and downloads them.

A place to look, or source, is a person ("someone") or one repository ("someone/game").

A game is any folder with a game.json in it, or a MakeCode pxt.json: a whole repository, or folders
inside one, such as games/my-game/. No login is needed. With one (see account.py), private repositories
that it may read are found too.
"""
import json
import re
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath
from urllib.parse import quote

from . import account, library
from .paths import data_dir, read_json, write_json

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
ZIP = "https://codeload.github.com"
MAX_DOWNLOAD = 300 * 1024 * 1024
MAX_DEPTH = 4
# What GitHub calls the main language of repositories that could be games. Used
# to skip the rest of somebody else's, because lookups are limited.
LANGUAGES = {"TypeScript", "JavaScript", "Python", "Makefile", "HTML", None}
looking = threading.Lock()      # one look at a time, as they share the cache file


class GitHubError(Exception):
    """A problem worded so it can go straight on the screen."""


class NotFound(GitHubError):
    pass


class EmptyRepository(GitHubError):
    """Made, but without any files so far."""


@dataclass
class RemoteGame:
    repo: str
    branch: str
    folder: str
    version: str
    name: str
    description: str
    type: str
    cover: str = ""
    private: bool = False

    @property
    def id(self):
        return library.game_id(self.repo, self.folder)


def valid_user(name):
    return bool(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", name))


def clean_source(text):
    """What was typed, or pasted as a link, as "someone" or "someone/game"."""
    text = re.sub(r"^(https?://)?(www\.)?github\.com/", "", text.strip(), flags=re.I)
    return "/".join(text.strip("/").split("/")[:2]).removesuffix(".git")


def valid_source(source):
    user, slash, repo = source.partition("/")
    return valid_user(user) and (not slash or bool(re.fullmatch(r"[A-Za-z0-9._-]{1,100}", repo))
                                 and repo not in (".", ".."))


def open_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "arcade-box"})
    if "/contents/" in url:
        request.add_header("Accept", "application/vnd.github.raw+json")
    try:
        login = account.token() if url.startswith(API + "/") else ""
    except account.AccountError as e:
        raise GitHubError(str(e))
    if login:       # not sent along when GitHub points to another address
        request.add_unredirected_header("Authorization", f"Bearer {login}")
    try:
        return urllib.request.urlopen(request, timeout=20)
    except urllib.error.HTTPError as e:
        if e.code == 429 or (e.code == 403 and e.headers.get("X-RateLimit-Remaining") == "0"):
            raise GitHubError("GitHub needs a break. Try again in an hour.")
        if e.code == 401 and login:
            account.sign_out()
            raise GitHubError("Your GitHub sign-in has ended. Sign in again in System > Games.")
        if e.code == 404:
            raise NotFound("GitHub couldn't find that. Is the name right?")
        if e.code == 409:
            raise EmptyRepository("There's nothing in this repository yet.")
        raise GitHubError(f"GitHub had a problem (error {e.code}).")
    except OSError:
        raise GitHubError("Can't reach GitHub. Check the internet connection.")


def fetch(url, limit=10 * 1024 * 1024):
    with open_url(url) as response:
        try:
            data = response.read(limit + 1)
        except OSError:
            raise GitHubError("The connection dropped. Try again.")
    if len(data) > limit:
        raise GitHubError("That file is too big.")
    return data


def fetch_json(url):
    try:
        return json.loads(fetch(url))
    except ValueError:
        raise GitHubError("GitHub sent something unexpected. Try again.")


def list_repos(user):
    if "/" in user:
        return [fetch_json(f"{API}/repos/{user}")]
    private = [r for r in private_repos() if r["full_name"].lower().startswith(user.lower() + "/")]
    repos, page = [], 1
    while True:
        batch = fetch_json(f"{API}/users/{quote(user)}/repos?per_page=100&sort=pushed&page={page}")
        repos += batch
        if len(batch) < 100:
            return [r for r in repos if not r.get("private")] + private
        page += 1


def private_repos():
    """The ones that whoever signed in lets this Arcade Box read."""
    if not account.signed_in():
        return []
    found = []
    for place in fetch_json(f"{API}/user/installations?per_page=100").get("installations", []):
        page = 1
        while True:
            batch = fetch_json(f"{API}/user/installations/{int(place['id'])}/repositories"
                               f"?per_page=100&page={page}").get("repositories", [])
            found += [r for r in batch if r.get("private")]
            if len(batch) < 100:
                break
            page += 1
    return found


def file_url(repo, branch, path, private):
    if private:
        return f"{API}/repos/{repo}/contents/{quote(path)}?ref={quote(branch, safe='')}"
    return f"{RAW}/{repo}/{quote(branch)}/{quote(path)}"


def fetch_file(game, path):
    """One file of a game, without downloading the rest."""
    try:
        return fetch(file_url(game.repo, game.branch, f"{game.folder}/{path}".lstrip("/"), game.private),
                     limit=4 * 1024 * 1024)
    except NotFound:
        raise FileNotFoundError(path)


def game_folders(tree):
    """{folder: version} for each game. Versions change only with that folder."""
    entries = tree.get("tree", [])
    versions = {e["path"]: e["sha"] for e in entries if e["type"] == "tree"}
    versions[""] = tree["sha"]
    folders = {}
    for path in sorted(e["path"] for e in entries if e["type"] == "blob"):
        p = PurePosixPath(path)
        if p.name in library.MANIFESTS and len(p.parts) <= MAX_DEPTH:
            folder = "" if len(p.parts) == 1 else str(p.parent)
            folders[folder] = versions.get(folder, tree["sha"])
    # A game inside another game belongs to that game.
    return {f: v for f, v in folders.items()
            if not any(f != g and (g == "" or f.startswith(g + "/")) for g in folders)}


def scan_repo(repo):
    full, branch, private = repo["full_name"], repo["default_branch"], bool(repo.get("private"))
    # Not its "size": that says 0 for a while when a repository is new.
    try:
        tree = fetch_json(f"{API}/repos/{full}/git/trees/{quote(branch, safe='')}?recursive=1")
    except EmptyRepository:
        return []
    paths = {e["path"] for e in tree.get("tree", [])}
    games = []
    for folder, version in game_folders(tree).items():
        prefix = folder + "/" if folder else ""
        try:
            for name in library.MANIFESTS:
                if prefix + name in paths:
                    manifest = library.Manifest.parse(fetch(file_url(full, branch, prefix + name, private)), name)
                    break
        except ValueError:
            continue
        game = RemoteGame(full, branch, folder, version, manifest.name,
                          manifest.description, manifest.type, private=private)
        game.cover = fetch_cover(game, prefix + manifest.image) if manifest.image else ""
        games.append(game)
    return games


def fetch_cover(game, path):
    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in (".png", ".jpg", ".jpeg", ".bmp"):
        return ""
    target = data_dir() / "covers" / (game.id + suffix)
    try:
        data = fetch(file_url(game.repo, game.branch, path, game.private), limit=2 * 1024 * 1024)
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)
    except (GitHubError, OSError):
        return ""
    return str(target)


def cache_file():
    return data_dir() / "github-cache-3.json"


def all_cached_games(sources):
    """The games found in all these places last time, each once."""
    games = {g.id: g for source in sources for g in cached_games(source)}
    return sorted(games.values(), key=lambda g: g.name.lower())


def find_all_games(sources, progress=lambda text: None):
    """Look everywhere, even if one place has a problem. Returns that problem or ""."""
    problem = ""
    for i, source in enumerate(sources):
        try:
            find_games(source, progress, everything=i == 0)
        except GitHubError as e:
            problem = problem or (f"{source}: {e}" if i else str(e))
    return problem


def cached_games(user):
    repos = read_json(cache_file(), {}).get(user.lower(), {})
    games = [RemoteGame(**g) for r in repos.values() for g in r["games"]]
    return sorted(games, key=lambda g: g.name.lower())


def find_games(user, progress=lambda text: None, everything=True):
    """All games in a user's repositories, or in one repository.

    GitHub allows 60 lookups an hour without a login, so repositories that
    haven't changed since last time come from the cache.
    """
    if not valid_source(user):
        raise GitHubError("Set your GitHub name in System > Games first.")
    with looking:
        return _find_games(user, progress, everything)


def _find_games(user, progress, everything):
    progress(f"Looking at {user}...")
    cache = read_json(cache_file(), {})
    before, after = cache.get(user.lower(), {}), {}
    repos = list_repos(user)
    if not everything and "/" not in user:
        repos = [r for r in repos if r.get("language") in LANGUAGES]
    try:
        for i, repo in enumerate(repos):
            name = repo["full_name"]
            known = before.get(name)
            if known and known["pushed_at"] == repo["pushed_at"]:
                after[name] = known
                continue
            progress(f"Checking {repo['name']} ({i + 1} of {len(repos)})")
            games = [asdict(g) for g in scan_repo(repo)]
            after[name] = {"pushed_at": repo["pushed_at"], "games": games}
    except GitHubError:
        # Keep what was found, so the next try carries on from here.
        cache[user.lower()] = {**before, **after}
        write_json(cache_file(), cache)
        raise
    cache[user.lower()] = after
    write_json(cache_file(), cache)
    return cached_games(user)


def download_and_install(game, progress=lambda text: None):
    url = f"{ZIP}/{game.repo}/zip/refs/heads/{quote(game.branch)}"
    if game.private:
        url = f"{API}/repos/{game.repo}/zipball/{quote(game.branch)}"
    with tempfile.TemporaryFile(dir=data_dir()) as archive:
        with open_url(url) as response:
            size = 0
            while True:
                try:
                    chunk = response.read(64 * 1024)
                except OSError:
                    raise GitHubError("The connection dropped. Try again.")
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_DOWNLOAD:
                    raise GitHubError("This game is too big to download.")
                archive.write(chunk)
                progress(f"Downloading {game.name}: {size / 1048576:.1f} MB")
        archive.seek(0)
        progress(f"Building {game.name}...")
        try:
            return library.install(archive, game.repo, game.folder, game.version)
        except ValueError as e:
            raise GitHubError(f"Can't install {game.name}: {e}.")
        except OSError as e:
            raise GitHubError(f"Can't save {game.name}: {e.strerror}.")

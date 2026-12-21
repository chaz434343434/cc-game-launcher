"""The list of games, what GitHub has, and downloading."""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import threading
import urllib.error
import urllib.request
import zipfile

from cc_update import ssl_context
import scan

OWNER = "chaz434343434"
LIST_URL = os.environ.get("CC_LIST_URL") or "https://raw.githubusercontent.com/%s/cc-game-launcher/main/" % OWNER
API = os.environ.get("CC_API") or "https://api.github.com/repos/"      # tests use a local server
MAX_SIZE = 1000 * 2 ** 20


def clean_games(data):
    """Only entries that make sense, and only from this GitHub account."""
    out, ids = [], set()
    for g in data["games"]:
        ok = (all(isinstance(g.get(k), str) and g[k] for k in ("id", "name", "about", "repo", "asset", "exe"))
              and re.fullmatch(r"[a-z0-9-]{1,40}", g["id"]) and g["id"] not in ids
              and re.fullmatch(re.escape(OWNER) + r"/[A-Za-z0-9_-]{1,80}", g["repo"])
              and re.fullmatch(r"[A-Za-z0-9 _-]{1,60}\.exe", g["exe"]))
        if ok:
            ids.add(g["id"])
            out.append(g)
    if not out:
        raise ValueError("no games in the list")
    return out


def fetch(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "cc-game-launcher"})
    with urllib.request.urlopen(req, timeout=20, context=ssl_context() if url.startswith("https") else None) as r:
        return r.read(limit)


class Release:
    """What GitHub has of one game. state: asking | ready | none | offline"""

    def __init__(self):
        self.state, self.version, self.url, self.size, self.sha = "asking", "", "", 0, ""


def ask_release(game):
    rel = Release()
    try:
        data = json.loads(fetch(API + game["repo"] + "/releases/latest", 2 ** 21).decode("utf-8"))
        for a in data.get("assets", []):
            if fnmatch.fnmatchcase(a["name"], game["asset"]):
                rel.version = data["tag_name"].lstrip("v")
                rel.url, rel.size = a["browser_download_url"], int(a["size"])
                digest = a.get("digest") or ""
                rel.sha = digest[7:] if digest.startswith("sha256:") else ""
                rel.state = "ready"
                return rel
        rel.state = "none"
    except urllib.error.HTTPError as e:
        rel.state = "none" if e.code == 404 else "offline"
    except Exception:
        rel.state = "offline"
    return rel


class Download:
    """Gets one game into its own folder in the library. state: waiting | loading | unpacking | done | failed"""

    def __init__(self, game, release, library):
        self.game, self.release = game, release
        self.folder = os.path.join(library, re.sub(r'[^A-Za-z0-9 _-]', "", game["name"]).strip() or game["id"])
        self.state, self.progress, self.problem, self.path = "waiting", 0.0, "", ""

    def run(self):
        try:
            self._run()
            self.state = "done"
        except Exception as e:
            self.problem = "No internet?" if isinstance(e, urllib.error.URLError) else str(e)[:80]
            self.state = "failed"

    def _run(self):
        r = self.release
        if not 0 < r.size <= MAX_SIZE:
            raise ValueError("odd size")
        os.makedirs(self.folder, exist_ok=True)
        if shutil.disk_usage(self.folder).free < r.size * 4:
            raise ValueError("Not enough disk space")
        part = os.path.join(self.folder, "download.part")
        self.state = "loading"
        try:
            done, h = 0, hashlib.sha256()
            req = urllib.request.Request(r.url, headers={"User-Agent": "cc-game-launcher"})
            with urllib.request.urlopen(req, timeout=30,
                                        context=ssl_context() if r.url.startswith("https") else None) as src, \
                    open(part, "wb") as f:
                while True:
                    piece = src.read(2 ** 17)
                    if not piece:
                        break
                    done += len(piece)
                    if done > r.size:
                        break
                    h.update(piece)
                    f.write(piece)
                    self.progress = done / r.size
            if done != r.size or (r.sha and h.hexdigest() != r.sha):
                raise ValueError("The download was damaged, try again")
            self.state = "unpacking"
            if self.game["asset"].lower().endswith(".zip"):
                self.path = self._unzip(part)
            else:
                self.path = os.path.join(self.folder, self.game["exe"])
                os.replace(part, self.path)
        finally:
            if os.path.exists(part):
                os.remove(part)

    def _unzip(self, part):
        root = os.path.realpath(self.folder)
        with zipfile.ZipFile(part) as z:
            for name in z.namelist():
                if os.path.commonpath([root, os.path.realpath(os.path.join(root, name))]) != root:
                    raise ValueError("odd path in the zip")
            z.extractall(root)
            for name in z.namelist():
                if os.path.basename(name).lower() == self.game["exe"].lower():
                    return os.path.join(root, *name.split("/"))
        raise ValueError("the game was not in the zip")


class Store:
    def __init__(self, bundled, library):
        self.games = clean_games(bundled)
        self.library = library
        self.releases = {g["id"]: Release() for g in self.games}
        self.downloads = {}
        self.new_list = None        # a newer list of games from GitHub, for the app to pick up
        self.covers = {}            # id -> png bytes, for games newer than this launcher
        self._queue, self._lock, self._busy = [], threading.Lock(), False

    def refresh(self, have_covers=()):
        threading.Thread(target=self._refresh, args=(set(have_covers),), daemon=True).start()

    def _refresh(self, have_covers):
        try:
            games = clean_games(json.loads(fetch(LIST_URL + "games.json", 2 ** 18).decode("utf-8")))
            if games != self.games:
                for g in games:
                    self.releases.setdefault(g["id"], Release())
                self.games = self.new_list = games
        except Exception:
            pass                    # the bundled list will do
        for g in self.games:
            threading.Thread(target=self._ask, args=(g,), daemon=True).start()
            if g["id"] not in have_covers:
                try:
                    self.covers[g["id"]] = fetch(LIST_URL + "covers/%s.png" % g["id"], 2 ** 21)
                except Exception:
                    pass

    def _ask(self, game):
        self.releases[game["id"]] = ask_release(game)

    def download(self, game):
        old = self.downloads.get(game["id"])
        rel = self.releases[game["id"]]
        if rel.state != "ready" or (old and old.state in ("waiting", "loading", "unpacking")):
            return
        d = self.downloads[game["id"]] = Download(game, rel, self.library)
        with self._lock:
            self._queue.append(d)
            if self._busy:
                return
            self._busy = True
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        while True:                 # one after another
            with self._lock:
                if not self._queue:
                    self._busy = False
                    return
                d = self._queue.pop(0)
            d.run()

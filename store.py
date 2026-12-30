"""The list of games, what GitHub has, and downloading."""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import threading
import time
import urllib.error
import urllib.request
import zipfile

from cc_update import ssl_context
import scan

OWNER = "chaz434343434"
LIST_URL = os.environ.get("CC_LIST_URL") or "https://raw.githubusercontent.com/%s/cc-game-launcher/main/" % OWNER
API = os.environ.get("CC_API") or "https://api.github.com/repos/"      # tests use a local server
SITE = os.environ.get("CC_SITE") or "https://github.com/"
CHECK_EVERY = 60            # seconds between looks for new versions while the launcher is open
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


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def newest_tag(game):
    """The newest version's number, or None. GitHub answers with a redirect to the release: tiny, and unlike the
    API it has no limit of 60 questions an hour."""
    url = SITE + game["repo"] + "/releases/latest"
    how = [NoRedirect()] + ([urllib.request.HTTPSHandler(context=ssl_context())] if url.startswith("https") else [])
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "cc-game-launcher"})
    try:
        urllib.request.build_opener(*how).open(req, timeout=20).close()
    except urllib.error.HTTPError as e:
        m = re.search(r"/releases/tag/v?([^/]+)$", e.headers.get("Location") or "")
        return m.group(1) if m else None
    except Exception:
        pass
    return None


STAGE = ".cc_update"        # beside the game while it is being updated, so the swap is a quick rename


def wipe(folder):
    def writable(func, path, _):
        os.chmod(path, stat.S_IWRITE)       # Evolution Sim's exe is read-only
        func(path)
    if os.path.isdir(folder):
        shutil.rmtree(folder, onerror=writable)


def in_use(target, whole_folder):
    """Is this copy running? A folder game counts as running when anything in its folder is."""
    exe = os.path.normcase(os.path.realpath(target))
    home = os.path.dirname(exe) + os.sep
    for p in scan.running():
        p = os.path.normcase(os.path.realpath(p))
        if p == exe or (whole_folder and p.startswith(home)):
            return True
    return False


class Download:
    """Gets one game into its own folder in the library, or, with `target` (the exe of a copy that is already
    on this PC), updates that copy where it is. state: waiting | loading | unpacking | done | failed"""

    def __init__(self, game, release, library, target=None):
        self.game, self.release, self.target = game, release, target
        self.zipped = game["asset"].lower().endswith(".zip")
        self.noted = False          # the app has seen that it is done
        self.folder = os.path.join(library, re.sub(r'[^A-Za-z0-9 _-]', "", game["name"]).strip() or game["id"])
        self.state, self.progress, self.problem, self.path = "waiting", 0.0, "", ""

    def run(self):
        try:
            self._run()
            self.state = "done"
        except Exception as e:
            self.problem = ("No internet?" if isinstance(e, urllib.error.URLError)
                            else "Windows won't let me change its files" if isinstance(e, PermissionError)
                            else str(e)[:80])
            self.state = "failed"

    def _run(self):
        r = self.release
        if not 0 < r.size <= MAX_SIZE:
            raise ValueError("odd size")
        if self.target:
            self._update()
            return
        os.makedirs(self.folder, exist_ok=True)
        if shutil.disk_usage(self.folder).free < r.size * 4:
            raise ValueError("Not enough disk space")
        part = os.path.join(self.folder, "download.part")
        try:
            self._fetch(part)
            self.state = "unpacking"
            if self.zipped:
                self.path = self._unzip(part, self.folder)
            else:
                self.path = os.path.join(self.folder, self.game["exe"])
                os.replace(part, self.path)
        finally:
            if os.path.exists(part):
                os.remove(part)

    def _fetch(self, part):
        """Download the release's file to `part` and check it."""
        r = self.release
        self.state = "loading"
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

    def _closed(self):
        if in_use(self.target, self.zipped):
            raise ValueError("Close the game first, then update")

    def _update(self):
        """Everything is prepared beside the old version first. Then the files change places by renaming;
        if any of them won't, all the old ones go back."""
        self._closed()
        home = os.path.dirname(self.target)
        if shutil.disk_usage(home).free < self.release.size * 4:
            raise ValueError("Not enough disk space")
        stage = os.path.join(home, STAGE)
        wipe(stage)
        fresh, old = os.path.join(stage, "new"), os.path.join(stage, "old")
        os.makedirs(fresh)
        os.makedirs(old)
        try:
            part = os.path.join(stage, "download.part")
            self._fetch(part)
            self.state = "unpacking"
            mine = os.path.basename(self.target)         # it may have been renamed: keep that name
            if self.zipped:
                exe = self._unzip(part, fresh)
                fresh = os.path.dirname(exe)
                if os.path.basename(exe) != mine:
                    os.rename(exe, os.path.join(fresh, mine))
            else:
                os.replace(part, os.path.join(fresh, mine))
            self._closed()                               # it may have been started meanwhile
            self._swap(home, fresh, old, mine)
            self.path = self.target
        finally:
            # `old` still holds something only if putting it back failed: then it must not be deleted
            if self.path or not os.listdir(old):
                try:
                    wipe(stage)
                except OSError:
                    pass                                 # leftovers are cleared by the next update

    @staticmethod
    def _swap(home, fresh, old, exe):
        # the exe goes first: if the game is in use after all, that is noticed before anything else moved
        names = sorted(os.listdir(fresh), key=lambda n: n != exe)
        moved, placed = [], []
        try:
            for n in names:
                if os.path.lexists(os.path.join(home, n)):
                    os.rename(os.path.join(home, n), os.path.join(old, n))
                    moved.append(n)
            for n in names:
                os.rename(os.path.join(fresh, n), os.path.join(home, n))
                placed.append(n)
        except OSError:
            for n in placed:
                os.rename(os.path.join(home, n), os.path.join(fresh, n))
            for n in moved:
                os.rename(os.path.join(old, n), os.path.join(home, n))
            raise

    def _unzip(self, part, folder):
        root = os.path.realpath(folder)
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
        self.have_covers, self.looking, self.listing, self.answers = set(), set(), False, {}
        self._checked, self._checking, self._asked = time.time(), False, {}
        self._queue, self._lock, self._busy = [], threading.Lock(), False

    def refresh(self, have_covers=()):
        threading.Thread(target=self._refresh, args=(set(have_covers),), daemon=True).start()

    def _get_list(self):
        """The list of games may have grown."""
        try:
            games = clean_games(json.loads(fetch(LIST_URL + "games.json", 2 ** 18).decode("utf-8")))
            if games != self.games:
                for g in games:
                    self.releases.setdefault(g["id"], Release())
                self.games = self.new_list = games
        except Exception:
            pass                    # the bundled list will do
        for g in self.games:
            if g["id"] not in self.have_covers:
                self.have_covers.add(g["id"])
                try:
                    self.covers[g["id"]] = fetch(LIST_URL + "covers/%s.png" % g["id"], 2 ** 21)
                except Exception:
                    self.have_covers.discard(g["id"])

    def _refresh(self, have_covers):
        self.have_covers |= have_covers
        self._get_list()
        for g in self.games:
            threading.Thread(target=self._ask, args=(g,), daemon=True).start()

    def keep_checking(self):
        """Call often: now and then it looks for new versions, so an open launcher shows them too."""
        if not self._checking and time.time() - self._checked >= CHECK_EVERY:
            self._checking = True
            threading.Thread(target=self._check, daemon=True).start()

    def _check(self):
        try:
            for g in list(self.games):
                tag, have = newest_tag(g), self.releases[g["id"]]
                if not tag or have.state == "asking" or (have.state == "ready" and have.version == tag):
                    continue
                last = self._asked.get(g["id"], ("", 0))
                if last[0] == tag and time.time() - last[1] < 600:
                    continue                    # asked already, its file isn't up: don't keep asking the API
                self._asked[g["id"]] = (tag, time.time())
                new = ask_release(g)
                if new.state == "ready":        # otherwise keep what we knew
                    self.releases[g["id"]] = new
        finally:
            self._checked, self._checking = time.time(), False

    def look(self, games=None):
        """Somebody pressed Refresh: look for new versions right now, of these games or of all (then for new games too).
        self.looking is what it's still busy with, self.answers what came out: new | same | none | offline."""
        ids = [g["id"] for g in (games or self.games)]
        with self._lock:
            if self.looking & set(ids) or games is None and self.listing:
                return False
            self.listing = self.listing or games is None
            self.looking |= set(ids)
            for i in ids:
                self.answers.pop(i, None)
        threading.Thread(target=self._look, args=(games,), daemon=True).start()
        return True

    def _look(self, games):
        if games is None:
            self._get_list()
            games = self.games
            with self._lock:
                self.looking = {g["id"] for g in games}           # some may have left the list
            self.listing = False
        for g in games:
            threading.Thread(target=self._look_at, args=(g,), daemon=True).start()

    def _look_at(self, g):
        """Only asks the API, which has a limit, when there really is another version."""
        answer = "offline"
        try:
            tag, have = newest_tag(g), self.releases[g["id"]]
            if tag and have.state == "ready" and have.version == tag:
                answer = "same"
            elif tag or have.state != "ready":
                new = ask_release(g)
                if new.state == "ready":
                    answer = "same" if have.version == new.version else "new"
                    self.releases[g["id"]] = new
                else:
                    answer = "none" if new.state == "none" else "offline"
                    if have.state != "ready":                    # otherwise keep what we knew
                        self.releases[g["id"]] = new
        finally:
            self.answers[g["id"]] = answer
            with self._lock:
                self.looking.discard(g["id"])

    def _ask(self, game):
        self.releases[game["id"]] = ask_release(game)

    def download(self, game, target=None):
        """Get a game, or with `target` update that copy of it."""
        old = self.downloads.get(game["id"])
        rel = self.releases[game["id"]]
        if rel.state != "ready" or (old and old.state in ("waiting", "loading", "unpacking")):
            return
        d = self.downloads[game["id"]] = Download(game, rel, self.library, target)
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

"""Finds CC games on this PC by the "CCGame" tag in an exe's version info (see kit/cc_tag.py).

Nothing is run and nothing leaves the PC. Copies from before the tag existed are known by their file name.
"""
import ctypes
import os
import stat
import string
import threading
from ctypes import wintypes

SKIP = {"windows", "$recycle.bin", "system volume information", "windowsapps", "winsxs", "node_modules", "site-packages",
        "__pycache__", "venv", "build", "_build", "recovery", "$windows.~bt", "$windows.~ws", ".update", "windows.old",
        "temp", "tmp", "cache", "caches", "inetcache", "crashdumps"}
# not on this PC yet (OneDrive "online only"): opening one would download it
LINKS = (stat.IO_REPARSE_TAG_SYMLINK, stat.IO_REPARSE_TAG_MOUNT_POINT)     # would lead round in circles
NOT_HERE = 0x1000 | 0x40000 | 0x400000      # OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS

_ver = ctypes.WinDLL("version", use_last_error=True)
_ver.GetFileVersionInfoSizeExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
_ver.GetFileVersionInfoSizeExW.restype = wintypes.DWORD
_ver.GetFileVersionInfoExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
_ver.GetFileVersionInfoExW.restype = wintypes.BOOL
_ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                ctypes.POINTER(wintypes.UINT)]
_ver.VerQueryValueW.restype = wintypes.BOOL
NEUTRAL = 0x02      # FILE_VER_GET_NEUTRAL: don't go looking for translation files


def read_tag(path):
    """(game id or None, version) of an exe."""
    path = os.path.abspath(path)
    if len(path) > 250:
        path = "\\\\?\\" + path
    size = _ver.GetFileVersionInfoSizeExW(NEUTRAL, path, ctypes.byref(wintypes.DWORD()))
    if not size:
        return None, ""
    buf = ctypes.create_string_buffer(size)
    if not _ver.GetFileVersionInfoExW(NEUTRAL, path, 0, size, buf):
        return None, ""

    def ask(key):
        p, n = ctypes.c_void_p(), wintypes.UINT()
        if _ver.VerQueryValueW(buf, "\\StringFileInfo\\040904B0\\" + key, ctypes.byref(p), ctypes.byref(n)) and n.value:
            return ctypes.wstring_at(p.value, n.value).split("\0")[0].strip()
        return ""
    return ask("CCGame") or None, ask("ProductVersion")


def number(v):
    try:
        return tuple(int(n) for n in v.split("."))
    except ValueError:
        return ()


def drives():
    k = ctypes.windll.kernel32
    bits = k.GetLogicalDrives()
    return [d + ":\\" for i, d in enumerate(string.ascii_uppercase)
            if bits >> i & 1 and k.GetDriveTypeW(d + ":\\") == 3]        # 3 = a fixed disk


class Scanner:
    """Looks in the likely places first, then everywhere. Read `found` at any time: id -> list of copies."""

    def __init__(self, games, known=(), first=(), roots=None):
        self.set_games(games)
        self.known, self.first = list(known), [p for p in first if os.path.isdir(p)]
        self.roots = drives() if roots is None else list(roots)
        self.found = {}
        self.seen = set()
        self.exes = 0
        self.where = ""
        self.quick_done = self.done = self.stop = False
        self.lock = threading.Lock()
        self.changed = 0

    def set_games(self, games):
        """The list can grow while scanning (a newer list from GitHub)."""
        self.ids = {g["id"] for g in games}
        self.by_name = {g["exe"].lower(): g["id"] for g in games}

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        return self

    def run(self):
        for p in self.known:
            self.look_at(p)
        for p in self.first:
            self.walk(p, 5)
        self.quick_done = True
        walkers = [threading.Thread(target=self.walk, args=(r, 40), daemon=True) for r in self.roots]
        for w in walkers:       # one per drive: more would only make a hard disk jump around
            w.start()
        for w in walkers:
            w.join()
        self.done = True

    def walk(self, top, depth):
        stack = [(top, 0)]
        while stack and not self.stop:
            folder, level = stack.pop()
            self.where = folder
            try:
                with os.scandir(folder) as entries:
                    for e in entries:
                        try:
                            attrs = e.stat(follow_symlinks=False).st_file_attributes
                            low = e.name.lower()
                            if attrs & stat.FILE_ATTRIBUTE_DIRECTORY:
                                if low in SKIP or low.startswith(".") or \
                                        e.stat(follow_symlinks=False).st_reparse_tag in LINKS:
                                    continue
                                if level < depth:
                                    stack.append((e.path, level + 1))
                            elif low.endswith(".exe") and not attrs & NOT_HERE:
                                self.look_at(e.path)
                        except OSError:
                            continue
            except OSError:
                continue

    def look_at(self, path):
        key = os.path.normcase(os.path.abspath(path))
        with self.lock:
            if key in self.seen:
                return
            self.seen.add(key)
        if not os.path.isfile(path):
            return
        self.exes += 1
        tag, version = read_tag(path)
        game = tag or self.by_name.get(os.path.basename(path).lower())
        if game not in self.ids:
            return
        with self.lock:
            self.found.setdefault(game, []).append(
                {"path": os.path.abspath(path), "version": version, "tagged": bool(tag)})
            self.changed += 1

    def best(self, game, library=""):
        """The copy to play: the newest, and of those the launcher's own, then the shortest path."""
        with self.lock:
            copies = [c for c in self.found.get(game, ()) if os.path.isfile(c["path"])]
        lib = os.path.normcase(library)
        return max(copies, default=None, key=lambda c: (
            number(c["version"]), bool(lib) and os.path.normcase(c["path"]).startswith(lib), -len(c["path"])))

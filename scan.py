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


# ---------------------------------------------------------------------- instant places
# Windows already knows most of the programs on this PC. Reading that takes well under a second.

RUN_HISTORY = (   # every program you've started, by full path (value names)
    r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache",
    r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store",
)


def run_history():
    import winreg
    out = []
    for key in RUN_HISTORY:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                i = 0
                while True:
                    try:
                        name = winreg.EnumValue(k, i)[0]
                    except OSError:
                        break
                    i += 1
                    low = name.lower()
                    cut = low.rfind(".exe")
                    if cut > 0:
                        out.append(name[:cut + 4])
        except OSError:
            pass
    return out


def running():
    """Full paths of the programs running right now."""
    k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
    ids = (wintypes.DWORD * 4096)()
    got = wintypes.DWORD()
    if not psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got)):
        return []
    out, buf = [], ctypes.create_unicode_buffer(1024)
    for pid in ids[:got.value // 4]:
        h = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            n = wintypes.DWORD(len(buf))
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                out.append(buf.value)
        finally:
            k32.CloseHandle(h)
    return out


def shortcut_target(path):
    """The program a .lnk file points at, read from the file itself (nothing is started)."""
    try:
        with open(path, "rb") as f:
            data = f.read(65536)
        if len(data) < 0x4C or data[:4] != b"\x4c\x00\x00\x00":
            return None
        flags = int.from_bytes(data[0x14:0x18], "little")
        pos = 0x4C
        if flags & 1:                                    # HasLinkTargetIDList
            pos += 2 + int.from_bytes(data[pos:pos + 2], "little")
        if not flags & 2:                                # HasLinkInfo
            return None
        info = data[pos:]
        header = int.from_bytes(info[4:8], "little")
        if header >= 0x24:                               # a Unicode path is there too
            off = int.from_bytes(info[28:32], "little")
            end = off
            while end + 1 < len(info) and info[end:end + 2] != b"\0\0":
                end += 2
            return info[off:end].decode("utf-16-le", "replace")
        off = int.from_bytes(info[16:20], "little")
        return info[off:info.index(b"\0", off)].decode("mbcs", "replace")
    except (OSError, ValueError, IndexError):
        return None


def shortcut_places():
    env = os.environ.get
    home = os.path.expanduser("~")
    roaming = env("APPDATA", os.path.join(home, "AppData", "Roaming"))
    return [os.path.join(home, "Desktop"), os.path.join(home, "OneDrive", "Desktop"),
            os.path.join(env("PUBLIC", r"C:\Users\Public"), "Desktop"),
            os.path.join(roaming, "Microsoft", "Windows", "Start Menu"),
            os.path.join(env("ProgramData", r"C:\ProgramData"), "Microsoft", "Windows", "Start Menu"),
            os.path.join(roaming, "Microsoft", "Internet Explorer", "Quick Launch")]


def shortcuts():
    out = []
    for place in shortcut_places():
        for base, dirs, files in os.walk(place):
            if base.count(os.sep) - place.count(os.sep) > 4:
                dirs[:] = []
            for name in files:
                if name.lower().endswith(".lnk"):
                    target = shortcut_target(os.path.join(base, name))
                    if target and target.lower().endswith(".exe"):
                        out.append(target)
    return out


# ---------------------------------------------------------------------- the scanner

# Folders that hold a huge number of others and almost never a game: looked through last.
LATE = {"appdata", "programdata"}


class Scanner:
    """Instant places first (what Windows knows), then the drives with several readers at once.
    Read `found` at any time: id -> list of copies."""

    WORKERS = 8

    def __init__(self, games, known=(), first=(), roots=None, instant=True):
        self.set_games(games)
        self.known, self.first = list(known), [p for p in first if os.path.isdir(p)]
        self.roots = drives() if roots is None else list(roots)
        self.instant = instant
        self.found = {}
        self.seen = set()
        self.exes = 0
        self.folders = 0
        self.where = ""
        self.quick_done = self.done = self.stop = False
        self.lock = threading.Lock()
        self.changed = 0
        self.started = 0.0
        self.seconds = 0.0

    def set_games(self, games):
        """The list can grow while scanning (a newer list from GitHub)."""
        self.ids = {g["id"] for g in games}
        self.by_name = {g["exe"].lower(): g["id"] for g in games}

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        return self

    def run(self):
        import time
        self.started = time.time()
        for p in self.known:
            self.look_at(p)
        if self.instant:
            for source in (running, run_history, shortcuts):
                try:
                    for p in source():
                        if self.stop:
                            return
                        parts = p.lower().split("\\")
                        if not {"temp", "tmp", "$recycle.bin", "build", "_build"} & set(parts):   # the history is full of old test copies
                            self.look_at(p)
                except Exception:          # one odd source must not stop the rest
                    pass
        self.quick_done = True
        # the likely folders, then the drives; AppData and ProgramData wait until the rest is done
        late = []
        self.walk_all([(p, 6) for p in self.first], late)
        self.walk_all([(r, 40) for r in self.roots], late)
        self.walk_all(late, [])
        self.seconds = time.time() - self.started
        self.done = True

    def walk_all(self, tops, late):
        """Several readers share one list of folders: a fast disk is read many folders at a time."""
        import queue
        q = queue.Queue()
        for top, depth in tops:
            q.put((top, depth))
        if q.empty():
            return

        def worker():
            while True:
                item = q.get()
                if item is None:
                    q.task_done()
                    return
                try:
                    if not self.stop:
                        self.read_folder(item[0], item[1], q, late)
                finally:
                    q.task_done()
        threads = [threading.Thread(target=worker, daemon=True) for _ in range(self.WORKERS)]
        for t in threads:
            t.start()
        q.join()
        for _ in threads:
            q.put(None)

    def read_folder(self, folder, depth, q, late):
        self.where = folder
        self.folders += 1
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    try:
                        st = e.stat(follow_symlinks=False)
                        low = e.name.lower()
                        if st.st_file_attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
                            if depth <= 0 or low in SKIP or low.startswith(".") or st.st_reparse_tag in LINKS:
                                continue
                            if low in LATE and late is not None:
                                with self.lock:
                                    late.append((e.path, depth - 1))
                            else:
                                q.put((e.path, depth - 1))
                        elif low.endswith(".exe") and not st.st_file_attributes & NOT_HERE:
                            self.look_at(e.path)
                    except OSError:
                        continue
        except OSError:
            pass

    def look_at(self, path):
        try:
            key = os.path.normcase(os.path.abspath(path))
        except (OSError, ValueError):
            return
        with self.lock:
            if key in self.seen:
                return
            self.seen.add(key)
        if not os.path.isfile(path):
            return
        self.exes += 1
        try:
            changed = os.path.getmtime(path)
        except OSError:
            changed = 0
        tag, version = read_tag(path)
        game = tag or self.by_name.get(os.path.basename(path).lower())
        if game not in self.ids:
            return
        with self.lock:
            self.found.setdefault(game, []).append(
                {"path": os.path.abspath(path), "version": version, "tagged": bool(tag), "mtime": changed})
            self.changed += 1

    def recheck(self):
        """Games that changed on disk since they were read (they update themselves too): read them again."""
        import time
        with self.lock:
            copies = [c for all_ in self.found.values() for c in all_]
        for c in copies:
            try:
                now = os.path.getmtime(c["path"])
            except OSError:
                continue
            if now != c["mtime"] and abs(time.time() - now) > 3:      # not while it is still being written
                self.refresh(c["path"])

    def refresh(self, path):
        """This copy was just downloaded or updated: read its version again."""
        path = os.path.abspath(path)
        key = os.path.normcase(path)
        with self.lock:
            self.seen.discard(key)
            for copies in self.found.values():
                copies[:] = [c for c in copies if os.path.normcase(c["path"]) != key]
        self.look_at(path)

    def best(self, game, library=""):
        """The copy to play: the newest, and of those the launcher's own, then the shortest path."""
        with self.lock:
            copies = [c for c in self.found.get(game, ()) if os.path.isfile(c["path"])]
        lib = os.path.normcase(library)
        return max(copies, default=None, key=lambda c: (
            number(c["version"]), bool(lib) and os.path.normcase(c["path"]).startswith(lib), -len(c["path"])))

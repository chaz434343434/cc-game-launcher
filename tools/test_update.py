"""Updating games in place (store.Download with a target), with a fake GitHub on localhost.

    py -3.9 tools/test_update.py
"""
import hashlib
import io
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import store

files, fails = {}, []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        fails.append(what)


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = files[self.path]
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
work = tempfile.mkdtemp(prefix="cc_update_games_")


def update(target, data, asset, exe, sha=None):
    files["/" + asset] = data
    r = store.Release()
    r.state, r.version, r.size = "ready", "2.0.0", len(data)
    r.url = "http://127.0.0.1:%d/%s" % (srv.server_address[1], asset)
    r.sha = sha or hashlib.sha256(data).hexdigest()
    d = store.Download({"id": "g", "name": "G", "asset": asset, "exe": exe}, r, os.path.join(work, "library"), target)
    d.run()
    return d


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def tree(folder):
    out = {}
    for base, _, names in os.walk(folder):
        for n in names:
            with open(os.path.join(base, n), "rb") as f:
                out[os.path.relpath(os.path.join(base, n), folder).replace("\\", "/")] = f.read()
    return out


buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    for n in ("Game.exe", "app/a.txt", "app/new.txt", "runtime/r.txt"):
        z.writestr("Game/" + n, "new")
ZIP = buf.getvalue()


def folder_game(name, exe="Game.exe"):
    home = os.path.join(work, name)
    for n in (exe, "app/a.txt", "app/gone.txt", "runtime/r.txt", "my notes.txt"):
        put(os.path.join(home, n), "old")
    os.chmod(os.path.join(home, exe), stat.S_IREAD)      # as jpackage leaves it
    return home


# ---- one exe
exe = os.path.join(work, "one", "My Renamed Game.exe")
put(exe, "old")
put(os.path.join(work, "one", "keep.txt"), "mine")
d = update(exe, b"new", "Game.exe", "Game.exe")
check(d.state == "done" and tree(os.path.dirname(exe)) == {"My Renamed Game.exe": b"new", "keep.txt": b"mine"},
      "exe game updated under its own name, other files untouched")
d = update(exe, b"newer", "Game.exe", "Game.exe", sha="0" * 64)
check(d.state == "failed" and tree(os.path.dirname(exe)) == {"My Renamed Game.exe": b"new", "keep.txt": b"mine"},
      "damaged download changes nothing")

# ---- a folder game
home = folder_game("folder", "Renamed.exe")
d = update(os.path.join(home, "Renamed.exe"), ZIP, "Game.zip", "Game.exe")
check(d.state == "done" and tree(home) == {"Renamed.exe": b"new", "app/a.txt": b"new", "app/new.txt": b"new",
                                           "runtime/r.txt": b"new", "my notes.txt": b"old"},
      "folder game updated: old parts gone, own files kept (%s)" % d.problem)

# ---- a file that is in use although no program of the game is running: all or nothing
home = folder_game("locked")
before = tree(home)
with open(os.path.join(home, "runtime", "r.txt")):
    d = update(os.path.join(home, "Game.exe"), ZIP, "Game.zip", "Game.exe")
check(d.state == "failed" and tree(home) == before, "a locked file: everything goes back (%s)" % d.problem)
d = update(os.path.join(home, "Game.exe"), ZIP, "Game.zip", "Game.exe")
check(d.state == "done" and tree(home)["runtime/r.txt"] == b"new", "and it works once the file is free")

# ---- the game is running
exe = os.path.join(work, "run", "Game.exe")
os.makedirs(os.path.dirname(exe))
shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), exe)
with open(exe, "rb") as f:
    was = f.read()
p = subprocess.Popen([exe, "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
try:
    d = update(exe, b"new", "Game.exe", "Game.exe")
    check(d.state == "failed" and "Close the game" in d.problem and tree(os.path.dirname(exe)) == {"Game.exe": was},
          "a running game is left alone (%s)" % d.problem)
finally:
    p.kill()
    p.wait()

srv.shutdown()
store.wipe(work)
print("ALL OK" if not fails else "FAILED: %s" % fails)
sys.exit(1 if fails else 0)

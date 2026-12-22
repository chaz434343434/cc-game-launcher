"""End-to-end test of cc_update.py and Evolution Sim's Updater.java against a fake GitHub on localhost.

    py -3.9 kit/test_cc_update.py
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
fails = []
files = {}


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        fails.append(what)


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = files.get(self.path)
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d/rel" % srv.server_address[1]


def publish(version, name, data, sha=None):
    files["/rel/latest/download/latest.json"] = json.dumps(
        {"version": version, "file": name, "size": len(data), "sha256": sha or hashlib.sha256(data).hexdigest()}).encode()
    files["/rel/download/v%s/%s" % (version, name)] = data


# ---------------------------------------------------------------- Python games (cc_update.py)
os.environ["CC_UPDATE_BASE"] = base
work = tempfile.mkdtemp(prefix="cc_update_test_")
sys.path.insert(0, work)
with open(os.path.join(work, "cc_version.py"), "w") as f:
    f.write('VERSION = "1.0.0"\nREPO = "x/y"\nEXE = "Game.exe"\n')
sys.path.insert(0, HERE)
import cc_update as U

exe = os.path.join(work, "Game.exe")


def fresh(version, payload, sha=None):
    with open(exe, "wb") as f:
        f.write(b"MZ old game")
    publish(version, "Game.exe", payload, sha)
    U.state, U.found, U._thread, U._told = "idle", "", None, False
    sys.frozen, sys.executable = True, exe
    U.start()
    U._thread.join(10)


fresh("1.0.0", b"MZ same")
check(U.state == "newest", "same version: nothing downloaded (%s)" % U.state)
fresh("1.2.0", b"MZ new game " * 1000, sha="0" * 64)
check(U.state == "failed" and not os.path.exists(exe + ".new")
      and not [n for n in os.listdir(work) if n.endswith(".part")], "damaged download refused and cleaned up")
fresh("1.2.0", b"MZ new game " * 1000)
check(U.state == "ready" and U.poll() and U.poll() is None, "newer version downloaded, told once")
with open(exe, "rb") as f:
    check(f.read() == b"MZ old game", "the running exe is left alone while playing")
U.again()
check(U.state == "ready", "looking again leaves a ready update alone")
check(U.finish(), "swap on close")
with open(exe, "rb") as f:
    check(f.read().startswith(b"MZ new game"), "next start is the new version")
fresh("1.3.0", b"MZ newer")
check(not os.path.exists(exe + ".old"), "the old version is cleaned up next time")
del sys.frozen

# ---------------------------------------------------------------- Evolution Sim (Updater.java)
jar = os.path.join(HERE, "..", "..", "EvolutionSim", "target", "evolution-sim.jar")
if os.path.exists(jar):
    home = os.path.join(work, "Evolution Sim")
    for part in ("app", "runtime"):
        os.makedirs(os.path.join(home, part))
        with open(os.path.join(home, part, "x.txt"), "w") as f:
            f.write("old")
    with open(os.path.join(home, "EvolutionSim.exe"), "w") as f:
        f.write("old")
    zpath = os.path.join(work, "u.zip")
    with zipfile.ZipFile(zpath, "w") as z:
        for part in ("app/x.txt", "runtime/x.txt", "EvolutionSim.exe"):
            z.writestr("EvolutionSim/" + part, "new")
    with open(zpath, "rb") as f:
        publish("9.0.0", "EvolutionSim.zip", f.read())
    env = dict(os.environ, CC_UPDATE_BASE=base)
    r = subprocess.run(["java", "-Djpackage.app-path=" + os.path.join(home, "EvolutionSim.exe"), "-jar", jar,
                        "--updatetest"], env=env, capture_output=True, text=True, timeout=60)
    check(r.returncode == 0, "java updater ran (%s)" % r.stderr.strip()[-200:])
    t = time.time()
    while time.time() - t < 30 and os.path.isdir(os.path.join(home, ".update")):
        time.sleep(0.5)

    def read(p):
        try:
            with open(os.path.join(home, p)) as f:
                return f.read()
        except OSError:
            return None
    check([read("EvolutionSim.exe"), read("app/x.txt"), read("runtime/x.txt")] == ["new"] * 3,
          "Evolution Sim's files swapped after it closed")
    check(not os.path.exists(os.path.join(home, ".update")), "its update folder is cleaned up")
else:
    print("(no evolution-sim.jar, Java updater not tested)")

srv.shutdown()
print("ALL OK" if not fails else "FAILED: %s" % fails)
sys.exit(1 if fails else 0)

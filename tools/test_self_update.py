"""The packaged launcher updating itself, restart included, from a fake GitHub on localhost. No window is shown.

    py -3.9 tools/test_self_update.py old.exe new.exe      (two builds with different versions)
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scan

old, new = sys.argv[1:3]
v_old, v_new = scan.read_tag(old)[1], scan.read_tag(new)[1]
with open(new, "rb") as f:
    data = f.read()
latest = json.dumps({"version": v_new, "file": "CCGameLauncher.exe", "size": len(data),
                     "sha256": hashlib.sha256(data).hexdigest()}).encode()


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = latest if self.path.endswith("latest.json") else data if self.path.endswith(".exe") else None
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def do_HEAD(self):
        self.send_error(404)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d" % srv.server_address[1]
box = os.path.realpath(tempfile.mkdtemp(prefix="cc_self_update_"))
exe = os.path.join(box, "CCGameLauncher.exe")
shutil.copy(old, exe)
env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", APPDATA=box, CC_UPDATE_BASE=url,
           CC_LIST_URL=url + "/list/", CC_API=url + "/api/", CC_SITE=url + "/", CC_STATE_DIR=os.path.join(box, "state"),
           CC_LIBRARY=os.path.join(box, "lib"))
env.pop("CC_UPDATED_TO", None)


def mine():
    return [p for p in scan.running() if os.path.normcase(p).startswith(os.path.normcase(box))]


p = subprocess.Popen([exe], env=env)
ok = False
try:
    t = time.time()
    while time.time() - t < 50 and p.poll() is None:
        time.sleep(0.2)
    closed = p.poll() is not None
    time.sleep(6)               # the new one opens, tidies up, and must not restart again
    ok = closed and scan.read_tag(exe)[1] == v_new and len(mine()) >= 1 and os.listdir(box).count("CCGameLauncher.exe.old") == 0
    print("%s -> %s: old one closed %s, exe is now %s, running %d, files %s"
          % (v_old, v_new, closed, scan.read_tag(exe)[1], len(mine()), sorted(os.listdir(box))))
finally:
    # only the copies started here: they all live in this test's own folder
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-Process CCGameLauncher -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $env:CC_TEST_EXE } | Stop-Process -Force"],
                   env=dict(os.environ, CC_TEST_EXE=exe))
    srv.shutdown()
    time.sleep(1)
    shutil.rmtree(box, ignore_errors=True)
print("SELF-UPDATE", "OK" if ok else "FAILED")
sys.exit(0 if ok else 1)

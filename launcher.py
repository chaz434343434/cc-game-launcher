"""CC Game Launcher: finds the CC games on this PC by their tag, plays them, and downloads the rest from GitHub.

Run:        py -3.9 launcher.py
Self-test:  py -3.9 launcher.py --selftest OUTDIR   (no window, no internet: a fake GitHub on localhost)
"""
import ctypes
import json
import os
import subprocess
import sys
import time

if "--selftest" in sys.argv:
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import warnings
warnings.filterwarnings("ignore")
import pygame

import cc_update
import pixelart
from cc_version import VERSION
import scan
from store import Store

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.expanduser("~")
LIBRARY = os.environ.get("CC_LIBRARY") or os.path.join(HOME, "CC Games")
STATE_DIR = os.environ.get("CC_STATE_DIR") or os.path.join(os.environ.get("APPDATA", HOME), "CCGameLauncher")
STATE = os.path.join(STATE_DIR, "state.json")

W, H = 520, 352              # the canvas, in art pixels: shown two, three... times as big
COLS, CARD_W, CARD_H, GAP = 4, 116, 137, 6
COVER = (112, 63)
TOP, FOOT = 50, 17
PANEL, PANEL_HI, INK, MUTED = (52, 48, 76), (70, 64, 100), (244, 240, 226), (170, 162, 196)
ORANGE = (224, 126, 44)
GREEN, BLUE, RED, GREY, GOLD = (72, 168, 80), (62, 118, 214), (206, 70, 66), (92, 86, 122), (255, 206, 84)


def likely_places():
    """Where games tend to be: looked through first, before the whole disk."""
    places = [LIBRARY]
    for base in (HOME, os.path.join(HOME, "OneDrive")):
        places += [os.path.join(base, n) for n in ("Desktop", "Downloads", "Documents")]
    places.append(os.path.join(os.environ.get("LOCALAPPDATA", HOME), "Programs"))
    return places


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(data):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(STATE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(STATE + ".tmp", STATE)
    except OSError:
        pass


def launch(path):
    """Start a game on its own, so closing the launcher doesn't close the game."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"     # a packaged game must unpack itself, not use our files
    if getattr(sys, "frozen", False):
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    flags = 0x00000008 | 0x00000200                # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([path], cwd=os.path.dirname(path), env=env, creationflags=flags, close_fds=True)


def fmt_mb(n):
    return "%.0f MB" % (n / 1e6)


UPDATE_EVERY = 300          # seconds between looks for a newer launcher while it is open


class App:
    def __init__(self, roots=None, scanner_roots_first=None, instant=True):
        self.instant = instant           # off in the self-test: it must not see this PC's real games
        pygame.init()
        pygame.display.set_caption("CC Game Launcher")
        self.scale = self.first_scale()
        self.window = pygame.display.set_mode((W * self.scale, H * self.scale), pygame.RESIZABLE)
        self.offset = (0, 0)
        self.screen = pygame.Surface((W, H))        # everything is drawn here, small
        try:
            pygame.display.set_icon(pygame.image.load(os.path.join(HERE, "covers", "icon.png")))
        except (pygame.error, FileNotFoundError):
            pass
        self.font, self.big = pixelart.PixelFont(1), pixelart.PixelFont(2)
        self.sky = pixelart.Sky(W, H)
        self.down = False                           # the mouse button is held: buttons sink in
        with open(os.path.join(HERE, "games.json"), encoding="utf-8") as f:
            self.store = Store(json.load(f), LIBRARY)
        self.covers = {}
        for g in self.store.games:
            self.load_cover(g["id"])
        self.store.refresh(have_covers=self.covers)
        self.state = load_state()
        os.makedirs(STATE_DIR, exist_ok=True)     # also tells the games the launcher is here
        self.roots, self.first = roots, scanner_roots_first
        self.scanner = None
        self.rescan()
        self.buttons = []            # (rect, action, game)
        self.scroll = 0
        self.asked = None            # what Refresh was pressed for: "all" or [id]
        self.rechecked = time.time()
        self.message, self.message_until = "", 0.0
        self.running = True
        cc_update.start()
        self.opened = self.touched = self.looked = time.time()
        self.clicked = False

    # ------------------------------------------------------------------ the window
    @staticmethod
    def first_scale():
        """The biggest whole step that leaves some room on the screen."""
        try:
            w, h = pygame.display.get_desktop_sizes()[0]
        except (pygame.error, IndexError):
            return 2
        return max(1, min(int(w * .85) // W, int(h * .85) // H))

    def present(self):
        w, h = self.window.get_size()
        self.scale = max(1, min(w // W, h // H))
        self.offset = ((w - W * self.scale) // 2, (h - H * self.scale) // 2)
        self.window.fill(pixelart.DARK)
        self.window.blit(pygame.transform.scale(self.screen, (W * self.scale, H * self.scale)), self.offset)
        pygame.display.flip()

    def to_canvas(self, pos):
        return ((pos[0] - self.offset[0]) // self.scale, (pos[1] - self.offset[1]) // self.scale)

    # ------------------------------------------------------------------ data
    def load_cover(self, gid, data=None):
        try:
            if data is not None:
                import io
                img = pygame.image.load(io.BytesIO(data), "cover.png")
            else:
                img = pygame.image.load(os.path.join(HERE, "covers", gid + ".png"))
            if img.get_size() != COVER:
                img = pygame.transform.smoothscale(img.convert(24), COVER)
            self.covers[gid] = img.convert()
        except (pygame.error, FileNotFoundError, ValueError):
            pass

    def rescan(self):
        if self.scanner:
            self.scanner.stop = True
        known = [c for c in self.state.get("known", []) if isinstance(c, str)]
        self.scanner = scan.Scanner(self.store.games, known=known,
                                    first=self.first if self.first is not None else likely_places(),
                                    roots=self.roots, instant=self.instant).start()
        self.saved_changes = -1

    def copy(self, g):
        d = self.store.downloads.get(g["id"])
        if d and d.state == "done" and d.noted is not self.scanner:     # once for each scan
            d.noted = self.scanner
            self.scanner.refresh(d.path)
        return self.scanner.best(g["id"], LIBRARY)

    def remember(self):
        """Keep where games were found, so the next start shows them at once."""
        if self.scanner.changed != self.saved_changes:
            self.saved_changes = self.scanner.changed
            paths = [c["path"] for copies in list(self.scanner.found.values()) for c in copies]
            # a scan that has only just begun must not forget what earlier ones found
            old = [p for p in self.state.get("known", []) if isinstance(p, str) and os.path.isfile(p)]
            self.state["known"] = sorted(set(paths + old))[:500]
            save_state(self.state)

    def outdated(self, g):
        """The copy to update, when GitHub has a newer version of a game on this PC."""
        have, rel, d = self.copy(g), self.store.releases.get(g["id"]), self.store.downloads.get(g["id"])
        if not have or not rel or rel.state != "ready" or not self.scanner.done:
            return None                    # until the search is done, a newer copy may still turn up
        if d and (d.state in ("waiting", "loading", "unpacking")
                  or d.state == "done" and d.release.version == rel.version):
            return None
        # a copy with no version is from before the tag, so it is old
        return have if scan.number(rel.version) > scan.number(have["version"]) else None

    def updates(self):
        return [g for g in self.store.games if self.outdated(g)]

    def status(self, g):
        """(button text, colour, action, detail line)"""
        have = self.copy(g)
        rel = self.store.releases.get(g["id"])
        d = self.store.downloads.get(g["id"])
        if d and d.state in ("waiting", "loading", "unpacking"):
            text = {"waiting": "Waiting...", "unpacking": "Unpacking..."}.get(d.state, "%d%%" % (d.progress * 100))
            return text, BLUE, None, "%s %s" % ("Updating," if d.target else "Downloading", fmt_mb(d.release.size))
        if have:
            v = have["version"]
            line = ("Version %s" % v) if v else "Installed"
            if self.outdated(g):
                line = d.problem if d and d.state == "failed" else "%s, %s is out" % (v or "Old one", rel.version)
            return "PLAY", GREEN, "play", line
        if d and d.state == "failed":
            return "TRY AGAIN", RED, "download", d.problem
        if not self.scanner.done:          # not found YET: never offer a download for a game you may have
            return "Still looking...", GREY, None, "Searching your PC for it first"
        if not rel or rel.state == "asking":
            return "Checking...", GREY, None, "Asking GitHub"
        if rel.state == "none":
            return "Not out yet", GREY, None, "No release on GitHub yet"
        if rel.state == "offline":
            return "Offline", GREY, "retry", "Click to try again"
        return "DOWNLOAD", BLUE, "download", "Version %s, %s" % (rel.version, fmt_mb(rel.size))

    def missing(self):
        if not self.scanner.done:
            return []
        return [g for g in self.store.games if not self.copy(g)
                and self.store.releases.get(g["id"]) and self.store.releases[g["id"]].state == "ready"
                and not (self.store.downloads.get(g["id"])
                         and self.store.downloads[g["id"]].state in ("waiting", "loading", "unpacking"))]

    # ------------------------------------------------------------------ actions
    def do(self, action, game):
        if action == "play":
            have = self.copy(game)
            try:
                launch(have["path"])
                self.say("Starting %s..." % game["name"])
            except OSError as e:
                self.say("Could not start %s: %s" % (game["name"], e))
        elif action == "download":
            self.store.download(game)
        elif action in ("update_game", "update_all"):
            for g in [game] if game else self.updates():
                have = self.outdated(g)
                if have:
                    self.store.download(g, target=have["path"])
        elif action == "all":
            for g in self.missing():
                self.store.download(g)
        elif action in ("retry", "refresh_game"):
            if self.store.look([game]):
                self.asked = [game["id"]]
                self.say("Looking for a new version of %s..." % game["name"], 30)
        elif action == "refresh":
            if self.store.look():                            # new versions, new games,
                self.asked = "all"
                self.rescan()                                # and games you put on this PC yourself
                cc_update.again()
                self.say("Looking for updates...", 30)
        elif action == "folder":
            os.makedirs(LIBRARY, exist_ok=True)
            os.startfile(LIBRARY)
        elif action == "update":
            self.restart_updated()

    def answer(self):
        """Says what a Refresh found, once it's done."""
        if not self.asked or self.store.looking or self.store.listing or self.store.new_list is not None or not self.scanner.done:
            return
        games = [g for g in self.store.games if self.asked == "all" or g["id"] in self.asked]
        got, newer = self.store.answers, [g["name"] for g in games if self.outdated(g)]
        self.asked = None
        if newer:
            self.say("New version: %s!" % ", ".join(newer), 6)
        elif not games or all(got.get(g["id"]) == "offline" for g in games):
            self.say("Could not reach GitHub. Are you online?", 6)
        elif len(games) == 1:
            g, have = games[0], self.copy(games[0])
            rel = self.store.releases[g["id"]]
            self.say("%s is not out yet" % g["name"] if rel.state != "ready" else
                     "%s is up to date (%s)" % (g["name"], have["version"] or rel.version) if have else
                     "%s %s is ready to download" % (g["name"], rel.version), 5)
        elif any(got.get(g["id"]) == "offline" for g in games):
            self.say("Could not check every game, try again in a moment", 6)
        else:
            self.say("All your games are up to date!" if any(map(self.copy, games)) else "Nothing new", 5)

    def update_myself(self, now=None, focused=None):
        """The launcher's own updates. True when it is a good moment to restart into the new version:
        just opened and nothing clicked yet, or left alone for a minute. Never while games are being fetched, and
        never from the background, where the new window would jump in front of a game. Then closing does it."""
        now = now or time.time()
        if now - self.looked > UPDATE_EVERY:
            self.looked = now
            cc_update.again()
        if cc_update.state != "ready" or os.environ.get("CC_UPDATED_TO") == cc_update.found:
            return False                    # (the second: it has just restarted for this one, don't go round in circles)
        if any(d.state in ("waiting", "loading", "unpacking") for d in self.store.downloads.values()):
            return False
        if focused is None:                 # (the tests' hidden window never has the focus)
            focused = pygame.key.get_focused() or pygame.display.get_driver() == "dummy"
        if not focused:
            return False
        return (now - self.opened < 30 and not self.clicked) or now - self.touched > 60

    def restart_updated(self):
        os.environ["CC_UPDATED_TO"] = cc_update.found
        if cc_update.restart():
            self.running = False

    def say(self, text, secs=3.0):
        self.message, self.message_until = text, time.time() + secs

    def click(self, pos):
        for rect, action, game in self.buttons:
            if action and rect.collidepoint(pos):
                self.do(action, game)
                return action
        return None

    # ------------------------------------------------------------------ drawing
    def text(self, s, pos, col=INK, big=False, anchor="topleft", width=None, shadow=pixelart.DARK):
        f = self.big if big else self.font
        s = str(s)
        if width and f.width(s) > width:
            while len(s) > 1 and f.width(s + "...") > width:
                s = s[:-1]
            s = s.rstrip() + "..."
        r = pygame.Rect(0, 0, f.width(s), 7 * f.scale)      # the letters themselves, without the tails
        setattr(r, anchor, pos)
        self.screen.blit(f.render(s, col, shadow), r)
        return r

    def wrap(self, s, width):
        lines, cur = [], ""
        for w in s.split():
            t = (cur + " " + w).strip()
            if cur and self.font.width(t) > width:
                lines.append(cur)
                cur = w
            else:
                cur = t
        return lines + [cur] if cur else lines

    def button(self, rect, label, col, action, game=None, icon=None):
        over = bool(action) and rect.collidepoint(self.mouse)
        sunk = 1 if over and self.down else 0
        face = pixelart.shade(col, 1.15) if over else col
        if sunk:
            pixelart.box(self.screen, rect.move(0, 1).inflate(0, -1), face, low=face)
        else:
            pixelart.box(self.screen, rect, face, edge=INK if over else pixelart.DARK)
        wide = len(pixelart.ICONS[icon][0]) if icon else 0
        w = self.font.width(label) + (wide + 4 if icon and label else wide)
        x, y = rect.centerx - w // 2, rect.centery - 4 + sunk
        ink = INK if action else MUTED
        if icon:
            up = y + 1 - (wide - 5) // 2
            pixelart.icon(self.screen, icon, x + 1, up + 1, pixelart.DARK)
            pixelart.icon(self.screen, icon, x, up, ink)
            x += wide + 4
        self.text(label, (x, y), ink)
        self.buttons.append((rect, action, game))

    def draw(self):
        for gid, data in list(self.store.covers.items()):
            self.store.covers.pop(gid)
            self.load_cover(gid, data)
        if self.store.new_list is not None:     # a newer list from GitHub: look out for its games too
            self.store.new_list = None
            self.rescan()                        # from the start: it may have passed one already
        s, now = self.screen, time.time()
        self.mouse = self.to_canvas(pygame.mouse.get_pos())
        self.sky.draw(s, now)
        self.buttons = []
        games = self.store.games
        have = sum(1 for g in games if self.copy(g))

        # header
        r = self.text("CC", (20, 7), GOLD, True)
        self.text("GAME LAUNCHER", (r.right + 9, 7), INK, True)
        sc = self.scanner
        busy = self.asked == "all"
        self.button(pygame.Rect(W - 87, 7, 67, 15), "Looking" if busy else "Refresh", GREY if busy else BLUE, None if busy else "refresh", icon="again")
        if not sc.done:
            look = "Looking%s %d of %d" % ("." * (1 + int(now * 3) % 3), have, len(games))
        else:
            look = "Found %d of %d games" % (have, len(games))
        self.text(look, (W - 94, 11), MUTED, anchor="topright")

        # the bar with news
        rest, newer = self.missing(), self.updates()
        bar = pygame.Rect(19, 28, W - 38, 18)
        if rest or newer:
            pixelart.box(s, bar, (58, 62, 116))
            x = bar.right - 2
            if rest:
                x -= 80
                self.button(pygame.Rect(x, bar.y + 2, 79, 14),
                            "Download %s" % ("all %d" % len(rest) if len(rest) > 1 else "it"), BLUE, "all", icon="down")
                x -= 2
            if newer:
                x -= 70
                self.button(pygame.Rect(x, bar.y + 2, 69, 14),
                            "Update %s" % ("all %d" % len(newer) if len(newer) > 1 else "it"), ORANGE,
                            "update_all", icon="up")
            words = []
            if newer:
                words.append("New version: %s!" % ", ".join(g["name"] for g in newer))
            if rest:
                words.append("Get the rest: %s" % ", ".join(g["name"] for g in rest))
            self.text("  ".join(words), (bar.x + 6, bar.y + 5), INK, width=x - bar.x - 12)
        elif sc.quick_done and have == len(games):
            self.text("You have every CC game. Nice!", (20, 33), GOLD)

        # cards
        area = pygame.Rect(0, TOP - 1, W, H - TOP - FOOT + 1)
        rows = (len(games) + COLS - 1) // COLS
        self.scroll = max(0, min(self.scroll, rows * (CARD_H + GAP) - GAP + 1 - area.h))
        s.set_clip(area)
        x0 = (W - (COLS * CARD_W + (COLS - 1) * GAP)) // 2
        for i, g in enumerate(games):
            r = pygame.Rect(x0 + (i % COLS) * (CARD_W + GAP), TOP + (i // COLS) * (CARD_H + GAP) - self.scroll,
                            CARD_W, CARD_H)
            if r.bottom < area.top or r.top > area.bottom:
                continue
            self.card(r, g)
        s.set_clip(None)

        # footer
        s.fill(pixelart.DARK, (0, H - FOOT, W, FOOT))
        s.fill(PANEL_HI, (0, H - FOOT, W, 1))
        y = H - 11
        if self.message and now < self.message_until:
            self.text(self.message, (20, y), GOLD, width=W - 190)
        else:
            r = self.text("Downloads: %s" % LIBRARY.replace("/", os.sep), (20, y), MUTED, width=W - 250)
            self.button(pygame.Rect(r.right + 7, H - 15, 47, 14), "Open", GREY, "folder", icon="folder")
        if cc_update.state == "ready":
            self.button(pygame.Rect(W - 168, H - 15, 148, 14), "Launcher %s: restart" % cc_update.found, GREEN, "update")
        else:
            self.text("v" + VERSION, (W - 20, y), MUTED, anchor="topright")

    def card(self, r, g):
        s = self.screen
        over = r.collidepoint(self.mouse)
        s.fill(pixelart.DARK, (r.x + 2, r.bottom, r.w - 2, 1))
        pixelart.box(s, r, PANEL_HI if over else PANEL, edge=GOLD if over else pixelart.DARK)
        top = pygame.Rect(r.x + 2, r.y + 2, *COVER)
        cover = self.covers.get(g["id"])
        if cover:
            s.blit(cover, top)
        else:
            s.fill((74, 66, 110), top)
            self.text(g["name"], top.center, INK, anchor="center", width=COVER[0] - 8)
        s.fill(pixelart.DARK, (top.x, top.bottom, top.w, 1))
        looking = g["id"] in self.store.looking
        self.button(pygame.Rect(top.right - 17, top.y + 2, 15, 15), "", GREY if looking else BLUE, None if looking else "refresh_game", g, icon="again")
        label, col, action, detail = self.status(g)
        if looking:
            detail = "Looking%s" % ("." * (1 + int(time.time() * 3) % 3))
        x, w = r.x + 5, CARD_W - 9
        self.text(g["name"], (x, r.y + 70), GOLD, width=w)
        for n, line in enumerate(self.wrap(g["about"], w)[:3]):
            self.text(line, (x, r.y + 81 + n * 9), INK, shadow=None)
        self.text(detail, (x, r.y + 110), MUTED, width=w, shadow=None)
        btn = pygame.Rect(r.x + 4, r.bottom - 18, CARD_W - 8, 15)
        d = self.store.downloads.get(g["id"])
        icons = {"play": "play", "download": "down", "retry": "again"}
        if d and d.state == "loading":
            pixelart.progress(s, btn, d.progress, BLUE)
            self.text(label, (btn.centerx, btn.y + 4), INK, anchor="midtop")
        elif self.outdated(g):              # still playable as it is, updating is up to you
            half = (btn.w - 2) // 2
            self.button(pygame.Rect(btn.x, btn.y, half, btn.h), label, col, action, g, icon="play")
            self.button(pygame.Rect(btn.right - half, btn.y, half, btn.h), "UPDATE", ORANGE, "update_game", g, icon="up")
        else:
            self.button(btn, label, col, action, g, icon=icons.get(action))

    # ------------------------------------------------------------------ loop
    def step(self):
        for e in pygame.event.get():
            if e.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL, pygame.KEYDOWN):
                self.touched = time.time()
                self.clicked = self.clicked or e.type != pygame.MOUSEMOTION
            if e.type == pygame.QUIT:
                self.running = False
            elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
                self.down = False
                self.click(self.to_canvas(e.pos))
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                self.down = True
            elif e.type == pygame.MOUSEWHEEL:
                self.scroll -= e.y * 24
        if self.running and self.update_myself():
            self.restart_updated()
            if not self.running:
                return
        self.store.keep_checking()
        if time.time() - self.rechecked > 5:
            self.rechecked = time.time()
            self.scanner.recheck()
        self.remember()
        self.answer()
        self.draw()
        self.present()

    def run(self):
        clock = pygame.time.Clock()
        while self.running:
            self.step()
            clock.tick(30)
        self.scanner.stop = True
        pygame.quit()


# ---------------------------------------------------------------------- self-test
def selftest(out):
    """Fake GitHub on localhost: a game list, releases and downloads. Checks find, download, play-state and tags."""
    import hashlib
    import shutil
    import tempfile
    import threading
    import zipfile
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    os.makedirs(out, exist_ok=True)
    if sys.stdout is None:          # the packaged launcher has no console: write to a file instead
        sys.stdout = sys.stderr = open(os.path.join(out, "selftest.log"), "w", encoding="utf-8")
    work = tempfile.mkdtemp(prefix="cc_launcher_test_")
    fails = []

    def check(ok, what):
        print(("PASS " if ok else "FAIL ") + what, flush=True)
        if not ok:
            fails.append(what)

    # an exe with a CC tag: when packaged, this launcher itself (tag "cc-game-launcher")
    me = sys.executable
    tagged = scan.read_tag(me)[0] == "cc-game-launcher"
    with open(me, "rb") as f:
        exe_bytes = f.read()
    zbuf = os.path.join(work, "game.zip")
    with zipfile.ZipFile(zbuf, "w") as z:
        z.writestr("Zipped Game/readme.txt", "hi")
        # an untagged exe, known by its name only (a copy of this one would carry the launcher's tag)
        z.write(os.path.join(os.environ["SystemRoot"], "System32", "where.exe"), "Zipped Game/ZippedGame.exe")
    with open(zbuf, "rb") as f:
        zip_bytes = f.read()
    files = {"/dl/Tagged.exe": exe_bytes, "/dl/game.zip": zip_bytes, "/dl/bad.exe": b"MZ broken"}
    games = {"games": [
        {"id": "cc-game-launcher" if tagged else "tagged", "name": "Tagged Game", "about": "Found by its tag.",
         "repo": "chaz434343434/tagged", "asset": "Tagged.exe", "exe": "Tagged.exe"},
        {"id": "zipped", "name": "Zipped Game", "about": "Comes as a zip.", "repo": "chaz434343434/zipped",
         "asset": "Zipped.v*.zip", "exe": "ZippedGame.exe"},
        {"id": "broken", "name": "Broken Download", "about": "Checksum is wrong.", "repo": "chaz434343434/broken",
         "asset": "bad.exe", "exe": "Bad.exe"},
        {"id": "unreleased", "name": "Unreleased", "about": "No release yet.", "repo": "chaz434343434/unreleased",
         "asset": "U.exe", "exe": "U.exe"},
        {"id": "sneaky", "name": "Sneaky", "about": "Another account: dropped.", "repo": "someone/else",
         "asset": "S.exe", "exe": "S.exe"},
    ]}

    def release(tag, name, path, sha=None):
        data = files[path]
        return {"tag_name": tag, "assets": [{"name": name, "size": len(data),
                                             "browser_download_url": "http://127.0.0.1:%d%s" % (port, path),
                                             "digest": "sha256:" + (sha or hashlib.sha256(data).hexdigest())}]}

    newest = {"/site/chaz434343434/tagged/releases/latest": "v2.0.0",
              "/site/chaz434343434/zipped/releases/latest": "v1.5.0",
              "/site/chaz434343434/broken/releases/latest": "v1.0.0"}
    asked = []

    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_HEAD(self):                  # github.com/<repo>/releases/latest
            tag = newest.get(self.path)
            self.send_response(302 if tag else 404)
            if tag:
                self.send_header("Location", self.path[:-6] + "tag/" + tag)
            self.end_headers()

        def do_GET(self):
            p = self.path
            asked.append(p)
            if p == "/list/games.json":
                body = json.dumps(games).encode()
            elif p == "/api/chaz434343434/tagged/releases/latest":
                body = json.dumps(release("v2.0.0", "Tagged.exe", "/dl/Tagged.exe")).encode()
            elif p == "/api/chaz434343434/zipped/releases/latest":
                body = json.dumps(release(newest[p.replace("/api/", "/site/")], "Zipped.v1.5.0.zip", "/dl/game.zip")).encode()
            elif p == "/api/chaz434343434/broken/releases/latest":
                body = json.dumps(release("v1.0.0", "bad.exe", "/dl/bad.exe", sha="0" * 64)).encode()
            elif p in files:
                body = files[p]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import store
    store.LIST_URL = "http://127.0.0.1:%d/list/" % port
    store.API = "http://127.0.0.1:%d/api/" % port
    store.SITE = "http://127.0.0.1:%d/site/" % port
    store.CHECK_EVERY = 1
    global LIBRARY, STATE_DIR, STATE
    LIBRARY = os.path.join(work, "CC Games")
    STATE_DIR = os.path.join(work, "state")
    STATE = os.path.join(STATE_DIR, "state.json")
    disk = os.path.join(work, "disk")
    os.makedirs(os.path.join(disk, "deep", "a", "b"))
    os.makedirs(os.path.join(disk, "node_modules"))
    shutil.copy(me, os.path.join(disk, "deep", "a", "b", "renamed copy.exe"))       # tag survives renaming
    shutil.copy(me, os.path.join(disk, "node_modules", "Tagged.exe"))              # skipped folder

    app = App(roots=[disk], scanner_roots_first=[], instant=False)

    def pump(secs, until=lambda: False):
        t = time.time()
        while time.time() - t < secs and not until():
            app.step()
            time.sleep(1 / 60)

    pump(20, lambda: app.scanner.done and "zipped" in app.store.releases
         and all(r.state != "asking" for r in app.store.releases.values()))
    ids = [g["id"] for g in app.store.games]
    check("sneaky" not in ids and len(ids) == 4, "game list from GitHub read, other accounts dropped (%s)" % ids)
    first = app.store.games[0]
    if tagged:
        found = app.scanner.found.get(first["id"], [])
        check(len(found) == 1 and found[0]["path"].endswith("renamed copy.exe") and found[0]["tagged"],
              "renamed copy found by its tag, skipped folder ignored (%s)" % found)
        check(app.status(first)[0] == "PLAY", "a found game says PLAY")
    else:
        print("(running from source: no tagged exe to test with, the packaged self-test covers it)")
    check(app.status(games["games"][3])[0] == "Not out yet", "no release: Not out yet")
    check(app.status(games["games"][1])[0] == "DOWNLOAD", "a missing game says DOWNLOAD")
    pygame.image.save(app.screen, os.path.join(out, "1_found.png"))

    del asked[:]
    pump(3)
    check(not [p for p in asked if p.startswith("/api/")], "looking for new versions doesn't use up the API")
    newest["/site/chaz434343434/zipped/releases/latest"] = "v1.6.0"
    pump(10, lambda: app.store.releases["zipped"].version == "1.6.0")
    check("1.6.0" in app.status(games["games"][1])[3], "a version released while the launcher is open shows up")

    # the refresh buttons
    pump(1)
    small = [b for b in app.buttons if b[1] == "refresh_game"]
    check(len(small) == 4 and all(r.w for r, _, _ in small), "every game has a refresh button")
    store.CHECK_EVERY = 999                 # from here on only the buttons look
    pump(1.5)
    newest["/site/chaz434343434/zipped/releases/latest"] = "v1.7.0"
    pump(1)
    check(app.store.releases["zipped"].version == "1.6.0", "not looked yet")
    del asked[:]
    app.click(small[0][0].center)
    pump(10, lambda: not app.asked)
    check(app.store.releases["zipped"].version == "1.6.0" and app.message and not [p for p in asked if p.startswith("/api/")],
          "refreshing one game leaves the others alone (%s)" % app.message)
    app.click(small[1][0].center)
    check("zipped" in app.store.looking or app.store.answers.get("zipped") == "new", "its button looks")
    pump(10, lambda: not app.asked)
    check(app.store.releases["zipped"].version == "1.7.0" and "1.7.0" in app.message, "and finds the new version (%s)" % app.message)
    app.click(small[3][0].center)
    pump(10, lambda: not app.asked)
    check("not out yet" in app.message, "a game without a release (%s)" % app.message)
    newest["/site/chaz434343434/zipped/releases/latest"] = "v1.8.0"
    games["games"].append({"id": "extra", "name": "Extra Game", "about": "New in the list.", "repo": "chaz434343434/zipped",
                           "asset": "Zipped.v*.zip", "exe": "Extra.exe"})
    app.click([b for b in app.buttons if b[1] == "refresh"][0][0].center)
    app.step()
    check(not [b for b in app.buttons if b[1] == "refresh"], "the big button waits while it looks")
    pygame.image.save(app.screen, os.path.join(out, "4_refreshing.png"))
    pump(20, lambda: not app.asked)
    check(app.store.releases["zipped"].version == "1.8.0" and "extra" in [g["id"] for g in app.store.games] and app.message
          and not app.message.startswith("Looking"), "Refresh looks at all games, and for new ones (%s)" % app.message)
    pygame.image.save(app.screen, os.path.join(out, "5_refreshed.png"))
    site, store.SITE, api, store.API = store.SITE, "http://127.0.0.1:9/", store.API, "http://127.0.0.1:9/"
    app.click([b for b in app.buttons if b[1] == "refresh_game"][1][0].center)
    pump(20, lambda: not app.asked)
    check("online" in app.message and app.store.releases["zipped"].version == "1.8.0", "offline: says so, forgets nothing")
    store.SITE, store.API = site, api
    games["games"].pop()
    app.do("refresh", None)
    pump(20, lambda: not app.asked)
    check(len(app.store.games) == 4 and not app.message.startswith("Looking"), "and back (%s)" % app.message)
    app.message_until = 0
    pump(.2)

    if tagged:
        old = app.outdated(first)
        check(old is not None, "a newer release is noticed")
        click = [b for b in app.buttons if b[1] == "update_game"]
        check(len(click) == 1, "the card has an UPDATE button")
        with open(old["path"], "ab") as f:
            f.write(b"old")                 # so that the update changes something
        copy = app.scanner.best(first["id"])
        copy["version"], copy["mtime"] = "0.0.1", 0          # as if it had been read before the game updated itself
        os.utime(old["path"], (1e9, 1e9))
        app.scanner.recheck()
        check(app.scanner.best(first["id"])["version"] not in ("", "0.0.1"), "a game that changed on disk is read again")
        app.click(click[0][0].center)
        pump(30, lambda: app.store.downloads[first["id"]].state in ("done", "failed"))
        with open(old["path"], "rb") as f:
            check(f.read() == exe_bytes, "updated in place, and it kept its own name")
        check(app.status(first)[0] == "PLAY" and not app.outdated(first), "after that: PLAY, nothing to update")

    # clicks land on the right pixel whatever the window's size
    for size in ((W, H), (1300, 900), (1700, 1100)):
        app.window = pygame.display.set_mode(size, pygame.RESIZABLE)
        app.step()
        rect = [b for b in app.buttons if b[1] == "folder"][0][0]
        at = [c * app.scale + o for c, o in zip(rect.center, app.offset)]
        check(rect.collidepoint(app.to_canvas(at)) and app.window.get_at(at) == app.screen.get_at(app.to_canvas(at)),
              "clicks fit a %dx%d window (pixels %dx)" % (size + (app.scale,)))

    # when it restarts into its own update
    was, now = (cc_update.state, cc_update.found), time.time()
    cc_update.state, cc_update.found = "ready", "9.9.9"
    app.opened = app.touched = app.looked = now
    app.clicked = False
    check(app.update_myself(now + 5, True), "just opened: restarts into the new launcher")
    check(not app.update_myself(now + 5, False), "not from the background")
    app.clicked = True
    check(not app.update_myself(now + 5, True), "not while it is being used")
    check(app.update_myself(now + 70, True), "left alone for a minute: restarts")
    app.store.downloads["busy"] = type("D", (), {"state": "loading"})()
    check(not app.update_myself(now + 70, True), "not while a game is downloading")
    del app.store.downloads["busy"]
    os.environ["CC_UPDATED_TO"] = "9.9.9"
    check(not app.update_myself(now + 70, True), "never twice for the same version")
    del os.environ["CC_UPDATED_TO"]
    cc_update.state, cc_update.found = was

    bar = [b for b in app.buttons if b[1] == "all"]
    check(bool(bar), "the 'get the rest' bar shows")
    app.click(bar[0][0].center)
    pump(1)
    pygame.image.save(app.screen, os.path.join(out, "2_downloading.png"))
    done = lambda: all(d.state in ("done", "failed") for d in app.store.downloads.values())
    pump(60, done)
    zipped = app.store.downloads.get("zipped")
    check(zipped and zipped.state == "done" and os.path.isfile(zipped.path), "zip downloaded and unpacked")
    check(app.status(games["games"][1])[0] == "PLAY", "a downloaded game says PLAY")
    bad = app.store.downloads.get("broken")
    check(bad and bad.state == "failed" and not os.listdir(bad.folder), "damaged download refused and cleaned up")
    check(app.status(games["games"][2])[0] == "TRY AGAIN", "failed download offers TRY AGAIN")
    if tagged:
        check(not os.path.exists(os.path.join(LIBRARY, "Tagged Game")), "a game already on the PC is not downloaded again")
    pump(0.5)
    pygame.image.save(app.screen, os.path.join(out, "3_after.png"))
    app.remember()
    check(os.path.isfile(STATE), "found games remembered for next time")

    # a second start finds them straight away, from what it remembered
    app.scanner.stop = True
    pygame.quit()
    again = App(roots=[], scanner_roots_first=[], instant=False)
    t = time.time()
    while again.copy(games["games"][1]) is None and time.time() - t < 15:
        again.step()                # the GitHub list arrives, then it looks again
        time.sleep(1 / 60)
    check(again.copy(games["games"][1]) is not None, "next start finds the downloaded game from memory")
    srv.shutdown()
    pygame.quit()
    shutil.rmtree(work, ignore_errors=True)
    print("SELFTEST", "OK" if not fails else "FAILED: %s" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        sys.exit(selftest(sys.argv[i + 1] if len(sys.argv) > i + 1 else "selftest_out"))
    try:
        ctypes.windll.user32.SetProcessDPIAware()       # or Windows stretches the window and blurs the pixels
    except (AttributeError, OSError):
        pass
    App().run()

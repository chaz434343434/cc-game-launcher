"""The launcher's pixel art: a hand-made font (from Desktop Aquarium), buttons, little icons and the night sky.

Everything is drawn on a small canvas that the launcher scales up in whole steps, so every pixel stays square.
"""
import math
import random
import unicodedata

import pygame

_G = {
    "A": ".XXX. X...X X...X XXXXX X...X X...X X...X",
    "B": "XXXX. X...X X...X XXXX. X...X X...X XXXX.",
    "C": ".XXX. X...X X.... X.... X.... X...X .XXX.",
    "D": "XXXX. X...X X...X X...X X...X X...X XXXX.",
    "E": "XXXXX X.... X.... XXXX. X.... X.... XXXXX",
    "F": "XXXXX X.... X.... XXXX. X.... X.... X....",
    "G": ".XXX. X...X X.... X.XXX X...X X...X .XXXX",
    "H": "X...X X...X X...X XXXXX X...X X...X X...X",
    "I": "XXX .X. .X. .X. .X. .X. XXX",
    "J": "..XXX ...X. ...X. ...X. X..X. X..X. .XX..",
    "K": "X...X X..X. X.X.. XX... X.X.. X..X. X...X",
    "L": "X.... X.... X.... X.... X.... X.... XXXXX",
    "M": "X...X XX.XX X.X.X X.X.X X...X X...X X...X",
    "N": "X...X XX..X X.X.X X..XX X...X X...X X...X",
    "O": ".XXX. X...X X...X X...X X...X X...X .XXX.",
    "P": "XXXX. X...X X...X XXXX. X.... X.... X....",
    "Q": ".XXX. X...X X...X X...X X.X.X X..X. .XX.X",
    "R": "XXXX. X...X X...X XXXX. X.X.. X..X. X...X",
    "S": ".XXXX X.... X.... .XXX. ....X ....X XXXX.",
    "T": "XXXXX ..X.. ..X.. ..X.. ..X.. ..X.. ..X..",
    "U": "X...X X...X X...X X...X X...X X...X .XXX.",
    "V": "X...X X...X X...X X...X X...X .X.X. ..X..",
    "W": "X...X X...X X...X X.X.X X.X.X X.X.X .X.X.",
    "X": "X...X X...X .X.X. ..X.. .X.X. X...X X...X",
    "Y": "X...X X...X .X.X. ..X.. ..X.. ..X.. ..X..",
    "Z": "XXXXX ....X ...X. ..X.. .X... X.... XXXXX",
    "a": ".... .... .XX. ...X .XXX X..X .XXX",
    "b": "X... X... XXX. X..X X..X X..X XXX.",
    "c": "... ... .XX X.. X.. X.. .XX",
    "d": "...X ...X .XXX X..X X..X X..X .XXX",
    "e": ".... .... .XX. X..X XXXX X... .XX.",
    "f": "..X .X. XXX .X. .X. .X. .X.",
    "g": ".... .... .XXX X..X X..X .XXX ...X ...X .XX.",
    "h": "X... X... XXX. X..X X..X X..X X..X",
    "i": "X . X X X X X",
    "j": "..X ... ..X ..X ..X ..X ..X X.X .X.",
    "k": "X... X... X..X X.X. XX.. X.X. X..X",
    "l": "X. X. X. X. X. X. .X",
    "m": "..... ..... XX.X. X.X.X X.X.X X.X.X X.X.X",
    "n": ".... .... XXX. X..X X..X X..X X..X",
    "o": ".... .... .XX. X..X X..X X..X .XX.",
    "p": ".... .... XXX. X..X X..X X..X XXX. X... X...",
    "q": ".... .... .XXX X..X X..X X..X .XXX ...X ...X",
    "r": "... ... X.X XX. X.. X.. X..",
    "s": ".... .... .XXX X... .XX. ...X XXX.",
    "t": ".X. .X. XXX .X. .X. .X. ..X",
    "u": ".... .... X..X X..X X..X X..X .XXX",
    "v": "..... ..... X...X X...X X...X .X.X. ..X..",
    "w": "..... ..... X...X X...X X.X.X X.X.X .X.X.",
    "x": ".... .... X..X X..X .XX. X..X X..X",
    "y": ".... .... X..X X..X X..X X..X .XXX ...X .XX.",
    "z": ".... .... XXXX ...X .XX. X... XXXX",
    "0": ".XXX. X...X X..XX X.X.X XX..X X...X .XXX.",
    "1": ".X. XX. .X. .X. .X. .X. XXX",
    "2": ".XXX. X...X ....X ...X. ..X.. .X... XXXXX",
    "3": "XXXX. ....X ....X .XXX. ....X ....X XXXX.",
    "4": "...X. ..XX. .X.X. X..X. XXXXX ...X. ...X.",
    "5": "XXXXX X.... XXXX. ....X ....X X...X .XXX.",
    "6": ".XXX. X.... X.... XXXX. X...X X...X .XXX.",
    "7": "XXXXX ....X ...X. ..X.. .X... .X... .X...",
    "8": ".XXX. X...X X...X .XXX. X...X X...X .XXX.",
    "9": ".XXX. X...X X...X .XXXX ....X ....X .XXX.",
    " ": "... ... ... ... ... ... ...",
    ".": ". . . . . . X",
    ",": ". . . . . . X X",
    "!": "X X X X X . X",
    "?": ".XXX. X...X ....X ...X. ..X.. ..... ..X..",
    ":": ". . X . . X .",
    ";": ". . X . . X X",
    "'": "X X . . . . .",
    '"': "X.X X.X ... ... ... ... ...",
    "-": "... ... ... XXX ... ... ...",
    "+": "..... ..X.. ..X.. XXXXX ..X.. ..X.. .....",
    "/": "....X ...X. ...X. ..X.. .X... .X... X....",
    "(": ".X X. X. X. X. X. .X",
    ")": "X. .X .X .X .X .X X.",
    "%": "XX..X XX..X ...X. ..X.. .X... X..XX X..XX",
    "#": ".X.X. XXXXX .X.X. .X.X. .X.X. XXXXX .X.X.",
    "=": "..... ..... XXXXX ..... XXXXX ..... .....",
    "<": "...X ..X. .X.. X... .X.. ..X. ...X",
    ">": "X... .X.. ..X. ...X ..X. .X.. X...",
    "_": "..... ..... ..... ..... ..... ..... XXXXX",
    "*": "..... X.X.X .XXX. XXXXX .XXX. X.X.X .....",
    "~": "..... ..... .X..X X.XX. ..... ..... .....",
    "&": ".XX.. X..X. .XX.. .X... X.X.X X..X. .XX.X",
    "[": "XX X. X. X. X. X. XX",
    "]": "XX .X .X .X .X .X XX",
    "\\": "X.... .X... .X... ..X.. ...X. ...X. ....X",
    "|": "X X X X X X X",
    "@": ".XXX. X...X X.XXX X.X.X X.XXX X.... .XXX.",
    "$": "..X.. .XXXX X.X.. .XXX. ..X.X XXXX. ..X..",
}
_GLYPHS = {ch: rows.split(" ") if ch != " " else ["..."] * 7 for ch, rows in _G.items()}

DARK = (18, 16, 30)


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


class PixelFont:
    """5x7 letters, with room below for g, j, p, q and y."""
    HEIGHT = 9

    def __init__(self, scale=1):
        self.scale, self.cache = scale, {}

    @staticmethod
    def plain(text):
        """Letters the font has: accents dropped, anything else is a question mark."""
        text = unicodedata.normalize("NFKD", str(text))
        return [c if c in _GLYPHS else "?" for c in text if not unicodedata.combining(c)]

    def width(self, text):
        return max(0, sum(len(_GLYPHS[c][0]) + 1 for c in self.plain(text)) - 1) * self.scale

    def render(self, text, col, shadow=None):
        key = (text, col, shadow)
        img = self.cache.get(key)
        if img is None:
            k = self.scale
            img = pygame.Surface((self.width(text) + k, (self.HEIGHT + 1) * k), pygame.SRCALPHA)
            for off, c in ((k, shadow), (0, col)):
                if c is None:
                    continue
                x = off
                for ch in self.plain(text):
                    for ry, row in enumerate(_GLYPHS[ch]):
                        for rx, bit in enumerate(row):
                            if bit == "X":
                                img.fill(c, (x + rx * k, off + ry * k, k, k))
                    x += (len(_GLYPHS[ch][0]) + 1) * k
            if len(self.cache) > 1500:
                self.cache.clear()
            self.cache[key] = img
        return img


ICONS = {name: rows.split() for name, rows in {
    "play": "X.... XXX.. XXXXX XXX.. X....",
    "down": "..X.. ..X.. XXXXX .XXX. ..X..",
    "up": "..X.. .XXX. XXXXX ..X.. ..X..",
    "again": "..XXX.X .X...XX X...XXX X...... X.....X .X...X. ..XXX..",
    "folder": "XX... XXXXX X...X X...X XXXXX",
}.items()}


def icon(s, name, x, y, col):
    for ry, row in enumerate(ICONS[name]):
        for rx, bit in enumerate(row):
            if bit == "X":
                s.fill(col, (x + rx, y + ry, 1, 1))


def box(s, r, face, edge=DARK, light=None, low=None):
    """A chunky panel: dark outline without its corners, a light top and a dark bottom."""
    r = pygame.Rect(r)
    s.fill(edge, (r.x + 1, r.y, r.w - 2, r.h))
    s.fill(edge, (r.x, r.y + 1, r.w, r.h - 2))
    i = r.inflate(-2, -2)
    s.fill(face, i)
    s.fill(light or shade(face, 1.3), (i.x, i.y, i.w, 1))
    s.fill(low or shade(face, .68), (i.x, i.bottom - 2, i.w, 2))


def progress(s, r, part, col):
    """A bar that fills up block by block."""
    r = pygame.Rect(r)
    box(s, r, (44, 42, 64))
    n = (r.w - 4) // 5
    for i in range(int(n * min(1, part) + .001)):
        s.fill(col, (r.x + 3 + i * 5, r.y + 2, 4, r.h - 5))
        s.fill(shade(col, 1.35), (r.x + 3 + i * 5, r.y + 2, 4, 1))


class Sky:
    """The background: a night sky with twinkling stars, a moon, and hills along the bottom."""

    def __init__(self, w, h):
        rnd = random.Random(5)
        self.img = pygame.Surface((w, h))
        cols = [(24, 20, 44), (30, 26, 56), (38, 32, 68), (48, 40, 80), (62, 48, 90)]
        for i, c in enumerate(cols):
            a, b = h * i // len(cols), h * (i + 1) // len(cols)
            self.img.fill(c, (0, a, w, b - a))
            if i:
                for x in range(0, w, 2):                # dithered where two colours meet
                    self.img.set_at((x, a), cols[i - 1])
                    self.img.set_at((x + 1, a - 1), c)
                    self.img.set_at((x + (a // 2) % 2, a + 2), cols[i - 1]) if x % 4 == 0 else None
        for far, base, tall, col in ((1, 44, 13, (40, 44, 78)), (2, 26, 9, (30, 52, 66))):
            for x in range(w):
                y = h - base + int(tall * math.sin(x / (31 * far) + far) + tall / 2 * math.sin(x / 13 + far * 2))
                self.img.fill(col, (x, y, 1, h - y))
                self.img.set_at((x, y), shade(col, 1.35))
        for x in range(6, w, 17):                       # little pines on the near hill
            x += rnd.randrange(9)
            y = h - 24 + int(9 * math.sin(x / 62 + 2) + 4.5 * math.sin(x / 13 + 4))
            for i in range(9):
                self.img.fill((22, 40, 54), (x - i // 2, y - 9 + i, i // 2 * 2 + 1, 1))
        self.stars = [(rnd.randrange(w), rnd.randrange(int(h * .8)), rnd.uniform(0, 6.3)) for _ in range(90)]

    def draw(self, s, t):
        s.blit(self.img, (0, 0))
        for i, (x, y, at) in enumerate(self.stars):
            b = math.sin(t * 1.3 + at)
            if b > -.6:
                c = (232, 226, 200) if b > .5 else (132, 122, 170)
                s.set_at((x, y), c)
                if b > .93 and i % 6 == 0:              # a few big ones sparkle
                    for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        if 0 <= x + d[0] < s.get_width() and 0 <= y + d[1] < s.get_height():
                            s.set_at((x + d[0], y + d[1]), (132, 122, 170))

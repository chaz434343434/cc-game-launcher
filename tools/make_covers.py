"""Draws the pixel art covers (112x63) out of each game's own sprites. Needs the games' source folders beside this one.

    py -3.9 tools/make_covers.py            all of them
    py -3.9 tools/make_covers.py drift-tag  one
"""
import math
import os
import random
import subprocess
import sys

os.environ["SDL_VIDEODRIVER"] = os.environ["SDL_AUDIODRIVER"] = "dummy"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAMES = os.path.dirname(HERE)
W, H = 112, 63


def outline(pg, s, col):
    m = pg.mask.from_surface(s, 100).to_surface(setcolor=(*col, 255), unsetcolor=(0, 0, 0, 0))
    out = pg.Surface((s.get_width() + 2, s.get_height() + 2), pg.SRCALPHA)
    for d in ((0, 1), (2, 1), (1, 0), (1, 2)):
        out.blit(m, d)
    out.blit(s, (1, 1))
    return out


def bands(pg, s, cols, y0, y1):
    """A sky in steps, with a dithered row where two colours meet."""
    n = len(cols)
    for i, c in enumerate(cols):
        a, b = y0 + (y1 - y0) * i // n, y0 + (y1 - y0) * (i + 1) // n
        s.fill(c, (0, a, W, b - a))
        if i:
            for x in range(0, W, 2):
                s.set_at((x, a), cols[i - 1])
                s.set_at((x + 1, a - 1), c)


def crop(s):
    return s.subsurface(s.get_bounding_rect()).copy()


def tiny_plots(pg, s, rnd):
    root = os.path.join(GAMES, "TinyPlots", "assets", "stacks")

    def pile(name, x, y, deg=0):
        folder = os.path.join(root, name)
        layers = [pg.image.load(os.path.join(folder, f)).convert_alpha() for f in sorted(os.listdir(folder)) if f.endswith(".png")]
        rots = [pg.transform.rotate(l, deg) for l in layers]
        w, h = max(r.get_width() for r in rots), max(r.get_height() for r in rots)
        out = pg.Surface((w, h + len(rots)), pg.SRCALPHA)
        for i, r in enumerate(rots):
            out.blit(r, r.get_rect(center=(w // 2, h // 2 + len(rots) - i)))
        out = outline(pg, crop(out), (40, 44, 40))
        s.blit(out, (x - out.get_width() // 2, y - out.get_height()))
    bands(pg, s, [(118, 190, 226), (146, 208, 232), (184, 226, 232)], 0, 26)
    for x, y, w in ((10, 7, 16), (70, 5, 20)):
        s.fill((240, 248, 248), (x, y + 2, w, 3))
        s.fill((240, 248, 248), (x + 4, y, w - 8, 3))
    s.fill((112, 168, 84), (0, 24, W, H))
    for _ in range(90):
        x, y = rnd.randrange(W), rnd.randrange(26, H)
        s.fill(rnd.choice([(126, 184, 92), (96, 150, 76)]), (x, y, 2, 1))
    s.fill((122, 84, 58), (50, 40, 58, 20))
    for y in range(42, 60, 4):
        s.fill((100, 66, 46), (51, y, 56, 1))
    pile("tree", 9, 36)
    pile("bld_cottage", 30, 42)
    pile("tree", 103, 34)
    pile("bld_mill", 80, 38)
    for i, x in enumerate(range(57, 107, 12)):
        pile(["crop_wheat_3", "crop_tomato_3", "crop_wheat_3", "crop_carrot_3", "crop_tomato_3"][i], x, 50)
        pile(["crop_pumpkin_4", "crop_carrot_3", "crop_pumpkin_4", "crop_berry_3", "crop_pumpkin_4"][i], x, 61)
    pile("fella_straw", 40, 58)
    pile("bld_crate", 14, 59)


def evolution_sim(pg, s, rnd):
    bands(pg, s, [(92, 164, 226), (120, 186, 236), (156, 208, 240)], 0, 30)
    pg.draw.circle(s, (255, 214, 92), (94, 9), 7)
    pg.draw.circle(s, (255, 236, 150), (93, 8), 4)
    s.fill((58, 118, 188), (0, 26, W, 6))
    for x in range(0, W, 9):
        s.fill((126, 180, 226), (x + (x // 9 % 2) * 3, 28, 4, 1))
    s.fill((226, 204, 142), (0, 31, W, 3))
    s.fill((92, 158, 72), (0, 34, W, H))
    for _ in range(80):
        s.fill(rnd.choice([(108, 176, 82), (78, 138, 62)]), (rnd.randrange(W), rnd.randrange(35, H), 2, 1))

    def box(x, y, w, h, c, d=3):                   # a little cube: top, front, dark side
        s.fill(tuple(min(255, v + 34) for v in c), (x, y, w, d))
        s.fill(c, (x, y + d, w, h - d))
        s.fill(tuple(int(v * .72) for v in c), (x + w - 2, y + d, 2, h - d))

    def animal(x, y, c, k=1, horns=False, teeth=False):
        dark = tuple(int(v * .6) for v in c)
        for lx in (1, 5, 13, 17):
            s.fill(dark, (x + lx, y + 11, 3, 5))
        box(x, y + 2, 20, 10, c)
        hx = x + 17
        box(hx, y - 3, 10, 9, c)
        s.fill((250, 250, 250), (hx + 6, y + 1, 2, 2))
        s.fill((20, 22, 30), (hx + 7, y + 1, 1, 2))
        if horns:
            s.fill((240, 232, 206), (hx + 2, y - 6, 1, 3))
            s.fill((240, 232, 206), (hx + 6, y - 6, 1, 3))
        if teeth:
            box(hx + 8, y + 1, 5, 5, c, 1)
            for t in range(3):
                s.fill((255, 255, 255), (hx + 7 + t * 2, y + 5, 1, 2))

    def tree(x, y):
        s.fill((104, 70, 44), (x - 1, y - 7, 3, 7))
        box(x - 7, y - 19, 15, 13, (52, 122, 54))
        box(x - 4, y - 23, 9, 5, (62, 138, 60), 2)
    tree(12, 41)
    tree(103, 44)
    animal(30, 29, (214, 158, 84), horns=True)
    animal(6, 45, (84, 140, 236))
    animal(64, 42, (206, 74, 62), teeth=True)
    for x, y in ((50, 56), (42, 52), (98, 58)):
        s.fill((70, 150, 60), (x, y - 3, 1, 4))
        s.fill((250, 232, 110), (x - 1, y - 4, 3, 2))


def drift_tag(pg, s, rnd):
    sys.path.insert(0, os.path.join(GAMES, "DriftTag"))
    os.chdir(sys.path[0])
    import drifttag as d
    s.fill((52, 104, 52))
    for _ in range(170):
        s.fill(rnd.choice([(62, 120, 58), (44, 90, 46)]), (rnd.randrange(W), rnd.randrange(H), 2, 1))
    c, r = (56, 80), 50
    pg.draw.circle(s, (206, 200, 186), c, r + 13)
    for a in range(0, 360, 6):                     # red and white kerb
        if a // 6 % 2:
            x, y = c[0] + (r + 12) * math.cos(math.radians(a)), c[1] + (r + 12) * math.sin(math.radians(a))
            s.fill((206, 60, 54), (int(x) - 1, int(y) - 1, 4, 3))
    pg.draw.circle(s, (66, 68, 76), c, r + 10)
    for _ in range(200):
        a, q = rnd.uniform(math.pi, 2 * math.pi), rnd.uniform(r - 12, r + 8)
        s.set_at((int(c[0] + q * math.cos(a)), int(c[1] + q * math.sin(a))), (78, 80, 90))
    pg.draw.circle(s, (206, 200, 186), c, r - 14)
    pg.draw.circle(s, (52, 104, 52), c, r - 16)
    for a in range(188, 352, 12):
        x, y = c[0] + (r - 2) * math.cos(math.radians(a)), c[1] + (r - 2) * math.sin(math.radians(a))
        s.fill((232, 226, 190), (int(x), int(y), 3, 1))
    for q in (r + 3, r - 7):                        # skid marks
        for a in range(196, 262):
            x, y = c[0] + q * math.cos(math.radians(a)), c[1] + q * math.sin(math.radians(a))
            s.fill((34, 35, 40), (int(x), int(y), 2, 1))

    def put(img, ax, ay, x, y):
        s.blit(img, (int(x - ax), int(y - ay)))
    for x, y, seed in ((8, 14, 1), (103, 12, 2), (56, 58, 4)):
        put(*d.tree_art(26, seed), x, y)
    for x, y, q in ((14, 41, 4), (10, 47, 5), (19, 36, 3), (52, 28, 3), (47, 30, 3), (56, 33, 2)):
        pg.draw.circle(s, (188, 190, 198), (x, y), q)
        pg.draw.circle(s, (224, 226, 232), (x - 1, y - 1), max(1, q - 2))
    for col, x, y, deg in (((236, 70, 58), 32, 31, 14), ((60, 170, 240), 74, 27, -40)):
        put(*d.stack(d.car_layers(col), deg), x, y)


def desktop_aquarium(pg, s, rnd):
    sys.path.insert(0, os.path.join(GAMES, "DesktopPurrfin"))
    os.chdir(sys.path[0])
    from purrfin import sprites as sp
    bands(pg, s, [(86, 178, 214), (62, 150, 198), (46, 122, 178), (36, 96, 152), (30, 76, 128)], 0, 54)
    for x in (18, 52, 84):                          # light from above
        for y in range(0, 40):
            if (y // 2) % 2:
                s.fill((112, 196, 224) if y < 12 else (74, 156, 202) if y < 26 else (54, 128, 182), (x - y // 2, y, 5, 1))
    s.fill((222, 192, 128), (0, 54, W, 9))
    for _ in range(70):
        s.set_at((rnd.randrange(W), rnd.randrange(55, H)), rnd.choice([(196, 162, 100), (240, 216, 158)]))
    for x, h, c in ((7, 26, (52, 146, 84)), (12, 17, (70, 170, 96)), (98, 30, (52, 146, 84)), (104, 20, (70, 170, 96))):
        for y in range(h):
            s.fill(c, (x + round(1.6 * math.sin(y / 3)), 56 - y, 3 if y < h - 4 else 2, 1))
    ids = [q for q in sp.SPECIES_BY_ID if q not in sp.ART]
    big = crop(sp.fish_frames(ids[0])[(True, False)][0])          # the golden catfish everybody starts with
    k = max(1, 56 // big.get_width())
    big = pg.transform.scale(big, (big.get_width() * k, big.get_height() * k))
    s.blit(big, (54 - big.get_width() // 2, 33 - big.get_height() // 2))
    s.blit(crop(sp.fish_frames("bluechannel")[(False, False)][0]), (76, 5))
    f = crop(sp.fish_frames(ids[3])[(True, False)][0])
    s.blit(f, (5, 4))
    for x, y, q in ((88, 30, 2), (91, 22, 1), (87, 15, 1), (26, 40, 1), (24, 33, 2)):
        pg.draw.circle(s, (206, 238, 248), (x, y), q, 1)


def think_fast(pg, s, rnd):
    A, B = (74, 70, 84), (62, 58, 72)
    for y in range(0, H, 9):
        for x in range(0, W, 9):
            s.fill(A if (x + y) // 9 % 2 else B, (x, y, 9, 9))
    s.fill((44, 40, 54), (0, 0, W, 13))
    s.fill((96, 90, 110), (0, 12, W, 2))
    for x in range(6, W, 22):
        s.fill((56, 52, 68), (x, 3, 14, 7))

    def person(x, y, skin, shirt, pants, hair, arm=0, band=None):
        o = (24, 22, 30)
        s.fill(o, (x - 6, y - 25, 12, 26))
        s.fill(o, (x - 8, y - 15, 16, 10))
        s.fill(pants, (x - 4, y - 5, 3, 5))
        s.fill(pants, (x + 1, y - 5, 3, 5))
        s.fill(shirt, (x - 5, y - 14, 10, 9))
        s.fill(tuple(min(255, v + 30) for v in shirt), (x - 5, y - 14, 10, 2))
        s.fill(skin, (x - 5, y - 23, 10, 9))
        s.fill(hair, (x - 5, y - 24, 10, 4))
        s.fill(o, (x - 2, y - 18, 1, 2))
        s.fill(o, (x + 2, y - 18, 1, 2))
        if band:
            s.fill(band, (x - 5, y - 20, 10, 1))
        for side, up in ((-1, arm < 0), (1, arm > 0)):
            ax = x - 8 if side < 0 else x + 5
            s.fill(o, (ax - 1, y - (24 if up else 15), 5, 11))
            s.fill(skin, (ax, y - (23 if up else 14), 3, 9))
    person(97, 56, (240, 200, 170), (240, 206, 84), (70, 82, 120), (150, 92, 50))                  # the one you protect
    person(66, 55, (232, 186, 150), (74, 146, 232), (48, 54, 78), (60, 42, 34), arm=-1)            # you, a chair up high
    o = (24, 22, 30)
    s.fill(o, (46, 18, 24, 5)); s.fill((190, 130, 72), (47, 19, 22, 3)); s.fill((222, 164, 100), (47, 19, 22, 1))
    for x in (47, 65):
        s.fill(o, (x - 1, 22, 5, 9)); s.fill((158, 104, 56), (x, 22, 3, 8))
    s.fill(o, (43, 8, 6, 15)); s.fill((190, 130, 72), (44, 9, 4, 13))
    for x, y, c in ((14, 40, (92, 170, 84)), (24, 60, (170, 80, 176))):
        person(x, y, c, (110, 60, 60), (52, 44, 52), tuple(int(v * .5) for v in c), arm=1, band=(220, 50, 50))
    for x, y in ((40, 34), (36, 40), (44, 44)):
        s.fill((255, 222, 90), (x, y, 5, 1)); s.fill((255, 222, 90), (x + 2, y - 2, 1, 5))


def hellhonk(pg, s, rnd):
    sys.path.insert(0, os.path.join(GAMES, "HellHonk"))
    os.chdir(sys.path[0])
    import assets as a
    bands(pg, s, [(70, 22, 22), (112, 34, 24), (164, 58, 26), (214, 100, 34)], 0, 32)
    pts = [(0, 32)]
    for x in range(0, W + 8, 8):
        pts.append((x, 24 + rnd.randrange(-5, 5)))
    pg.draw.polygon(s, (48, 20, 24), pts + [(W, 32)])
    s.fill((78, 40, 32), (0, 31, W, H))
    for _ in range(46):
        x, y = rnd.randrange(W), rnd.randrange(33, H)
        w = 2 + (y - 31) // 4
        s.fill((238, 108, 32), (x, y, w, 1))
        s.fill((255, 190, 70), (x + 1, y, max(1, w - 3), 1))

    def bird(img, x, y, h):
        img = crop(img)
        w = max(1, img.get_width() * h // img.get_height())
        img = outline(pg, pg.transform.scale(img, (w, h)), (26, 14, 18))
        s.blit(img, (x - img.get_width() // 2, y - img.get_height()))
    bird(a.quackling("walk0", 0), 16, 42, 20)
    bird(a.brute("walk0", 0), 90, 52, 36)
    bird(a.fireswan("walk0", 0), 66, 37, 18)
    bird(a.coop_goose("fire", 0, "honker", 2), 43, 63, 52)
    for r, c in ((9, (255, 226, 120)), (13, (255, 180, 70))):    # the honk
        pg.draw.arc(s, c, (58 - r + 6, 41 - r, 2 * r, 2 * r), -.8, .8, 1)


def malicious(pg, s, rnd):
    folder = os.path.join(GAMES, "Py", "fliped", "flipguy", "sprites")
    bands(pg, s, [(24, 92, 132), (28, 108, 146), (34, 124, 158)], 0, H)
    s.fill((30, 32, 42), (0, 56, W, 7))
    s.fill((60, 64, 80), (0, 56, W, 1))
    s.fill((92, 172, 240), (2, 58, 4, 4))
    for x in (10, 17, 24):
        s.fill((120, 124, 144), (x, 58, 4, 4))
    o = (18, 40, 58)

    def icon(x, y, c, folder_=True, tilt=0):
        i = pg.Surface((13, 11), pg.SRCALPHA)
        if folder_:
            i.fill(o, (0, 1, 13, 10)); i.fill(c, (1, 3, 11, 7)); i.fill(c, (1, 2, 5, 2))
            i.fill(tuple(min(255, v + 30) for v in c), (1, 4, 11, 1))
        else:
            i.fill(o, (1, 0, 10, 11)); i.fill((240, 242, 246), (2, 1, 8, 9)); i.fill(c, (3, 3, 6, 1)); i.fill(c, (3, 5, 6, 1)); i.fill(c, (3, 7, 4, 1))
        s.blit(pg.transform.rotate(i, tilt), (x, y))
        if not tilt:
            s.fill((226, 236, 242), (x + 1, y + 12, 10, 1))
    icon(5, 4, (244, 200, 84)); icon(5, 20, (110, 130, 160), False); icon(5, 36, (244, 200, 84))
    icon(94, 4, (110, 130, 160), False); icon(94, 21, (236, 100, 90)); icon(78, 6, (244, 200, 84), tilt=90)
    icon(24, 8, (90, 200, 130), tilt=0)
    guy = crop(pg.image.load(os.path.join(folder, os.environ.get("GUY", "sprite_00.png"))).convert_alpha())
    k = max(1, 46 // guy.get_height())
    guy = outline(pg, pg.transform.scale(guy, (guy.get_width() * k, guy.get_height() * k)), (236, 240, 246))
    s.blit(guy, (56 - guy.get_width() // 2, 57 - guy.get_height()))


def sunset_city(pg, s, rnd):
    bands(pg, s, [(58, 28, 84), (92, 38, 98), (140, 50, 102), (192, 72, 96), (232, 106, 82), (250, 148, 84)], 0, 38)
    for y in range(-15, 16):                       # the striped sun at the end of the street
        half = int(math.sqrt(240 - y * y))
        if not (y > 1 and y % 4 == 0):
            s.fill((255, 218 - (y + 15) * 4, 98), (56 - half, 22 + y, half * 2, 1))
    for x, w, h in ((0, 13, 36), (14, 9, 26), (24, 8, 17), (33, 6, 9), (99, 13, 34), (89, 9, 27), (80, 8, 15), (73, 6, 10)):
        near = min(x, W - x - w)
        c = (62 + near, 28 + near // 3, 84 + near // 2)
        s.fill(c, (x, 38 - h, w, h))
        s.fill(tuple(v + 22 for v in c), (x if x > 56 else x + w - 1, 38 - h, 1, h))      # lit by the sun
        for y in range(38 - h + 2, 36, 4):
            for i in range(x + 2, x + w - 2, 3):
                if rnd.random() < .5:
                    s.fill((255, 176, 90), (i, y, 2, 2))
    s.fill((150, 96, 124), (0, 38, W, 25))
    for y in range(38, 63):                        # the street
        half = 6 + (y - 38) * 2
        s.fill((52, 32, 70), (56 - half, y, half * 2, 1))
        if (y - 38) % 8 < 4:
            for k in (-1, 1):
                s.fill((238, 200, 190), (56 + k * half // 2, y, 1 + (y - 38) // 12, 1))
    car = pg.image.load(os.path.join(GAMES, "SunsetCity", "art", "car_back.png")).convert_alpha()
    car = outline(pg, pg.transform.scale(car, (car.get_width() * 2, car.get_height() * 2)), (34, 18, 48))
    s.blit(car, (56 - car.get_width() // 2, 61 - car.get_height()))


ALL = {f.__name__.replace("_", "-"): f for f in
       (tiny_plots, evolution_sim, drift_tag, desktop_aquarium, think_fast, hellhonk, malicious, sunset_city)}

if __name__ == "__main__":
    if len(sys.argv) < 2:                 # one process each: the games have modules with the same names
        for p in [subprocess.Popen([sys.executable, "-W", "ignore", os.path.abspath(__file__), n]) for n in ALL]:
            if p.wait():
                print("FAILED")
    else:
        import pygame
        pygame.init()
        pygame.display.set_mode((W, H))
        surf = pygame.Surface((W, H))
        ALL[sys.argv[1]](pygame, surf, random.Random(7))
        pygame.image.save(surf, os.path.join(HERE, "covers", sys.argv[1] + ".png"))
        print("drew", sys.argv[1])

#!/usr/bin/env python3
"""
Fabrique le fond d'écran 2D animé du menu Minecraft : le même cerisier en blocs que dans le launcher,
avec ses pétales qui tombent, ses nuages qui flottent et ses étoiles qui scintillent. Boucle sans à-coup.

  pip install pillow
  python tools/make_menu_animation.py                  ->  game/config/fancymenu/assets/felix_menu.gif (+ .png)
  python tools/make_menu_animation.py --size 960x540   ->  plus léger
  python tools/make_menu_animation.py --frames 1       ->  image fixe seulement

Ce fichier est ensuite choisi comme fond dans FancyMenu (menu principal) et dans Drippy Loading Screen (démarrage).
Le dessin est un portage Python de src/Felix.Launcher/Controls/Sakura.cs (thème printemps).
"""
import argparse
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "game" / "config" / "fancymenu" / "assets"


def rgb(h):
    return ((h >> 16) & 255, (h >> 8) & 255, h & 255)


def lerp(a, b, t):
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3))


def noise(x, y, seed=0):
    h = (x * 374761393 + y * 668265263 + seed * 144665) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h ^= h >> 16
    return (h & 0xFFFFFF) / 0x1000000


SKY = [rgb(0x1d1840), rgb(0x5b3a78), rgb(0xd9709a), rgb(0xffc3a0)]


def sky(t):
    if t < 0.45:
        return lerp(SKY[0], SKY[1], t / 0.45)
    if t < 0.78:
        return lerp(SKY[1], SKY[2], (t - 0.45) / 0.33)
    return lerp(SKY[2], SKY[3], (t - 0.78) / 0.22)


class Scene:
    def __init__(self, width, height):
        self.W, self.H = width, height
        self.cell = max(5, round(height / 56))
        self.cols = math.ceil(width / self.cell) + 1
        self.rows = math.ceil(height / self.cell) + 1
        self.ground = self.rows - max(6, round(self.rows * 0.20))
        self.u = self.rows / 56.0
        self.tree_col = self.cols * 0.70
        self.tree_x = round(self.tree_col)
        self.canopy_top = (self.ground - self.rows * 0.58) * self.cell
        self.img = Image.new("RGB", (self.cols * self.cell, self.rows * self.cell))
        self.d = ImageDraw.Draw(self.img)
        self.build()

    # -------------------------------------------------------------- dessin de base
    def add(self, c, r, w, h, color):
        if w <= 0 or h <= 0:
            return
        k = self.cell
        self.d.rectangle([c * k, r * k, (c + w) * k - 1, (r + h) * k - 1], fill=color)

    def build(self):
        add, cols, rows, ground, u = self.add, self.cols, self.rows, self.ground, self.u
        uu = max(1, round(u))

        for r in range(0, ground, 2):
            add(0, r, cols, min(2, ground - r), sky(r / ground))

        self.stars = []
        for i in range(46):
            sx, sy = int(noise(i, 11) * cols), int(noise(i, 12) * ground * 0.38)
            self.stars.append((sx, sy, i))
            add(sx, sy, 1, 1, rgb(0xe9defa))

        sun_x, sun_y, s = int(cols * 0.36), int(ground * 0.42), max(1, round(u))
        add(sun_x - 7 * s, sun_y - 7 * s, 15 * s, 15 * s, rgb(0x73478a))
        add(sun_x - 5 * s, sun_y - 5 * s, 11 * s, 11 * s, rgb(0xa4578f))
        add(sun_x - 3 * s, sun_y - 3 * s, 7 * s, 7 * s, rgb(0xf08aa6))
        add(sun_x - 2 * s, sun_y - 2 * s, 5 * s, 5 * s, rgb(0xffd9c0))

        def hills(base, amp, phase, color):
            def top(x):
                return round(base + amp * (0.5 * math.sin(x * 0.05 + 1.3 + phase)
                                           + 0.3 * math.sin(x * 0.11 + 4.1 + phase)
                                           + 0.2 * math.sin(x * 0.023 + 0.6 + phase)))
            start, run_top = 0, top(0)
            for x in range(1, cols + 1):
                t = top(x) if x < cols else -10 ** 9
                if t == run_top:
                    continue
                add(start, run_top, x - start, max(1, ground - run_top), color)
                start, run_top = x, t

        hills(ground - 9 * u, 5 * u, 0.0, rgb(0x8d5a98))
        hills(ground - 4 * u, 3 * u, 2.2, rgb(0x62407e))

        grass = [rgb(0x86c85a), rgb(0x7bbf55), rgb(0x74b64e)]
        dirt = [rgb(0x5a3a28), rgb(0x6a4630), rgb(0x7a5238), rgb(0x85583c)]
        for r in range(ground, rows):
            for x in range(cols):
                depth, h = r - ground, noise(x, r, 7)
                if depth == 0:
                    d = abs(x - self.tree_col) / (30.0 * u)
                    if noise(x, r, 9) < 1.0 * (0.20 * max(0, 1.2 - d) + 0.04):
                        color = rgb(0xf7b3cf)
                    else:
                        color = grass[0] if h < 0.33 else grass[1] if h < 0.66 else grass[2]
                elif depth == 1:
                    color = rgb(0x5f9e43) if h < 0.5 else rgb(0x66a847)
                else:
                    color = dirt[0] if h < 0.12 else dirt[1] if h < 0.35 else dirt[2] if h < 0.7 else dirt[3]
                add(x, r, 1, 1, color)

        for x in range(self.tree_x - int(26 * u), self.tree_x + int(26 * u) + 1):
            if 0 <= x < cols and noise(x, 5, 21) < 0.8:
                add(x, ground, 1, 1, lerp(grass[1], (0, 0, 0), 0.22))

        # torii
        pw, gap, ph, tx = max(2, uu * 2), 12 * uu, 14 * uu, int(cols * 0.15)
        ttop = ground - ph
        red, dark = rgb(0xc8423a), rgb(0x2b1d2b)
        add(tx, ttop, pw, ph + 1, red)
        add(tx + gap, ttop, pw, ph + 1, red)
        add(tx, ground - uu, pw, uu + 1, rgb(0x8e2f2a))
        add(tx + gap, ground - uu, pw, uu + 1, rgb(0x8e2f2a))
        add(tx, ttop + 4 * uu, gap + pw, max(1, uu), red)
        add(tx - 2 * uu, ttop, gap + pw + 4 * uu, max(2, uu * 2), dark)
        add(tx - 3 * uu, ttop - uu, uu * 2, uu, dark)
        add(tx + gap + pw + uu, ttop - uu, uu * 2, uu, dark)

        # arbre
        trunk_h = round(rows * 0.30)
        crown = ground - trunk_h

        def lean(k):
            return round(math.sin(k / trunk_h * 2.4) * 3 * u)

        trunk = [rgb(0x3a2230), rgb(0x5e3f4d), rgb(0x4a2e3a), rgb(0x543645)]
        for k in range(trunk_h + 1):
            w = max(2, round(5 * u - 2 * u * k / trunk_h))
            left, row = self.tree_x + lean(k) - w // 2, ground - k
            for i in range(w):
                h = noise(left + i, row, 31)
                add(left + i, row, 1, 1, trunk[0] if i == 0 else trunk[1] if i == w - 1 else trunk[2] if h < 0.5 else trunk[3])

        top_x = self.tree_x + lean(trunk_h)
        blobs = [(top_x, crown - 9 * u, 24 * u, 14 * u), (top_x - 14 * u, crown - 3 * u, 14 * u, 9 * u),
                 (top_x + 15 * u, crown - 4 * u, 14 * u, 9 * u), (top_x, crown - 20 * u, 14 * u, 7 * u)]
        for fraction, direction, length in ((0.45, -1, 15.0), (0.60, 1, 17.0), (0.78, -1, 11.0)):
            k0 = int(fraction * trunk_h)
            x0, y0, ln = self.tree_x + lean(k0), ground - k0, round(length * u)
            for step in range(ln + 1):
                x, y = x0 + direction * step, y0 - int(step * 0.6)
                for dy in range(max(2, round(3 * u - step / 6.0))):
                    add(x, y + dy, 1, 1, trunk[2] if noise(x, y + dy, 41) < 0.5 else trunk[1])
            blobs.append((x0 + direction * ln, y0 - int(ln * 0.6) - 3 * u, 13 * u, 8 * u))

        min_x = max(0, math.floor(min(b[0] - b[2] for b in blobs)))
        max_x = min(cols - 1, math.ceil(max(b[0] + b[2] for b in blobs)))
        min_y = max(0, math.floor(min(b[1] - b[3] for b in blobs)))
        max_y = min(ground - 2, math.ceil(max(b[1] + b[3] for b in blobs)))
        leaf = set()
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                v = min(((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 for cx, cy, rx, ry in blobs)
                if v >= 1.0 - 0.55 * noise(x, y, 3):
                    continue
                if v > 0.35 and noise(x, y, 4) < 0.08:
                    continue
                leaf.add((x, y))

        for (x, y) in leaf:
            above, below, h = (x, y - 1) in leaf, (x, y + 1) in leaf, noise(x, y, 5)
            if not above:
                color = rgb(0xffc9de)
            elif not below:
                color = rgb(0xd9689a) if h < 0.6 else rgb(0xe8809f)
            else:
                color = rgb(0xffd7e6) if h < 0.15 else rgb(0xf7a8c8) if h < 0.55 else rgb(0xee91b6)
            add(x, y, 1, 1, color)
        for (x, y) in leaf:
            if (x, y + 1) not in leaf and noise(x, y, 6) < 0.14:
                add(x, y + 1, 1, 2 if noise(x, y, 8) > 0.5 else 1, rgb(0xf7a8c8))

        for x in range(cols):
            h = noise(x, 77)
            if h < 0.03:
                add(x, ground - 1, 1, 1, rgb(0xff9ec4))
            elif h < 0.18:
                add(x, ground - 1, 1, 1, lerp(grass[1], (0, 0, 0), 0.05 if noise(x, 78) < 0.5 else 0.2))

        self.base = self.img.crop((0, 0, self.W, self.H))


def make_animation(scene, frames, fps, seed=7):
    rnd = random.Random(seed)
    cell, W, H = scene.cell, scene.W, scene.H
    ground_y = scene.ground * cell
    canopy_h = 16 * scene.u * cell

    clouds = [dict(w=rnd.randint(10, 18), rows=rnd.randint(2, 3), x=rnd.random() * W,
                   y=scene.rows * cell * (0.04 + 0.11 * rnd.random()), ph=rnd.random() * math.tau) for _ in range(5)]
    petals = []
    for _ in range(60):
        petals.append(dict(
            x0=scene.tree_x * 1.0 + (rnd.random() * 2 - 1) * 30 * scene.u * cell,
            u0=rnd.random(), loops=rnd.choice([1, 1, 2]),
            drift=rnd.uniform(40, 110) * cell / 14, amp=rnd.uniform(6, 16) * cell / 14,
            n=rnd.choice([1, 2, 3]), ph=rnd.random(),
            size=max(2, round(cell * (0.35 + 0.35 * rnd.random()))),
            color=rgb(rnd.choice([0xffc9de, 0xf7a8c8, 0xee91b6, 0xffe0ee]))))

    out = []
    for f in range(frames):
        t = f / frames                      # 0..1 : une boucle complète
        im = scene.base.copy()
        d = ImageDraw.Draw(im)
        for sx, sy, i in scene.stars:       # étoiles qui scintillent
            if math.sin(math.tau * (t * (1 + i % 2) + noise(i, 3))) > 0.75:
                d.rectangle([sx * cell, sy * cell, (sx + 1) * cell - 1, (sy + 1) * cell - 1], fill=sky(sy / scene.ground))
        for c in clouds:                    # nuages qui flottent doucement
            x = c["x"] + 2 * cell * math.sin(math.tau * t + c["ph"])
            y = c["y"] + 0.5 * cell * math.sin(math.tau * 2 * t + c["ph"])
            w = c["w"] * cell
            d.rectangle([x, y + cell * (c["rows"] - 1), x + w - 1, y + cell * c["rows"] - 1], fill=rgb(0xd9b4d6))
            d.rectangle([x, y, x + w - 1, y + cell * (c["rows"] - 1) - 1], fill=rgb(0xf3d6ea))
            d.rectangle([x + cell * 2, y - cell, x + w - cell * 3 - 1, y - 1], fill=rgb(0xfff0f8))
        for p in petals:                    # pétales : tombent et reviennent sans à-coup
            frac = (p["u0"] + t * p["loops"]) % 1.0
            y = scene.canopy_top + frac * (ground_y - scene.canopy_top)
            x = p["x0"] + p["drift"] * frac + p["amp"] * math.sin(math.tau * (p["n"] * t + p["ph"]))
            d.rectangle([round(x), round(y), round(x) + p["size"] - 1, round(y) + p["size"] - 1], fill=p["color"])
        out.append(im)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--fps", type=int, default=15)
    args = ap.parse_args()
    width, height = (int(v) for v in args.size.lower().split("x"))

    scene = Scene(width, height)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    scene.base.save(OUT_DIR / "felix_menu.png", optimize=True)
    print("image fixe :", OUT_DIR / "felix_menu.png")
    if args.frames <= 1:
        return

    frames = make_animation(scene, args.frames, args.fps)
    palette = frames[0].quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    paletted = [fr.quantize(palette=palette, dither=Image.Dither.NONE) for fr in frames]
    gif = OUT_DIR / "felix_menu.gif"
    paletted[0].save(gif, save_all=True, append_images=paletted[1:], duration=int(1000 / args.fps), loop=0, optimize=False, disposal=1)
    print(f"animation : {gif} ({gif.stat().st_size // 1024} Ko, {args.frames} images)")


if __name__ == "__main__":
    main()

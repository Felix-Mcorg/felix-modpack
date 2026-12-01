#!/usr/bin/env python3
"""
Fabrique le pack de ressources « FelixSakura » : le menu principal de Minecraft (panorama) devient un
bosquet de cerisiers au crépuscule, en blocs, dans la même ambiance que le launcher.

  pip install numpy pillow
  python tools/make_resourcepack.py            ->  game/resourcepacks/FelixSakura.zip
  python tools/make_resourcepack.py --preview  ->  aperçu dans tools/_apercu/ (sans écrire le pack)
  python tools/make_resourcepack.py --size 256 ->  panorama plus léger (512 par défaut)

Ensuite : python tools/generate_manifest.py  (pour que les joueurs reçoivent le pack).
Le launcher l'active une seule fois (options.txt), le joueur peut le désactiver dans Options > Packs de ressources.

Pour Minecraft 1.20.1 (pack_format 15). Le rendu est déterministe : même résultat à chaque exécution.
"""
import argparse
import io
import math
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT_ZIP = ROOT / "game" / "resourcepacks" / "FelixSakura.zip"
PREVIEW = Path(__file__).resolve().parent / "_apercu"

# ------------------------------------------------------------------ le monde en blocs
NX, NY, NZ = 112, 48, 112
OFF = np.array([NX // 2, 0, NZ // 2])
AIR, GRASS, DIRT, LOG, LEAVES, WATER, TORII_RED, TORII_DARK = range(8)


def hash3(a, b, c, seed=0):
    """Bruit déterministe 0..1 (tableaux numpy d'entiers)."""
    h = (a.astype(np.int64) * 374761393 + b.astype(np.int64) * 668265263
         + c.astype(np.int64) * 2147483647 + seed * 144665) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h = h ^ (h >> 16)
    return (h & 0xFFFFFF) / float(0x1000000)


def build_world():
    rng = np.random.default_rng(11)
    blocks = np.zeros((NX, NY, NZ), dtype=np.uint8)
    xs = np.arange(-NX // 2, NX // 2)
    zs = np.arange(-NZ // 2, NZ // 2)
    X, Z = np.meshgrid(xs, zs, indexing="ij")

    H = (5 + 2.2 * np.sin(X * 0.17 + 1.0) * np.cos(Z * 0.13)
         + 1.6 * np.sin(X * 0.07 + Z * 0.09 + 2.0) + 1.2 * np.cos(Z * 0.21 - X * 0.05))
    r = np.sqrt(X ** 2 + Z ** 2)
    w = np.clip((r - 5) / 9, 0, 1)
    H = 5.5 * (1 - w) + H * w
    pond = np.sqrt((X - 15) ** 2 + (Z + 11) ** 2)          # un étang
    H = np.where(pond < 7, 2.0 + np.clip(pond - 4, 0, 3) * 0.7, H)
    H = np.round(H).astype(int)

    for ix in range(NX):
        for iz in range(NZ):
            h = H[ix, iz]
            blocks[ix, 0:max(h - 2, 0), iz] = DIRT
            blocks[ix, max(h - 2, 0):h, iz] = DIRT
            blocks[ix, h, iz] = GRASS
            if h < 3:
                blocks[ix, h + 1:4, iz] = WATER   # niveau de l'eau : y = 3

    def put(x, y, z, bid, only_air=False):
        ix, iy, iz = x + OFF[0], y, z + OFF[2]
        if 0 <= ix < NX and 0 <= iy < NY and 0 <= iz < NZ:
            if not only_air or blocks[ix, iy, iz] == AIR:
                blocks[ix, iy, iz] = bid

    def ground(x, z):
        return int(H[x + OFF[0], z + OFF[2]])

    def blob(cx, cy, cz, rx, ry, rz, seed):
        for dx in range(-int(rx) - 1, int(rx) + 2):
            for dy in range(-int(ry) - 1, int(ry) + 2):
                for dz in range(-int(rz) - 1, int(rz) + 2):
                    d = (dx / rx) ** 2 + (dy / ry) ** 2 + (dz / rz) ** 2
                    n = hash3(np.array(cx + dx), np.array(cy + dy), np.array(cz + dz), seed)
                    if d < 1.0 - 0.45 * n:
                        put(cx + dx, cy + dy, cz + dz, LEAVES, only_air=True)

    def cherry(tx, tz, scale, seed):
        gy = ground(tx, tz)
        if gy < 4:
            return
        h = int(round(rng.integers(5, 8) * scale))
        x = tx
        for k in range(1, h + 1):
            if k == h // 2 and rng.random() < 0.7:
                x += int(rng.choice([-1, 1]))
            put(x, gy + k, tz, LOG)
        top = gy + h
        blob(x, top + 2, tz, 4.8 * scale, 3.0 * scale, 4.8 * scale, seed)
        for _ in range(2):  # deux branches avec leur touffe
            dx, dz = rng.choice([-1, 0, 1]), rng.choice([-1, 0, 1])
            if dx == 0 and dz == 0:
                dx = 1
            bx, bz, by = x, tz, top - 2
            for step in range(1, 4):
                put(bx + dx * step, by + step // 2, bz + dz * step, LOG)
            blob(bx + dx * 4, by + 3, bz + dz * 4, 2.8 * scale, 2.0 * scale, 2.8 * scale, seed + 5)

    # arbre principal près de la caméra + bosquet autour
    cherry(9, 12, 1.25, 1)
    cherry(-12, 9, 1.1, 2)
    placed = [(9, 12), (-12, 9)]
    attempts = 0
    while len(placed) < 22 and attempts < 400:
        attempts += 1
        ang = rng.random() * math.tau
        dist = 14 + rng.random() * 34
        tx, tz = int(math.cos(ang) * dist), int(math.sin(ang) * dist)
        if abs(tx) > NX // 2 - 8 or abs(tz) > NZ // 2 - 8:
            continue
        if any((tx - px) ** 2 + (tz - pz) ** 2 < 49 for px, pz in placed):
            continue
        if (tx - 15) ** 2 + (tz + 11) ** 2 < 100:
            continue
        placed.append((tx, tz))
        cherry(tx, tz, 0.9 + rng.random() * 0.45, 10 + len(placed))

    # torii rouge en vue
    tx, tz = -20, -14
    gy = ground(tx, tz)
    for k in range(1, 8):
        put(tx, gy + k, tz, TORII_RED)
        put(tx + 6, gy + k, tz, TORII_RED)
    for x in range(tx, tx + 7):
        put(x, gy + 6, tz, TORII_RED)
    for x in range(tx - 2, tx + 9):
        put(x, gy + 8, tz, TORII_DARK)
    for x in range(tx - 1, tx + 8):
        put(x, gy + 7, tz, TORII_DARK)

    return blocks, int(H[OFF[0], OFF[2]])


# ------------------------------------------------------------------ textures (8 x 8 px par face)
def rgb(h):
    return np.array([(h >> 16) & 255, (h >> 8) & 255, h & 255], dtype=np.float32) / 255.0


PAL = {
    "grass_top": [rgb(0x86c85a), rgb(0x7bbf55), rgb(0x74b64e), rgb(0xf7b3cf)],
    "dirt": [rgb(0x5a3a28), rgb(0x6a4630), rgb(0x7a5238), rgb(0x85583c)],
    "log_side": [rgb(0x3a2230), rgb(0x4a2e3a), rgb(0x543645), rgb(0x5e3f4d)],
    "log_top": [rgb(0xc99aa6), rgb(0xe3b9c3), rgb(0xa97d89)],
    "leaves": [rgb(0xffc9de), rgb(0xf7a8c8), rgb(0xee91b6), rgb(0xd9689a)],
    "water": [rgb(0x4c78bc), rgb(0x5a86c8), rgb(0x8fb4e8)],
    "red": [rgb(0xc8423a), rgb(0xb83a33), rgb(0x8e2f2a)],
    "dark": [rgb(0x2b1d2b), rgb(0x362536)],
}
MEAN = {GRASS: rgb(0x7bbf55), DIRT: rgb(0x6e4a34), LOG: rgb(0x4f3340), LEAVES: rgb(0xf0a0c0),
        WATER: rgb(0x5a86c8), TORII_RED: rgb(0xc8423a), TORII_DARK: rgb(0x2b1d2b)}


def pick(table, n):
    """Choisit une couleur de la table selon le bruit n (0..1)."""
    k = len(table)
    idx = np.minimum((n * k).astype(int), k - 1)
    return np.stack(table)[idx]


def texture(bid, axis, sgn, u, v, bx, by, bz):
    """Couleur (N,3) et opacité (N,) pour des impacts sur une face d'un bloc."""
    n = len(bid)
    px = np.minimum((u * 8).astype(int), 7)
    py = np.minimum((v * 8).astype(int), 7)
    nz = hash3(px, py, np.full(n, axis * 3 + (sgn > 0)), 5)
    col = np.zeros((n, 3), dtype=np.float32)
    opaque = np.ones(n, dtype=bool)
    top = (axis == 1) & (sgn < 0)          # on entre par le dessus : normale vers le haut
    bottom = (axis == 1) & (sgn > 0)

    m = bid == GRASS
    if m.any():
        side = m & ~top & ~bottom
        c = pick(PAL["grass_top"][:3], nz)
        # pétales tombés sur l'herbe
        petal = hash3(bx, bz, np.zeros(n, dtype=int), 9) < 0.22
        c = np.where((m & top & petal & (nz > 0.45))[:, None], PAL["grass_top"][3], c)
        d = pick(PAL["dirt"], nz)
        c = np.where((side & (py >= 2))[:, None], d, c)
        c = np.where((bottom & m)[:, None], d, c)
        col[m] = c[m]

    m = bid == DIRT
    if m.any():
        col[m] = pick(PAL["dirt"], nz)[m]

    m = bid == LOG
    if m.any():
        side = pick(PAL["log_side"], hash3(px, np.zeros(n, dtype=int), np.full(n, 3), 2))
        ring = np.maximum(np.abs(px - 3.5), np.abs(py - 3.5))
        endc = np.where((ring < 1.6)[:, None], PAL["log_top"][1], np.where((ring < 3)[:, None], PAL["log_top"][2], PAL["log_top"][0]))
        c = np.where((top | bottom)[:, None], endc, side)
        col[m] = c[m]

    m = bid == LEAVES
    if m.any():
        c = pick(PAL["leaves"], nz)
        c = np.where((top & (nz > 0.6))[:, None], PAL["leaves"][0], c)
        c = np.where((bottom)[:, None], PAL["leaves"][3], c)
        col[m] = c[m]
        opaque[m] = hash3(px, py, np.full(n, 77), 3)[m] > 0.17     # trous dans les feuilles

    m = bid == WATER
    if m.any():
        c = pick(PAL["water"][:2], nz)
        c = np.where((nz > 0.93)[:, None], PAL["water"][2], c)
        col[m] = c[m]

    m = bid == TORII_RED
    if m.any():
        col[m] = pick(PAL["red"], nz)[m]
    m = bid == TORII_DARK
    if m.any():
        col[m] = pick(PAL["dark"], nz)[m]
    return col, opaque


def mean_color(bid):
    out = np.zeros((len(bid), 3), dtype=np.float32)
    for k, c in MEAN.items():
        out[bid == k] = c
    return out


# ------------------------------------------------------------------ ciel
SUN_DIR = np.array([0.75, 0.16, -0.64], dtype=np.float32)
SUN_DIR /= np.linalg.norm(SUN_DIR)
SKY = [(0.0, rgb(0xffc3a0)), (0.12, rgb(0xe9809f)), (0.30, rgb(0xa8588a)), (0.60, rgb(0x5b3a78)), (1.0, rgb(0x1d1840))]


def sky_color(d):
    e = np.clip(d[:, 1], 0, 1)
    col = np.zeros((len(d), 3), dtype=np.float32)
    for (t0, c0), (t1, c1) in zip(SKY[:-1], SKY[1:]):
        m = (e >= t0) & (e <= t1)
        f = ((e - t0) / (t1 - t0))[:, None]
        col = np.where(m[:, None], c0 * (1 - f) + c1 * f, col)

    # soleil carré et son halo
    s = SUN_DIR
    right = np.cross([0, 1, 0], s)
    right /= np.linalg.norm(right)
    up2 = np.cross(s, right)
    ds = d @ s
    with np.errstate(divide="ignore", invalid="ignore"):
        a = (d @ right) / ds
        b = (d @ up2) / ds
    q = np.maximum(np.abs(a), np.abs(b))
    front = ds > 0
    glow = np.where(front, 0.5 / (1 + (q / 0.12) ** 2), 0.0)[:, None]
    col = col + glow * rgb(0xff9fa8) * 0.55
    col = np.where((front & (q < 0.10))[:, None], rgb(0xf08aa6), col)
    col = np.where((front & (q < 0.07))[:, None], rgb(0xffb89a), col)
    col = np.where((front & (q < 0.045))[:, None], rgb(0xffe6cf), col)

    # étoiles
    q3 = np.floor(d * 70).astype(int)
    st = hash3(q3[:, 0], q3[:, 1], q3[:, 2], 3) > 0.9965
    col = np.where((st & (d[:, 1] > 0.3))[:, None], np.maximum(col, rgb(0xe9defa)), col)
    return np.clip(col, 0, 1)


def clouds(o, d, col):
    """Nuages en blocs, comme ceux du jeu, à y = 36."""
    dy = d[:, 1]
    ok = dy > 0.03
    t = np.where(ok, (36.0 - o[1]) / np.where(ok, dy, 1), 1e9)
    px = o[0] + d[:, 0] * t
    pz = o[2] + d[:, 2] * t
    cx, cz = np.floor(px / 9).astype(int), np.floor(pz / 9).astype(int)
    blob = (hash3(cx, cz, np.zeros_like(cx), 21) > 0.80) & (hash3(cx // 3, cz // 3, np.zeros_like(cx), 22) > 0.35)
    near = t < 520
    m = ok & blob & near
    fade = np.clip(1 - t / 520, 0, 1)[:, None]
    cloud = rgb(0xf6c9dd)
    return np.where(m[:, None], col * (1 - 0.7 * fade) + cloud * 0.7 * fade, col)


# ------------------------------------------------------------------ rayons (DDA dans la grille de blocs)
def render(blocks, eye, forward, up, size):
    f = np.array(forward, dtype=np.float32)
    u = np.array(up, dtype=np.float32)
    r = np.cross(f, u)
    ii, jj = np.meshgrid(np.arange(size), np.arange(size))
    x = (2 * (ii.ravel() + 0.5) / size - 1).astype(np.float32)
    y = (1 - 2 * (jj.ravel() + 0.5) / size).astype(np.float32)
    d = f[None, :] + x[:, None] * r[None, :] + y[:, None] * u[None, :]
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    n = len(d)

    o = np.array(eye, dtype=np.float64)
    out = sky_color(d)
    out = clouds(o, d, out)

    ids = np.arange(n)
    dd = d.astype(np.float64)
    pos = np.tile(np.floor(o).astype(np.int64), (n, 1))
    step = np.where(dd > 0, 1, -1)
    safe = np.where(np.abs(dd) < 1e-9, 1e-9, dd)
    tdelta = np.abs(1.0 / safe)
    bound = np.where(dd > 0, pos + 1 - o, o - pos)
    tmax = bound * tdelta

    horizon_fog = None
    for _ in range(260):
        if len(ids) == 0:
            break
        axis = np.argmin(tmax, axis=1)
        rows = np.arange(len(ids))
        t = tmax[rows, axis]
        pos[rows, axis] += step[rows, axis]
        tmax[rows, axis] += tdelta[rows, axis]

        idx = pos + OFF
        inb = (idx[:, 0] >= 0) & (idx[:, 0] < NX) & (idx[:, 1] >= 0) & (idx[:, 1] < NY) & (idx[:, 2] >= 0) & (idx[:, 2] < NZ)
        b = np.zeros(len(ids), dtype=np.int64)
        b[inb] = blocks[idx[inb, 0], idx[inb, 1], idx[inb, 2]]

        hit = b > 0
        keep = inb.copy()
        if hit.any():
            h = np.where(hit)[0]
            ax = axis[h]
            sg = step[h, ax]
            p = o[None, :] + dd[h] * t[h][:, None]
            bx, by, bz = pos[h, 0], pos[h, 1], pos[h, 2]
            frac = p - np.floor(p)
            uu = np.where(ax == 0, frac[:, 2], np.where(ax == 1, frac[:, 0], frac[:, 0]))
            vv = np.where(ax == 1, frac[:, 2], 1 - frac[:, 1])
            col, opaque = texture(b[h], ax, sg, uu, vv, bx, by, bz)

            # loin : on s'éloigne du détail pour éviter le scintillement
            detail = np.clip(1 - t[h] / 34.0, 0, 1)[:, None]
            mean = mean_color(b[h])
            col = mean + (col - mean) * detail

            shade = np.where(ax == 1, np.where(sg < 0, 1.0, 0.5), np.where(ax == 0, 0.84, 0.72))[:, None]
            col = col * shade * np.array([1.0, 0.94, 0.93], dtype=np.float32) + np.array([0.02, 0.0, 0.035], dtype=np.float32)

            water = (b[h] == WATER)[:, None]
            skyc = sky_color(np.stack([dd[h, 0], np.abs(dd[h, 1]), dd[h, 2]], axis=1).astype(np.float32))
            col = np.where(water, col * 0.6 + skyc * 0.4, col)

            fog = np.clip((t[h] - 20) / 75.0, 0, 1)[:, None] ** 1.2 * 0.92
            skyd = sky_color(d[ids[h]])
            col = col * (1 - fog) + skyd * fog

            final = opaque
            out[ids[h[final]]] = np.clip(col[final], 0, 1)
            keep[h[final]] = False

        pos, step, tdelta, tmax, ids, dd = pos[keep], step[keep], tdelta[keep], tmax[keep], ids[keep], dd[keep]
    return out.reshape(size, size, 3)


FACES = [  # ordre des captures de panorama de Minecraft : devant, droite, derrière, gauche, haut, bas
    ((1, 0, 0), (0, 1, 0)),
    ((0, 0, 1), (0, 1, 0)),
    ((-1, 0, 0), (0, 1, 0)),
    ((0, 0, -1), (0, 1, 0)),
    ((0, 1, 0), (-1, 0, 0)),
    ((0, -1, 0), (1, 0, 0)),
]


def to_image(arr):
    return Image.fromarray((np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")


# ------------------------------------------------------------------ autres textures du pack
def options_tile():
    """Fond des écrans d'options : une tuile de bois de cerisier sombre."""
    img = Image.new("RGB", (16, 16))
    cols = [(0x2a, 0x1c, 0x2c), (0x31, 0x22, 0x33), (0x38, 0x28, 0x3a), (0x26, 0x19, 0x28)]
    for y in range(16):
        for x in range(16):
            n = hash3(np.array(x), np.array(y), np.array(0), 4)
            img.putpixel((x, y), cols[min(int(n * 4), 3)])
    return img


def pack_icon():
    """Icône du pack : le logo Felix Launcher (tools/logo.png), sinon un simple dégradé."""
    logo = Path(__file__).resolve().parent / "logo.png"
    if logo.exists():
        return Image.open(logo).convert("RGBA").resize((128, 128), Image.NEAREST)
    return Image.new("RGB", (128, 128), (0xd9, 0x70, 0x9a))


SPLASHES = [
    "Sous les cerisiers !",
    "Bienvenue sur Felix Factory !",
    "Les pétales tombent...",
    "Un cerisier vaut mille blocs !",
    "Pense à la mémoire allouée !",
    "Ça sent les fleurs de cerisier.",
    "Fabriqué avec amour au Japon... en blocs !",
    "Hanami !",
    "Construis, automatise, recommence.",
    "Encore un tour de machine ?",
    "Pas de Creeper dans le jardin zen.",
    "Le torii est par là.",
    "Vive le printemps !",
    "Felix te souhaite une bonne partie.",
    "Attention aux pétales !",
    "Fait avec des blocs et du thé vert.",
]


def png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=512, help="taille d'une face du panorama (512 par défaut)")
    ap.add_argument("--preview", action="store_true", help="écrit seulement un aperçu dans tools/_apercu")
    args = ap.parse_args()

    blocks, ground_h = build_world()
    eye = (0.5, ground_h + 1 + 1.62, 0.5)
    faces = []
    for k, (fwd, up) in enumerate(FACES):
        print(f"rendu de la face {k + 1}/6...", flush=True)
        faces.append(to_image(render(blocks, eye, fwd, up, args.size)))

    if args.preview:
        PREVIEW.mkdir(exist_ok=True)
        strip = Image.new("RGB", (args.size * 4, args.size))
        for k in range(4):
            strip.paste(faces[k], (k * args.size, 0))
        strip.save(PREVIEW / "panorama_horizontal.png")
        for k, face in enumerate(faces):
            face.save(PREVIEW / f"panorama_{k}.png")
        print("aperçu écrit dans", PREVIEW)
        return

    OUT_ZIP.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("pack.mcmeta", '{\n  "pack": {\n    "pack_format": 15,\n    "description": "§dFelix Sakura§r - le menu sous les cerisiers"\n  }\n}\n')
        z.writestr("pack.png", png_bytes(pack_icon()))
        for k, face in enumerate(faces):
            z.writestr(f"assets/minecraft/textures/gui/title/background/panorama_{k}.png", png_bytes(face))
        z.writestr("assets/minecraft/textures/gui/options_background.png", png_bytes(options_tile()))
        z.writestr("assets/minecraft/texts/splashes.txt", "\n".join(SPLASHES) + "\n")
    print("pack écrit :", OUT_ZIP, f"({OUT_ZIP.stat().st_size // 1024} Ko)")


if __name__ == "__main__":
    sys.exit(main())

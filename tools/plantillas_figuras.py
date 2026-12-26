"""Las fotos de ejemplo de las plantillas de GRAPHICS: figuras y paisajes sintéticos (D-434). Nadie real: el cuerpo es el común de
`body3d`, con equipación lisa inventada, pintado aquí con luces de estudio.

    python tools/plantillas_figuras.py [cual]          # por defecto, assets/graphics/plantillas_muestra/ejemplos
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "graphics", "plantillas_muestra", "ejemplos")

KICK = {"leg_forward.R": 74, "knee.R": 16, "ankle.R": -40, "leg_forward.L": -12, "knee.L": 20, "leg_out.L": 6, "ankle.L": 4,
        "bend": -10, "turn": 24, "side": -10, "arm_out.L": 78, "arm_forward.L": 40, "elbow.L": 34, "arm_out.R": 62, "arm_forward.R": -36,
        "elbow.R": 42, "nod": 22, "look": -8, "fingers.": 34}
THROW = {"arm_out.R": 118, "arm_forward.R": -8, "arm_turn.R": -40, "elbow.R": 72, "arm_out.L": 62, "arm_forward.L": 62, "elbow.L": 46,
         "bend": -6, "turn": -26, "side": 12, "leg_forward.R": 48, "knee.R": 92, "leg_out.R": 10, "ankle.R": -30, "leg_forward.L": -16,
         "knee.L": 34, "ankle.L": -38, "nod": 6, "look": 22, "fingers.L": 30, "fingers.R": 22}

CUT = {"celebra.png": .53, "jugadora.png": .57}
RUN = {"leg_forward.R": 82, "knee.R": 96, "ankle.R": -6, "leg_forward.L": -24, "knee.L": 12, "ankle.L": -32, "bend": 12, "turn": 12,
       "arm_out.L": 14, "arm_forward.L": 58, "elbow.L": 88, "arm_out.R": 16, "arm_forward.R": -44, "elbow.R": 84, "nod": -6, "fingers.": 52}
CHEER = {"arm_out.L": 146, "elbow.L": 16, "arm_out.R": 140, "elbow.R": 28, "bend": -12, "nod": -18, "leg_out.L": 14, "leg_out.R": 14,
         "knee.L": 10, "knee.R": 6, "fingers.": 88}
SHOT = {"arm_out.R": 20, "arm_forward.R": 148, "elbow.R": 34, "arm_out.L": 26, "arm_forward.L": 118, "elbow.L": 62, "bend": -5, "nod": -20,
        "leg_forward.R": 10, "knee.R": 24, "ankle.R": -40, "leg_forward.L": -4, "knee.L": 34, "ankle.L": -40, "fingers.": 14}
PROUD = {"arm_out.L": 46, "arm_forward.L": -14, "arm_turn.L": 42, "elbow.L": 92, "arm_out.R": 12, "elbow.R": 10, "leg_out.L": 9, "leg_out.R": 7,
         "turn": 8, "look": -10, "fingers.": 40}


def _noise(p, f, seed):
    r = np.random.default_rng(seed)
    out = np.zeros(len(p))
    for _ in range(7):
        k = r.normal(size=3)
        out += np.sin(p @ (k / np.linalg.norm(k)) * f * r.uniform(.6, 1.5) + r.uniform(0, 6.28))
    return out / 7


def figure(sex: str, preset: str, pose: dict, yaw: float, pitch: float, side: int, colors: dict, ball: str = "", cam: float = 5200.0, suit: bool = False):
    """RGBA uint8 de la figura vestida: `colors` = {skin, shirt, shorts, socks, boots, hair}. La cámara, a la altura de la cadera."""
    from body3d import bodies as B
    from body3d import figure as F
    from body3d import pose as P
    from body3d import wear as W
    f = F.figure(B.start(sex, preset))
    k, v0, v = W._kit(f.base, f.spec["sex"]), f.base.v, P.move(f, pose)
    limbs = F.limb(f.base)[:, None].astype(float)

    def at(b, end="head"):
        return float(v0[f.base.bones[b][end]].mean(axis=0)[1])
    hip, knee, ankle, neck, waist = at("upperleg01.L"), at("lowerleg01.L"), at("foot.L"), at("neck01"), at("upperleg01.L") + 95
    sh, el = (v0[f.base.bones[b]["head"]].mean(axis=0) for b in ("upperarm01.L", "lowerarm01.L"))
    d = (el - sh) / np.linalg.norm(el - sh)
    twice = {id(x): W._Fine(x.quads, int(x.quads.max()) + 1) for x in (k.fs, k.fc)}
    meshes = []                                                                              # (puntos, caras, color, brillo)

    def add(mesh, pts, zone, push, color, gloss, melt=0):
        """La parte de una malla con `zone` > 0, separada de la piel `push` mm."""
        fine = twice[id(mesh)]
        x = mesh.smooth(pts)
        z1 = zone
        for _ in range(melt):                                                                # la bota no marca los dedos
            c = np.maximum(np.bincount(mesh.quads.reshape(-1), minlength=len(x)), 1)[:, None]
            ctr = np.repeat(x[mesh.quads].mean(axis=1), 4, axis=0)
            m = np.stack([np.bincount(mesh.quads.reshape(-1), ctr[:, j], len(x)) for j in range(3)], 1) / c
            x = np.where((z1 > .1)[:, None], m, x)
        x, zone, push = fine.smooth(x), fine.smooth(zone[:, None])[:, 0], fine.smooth(push[:, None])[:, 0]
        mesh = fine
        t = F.tris(mesh.quads)
        nn = W.normals(x, t)
        x = x + nn * push[:, None]
        nn = W.normals(x, t)
        t, pt, at_ = W._cut(t[(zone[t] > 0).any(axis=1)], zone)                              # el borde de la tela, limpio
        x, nn = (g[pt[:, 0]] * (1 - at_)[:, None] + g[pt[:, 1]] * at_[:, None] for g in (x, nn))
        meshes.append((x, nn, t, np.tile(_rgb(color), (len(x), 1)), gloss))
        return x

    def zones(mesh):
        r = mesh.flat(v0)
        arm = mesh.flat(limbs)[:, 0] > .5
        along = ((np.stack([np.abs(r[:, 0]), r[:, 1], r[:, 2]], 1) - sh) @ d) / np.linalg.norm(el - sh)
        return r, arm, along
    r, arm, along = zones(k.fs)
    y = r[:, 1]
    top, head = float(y.max()), at("head")
    boots = np.where(arm, -1, (ankle + 28 - y) / 40)
    add(k.fs, v, np.where(boots > .3, -1.0, 1.0), np.zeros(len(y)), colors["skin"], .16)
    used = np.bincount(k.fs.quads.reshape(-1), minlength=len(y)) > 0
    feet = [_wider(k.fs.smooth(v)[(boots > .15) & used & (lado * r[:, 0] > 0)]) for lado in (1, -1)]
    back = np.clip((64 - r[:, 2]) / 128, 0, 1)
    line = (top - 58) * (1 - back) + (head + 34) * back                                      # del nacimiento en la frente a la nuca
    hair = np.where(arm | (y < head), -1, (y - line - 26 * np.sin(np.clip(back * 2 - .35, 0, 1) * np.pi)) / 14)
    add(k.fs, v, hair, 4 + 12 * np.clip(hair, 0, 1), colors["hair"], .16)
    r, arm, along = zones(k.fc)
    y, p0, cloth = r[:, 1], k.fc.smooth(v), W._tense(v, k)
    below = np.clip((hip - y) / (hip - knee), 0, 1)
    shorts = np.where(arm, -1, np.minimum((waist - y) / 60, (y - (hip - .74 * (hip - knee))) / 60))
    if suit:                                                                                # traje: pantalón y manga largos
        shorts, below = np.where(arm, -1, np.minimum((waist - y) / 60, (y - ankle - 6) / 60)), np.clip((hip - y) / (hip - ankle), 0, 1) * .9
    add(k.fc, cloth, shorts, 9 + 34 * below + (4 + 12 * below) * _noise(p0, .035, 5), colors["shorts"], .05)
    socks = np.where(arm, -1, np.minimum((knee - 62 - y) / 60, (y - ankle + 12) / 40))
    add(k.fc, v, socks, np.full(len(y), 5.0), colors["socks"], .05)
    low = np.clip((hip + 260 - y) / 300, 0, 1)
    shirt = np.where(arm, 1 - along / (1.86 if suit else .74), np.minimum((y - hip + 30) / 60, (neck + 6 - y) / 40))
    sleeve = np.where(arm, np.clip(along / .74, 0, 1), 0) * (.3 if suit else 1)
    add(k.fc, cloth, shirt, 11 + 16 * low + 16 * sleeve + (5 + 9 * low) * _noise(p0, .026, 3) + 4 * _noise(p0, .07, 4), colors["shirt"], .05)
    hand = v[f.base.bones["finger3-1.R"]["head"]].mean(axis=0)
    foot = v[f.base.bones["foot.R"]["tail"]].mean(axis=0)
    if ball:
        c = hand + np.array([0, 70, 20]) if ball in ("hand", "basket") else foot + np.array([-40, 150, 250])
        bp, bq, bc = _ball(c, {"hand": 92, "basket": 124}.get(ball, 112), ball == "foot")
        meshes.append((bp, (bp - c) / np.linalg.norm(bp - c, axis=1, keepdims=True), bq, bc, .08))
    s, n = np.concatenate([m[0] for m in meshes]), np.concatenate([m[1] for m in meshes])
    base = np.concatenate([m[3] for m in meshes])
    gl = np.concatenate([np.full(len(m[0]), m[4]) for m in meshes])
    n0 = np.cumsum([0] + [len(m[0]) for m in meshes])
    faces = np.concatenate([m[2] + n0[i] for i, m in enumerate(meshes)])
    a, b = np.radians(yaw), np.radians(pitch)
    ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    m = rx @ ry
    c0 = np.array([0, 900.0, 0])
    p, nn = (s - c0) @ m.T, n @ m.T
    z = cam - p[:, 2]
    uv = np.stack([p[:, 0], -p[:, 1]], 1) / z[:, None]
    shoe = np.concatenate([(g - c0) @ m.T for g in feet])
    uv0 = np.concatenate([uv, np.stack([shoe[:, 0], -shoe[:, 1]], 1) / (cam - shoe[:, 2])[:, None]])
    lo, hi = uv0.min(0), uv0.max(0)
    ss = 2
    k = side * ss / (hi - lo).max()
    uv = (uv - lo) * k + 8
    w, h = np.ceil((hi - lo) * k + 16).astype(int)
    # luces: principal lateral dura, relleno frío y dos contras
    view = np.array([0, 0, 1.0])
    lights = ((np.array([-.62, .55, .56]), 1.0, 1.0), (np.array([.8, .1, .35]), .22, 1.0))
    lum = np.full(len(s), .10)
    for d, g, _ in lights:
        d = d / np.linalg.norm(d)
        lum += g * np.clip(nn @ d, 0, 1)
    fres = np.clip(1 - np.abs(nn @ view), 0, 1) ** 2.6
    rim = fres * (np.clip(nn[:, 0], 0, 1) * 1.0 + np.clip(-nn[:, 0], 0, 1) * .35 + .10)
    half = np.array([-.62, .55, 1.56])
    half /= np.linalg.norm(half)
    spec = np.clip(nn @ half, 0, 1) ** 26 * gl
    ao = np.clip((s[:, 1] - s[:, 1].min()) / 500, .55, 1)
    col = base * (lum * ao)[:, None] + (rim * .55 + spec)[:, None]
    away = np.clip(nn[:, 2] * 4 + .8, .12, 1)[:, None]                                       # el revés de la tela, en sombra
    col = np.where((gl == .05)[:, None], col * away, col)
    # de atrás adelante
    ctr = z[faces].mean(axis=1)
    fn = nn[faces].mean(axis=1)
    keep = np.einsum("ij,ij->i", fn, np.concatenate([-p[faces].mean(axis=1)[:, :2], z[faces].mean(axis=1)[:, None]], 1)) > -200
    order = np.argsort(-ctr)
    img = np.zeros((h, w, 4), np.float32)
    pts = np.round(uv * 16).astype(np.int32)
    fc = np.concatenate([np.clip(col, 0, 4), np.ones((len(col), 1))], 1)
    soles = [((cam - ((g - c0) @ m.T)[:, 2]).mean() - 70, (g - c0) @ m.T) for g in feet]
    soles = sorted(((zz, (np.stack([g[:, 0], -g[:, 1]], 1) / (cam - g[:, 2])[:, None] - lo) * k + 8) for zz, g in soles), key=lambda c: -c[0])
    for i in order:
        while soles and ctr[i] < soles[0][0]:                                                # la bota: el contorno del pie, sin dedos
            hull = cv2.convexHull(soles.pop(0)[1].astype(np.float32))
            cv2.fillPoly(img, [np.round(hull * 16).astype(np.int32)], [*(_rgb(colors["boots"]) * .8), 1.0], cv2.LINE_8, 4)
        if not keep[i]:
            continue
        cv2.fillConvexPoly(img, pts[faces[i]], fc[faces[i]].mean(0).tolist(), cv2.LINE_8, 4)
    rgb, al = img[..., :3], img[..., 3]
    soft = cv2.GaussianBlur(rgb * al[..., None], (0, 0), 1.6) / np.maximum(cv2.GaussianBlur(al, (0, 0), 1.6), 1e-3)[..., None]
    rgb = np.where(al[..., None] > 0, soft, 0)
    out = np.concatenate([rgb, al[..., None]], -1)
    out = cv2.resize(out, (w // ss, h // ss), interpolation=cv2.INTER_AREA)
    a = out[..., 3:]
    c = np.clip(out[..., :3] / np.maximum(a, 1e-3), 0, 4)
    c = c / (1 + .28 * c) * 1.12
    c = np.clip(c, 0, 1) ** (1 / 2.2)
    return (np.concatenate([c, a], -1) * 255 + .5).astype(np.uint8)


def _wider(g):
    c = g.mean(axis=0)
    return c + (g - c) * 1.05


def _rgb(h):
    c = np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return c ** 2.2


def _ball(c, r, panels=True):
    a, b = np.meshgrid(np.linspace(0, 2 * np.pi, 193)[:-1], np.linspace(0, np.pi, 97))
    d = np.stack([np.sin(b) * np.cos(a), np.cos(b), np.sin(b) * np.sin(a)], -1).reshape(-1, 3)
    g = (1 + 5 ** .5) / 2
    ico = np.array([[0, 1, g], [0, -1, g], [0, 1, -g], [0, -1, -g], [1, g, 0], [-1, g, 0], [1, -g, 0], [-1, -g, 0], [g, 0, 1], [-g, 0, 1],
                    [g, 0, -1], [-g, 0, -1]]) / np.hypot(1, g)
    dark = (d @ ico.T).max(axis=1) > .925
    if not panels:                                                                           # balonmano: liso con una costura
        dark = np.abs(d @ np.array([.5, .3, .81]) - .1) < .018
    i = np.arange(192)
    q = np.concatenate([np.stack([j * 192 + i, j * 192 + (i + 1) % 192, (j + 1) * 192 + (i + 1) % 192, (j + 1) * 192 + i], 1) for j in range(96)])
    return c + d * r, np.concatenate([q[:, [0, 2, 1]], q[:, [0, 3, 2]]]), np.where(dark[:, None], .02, .82) * np.ones(3)


def grey(rgba, contrast=1.25, grain=.035, seed=1):
    """En blanco y negro con contraste y grano."""
    a = rgba[..., :3].astype(np.float32) / 255 @ np.array([.3, .59, .11], np.float32)
    a = np.clip((a - .42) * contrast + .47, 0, 1)
    g = cv2.GaussianBlur(np.random.default_rng(seed).normal(size=a.shape).astype(np.float32), (0, 0), .8) * grain * 1.8
    a = np.clip(a + g, 0, 1)
    return np.dstack([np.repeat((a * 255).astype(np.uint8)[..., None], 3, 2), rgba[..., 3]])


def print_two(rgba, ink, paper, tint, pitch=11.0):
    """Serigrafía a dos tintas: trama de puntos `ink` sobre papel; lo de color vivo, sobre `tint`."""
    c = rgba[..., :3].astype(np.float32) / 255
    lum = c @ np.array([.3, .59, .11], np.float32)
    vivid = cv2.GaussianBlur(((c.max(-1) - c.min(-1) > .30) & (c[..., 1] >= c[..., 0] * .96)).astype(np.float32), (0, 0), 1.2)[..., None]
    lum = np.where(vivid[..., 0] > .5, np.clip((lum - .30) / .52, 0, 1), np.clip((lum - .10) / .72, 0, 1))
    k = 3
    h, w = lum.shape
    big = cv2.resize(lum, (w * k, h * k), interpolation=cv2.INTER_LINEAR)
    yy, xx = np.mgrid[0:h * k, 0:w * k].astype(np.float32)
    u, v = (xx + yy) * .7071 / k, (xx - yy) * .7071 / k
    cell = (np.cos(u * 6.2832 / pitch) + np.cos(v * 6.2832 / pitch)) / 4 + .5
    dots = np.clip((cell * .92 + .02 - big ** .8) * 14 + .5, 0, 1)
    dots = cv2.resize(dots, (w, h), interpolation=cv2.INTER_AREA)[..., None]
    base = vivid * _hex(tint) + (1 - vivid) * _hex(paper)
    out = base * (1 - dots) + _hex(ink) * dots
    return np.dstack([(out * 255 + .5).astype(np.uint8), rgba[..., 3]])


def _shirt(c):
    """Lo de color vivo (la ropa verde de partida), como máscara blanda."""
    return cv2.GaussianBlur(((c.max(-1) - c.min(-1) > .30) & (c[..., 1] >= c[..., 0] * .96)).astype(np.float32), (0, 0), 1.2)[..., None]


def poster(rgba, tones, cloth, blur=5):
    """Cartel de tintas planas: la luz en escalones. `tones` = de oscuro a claro; `cloth` = [sombra, medio, luz] de la camiseta."""
    c = rgba[..., :3].astype(np.float32) / 255
    lum = cv2.GaussianBlur(cv2.bilateralFilter(c @ np.array([.3, .59, .11], np.float32), 9, .12, blur * 2), (0, 0), blur * .6)
    v = _shirt(c)

    def steps(x, cols, lo, hi):
        q = np.clip((x - lo) / (hi - lo), 0, .9999) * len(cols)
        out = np.repeat(_hex(cols[0])[None, None], x.shape[0], 0).repeat(x.shape[1], 1)
        for i, k in enumerate(cols[1:], 1):
            a = np.clip((q - i) * 26 + .5, 0, 1)[..., None]
            out = out * (1 - a) + _hex(k) * a
        return out
    out = steps(lum, tones, .12, .74) * (1 - v) + steps(lum, cloth, .42, .86) * v
    return np.dstack([(np.clip(out, 0, 1) * 255 + .5).astype(np.uint8), rgba[..., 3]])


def engrave(rgba, ink, paper, tint, pitch=9.0):
    """Grabado: líneas que engordan con la sombra."""
    c = rgba[..., :3].astype(np.float32) / 255
    lum, v = c @ np.array([.3, .59, .11], np.float32), _shirt(c)
    lum = np.where(v[..., 0] > .5, np.clip((lum - .30) / .50, 0, 1), np.clip((lum - .08) / .72, 0, 1))
    yy, xx = np.mgrid[0:lum.shape[0], 0:lum.shape[1]].astype(np.float32)
    wave = np.abs(((yy + 5 * np.sin(xx / 60) + xx * .22) / pitch) % 1 - .5) * 2
    a = np.clip((1 - cv2.GaussianBlur(lum, (0, 0), 1.5) ** .8 * 1.02 - wave) * pitch / 2 + .5, 0, 1)[..., None]
    out = (v * _hex(tint) + (1 - v) * _hex(paper)) * (1 - a) + _hex(ink) * a
    return np.dstack([(out * 255 + .5).astype(np.uint8), rgba[..., 3]])


def round_crest():
    """Otro escudo inventado: redondo, con un puente de tres ojos y las iniciales."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", (2400, 2400))
    d = ImageDraw.Draw(im)
    for r, c in ((1080, "#FFFFFF"), (1020, "#0B4F8A"), (900, "#FFFFFF"), (850, "#0B4F8A")):
        d.ellipse((1200 - r, 1200 - r, 1200 + r, 1200 + r), fill=c)
    d.rectangle((520, 1330, 1880, 1640), fill="#FFD447")
    for x in (700, 1200, 1700):
        d.pieslice((x - 170, 1420, x + 170, 1860), 180, 360, fill="#0B4F8A")
    d.text((1200, 900), "RP", font=ImageFont.truetype(_font("archivo-black"), 620), fill="#FFFFFF", anchor="mm")
    return im.resize((600, 600), Image.LANCZOS)


def crest():
    """Escudo inventado: banda de río y las iniciales."""
    from PIL import Image, ImageDraw, ImageFont
    k, im = 4, Image.new("RGBA", (2400, 2400))
    d, t = ImageDraw.Draw(im), np.linspace(0, np.pi / 2, 40)

    def shield(q, color):
        a, h = 900 * q, 1050 * q
        side = [(1200 + a * np.cos(x), 1200 + h * np.sin(x)) for x in t]
        d.polygon([(1200 - a, 1200 - h * .92), (1200 + a, 1200 - h * .92)] + side + [(2400 - x, y) for x, y in side[::-1]], fill=color)
    shield(1, "#1B1033")
    shield(.92, "#FF5C35")
    shield(.85, "#1B1033")
    x = np.arange(500, 1901, 20)
    for y0, c in ((1500, "#FF5C35"), (1660, "#FFFFFF"), (1820, "#FF5C35")):
        lim = 765 * np.sqrt(np.clip(1 - ((y0 - 1200) / 892) ** 2, 0, 1)) - 70
        q = x[np.abs(x - 1200) < lim]
        w = 34 * np.sin(q / 95)
        d.polygon([(a, y0 + b) for a, b in zip(q, w)] + [(a, y0 + 70 + b) for a, b in zip(q[::-1], w[::-1])], fill=c)
    f = ImageFont.truetype(_font("archivo-black"), 620)
    d.text((1200, 890), "RA", font=f, fill="#FFFFFF", anchor="mm")
    return im.resize((2400 // k,) * 2, Image.LANCZOS)


def bakery():
    """Logo inventado de una panadería: una hogaza y el nombre."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", (2400, 2400))
    d, c = ImageDraw.Draw(im), "#DCCBFF"
    d.pieslice((420, 330, 1980, 1730), 180, 360, fill=c)
    d.rounded_rectangle((420, 1000, 1980, 1190), 95, fill=c)
    for x in (800, 1130, 1460):
        d.line([(x, 880), (x + 200, 560)], fill="#1B1033", width=70)
        for q in ((x, 880), (x + 200, 560)):
            d.ellipse((q[0] - 35, q[1] - 35, q[0] + 35, q[1] + 35), fill="#1B1033")
    d.text((1200, 1660), "Olmo", font=ImageFont.truetype(_font("pacifico"), 780), fill="#FFFFFF", anchor="mm")
    return im.resize((600, 600), Image.LANCZOS)


def _font(name):
    folder = os.path.join(os.path.dirname(os.path.dirname(OUT)), "fuentes")
    return next(os.path.join(folder, f) for f in os.listdir(folder) if f.lower().replace("_", "-").startswith(name))


def _hex(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255


def save(rgb, path, quality=88):
    if os.path.basename(path) in CUT:                                                        # de medio cuerpo
        rgb = rgb[:int(len(rgb) * CUT[os.path.basename(path)])]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    from PIL import Image
    im = Image.fromarray(rgb)
    im.save(path, **({"quality": quality} if path.endswith("jpg") else {"optimize": True}))
    print(path, im.size, os.path.getsize(path) // 1024, "KB")


def _ridge(w, seed, rough):
    r = np.random.default_rng(seed)
    x = np.linspace(0, 1, w)
    return sum(np.sin(x * 6.283 * f * r.uniform(.8, 1.2) + r.uniform(0, 6.3)) * rough / f ** 1.15 for f in (.7, 1.3, 2.4, 5, 11, 23, 47, 95))


def sunset(w=2000, h=2600):
    """Una pareja (siluetas) en una loma al atardecer: cielo limpio arriba, para el título."""
    y = np.linspace(0, 1, h)[:, None]
    stops = np.array([0, .30, .52, .66, .74, 1])
    cols = np.array([_rgb(c) for c in ("#39406B", "#7D6A93", "#D98F87", "#F6B98A", "#FCD6A0", "#FCD6A0")])
    img = np.repeat(np.stack([np.interp(y[:, 0], stops, cols[:, j]) for j in range(3)], 1)[:, None], w, 1).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    sx, sy = w * .60, h * .665
    d = np.hypot(xx - sx, yy - sy) / w
    img += (np.exp(-(d / .30) ** 2) * .30)[..., None] * _rgb("#FFC27A") + (np.exp(-(d / .09) ** 2) * .5)[..., None] * _rgb("#FFE6B8")
    disc = np.clip((w * .046 - np.hypot(xx - sx, yy - sy)) / 2 + .5, 0, 1)[..., None]
    img = img * (1 - disc) + disc * np.array([1.25, 1.08, .78], np.float32)
    r = np.random.default_rng(5)                                                             # jirones de nube bajos
    n = cv2.resize(r.normal(size=(90, 14)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    n += .5 * cv2.resize(r.normal(size=(240, 40)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    band = np.exp(-((yy / h - .50) / .10) ** 2)
    img += (np.clip(n - .55, 0, 1.4) * band * .16)[..., None] * _rgb("#FFD9C0")
    layers = ((.700, .012, "#D79A86", 11), (.728, .016, "#B97F80", 12), (.762, .020, "#8F6475", 13), (.806, .022, "#634A62", 14),
              (.862, .018, "#3C304A", 15))
    for top, rough, col, seed in layers:
        line = h * top + _ridge(w, seed, rough * h)
        m = np.clip(yy - line[None], 0, 1)[..., None]
        haze = np.exp(-np.clip(yy - line[None], 0, None) / (h * .035))[..., None] * .22
        c = _rgb(col) * (1 - haze) + _rgb("#F6B98A") * haze
        img = img * (1 - m) + c * m
    x0, g = w * .30, h * .885                                                                # la loma, y la pareja encima
    line = g + ((np.arange(w) - x0) / w) ** 2 * h * .16 + _ridge(w, 21, h * .0016)
    m = np.clip(yy - line[None], 0, 1)[..., None]
    ink = _rgb("#1B1626")
    img = img * (1 - m) + ink * m
    rr = np.random.default_rng(8)
    grass = np.zeros((h, w), np.uint8)
    for _ in range(5200):
        x = int(rr.uniform(0, w))
        b = line[x] + 6
        t = rr.normal(0, 7)
        cv2.line(grass, (x, int(b)), (int(x + t), int(b - rr.uniform(8, 34))), 255, 1, cv2.LINE_AA)
    img = img * (1 - grass[..., None] / 255.) + ink * (grass[..., None] / 255.)
    black = dict.fromkeys(("skin", "shirt", "shorts", "socks", "boots", "hair"), "#000000")
    he = figure("male", "medium", {"arm_out.L": 9, "elbow.L": 8, "arm_out.R": 17, "elbow.R": 14, "leg_out.L": -1, "leg_out.R": -1, "look": -34},
                176, 0, 480, black, suit=True)[..., 3]
    she = figure("female", "slim", {"arm_out.L": 20, "elbow.L": 14, "arm_out.R": 14, "elbow.R": 40, "arm_forward.R": 26, "look": 36},
                 184, 0, 446, black)[..., 3]
    she = np.pad(she, ((14, 0), (150, 150)))
    a, c, u = she.shape[0], she.shape[1] / 2, 446 / 575
    dress = [(-30, .20), (30, .20), (34, .30), (27, .385), (52, .49), (76, .72), (118, .985), (20, 1.0), (-92, .985), (-64, .72), (-52, .49), (-27, .385), (-34, .30)]
    mask = np.zeros((a * 4, she.shape[1] * 4), np.uint8)                                      # el vestido largo y el moño bajo
    cs = [np.array(q, float) for q in dress]
    pts = [.5 * (2 * cs[i] + (cs[(i + 1) % 13] - cs[i - 1]) * t + (2 * cs[i - 1] - 5 * cs[i] + 4 * cs[(i + 1) % 13] - cs[(i + 2) % 13]) * t * t +
                 (3 * cs[i] - cs[i - 1] - 3 * cs[(i + 1) % 13] + cs[(i + 2) % 13]) * t ** 3) for i in range(13) for t in np.linspace(0, 1, 9)[:-1]]
    cv2.fillPoly(mask, [np.round([[(c + x * u) * 4, y * a * 4] for x, y in pts]).astype(np.int32)], 255)
    head = np.nonzero(she.max(axis=1) > 128)[0][0]
    hx = float(np.nonzero(she[head + 18] > 128)[0].mean())
    cv2.ellipse(mask, (int((hx - 3) * 4), int((head + 26) * 4)), (22 * 4, 27 * 4), 0, 0, 360, 255, -1)
    cv2.circle(mask, (int((hx - 12) * 4), int((head + 6) * 4)), 13 * 4, 255, -1)
    she[int(a * .53):] = 0                                                                   # de la cadera abajo, solo el vestido
    she = np.maximum(she, cv2.resize(mask, she.shape[::-1], interpolation=cv2.INTER_AREA))
    for fig, cx in ((he, x0 - 66), (she, x0 + 58)):
        fh, fw = fig.shape
        X, Y = int(cx - fw / 2), int(line[int(cx)] + 10 - fh)
        al = fig[..., None] / 255.
        img[Y:Y + fh, X:X + fw] = img[Y:Y + fh, X:X + fw] * (1 - al) + ink * al
    img += np.random.default_rng(2).normal(0, .010, (h, w, 1)).astype(np.float32) * np.sqrt(np.clip(img, .02, 1))
    return (np.clip(img, 0, 1) ** (1 / 2.2) * 255 + .5).astype(np.uint8)


def main(only="", out=OUT):
    """`python tools/plantillas_figuras.py [futbol|balonmano|atardecer]` (≈ 45 s cada una)."""
    if only in ("", "futbol"):
        kit = dict(skin="#A8734F", shirt="#D9F24B", shorts="#F4F1E6", socks="#D9F24B", boots="#15171A", hair="#1A1310")
        fig = figure("male", "medium", KICK, -50, -4, 1800, kit, "foot")
        save(print_two(fig, "#0B2B21", "#F4F0E2", "#FF6A3D"), os.path.join(out, "futbol.png"))
    if only in ("", "balonmano"):
        throw = dict(THROW, **{"arm_forward.L": 30, "arm_out.L": 70})
        white = dict(skin="#B88363", shirt="#CFCDC6", shorts="#1B1D21", socks="#CFCDC6", boots="#131416", hair="#1A1310")
        photo = court(grey(figure("male", "medium", throw, 14, -10, 1500, white, "hand"), 1.45, .02))
        photo = np.dstack([photo, np.full(photo.shape[:2], 255, np.uint8)])
        save(print_two(photo, "#111111", "#F2F0EA", "#F2F0EA", 12.5)[..., :3], os.path.join(out, "balonmano.jpg"), 84)
    kit = dict(skin="#A8734F", shirt="#D9F24B", shorts="#F4F1E6", socks="#D9F24B", boots="#15171A", hair="#1A1310")
    if only in ("", "logos"):
        crest().save(os.path.join(out, "escudo.png"), optimize=True)
        round_crest().save(os.path.join(out, "escudo2.png"), optimize=True)
        bakery().save(os.path.join(out, "panaderia.png"), optimize=True)
    if only in ("", "fotomaton"):
        party = (("female", "medium", CHEER, -10, "#F2C14E", ["#2B1A2F", "#7D3B5C", "#E99A7B", "#FFE0C2"], ["#1E6F66", "#2FA396", "#7AD8C8"]),
                 ("male", "medium", PROUD, 14, "#7AC7C4", ["#1F1B33", "#6B3E4E", "#D98F6C", "#FFDDB8"], ["#C23B4E", "#EF5D60", "#FFA39A"]),
                 ("female", "slim", SHOT, 24, "#EF8A9B", ["#2A1626", "#803A4A", "#EFA37E", "#FFE3C6"], ["#D49A00", "#FFC52E", "#FFE48A"]))
        for i, (sex, shape, pose, yaw, bg, tones, cloth) in enumerate(party, 1):
            fig = poster(figure(sex, shape, pose, yaw, -3, 1500, kit), tones, cloth, 6)
            busy = np.nonzero(fig[..., 3].any(1))[0][0]
            cut = fig[busy:busy + 640]
            x = int(np.average(np.arange(cut.shape[1]), weights=cut[..., 3].sum(0) + 1e-3))
            page = np.empty((680, 680, 3), np.float32)
            page[:] = _hex(bg) * 255
            a0 = max(x - 340, 0)
            part = cut[:, a0:a0 + 680].astype(np.float32)
            x0 = 340 - (x - a0)
            part = part[:, :680 - x0]
            q = part[..., 3:] / 255
            page[40:680, x0:x0 + part.shape[1]] = page[40:680, x0:x0 + part.shape[1]] * (1 - q) + part[..., :3] * q
            save(page.astype(np.uint8), os.path.join(out, f"fotomaton{i}.jpg"))
    if only in ("", "corredora"):
        fig = figure("female", "slim", RUN, -58, -4, 1500, kit)
        save(poster(fig, ["#1D1B3A", "#5B3A7A", "#F08A6B", "#FFD9B0"], ["#E0A800", "#FFD000", "#FFE45C"]), os.path.join(out, "corredora.png"))
    if only in ("", "celebra"):
        fig = figure("male", "medium", CHEER, 16, -10, 1500, kit)
        save(poster(fig, ["#14070A", "#7A1022", "#E8604A", "#FFD8B8"], ["#C9BFAE", "#F2E8D5", "#FFFFFF"], 9), os.path.join(out, "celebra.png"))
    if only in ("", "canasta"):
        fig = figure("male", "medium", SHOT, -34, -8, 1500, kit, "basket")
        save(engrave(fig, "#131313", "#FFF3DF", "#FF7A1F"), os.path.join(out, "canasta.png"))
    if only in ("", "jugadora"):
        fig = figure("female", "medium", PROUD, -14, -2, 1700, kit)
        save(print_two(fig, "#101B4D", "#FDF7EC", "#7DE0C6", 10), os.path.join(out, "jugadora.png"))
    if only in ("", "atardecer"):
        save(sunset(), os.path.join(out, "atardecer.jpg"))


def court(fig, w=2000, h=1500):
    """La figura en blanco y negro sobre un pabellón desenfocado."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    bg = .62 - .30 * np.clip(yy / h, 0, 1) - .22 * np.hypot((xx - w * .56) / w, (yy - h * .35) / h)
    r = np.random.default_rng(4)
    lights = np.zeros((h, w), np.float32)
    for row, y0 in enumerate((.10, .20)):
        for i in range(9):
            cv2.circle(lights, (int(w * (.02 + i * .12 + row * .05)), int(h * y0)), 34 - 8 * row, 1.0, -1, cv2.LINE_AA)
    bg += cv2.GaussianBlur(lights, (0, 0), 9) * .34
    crowd = cv2.resize(r.uniform(0, 1, (46, 104)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    band = np.clip((yy / h - .30) * 12, 0, 1) * np.clip((.74 - yy / h) * 12, 0, 1)
    bg += cv2.GaussianBlur(crowd - .5, (0, 0), 9) * band * .55 - band * .12
    floor = np.clip((yy / h - .78) * 60, 0, 1)
    bg = bg * (1 - floor) + (.52 + .25 * (yy / h - .78)) * floor
    bg = np.clip(bg, .03, .97)
    img = np.repeat((bg * 255)[..., None], 3, 2)
    fh = int(h * 1.12)
    f = cv2.resize(fig, (int(fig.shape[1] * fh / fig.shape[0]), fh), interpolation=cv2.INTER_AREA)
    x, y = int(w * .56 - f.shape[1] / 2), int(h * .05)
    f = f[:h - y]
    a = f[..., 3:] / 255.
    img[y:y + f.shape[0], x:x + f.shape[1]] = img[y:y + f.shape[0], x:x + f.shape[1]] * (1 - a) + f[..., :3] * a
    g = cv2.GaussianBlur(r.normal(size=(h, w)).astype(np.float32), (0, 0), .9) * 11
    return np.clip(img + g[..., None], 0, 255).astype(np.uint8)


if __name__ == "__main__":
    main(*sys.argv[1:2])

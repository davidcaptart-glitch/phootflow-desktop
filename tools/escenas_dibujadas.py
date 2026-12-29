"""Fotos de muestra **dibujadas** (nadie real) para las capturas de los espacios de Photography: estudio, boda, partido, noche, piso.

`scene(tipo, i)` da una imagen de 1500×1000 (o en vertical) y `camera(...)` llena una carpeta con sus EXIF, como si saliera de una tarjeta."""
import datetime as dt
import math
import os
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

SKINS = ((236, 190, 160), (214, 160, 124), (168, 112, 78), (120, 78, 54), (244, 206, 180))
HAIRS = ((44, 30, 26), (92, 58, 36), (176, 124, 70), (28, 26, 32), (134, 62, 40), (120, 116, 118))


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def grad(w, h, top, bottom, glow=None, at=(.5, .4), r=.6):
    """Fondo suave: degradado y, si se da, un foco de luz."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    t = (y / h)[..., None]
    im = np.array(top, np.float32) * (1 - t) + np.array(bottom, np.float32) * t
    if glow:
        d = np.hypot(x / w - at[0], (y / h - at[1]) * h / w) / r
        k = np.clip(1 - d, 0, 1)[..., None] ** 1.6
        im = im * (1 - k) + np.array(glow, np.float32) * k
    return Image.fromarray(np.clip(im, 0, 255).astype(np.uint8))


def soft(im, shape, color, blur, alpha=255):
    """Pinta `shape(draw)` desenfocado sobre la imagen."""
    m = Image.new("L", im.size, 0)
    shape(ImageDraw.Draw(m), alpha)
    im.paste(color, (0, 0), m.filter(ImageFilter.GaussianBlur(blur)))


def person(im, cx, top, u, skin=0, hair=0, style="long", wear=(60, 70, 110), smile=1.0, look=0.0, light=-1, dress=None, extra=None, legs=False):
    """Una persona: `u` = alto de la cabeza en px, `top` = lo alto del pelo, `light` = de qué lado viene la luz."""
    W, H = im.size
    sk, hr = SKINS[skin % len(SKINS)], HAIRS[hair % len(HAIRS)]
    dark, lit = mix(sk, (90, 40, 40), .38), mix(sk, (255, 246, 230), .45)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    cy, rx, ry = top + .56 * u, .36 * u, .47 * u
    e = lambda x0, y0, x1, y1, c: d.ellipse((cx + min(x0, x1) * u, top + y0 * u, cx + max(x0, x1) * u, top + y1 * u), fill=c)  # noqa: E731
    pt = lambda ps: [(cx + x * u, top + y * u) for x, y in ps]  # noqa: E731
    if style == "long":
        d.polygon(pt([(-.46, .4), (-.56, 1.35), (-.3, 1.6), (.3, 1.6), (.56, 1.35), (.46, .4)]), fill=mix(hr, (0, 0, 0), .25))
        e(-.56, 1.1, -.1, 1.68, mix(hr, (0, 0, 0), .25))
        e(.1, 1.1, .56, 1.68, mix(hr, (0, 0, 0), .25))
    if style == "bun":
        e(-.2, -.22, .2, .16, hr)
    end = 7.2 if legs else 9
    if legs:                                                     # pantalón corto, piernas en carrera y botas
        for a in (-1, 1):
            back = a * light > 0
            knee, foot = ((a * .62, 4.75), (a * 1.0, 5.75)) if back else ((a * .42, 4.9), (a * .3, 6.35))
            d.line(pt([(a * .28, 3.7), knee]), fill=sk, width=int(.34 * u))
            d.line(pt([knee, foot]), fill=mix(wear, (0, 0, 0), .12), width=int(.27 * u))
            e(knee[0] - .16, knee[1] - .16, knee[0] + .16, knee[1] + .16, sk)
            e(foot[0] - .2, foot[1] - .1, foot[0] + .34 * -light + .1, foot[1] + .16, (26, 26, 30))
            d.polygon(pt([(0, 3.3), (a * .7, 3.3), (a * .78, 4.3), (a * .1, 4.25)]), fill=legs)
    low = 3.5 if legs else end
    body = [(-.16, 1.28), (-.62, 1.45), (-.92, 1.72), (-1.02, 2.5), (-.72 if legs else -.95, low), (.72 if legs else .95, low), (1.02, 2.5), (.92, 1.72), (.62, 1.45), (.16, 1.28)]
    d.polygon(pt(body), fill=dress or wear)
    for a in (-1, 1):
        e(min(a * .56, a * .97), 1.5, max(a * .56, a * .97), 2.0, dress or wear)
        if legs:                                                 # brazos al aire
            q = [(a * .84, 1.86), (a * 1.12, 2.55), (a * (1.3 if a * light > 0 else .86), 3.15)]
            d.line(pt(q), fill=sk, width=int(.2 * u), joint="curve")
            e(q[2][0] - .13, q[2][1] - .13, q[2][0] + .13, q[2][1] + .13, sk)
            d.polygon(pt([(a * .6, 1.5), (a * .95, 1.7), (a * 1.12, 2.2), (a * .82, 2.36)]), fill=mix(wear, (0, 0, 0), .1))
    d.polygon(pt([(-.17, .85), (.17, .85), (.2, 1.38), (0, 1.62), (-.2, 1.38)]), fill=mix(sk, dark, .55))
    if dress:                                                    # escote y mangas al aire
        d.polygon(pt([(-.62, 1.44), (.62, 1.44), (.5, 1.86), (0, 2.02), (-.5, 1.86)]), fill=sk)
        for a in (-1, 1):
            d.line(pt([(a * .82, 1.72), (a * .96, 2.6), (a * .6, 3.1)]), fill=sk, width=int(.24 * u), joint="curve")
    elif extra == "suit":
        d.polygon(pt([(-.26, 1.34), (.26, 1.34), (0, 2.5)]), fill=(244, 244, 246))
        d.polygon(pt([(-.06, 1.5), (.06, 1.5), (.09, 2.3), (0, 2.5), (-.09, 2.3)]), fill=(120, 36, 50))
        for a in (-1, 1):
            d.polygon(pt([(a * .26, 1.3), (a * .5, 1.5), (a * .4, 1.8), (0, 2.6)]), fill=mix(wear, (255, 255, 255), .1))
    else:
        d.arc([*pt([(-.24, 1.1)])[0], *pt([(.24, 1.62)])[0]], 10, 170, fill=mix(wear, (255, 255, 255), .22), width=max(2, int(.05 * u)))
    for a in (-1, 1):
        e(min(a * .32, a * .42), .5, max(a * .32, a * .42), .74, mix(sk, dark, .35))
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry * .98), fill=sk)
    sh = Image.new("L", (W, H), 0)                               # volumen: sombra de un lado y luz del otro
    s = ImageDraw.Draw(sh)
    s.ellipse((cx - rx - light * .3 * u, cy - ry, cx + rx - light * .3 * u, cy + ry), fill=255)
    face = Image.new("L", (W, H), 0)
    ImageDraw.Draw(face).ellipse((cx - rx, cy - ry, cx + rx, cy + ry * .98), fill=255)
    side = Image.new("L", (W, H), 0)
    ImageDraw.Draw(side).ellipse((cx - rx + light * .22 * u, cy - ry, cx + rx + light * .22 * u, cy + ry), fill=255)
    shade = ImageChops.multiply(ImageChops.invert(side).filter(ImageFilter.GaussianBlur(.1 * u)), face)
    lay.paste(dark, (0, 0), shade.point(lambda v: int(v * .62)))
    glow = ImageChops.multiply(ImageChops.invert(sh).filter(ImageFilter.GaussianBlur(.08 * u)), face)
    lay.paste(lit, (0, 0), glow.point(lambda v: int(v * .5)))
    d = ImageDraw.Draw(lay)
    g = look * .08
    for a in (-1, 1):
        x = a * .155 + g
        e(x - .075, .53, x + .075, .62, (250, 248, 246))
        e(x - .04 + g * .3, .53, x + .04 + g * .3, .615, (70, 48, 36))
        e(x - .02 + g * .3, .55, x + .02 + g * .3, .595, (16, 12, 12))
        e(x + light * .02, .545, x + light * .02 + .018, .563, (255, 255, 255))
        d.arc([*pt([(x - .09, .5)])[0], *pt([(x + .09, .64)])[0]], 195, 345, fill=mix(hr, (20, 10, 10), .5), width=max(2, int(.022 * u)))
        d.arc([*pt([(x - .11, .4)])[0], *pt([(x + .11, .58)])[0]], 205, 335, fill=mix(hr, (30, 20, 20), .3), width=max(2, int(.03 * u)))
    d.line(pt([(.01 + g, .6), (.045 + g, .74), (-.02 + g, .765)]), fill=mix(sk, dark, .8), width=max(2, int(.018 * u)), joint="curve")
    lip = (176, 66, 72) if style != "short" else mix(sk, (160, 60, 60), .55)
    if smile > .6:
        d.chord([*pt([(-.13 + g, .72)])[0], *pt([(.13 + g, .72 + .2 * smile)])[0]], 0, 180, fill=lip)
        d.chord([*pt([(-.1 + g, .755)])[0], *pt([(.1 + g, .74 + .13 * smile)])[0]], 0, 180, fill=(252, 250, 248))
    else:
        e(-.1 + g, .82, .1 + g, .875, lip)
    top_hair = Image.new("L", (W, H), 0)
    t = ImageDraw.Draw(top_hair)
    t.ellipse((cx - .42 * u, top - .02 * u, cx + .42 * u, top + 1.0 * u), fill=255)
    if style == "short":
        t.ellipse((cx - .4 * u, top + .3 * u, cx + .4 * u, top + 1.4 * u), fill=0)
    else:
        t.polygon(pt([(-.02, .2), (-.36, .52), (-.33, 1.2), (.33, 1.2), (.37, .5), (.12, .24)]), fill=0)
    lay.paste(hr, (0, 0), top_hair)
    shine = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shine).arc((cx - .32 * u, top + .06 * u, cx + .32 * u, top + .7 * u), 215 if light < 0 else 275, 265 if light < 0 else 325, fill=150, width=int(.07 * u))
    lay.paste(mix(hr, (255, 236, 210), .45), (0, 0), ImageChops.multiply(shine.filter(ImageFilter.GaussianBlur(.035 * u)), top_hair))
    if extra == "veil":
        v = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(v).polygon(pt([(-.3, .02), (.3, .02), (1.3, 4.6), (.75, 4.6), (.42, .7), (-.42, .7), (-.75, 4.6), (-1.3, 4.6)]), fill=(255, 255, 255, 120))
        v = v.filter(ImageFilter.GaussianBlur(.03 * u))
        clear = Image.new("L", (W, H), 255)                      # por detrás de la cara
        ImageDraw.Draw(clear).ellipse((cx - .44 * u, top - .02 * u, cx + .44 * u, top + 1.2 * u), fill=0)
        v.putalpha(ImageChops.multiply(v.split()[3], clear))
        lay.alpha_composite(v)
    if extra == "flowers":
        rr = random.Random(int(cx))
        for _ in range(26):
            x, y, r = rr.uniform(-.42, .42), rr.uniform(2.65, 3.3), rr.uniform(.08, .15)
            e(x - r, y - r, x + r, y + r, rr.choice(((250, 226, 226), (255, 250, 244), (226, 150, 160), (96, 128, 84))))
    a = lay.split()[3]                                           # luz de recorte y sombra del cuerpo entero
    rim = ImageChops.subtract(a, ImageChops.offset(a, int(-light * .03 * u) or 1, 0)).filter(ImageFilter.GaussianBlur(.012 * u))
    lay.paste((255, 244, 226), (0, 0), ImageChops.multiply(rim.point(lambda v: int(v * .55)), a))
    im.paste(lay.convert("RGB"), (0, 0), a.filter(ImageFilter.GaussianBlur(max(.6, .004 * u))))


# ------------------------------------------------------------------ las escenas
def portrait(i: int, r) -> Image.Image:
    """Sesión de una actriz: los mismos rasgos, cinco fondos, planos cortos y medios."""
    looks = (((44, 46, 54), (22, 23, 28), (112, 112, 122), (120, 32, 46)), ((196, 178, 160), (150, 130, 112), (238, 226, 210), (36, 58, 74)),
             ((40, 62, 70), (18, 30, 36), (96, 132, 138), (226, 214, 196)), ((206, 206, 210), (168, 168, 174), (248, 248, 250), (30, 30, 34)))
    a, b, g, wear = looks[(i // 3) % 4]
    tall = i % 3 != 1
    w, h = (1000, 1500) if tall else (1500, 1000)
    im = grad(w, h, a, b, g, (.5 + .12 * r.choice((-1, 1)), .4), .75)
    u = (560, 470, 380)[i % 3]
    person(im, w * (.5 if tall else .42), h * (.13 if tall else .12), u, 0, 1, "long" if (i // 3) % 2 == 0 else "bun", wear, (1.0, .3, 1.15)[i % 3], (0, -.8, .5)[i % 3], -1 if i % 2 else 1)
    return im


def wedding(i: int, r) -> Image.Image:
    kind = ("ready", "church", "couple", "group", "dinner", "dance")[min(5, i * 6 // 12)]
    w, h = 1500, 1000
    if kind in ("couple", "group"):
        im = grad(w, h, (250, 224, 186), (112, 134, 84), (255, 246, 220), (.7, .2), .6)
        for _ in range(60):
            x, y, q = r.uniform(0, w), r.uniform(0, h * .62), r.uniform(20, 80)
            soft(im, lambda d, a: d.ellipse((x - q, y - q, x + q, y + q), fill=a), r.choice(((132, 150, 92), (90, 116, 74), (250, 236, 196))), 8, 90)  # noqa: B023
    elif kind == "church":
        im = grad(w, h, (92, 76, 64), (58, 44, 38), (246, 214, 156), (.5, .25), .5)
        for x in (200, 420, 1080, 1300):
            ImageDraw.Draw(im).rectangle((x - 26, 0, x + 26, h), fill=(126, 106, 88))
    elif kind == "ready":
        im = grad(w, h, (238, 232, 226), (206, 194, 186), (255, 255, 252), (.12, .35), .6)
        ImageDraw.Draw(im).rectangle((60, 80, 380, 720), fill=(255, 254, 248), outline=(214, 204, 194), width=16)
    else:
        im = grad(w, h, (46, 32, 40), (26, 18, 24), (196, 128, 70), (.5, .2), .7)
        for k in range(16):
            x, y = 60 + k * 94, 90 + 70 * math.sin(k * .9)
            soft(im, lambda d, a: d.ellipse((x - 22, y - 22, x + 22, y + 22), fill=a), (255, 222, 150), 9)  # noqa: B023
    white, suit = (250, 247, 242), (34, 40, 58)
    if kind == "ready":
        person(im, 820, 130, 330, 0, 1, "bun", dress=white, extra="veil", light=-1)
    elif kind == "group":
        for k, (sk, hr, st, c, ex) in enumerate(((1, 3, "short", (86, 96, 112), "suit"), (0, 5, "bun", (120, 74, 96), None), (1, 0, "short", suit, "suit"), (0, 1, "bun", white, "bride"),
                                                 (4, 5, "short", (62, 60, 66), "suit"), (2, 0, "long", (58, 104, 98), None))):
            person(im, 190 + k * 225, 210 + (k % 2) * 36, 185, sk, hr, st, c, dress=white if ex == "bride" else None, extra="flowers" if ex == "bride" else ex)
    else:
        z = 250 if kind in ("couple", "church") else 270
        person(im, 600 + r.randint(-30, 30), 130, z, 1, 0, "short", suit, 1.0, .8, extra="suit")
        person(im, 600 + int(z * 1.25), 175, int(z * .96), 0, 1, "bun", dress=white, extra="veil" if kind == "church" else "flowers", look=-.8)
    return im


def sport(i: int, r) -> Image.Image:
    w, h = 1500, 1000
    im = grad(w, h, (92, 122, 152), (66, 132, 70))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 250, w, 420), fill=(70, 78, 92))
    for _ in range(420):
        x, y = r.uniform(0, w), r.uniform(255, 410)
        d.ellipse((x, y, x + 16, y + 18), fill=r.choice(((120, 130, 150), (170, 90, 80), (200, 190, 170), (60, 70, 90))))
    im = im.filter(ImageFilter.GaussianBlur(7))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 420, w, h), fill=(62, 138, 72))
    for k in range(0, w, 300):
        d.polygon([(k, 420), (k + 150, 420), (k + 190, h), (k - 40, h)], fill=(70, 148, 80))
    d.line((0, 560, w, 520), fill=(232, 240, 232), width=9)
    red, blue, white = (206, 38, 44), (36, 74, 178), (240, 240, 244)
    team = [(red, (7, 9, 4, 2)[i % 4]), (blue, (10, 5, 8, 11)[i % 4]), (red, (4, 2, 9, 7)[i % 4])][: 1 + (i % 3 != 0) + (i % 3 == 2)]
    from PIL import ImageFont
    f = _font()
    for k, (c, n) in enumerate(team):
        u, x, y = 124, 420 + k * 330 + r.randint(-40, 40), 130 + (k % 2) * 40
        soft(im, lambda q, a: q.ellipse((x - 120, y + 830, x + 150, y + 875), fill=a), (24, 60, 32), 12, 170)  # noqa: B023
        person(im, x, y, u, (1, 0, 2)[(n + k) % 3], n % 5, "short" if n % 2 else "bun", c, .3 if i % 2 else 1.0, .6 * (-1) ** k, legs=white if c == red else (24, 40, 96))
        q = ImageDraw.Draw(im)
        q.text((x, y + 2.45 * u), str(n), fill="white", anchor="mm", font=ImageFont.truetype(f, 92) if f else None)
    bx, by = 420 + 180 + r.randint(-30, 120), 900 - (i % 3) * 120
    d = ImageDraw.Draw(im)
    d.ellipse((bx - 42, by - 42, bx + 42, by + 42), fill=(246, 246, 246), outline=(40, 40, 44), width=4)
    d.regular_polygon((bx, by, 16), 5, fill=(34, 34, 38))
    return im


def night(i: int, r) -> Image.Image:
    w, h = 1500, 1000
    a, b = (((240, 40, 150), (40, 90, 255)), ((130, 50, 255), (30, 220, 230)), ((255, 90, 40), (200, 30, 160)), ((40, 230, 160), (90, 60, 255)))[(i // 2) % 4]
    im = grad(w, h, (16, 10, 30), (8, 6, 16), mix(a, (20, 10, 30), .45), (.5, .25), .7)
    lay = np.zeros((h, w, 3), np.float32)
    for k in range(7):
        m = Image.new("L", (w, h), 0)
        x = 120 + k * 210
        ImageDraw.Draw(m).polygon([(x - 8, 0), (x + 8, 0), (x + 330 * math.sin(k * 1.7 + i) + 120, h), (x + 330 * math.sin(k * 1.7 + i) - 120, h)], fill=120)
        lay += np.asarray(m.filter(ImageFilter.GaussianBlur(14)), np.float32)[..., None] / 255 * np.array(a if k % 2 else b, np.float32) * np.linspace(1.1, .1, h, dtype=np.float32)[:, None, None]
    im = Image.fromarray(np.clip(np.asarray(im, np.float32) + lay, 0, 255).astype(np.uint8))
    if i % 4 in (0, 1):                                          # el DJ y la mesa
        person(im, 760 + r.randint(-60, 60), 190, 230, i // 4, 3, "short", (24, 24, 30), .3, .5 * (-1) ** i)
        d = ImageDraw.Draw(im)
        d.rectangle((330, 760, 1190, h), fill=(18, 18, 24))
        for x in (520, 1000):
            d.ellipse((x - 110, 730, x + 110, 800), fill=(44, 44, 54), outline=a, width=5)
        for x in range(680, 850, 34):
            d.rectangle((x, 745, x + 12, 785), fill=b)
    elif i % 4 == 2:
        for k in range(3):
            person(im, 390 + k * 350, 230 + (k % 2) * 50, 250, k + i, k * 2 + i, ("long", "short", "bun")[(k + i) % 3], (mix(a, (30, 20, 40), .5), (30, 30, 40), mix(b, (30, 20, 40), .5))[k])
    d = ImageDraw.Draw(im)
    for k in range(16):                                          # el público, de espaldas
        x, y = k * 104 + r.randint(-20, 20), 850 + r.randint(-34, 34)
        d.ellipse((x - 46, y - 50, x + 46, y + 56), fill=(8, 6, 14))
        d.rounded_rectangle((x - 82, y + 46, x + 82, h + 60), 50, fill=(8, 6, 14))
        if k % 3 == i % 3:
            d.line((x + 40, y + 70, x + 66, y - 120), fill=(8, 6, 14), width=30)
    return im


def room(i: int, r) -> Image.Image:
    """Salón, cocina, dormitorio, baño, terraza: paredes en perspectiva, ventana con vistas y muebles."""
    w, h = 1500, 1000
    kind = ("salon", "salon", "cocina", "cocina", "dormitorio", "dormitorio", "bano", "terraza")[i % 8]
    wall = {"salon": (232, 226, 216), "cocina": (226, 230, 230), "dormitorio": (222, 216, 226), "bano": (214, 228, 232), "terraza": (236, 226, 208)}[kind]
    im = Image.new("RGB", (w, h), wall)
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = 330, 190, 1170, 660
    d.polygon([(0, 0), (w, 0), (x1, y0), (x0, y0)], fill=mix(wall, (255, 255, 255), .6))
    d.polygon([(0, 0), (x0, y0), (x0, y1), (0, h)], fill=mix(wall, (120, 110, 100), .22))
    d.polygon([(w, 0), (x1, y0), (x1, y1), (w, h)], fill=mix(wall, (120, 110, 100), .1))
    floor = (178, 132, 92) if kind in ("salon", "dormitorio") else (198, 194, 188)
    d.polygon([(0, h), (x0, y1), (x1, y1), (w, h)], fill=floor)
    for k in range(-6, 18):
        d.line((x0 + (x1 - x0) * k / 11, y1, -900 + 3300 * k / 11, h), fill=mix(floor, (60, 40, 30), .22), width=3)
    wx0, wx1, wy0, wy1 = (560, 940, 260, 480) if kind != "terraza" else (360, 1140, 215, 600)
    view = grad(wx1 - wx0, wy1 - wy0, (138, 188, 236), (236, 236, 220))
    v = ImageDraw.Draw(view)
    for k in range(9):
        q = r.randint(40, 130)
        v.rectangle((k * 90, wy1 - wy0 - q, k * 90 + 70, wy1 - wy0), fill=mix((150, 140, 140), (210, 196, 180), r.random()))
    im.paste(view, (wx0, wy0))
    d.rectangle((wx0 - 10, wy0 - 10, wx1 + 10, wy1 + 10), outline=(250, 250, 250), width=12)
    d.line(((wx0 + wx1) // 2, wy0, (wx0 + wx1) // 2, wy1), fill=(250, 250, 250), width=10)
    box = lambda a, c, q=18: d.rounded_rectangle(a, q, fill=c)  # noqa: E731
    if kind == "salon":
        d.ellipse((430, 790, 1120, 960), fill=(222, 208, 186))
        box((420, 560, 1010, 700), (84, 108, 118), 30)
        box((400, 640, 1030, 800), (102, 128, 138), 30)
        for x in (470, 640, 830):
            box((x, 590, x + 130, 700), r.choice(((226, 172, 92), (238, 230, 218), (190, 96, 84))), 22)
        box((560, 830, 900, 862), (112, 78, 52), 12)
        d.line((1090, 330, 1090, 740), fill=(60, 56, 54), width=8)
        d.polygon([(1040, 340), (1140, 340), (1170, 420), (1010, 420)], fill=(250, 232, 190))
    elif kind == "cocina":
        box((340, 520, 1160, 700), (246, 246, 244), 6)
        d.rectangle((330, 505, 1170, 528), fill=(70, 72, 76))
        for x in range(360, 1160, 134):
            d.rectangle((x, 545, x + 118, 685), outline=(206, 206, 204), width=4)
        d.rectangle((360, 210, 540, 400), fill=(118, 148, 134))
        d.rectangle((960, 210, 1140, 400), fill=(118, 148, 134))
        box((480, 760, 1060, 800), (150, 106, 70), 10)
        for x in (560, 760, 960):
            d.ellipse((x - 46, 830, x + 46, 866), fill=(66, 62, 60))
    elif kind == "dormitorio":
        box((470, 500, 1030, 640), (150, 112, 84), 16)
        box((440, 610, 1060, 860), (246, 244, 242), 30)
        box((440, 700, 1060, 880), (120, 130, 164), 26)
        for x in (520, 780):
            box((x, 575, x + 200, 660), (255, 255, 255), 28)
    elif kind == "bano":
        box((380, 620, 860, 800), (252, 252, 252), 70)
        box((920, 560, 1150, 730), (178, 138, 100), 8)
        d.ellipse((960, 530, 1110, 580), fill=(252, 252, 252))
    else:
        for x in (460, 900):
            box((x, 650, x + 170, 800), (206, 170, 122), 20)
        d.ellipse((680, 700, 850, 750), fill=(236, 236, 232))
        for x in (350, 1130):
            for k in range(14):
                q = x + r.randint(-50, 50), 560 + r.randint(-70, 60)
                d.ellipse((q[0] - 34, q[1] - 20, q[0] + 34, q[1] + 20), fill=r.choice(((74, 122, 78), (100, 146, 92))))
    shade = np.asarray(im, np.float32)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    k = np.clip(1.12 - .55 * np.hypot((x - 750) / w, (y - 420) / h), .5, 1.1)[..., None]
    return Image.fromarray(np.clip(shade * k * (1 if i % 2 == 0 else .72), 0, 255).astype(np.uint8))


def product(i: int, r) -> Image.Image:
    """Cosmética sobre fondo claro: frasco, tarro, tubo y bote, con su etiqueta."""
    from PIL import ImageFont
    w, h = 1000, 1400
    im = grad(w, h, (240, 237, 232), (222, 217, 210), (252, 251, 249), (.5, .4), .8)
    c = ((38, 88, 120), (196, 120, 92), (92, 120, 84), (150, 100, 140))[i % 4]
    y0, y1, a = ((420, 1140, 170), (720, 1100, 250), (330, 1140, 150), (520, 1140, 210))[i % 4]
    soft(im, lambda d, q: d.ellipse((500 - a - 60, y1 - 34, 500 + a + 110, y1 + 46), fill=q), (150, 142, 134), 22, 190)
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    if i % 4 == 2:
        d.polygon([(500 - a, y0), (500 + a, y0), (500 + a - 40, y1 - 110), (500 - a + 40, y1 - 110)], fill=c)
        d.rounded_rectangle((500 - a + 46, y1 - 120, 500 + a - 46, y1), 16, fill=(246, 244, 240))
    else:
        d.rounded_rectangle((500 - a, y0, 500 + a, y1), 46 if i % 4 != 3 else 26, fill=c)
        top = {0: (430, y0 - 230, 570, y0 + 6), 1: (500 - a - 8, y0 - 120, 500 + a + 8, y0 + 20), 3: (500 - a + 20, y0 - 110, 500 + a - 20, y0 + 10)}[i % 4]
        d.rounded_rectangle(top, 18, fill=(240, 236, 228) if i % 4 else (32, 34, 40))
        if i % 4 == 0:
            d.rectangle((455, y0 - 20, 545, y0 + 8), fill=(200, 170, 110))
    fnt = _font()
    mid = (y0 + y1) // 2 + (-60 if i % 4 == 2 else 20)
    d.rounded_rectangle((500 - a + 34, mid - 110, 500 + a - 34, mid + 120), 8, fill=(250, 248, 244))
    d.text((500, mid - 30), "ALBA", fill=mix(c, (0, 0, 0), .35), anchor="mm", font=ImageFont.truetype(fnt, 62) if fnt else None)
    d.text((500, mid + 48), ("sérum", "crema", "manos", "bruma")[i % 4], fill=c, anchor="mm", font=ImageFont.truetype(fnt, 36) if fnt else None)
    al = lay.split()[3]
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :].repeat(h, 0)
    u = np.clip((x * w - (500 - a)) / (2 * a), 0, 1)              # volumen de cilindro: brillo a la izquierda, sombra a la derecha
    k = 1.0 + .38 * np.exp(-((u - .2) / .07) ** 2) - .42 * np.clip(u - .55, 0, 1) - .22 * np.clip(.12 - u, 0, 1) * 6
    rgb = np.clip(np.asarray(lay.convert("RGB"), np.float32) * k[..., None], 0, 255).astype(np.uint8)
    im.paste(Image.fromarray(rgb), (0, 0), al)
    return im


def _font() -> str:
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
    return next((os.path.join(b, "Oxanium.ttf") for b, _s, fs in os.walk(root) if "Oxanium.ttf" in fs), "")


KINDS = {"product": product, "portrait": portrait, "wedding": wedding, "sport": sport, "night": night, "room": room}


def scene(kind: str, i: int, seed: int = 0) -> Image.Image:
    im = KINDS[kind](i, random.Random(1000 * seed + i))
    a = np.asarray(im, np.float32)                               # un poco de grano: sin él parece un dibujo plano y Events lo da por movido
    n = np.random.default_rng(i + 99 * seed).normal(0, 3.2, a.shape[:2] + (1,)).astype(np.float32)
    return Image.fromarray(np.clip(a + n, 0, 255).astype(np.uint8))


def camera(folder: str, kind: str, n: int, start="2027-06-12 11:00", minutes: float = 360, make="SONY", model="ILCE-6700", seed: int = 0, stem="DSC", first: int = 1040, digits: int = 5) -> list:
    os.makedirs(folder, exist_ok=True)
    out, t0 = [], dt.datetime.strptime(start, "%Y-%m-%d %H:%M")
    for i in range(n):
        im = scene(kind, i, seed)
        ex = im.getexif()
        x = ex.get_ifd(0x8769)
        x[0x9003] = (t0 + dt.timedelta(minutes=minutes * i / n)).strftime("%Y:%m:%d %H:%M:%S")
        x[0x829A], x[0x829D], x[0x8827], x[0x920A] = 1 / 200, 2.8, 400, 35.0
        ex[0x10F], ex[0x110] = make, model
        out.append(os.path.join(folder, f"{stem}{first + i:0{digits}d}.jpg"))
        im.save(out[-1], quality=92, exif=ex)
    return out


if __name__ == "__main__":
    import sys
    im = Image.new("RGB", (2000, 1700), (20, 20, 24))
    for r_, k_ in enumerate(KINDS):
        for c_ in range(6):
            t_ = scene(k_, c_ * 2 if k_ != "sport" else c_)
            t_.thumbnail((325, 325))
            im.paste(t_, (c_ * 333, r_ * 340))
    im.save(sys.argv[1])

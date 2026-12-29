"""Un torneo **dibujado** (nadie real) para las capturas: la sesión de `tests.pick_session` con jugadores de mejor aspecto (`tools.escenas_dibujadas`).

`install(S)` cambia cómo dibuja `S` y da (detector, expresiones): saben dónde está cada cara porque la han dibujado, sin leer nada."""
import io
import os
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from tools import escenas_dibujadas as D

K = 1.5                                                          # 1440×960: se ve bien a pantalla completa
_seen: list = []                                                 # (huella de la foto, [(cara 0..1, ojos cerrados)])


def _field(r, W: int, H: int) -> Image.Image:
    im = D.grad(W, H, (100, 130, 160), (70, 134, 76))
    d = ImageDraw.Draw(im)
    d.rectangle((0, int(H * .2), W, int(H * .5)), fill=(66, 74, 90))
    for _ in range(520):
        x, y = r.uniform(0, W), r.uniform(H * .21, H * .48)
        d.ellipse((x, y, x + 17, y + 19), fill=r.choice(((120, 130, 150), (170, 96, 86), (206, 196, 176), (62, 72, 94), (226, 200, 120))))
    im = im.filter(ImageFilter.GaussianBlur(9))
    d = ImageDraw.Draw(im)
    d.rectangle((0, int(H * .5), W, H), fill=(64, 138, 74))
    for k in range(-200, W, 280):
        d.polygon([(k, H * .5), (k + 140, H * .5), (k + 190, H), (k - 50, H)], fill=(72, 148, 82))
    d.line((0, H * .66, W, H * .62), fill=(230, 238, 230), width=8)
    return im.filter(ImageFilter.GaussianBlur(1.6))


def _print(a) -> np.ndarray:
    a = np.asarray(a)[..., :3]
    if a.dtype != np.uint8:
        a = (np.clip(a, 0, 1) * 255).astype(np.uint8)
    f = np.asarray(Image.fromarray(a).resize((24, 16), Image.BOX), np.float32)
    return (f - f.mean()) / (f.std() + 1)                       # vale más clara, más oscura o borrosa


def _find(a) -> list:
    k = _print(a)
    return min(_seen, key=lambda s: float(np.abs(s[0] - k).mean()))[1] if _seen else []


def install(S) -> tuple:
    W, H = int(S.W * K), int(S.H * K)
    fonts = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets")
    font = next(os.path.join(b, x) for b, _s, fs in os.walk(fonts) for x in fs if x == "Oxanium.ttf")

    def draw(players, seed=0, blur=0.0, dark=1.0) -> bytes:
        r = random.Random(seed)
        im = _field(r, W, H)
        s, faces = 1.0 if len(players) <= 4 else .62, []
        for i, (num, team, x, shut) in sorted(enumerate(players), key=lambda q: q[0] % 2 == 1 and s < 1):
            cy = (204 if s == 1 else 150 + (110 if i % 2 else 40) + 33) * K
            u, cx = 128 * s * K, x * W
            top, wear = cy - .56 * u, S.TEAMS[team][1]
            style, look = ("long", "short", "bun", "short")[num % 4], .5 * (-1) ** i if len(players) > 1 else 0
            skin, hair = num % 5, num * 3 % 6
            D.person(im, cx, top, u, skin, hair, style, wear, 1.0 if (num + seed) % 3 else .3, look, legs=D.mix(wear, (250, 250, 250), .85))
            d = ImageDraw.Draw(im)
            d.text((cx, top + 2.45 * u), str(num), fill="white", anchor="mm", font=ImageFont.truetype(font, int(.72 * u)))
            if shut:
                for a in (-1, 1):
                    ex, ey = cx + (a * .155 + look * .08) * u, top + .575 * u
                    d.ellipse((ex - .1 * u, ey - .065 * u, ex + .1 * u, ey + .06 * u), fill=D.SKINS[skin])
                    d.arc((ex - .08 * u, ey - .06 * u, ex + .08 * u, ey + .04 * u), 20, 160, fill=(60, 34, 28), width=max(2, int(.025 * u)))
            faces.append((((cx - .36 * u) / W, (cy - .45 * u) / H, .72 * u / W, .9 * u / H), shut))
        if blur:
            im = im.filter(ImageFilter.GaussianBlur(blur * K))
        if dark != 1.0:
            im = im.point(lambda v: int(v * dark))
        _seen.append((_print(im), faces))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=90)
        return b.getvalue()

    def detector(rgb, min_score=0.75):  # noqa: ARG001
        h, w = np.asarray(rgb).shape[:2]
        out = [[x * w, y * h, a * w, b * h] + [0.0] * 10 + [0.99] for (x, y, a, b), _shut in _find(rgb)]
        return np.array(out, np.float32).reshape(-1, 15)

    def expressions(rgb01, faces):
        h, w = np.asarray(rgb01).shape[:2]
        known, out = _find(rgb01), []
        for f in faces:
            fx = (f[0] + f[2] / 2) / w
            shut = bool(known) and min(known, key=lambda q: abs(q[0][0] + q[0][2] / 2 - fx))[1]
            out.append({"eyes": 0.1 if shut else 0.95, "smile": 0.5, "mouth": 0, "gaze": 0, "frown": 0, "issues": ["eyes"] if shut else []})
        return out
    S.draw = draw
    return detector, expressions


def last_works(sh, target: str) -> None:
    """Las últimas sesiones que se ven al empezar: inventadas y dibujadas."""
    import time

    from PIL import ImageOps
    from PIL.ImageQt import ImageQt
    from PySide6.QtGui import QPixmap

    from shell_welcome import Recent
    from tools import escenas_dibujadas as D
    c, now = sh.recent_works, time.time()
    rows = []
    for i, (name, kind, n, days) in enumerate((("Boda de Clara y Hugo", "wedding", 1, .1), ("Final de primavera", "sport", 2, 1), ("Noche de verano", "night", 1, 4),
                                               ("Retratos de estudio", "portrait", 3, 9))):
        rows.append(Recent(name, target.capitalize(), target, now - days * 86400, os.path.join("Fotos", name), kind="session", target=target))
        c.pics[rows[-1].path] = QPixmap.fromImage(ImageQt(ImageOps.fit(D.scene(kind, n).convert("RGB"), (600, 400), centering=(.5, .25))).copy())
    c.refresh = lambda *a: None
    c._rows(rows)

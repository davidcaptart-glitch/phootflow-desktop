"""Sesión inventada para «Entrégame 120»: un torneo con jugadores **dibujados** (sin fotos reales) y su análisis hecho.

El lector de caras de verdad no reconoce dibujos: `fake_detector` los encuentra por el color de la piel y
`fake_expressions` sabe si los ojos están cerrados por el tono (`SKIN_OPEN` / `SKIN_SHUT`).
"""
import datetime as dt
import io
import os
import random
import types

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SKIN_OPEN, SKIN_SHUT = (232, 180, 146), (204, 180, 146)
NAMES = ["Marta", "Hugo", "Lucía", "Omar", "Nadia", "Iván", "Sara", "Elena", "Rubén", "Clara", "Dani", "Alba"]
TEAMS = {"t1": ("Sénior femenino", (38, 72, 190)), "t2": ("Sénior masculino", (190, 40, 48)),
         "t3": ("Veteranos", (32, 130, 92))}
W, H = 960, 640


def draw(players, seed=0, blur=0.0, dark=1.0) -> bytes:
    """players = [(número, equipo, x 0..1, ojos cerrados)]. Un pabellón y cada jugador de cuerpo entero."""
    r = random.Random(seed)
    im = Image.new("RGB", (W, H), (34, 42, 78))
    d = ImageDraw.Draw(im)
    for _ in range(170):
        x, y = r.randint(0, W), r.randint(0, 300)
        d.ellipse((x, y, x + 20, y + 20), fill=tuple(r.randint(48, 96) for _ in range(3)))
    d.rectangle((0, 360, W, H), fill=(178, 116, 62))
    d.line((0, 430, W, 400), fill=(236, 214, 180), width=5)
    s = 1.0 if len(players) <= 4 else 0.62
    for i, (num, team, x, shut) in enumerate(players):
        cx, top = int(x * W), int(150 + (0 if s == 1 else (110 if i % 2 else 40)) + r.randint(-12, 12))
        k, f = TEAMS[team][1], lambda v: int(v * s)  # noqa: B023,E731
        skin = SKIN_SHUT if shut else SKIN_OPEN
        d.rectangle((cx - f(48), top + f(108), cx + f(48), top + f(250)), fill=k)
        d.rectangle((cx - f(46), top + f(250), cx + f(46), top + f(320)), fill=tuple(v // 2 for v in k))
        for a in (-1, 1):
            d.rectangle((cx + a * f(28) - f(13), top + f(320), cx + a * f(28) + f(13), top + f(420)), fill=(150, 104, 80))
        d.text((cx - f(16), top + f(150)), str(num), fill="white", font_size=f(48))
        d.ellipse((cx - f(56), top - f(16), cx + f(56), top + f(90)), fill=(58 + num * 7 % 70, 36, 24))
        d.ellipse((cx - f(46), top, cx + f(46), top + f(108)), fill=skin)
        for a in (-1, 1):
            ex, ey = cx + a * f(18), top + f(46)
            if shut:
                d.line((ex - f(9), ey, ex + f(9), ey), fill=(60, 30, 20), width=max(2, f(4)))
            else:
                d.ellipse((ex - f(8), ey - f(7), ex + f(8), ey + f(7)), fill="white")
                d.ellipse((ex - f(4), ey - f(4), ex + f(4), ey + f(4)), fill=(30, 20, 20))
        d.arc((cx - f(20), top + f(58), cx + f(20), top + f(84)), 15, 165, fill=(150, 40, 50), width=max(2, f(4)))
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    if dark != 1.0:
        im = im.point(lambda v: int(v * dark))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=90)
    return b.getvalue()


def small(jpg: bytes, w: int = 360) -> bytes:
    im = Image.open(io.BytesIO(jpg))
    im.thumbnail((w, w))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return b.getvalue()


def fake_detector(rgb, min_score=0.75):
    a = np.asarray(rgb)[..., :3].astype(np.int16)
    m = ((abs(a[..., 1] - 180) < 14) & (abs(a[..., 2] - 146) < 16) & (a[..., 0] > 190)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, _l, st, _c = cv2.connectedComponentsWithStats(m)
    out = [[x, y, w, h] + [0.0] * 10 + [0.99] for x, y, w, h, area in st[1:] if w > 25 and h > 25 and area > 500]
    return np.array(out, np.float32).reshape(-1, 15)


def fake_expressions(rgb01, faces):
    out = []
    for f in faces:
        x, y, w, h = (int(v) for v in f[:4])
        cheek = rgb01[y + int(h * .72):y + int(h * .78), x + int(w * .16):x + int(w * .24), 0].mean() * 255
        shut = cheek < 218
        out.append({"eyes": 0.1 if shut else 0.95, "smile": 0.5, "mouth": 0, "gaze": 0, "frown": 0,
                    "issues": ["eyes"] if shut else []})
    return out


class FakePeople:
    """Lo que la ventana usa de `people.People`."""

    def __init__(self):
        self.names, self.auto, self.assign, self.faces = {}, set(), {}, {}

    def put(self, photo, i, pid, box):
        k = f"{photo}#{i}"
        self.assign[k] = pid
        self.faces[k] = {"box": box, "px": 90, "q": 1.0}

    def groups(self, *_a):
        return list(self.names)

    def index(self):
        import people as PE
        out = {}
        for k, p in self.assign.items():
            out.setdefault(PE.photo_of(k), set()).add(p)
        return out

    def photos_of(self, pid):
        return {k.split('#')[0] for k in self.members(pid)}

    def sample(self, pid):
        return next(iter(self.members(pid)), '')

    def members(self, pid):
        return [k for k, p in self.assign.items() if p == pid]

    def name(self, pid, n=None):
        return self.names.get(pid, f"Persona {n}")


def build(folder: str, n: int = 240, hugo: int = 5):
    """(fotos, personas, {foto: equipo}): `n` fotos en 5 ratos. Hugo sale en `hugo` fotos y solo 2 son buenas."""
    import engine as E
    import people as PE
    assert PE.photo_of("a.jpg#0") == "a.jpg"
    r = random.Random(7)
    os.makedirs(folder, exist_ok=True)
    pp, teams, photos = FakePeople(), {}, []
    pp.names = {f"p{i}": nm for i, nm in enumerate(NAMES)}
    t, h_left, i = dt.datetime(2026, 12, 20, 9, 40), hugo, 0
    cache: dict = {}
    while i < n:
        t += dt.timedelta(seconds=r.randint(30, 150) + (3600 if i and i // (n // 5) != (i - 1) // (n // 5) else 0))
        team = r.choice(list(TEAMS))
        group = r.random() < 0.07
        pool = [x for x in range(12) if x != 1]
        who = r.sample(pool, 9 if group else r.choice([1, 1, 2]))
        if h_left and not group and r.random() < 0.15:
            who, h_left = [1] + who[:1], h_left - 1
            bad = h_left >= 2
        else:
            bad = False
        burst = r.choice([1, 1, 1, 3, 5]) if not bad else 1
        dh = r.getrandbits(64)
        xs = [(j + 0.7) / (len(who) + 0.4) for j in range(len(who))]
        for b in range(min(burst, n - i)):
            shut = [bad and j == 0 or r.random() < (0.12 if burst > 1 else 0.05) for j in range(len(who))]
            blur = 4.0 if burst > 1 and b == 1 else 0.0
            dark = 0.5 if r.random() < 0.05 else 1.0
            sig = (tuple(who), tuple(shut), blur, dark, team, i % 9)
            jpg = cache.get(sig) or cache.setdefault(sig, draw([(w + 4, team, x, s) for w, x, s in zip(who, xs, shut)],
                                                              i % 9, blur, dark))
            name = f"IMG_{i:04d}"
            path = os.path.join(folder, name + ".jpg")
            with open(path, "wb") as f:
                f.write(jpg)
            photos.append(E.Photo(
                path, name=name, when=t + dt.timedelta(seconds=b), thumb=small(jpg), preview=jpg, faces=len(who),
                sharp=(12 if blur else 60) + r.random() * 30, face_sharp=(8 if blur else 60) + r.random() * 30,
                crops={"Original": (0.0, 0.0, 1.0, 1.0)}, best="Original",
                eyes_open=0.1 if any(shut) and len(who) < 4 else 0.95, dhash=dh ^ (1 << b), aspect=1.5,
                keep=r.random() > 0.12 or 1 in who, fav=r.random() < 0.03,
                fix=(["caras"] if blur else []) + (["luz"] if dark < 1 else []), meta={"Model": "Prueba"}))
            s = 1.0 if len(who) <= 4 else 0.62
            for j, (w, x) in enumerate(zip(who, xs)):
                cy = 204 if s == 1 else 150 + (110 if j % 2 else 40) + 33
                pp.put(name + ".jpg", j, f"p{w}", ((x * W - 46 * s) / W, (cy - 54 * s) / H, (x * W + 46 * s) / W,
                                                  (cy + 54 * s) / H))
            teams[name + ".jpg"] = team
            i += 1
            if i >= n:
                break
    return photos, pp, teams


def open_in(m, folder: str, n: int = 240, **kw):
    """Deja la sesión analizada en la ventana de Events (sin analizar nada)."""
    import sports.assign as SA
    photos, pp, teams = build(folder, n, **kw)
    m.src.setText(folder)
    m.out.setText(os.path.join(folder, "Editadas"))
    m.autosave = True
    m.photos = photos
    m.people_bar.rebuild = lambda *_a, **_k: None       # las personas son las dibujadas, no las de un análisis
    m.people_bar.people = pp
    from people_ui import FaceCache
    m.people_bar._cache = FaceCache(photos)
    doc = SA.empty("", "ev")
    for k, t in teams.items():
        SA.set_manual(doc, k, "team", t)
    SA.save(m.out_dir(), doc)
    m.fill_grid()
    return types.SimpleNamespace(photos=photos, people=pp, teams=teams)

"""Cartel plano → diseño editable de GRAPHICS (D-445, D-510). Motor sin ventanas ni Qt; las letras parecidas y su medida, en `flat_fonts`.

Una imagen con sus textos pintados se convierte en: el fondo rehecho debajo de cada texto + los textos como piezas (`Piece`) que se repasan y luego se crean.
- `open_image` (nunca escribe en el original), `guess_corners` + `straighten` si es la foto de un cartel.
- `read_poster`: lee dos veces y compara (lo que no sale igual queda dudoso), más unas reglas para precios, fechas y signos raros. **Habrá fallos sin
  marcar**: la pantalla lo dice siempre (`CARE`).
- `hand_piece`: un texto marcado a mano. `clean`: el fondo sin los textos (liso o degradado, exacto; si no, LaMa si ya está bajado; si no, relleno simple).
- `build`: el diseño nuevo, con la imagen del fondo en `<diseños>/carteles/`."""
from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass, field

import cv2
import numpy as np

MAX_SIDE = 4000                       # el diseño, como mucho, de este lado
CARE = "Puede haber fallos sin marcar. Repasa fechas, horas y precios."
TWICE, ONCE, PRICE, DATE, ODD, HAND = "twice", "once", "price", "date", "odd", "hand"
WHY = {TWICE: "Lo he leído dos veces y no sale lo mismo", PRICE: "Parece un precio", DATE: "Parece un número", ODD: "Hay un signo raro",
       ONCE: "Solo lo he visto una vez: puede ser un dibujo", HAND: "Aquí no he podido leer nada"}


class Cancelled(Exception):
    pass


@dataclass
class Doubt:
    a: int                            # del carácter a al b de `Piece.text`
    b: int
    why: str
    hint: str = ""                    # lo que podría poner


@dataclass
class Piece:
    text: str
    cx: float                         # centro, ancho, alto y giro (grados, como las agujas del reloj) en píxeles de la imagen
    cy: float
    w: float
    h: float
    rot: float = 0.0
    rows: list = field(default_factory=list)      # la tinta de cada línea: x0, y0, x1, y1 desde la esquina de la caja
    color: str = "#000000"
    align: str = "left"
    doubts: list = field(default_factory=list)
    keep: bool = False                # se queda en la imagen, como está
    seen: bool = False                # la persona ha dicho «Está bien»
    hand: bool = False                # lo ha marcado la persona
    ghost: bool = False               # solo salió en una de las lecturas: puede ser un dibujo, y se queda en la imagen mientras nadie diga que es texto
    font: tuple = ()                  # familia, negrita, cursiva
    fonts: list = field(default_factory=list)     # las tres más parecidas
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def pending(self) -> bool:
        return not self.keep and not self.seen and (bool(self.doubts) or not self.text.strip())

    def stays(self) -> bool:
        """No pasa al diseño como texto: se queda pintado en el fondo."""
        return self.keep or not self.text.strip() or self.ghost and not self.seen

    def corners(self) -> np.ndarray:
        """Las cuatro esquinas en la imagen."""
        r = np.deg2rad(self.rot)
        c, s = np.cos(r), np.sin(r)
        q = np.float32([[-self.w, -self.h], [self.w, -self.h], [self.w, self.h], [-self.w, self.h]]) / 2
        return np.float32([[self.cx + x * c - y * s, self.cy + x * s + y * c] for x, y in q])


# ------------------------------------------------------------------ la imagen
def open_image(path: str) -> tuple[np.ndarray, bool]:
    """(BGR derecha y a tamaño de trabajo, si la hizo una cámara). Lo transparente, sobre blanco."""
    from PIL import Image, ImageOps

    import engine  # noqa: F401 - registra HEIC en Pillow si está
    with Image.open(path) as im:
        ex = im.getexif()
        camera = bool(str(ex.get(271) or "").strip() or str(ex.get(272) or "").strip())
        im.draft("RGB", (MAX_SIDE, MAX_SIDE)) if im.format == "JPEG" else None
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
            im = im.convert("RGBA")
            back = Image.new("RGBA", im.size, "white")
            back.alpha_composite(im)
            im = back
        im = im.convert("RGB")
        if max(im.size) > MAX_SIDE:
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR), camera


def order(q) -> np.ndarray:
    """Cuatro puntos en orden: arriba izquierda, arriba derecha, abajo derecha, abajo izquierda."""
    q = np.float32(q).reshape(4, 2)
    q = q[np.argsort(np.arctan2(*(q - q.mean(0)).T[::-1]))]
    return np.roll(q, -int(np.argmin(q.sum(1))), axis=0)


def _sides(pts: np.ndarray, q: np.ndarray) -> np.ndarray | None:
    """Las esquinas por donde se cruzan los lados de verdad: unas esquinas redondas no los tuercen. None si no son rectas."""
    full = np.concatenate([np.linspace(a, b, max(2, int(np.hypot(*(b - a))))) for a, b in zip(pts.astype(float), np.roll(pts, -1, 0).astype(float))])
    lines = []
    for i in range(4):
        a, d = q[i], q[(i + 1) % 4] - q[i]
        n = float(np.hypot(*d))
        d = d / max(n, 1e-6)
        t, off = (full - a) @ d, (full - a) @ np.array([-d[1], d[0]])
        on = full[(t > .15 * n) & (t < .85 * n) & (np.abs(off) < .04 * n + 3)]
        if len(on) < .5 * n:
            return None
        vx, vy, x, y = cv2.fitLine(on.astype(np.float32), cv2.DIST_HUBER, 0, .01, .01).ravel()
        if np.percentile(np.abs((on - [x, y]) @ np.array([-vy, vx])), 90) > .012 * n + 1:
            return None
        lines.append(np.array([vy, -vx, vx * y - vy * x]))
    out = []
    for i in range(4):
        x, y, w = np.cross(lines[i - 1], lines[i])
        if abs(w) < 1e-6:
            return None
        out.append((x / w, y / w))
    return np.float32(out)


def guess_corners(bgr: np.ndarray) -> np.ndarray | None:
    """Las esquinas del cartel si la imagen es la foto de uno: un cuadrilátero grande, torcido y con pared alrededor. None si no lo parece."""
    h, w = bgr.shape[:2]
    k = 700 / max(h, w)
    g = cv2.GaussianBlur(cv2.resize(bgr, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), (0, 0), 1.6)
    H, W = g.shape[:2]
    best = None
    for ch in (*cv2.split(g), cv2.cvtColor(g, cv2.COLOR_BGR2HSV)[..., 1]):
        for lo, hi in ((25, 70), (60, 150)):
            e = cv2.dilate(cv2.Canny(ch, lo, hi), np.ones((3, 3), np.uint8))
            for c in cv2.findContours(e, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
                a = cv2.contourArea(c)
                if a < .15 * H * W or a > .93 * H * W:
                    continue
                p = cv2.approxPolyDP(cv2.convexHull(c), .02 * cv2.arcLength(c, True), True)
                if len(p) == 4 and a > .9 * cv2.contourArea(p) and (best is None or a > best[0]):
                    q = _sides(c.reshape(-1, 2), order(p))
                    best = (a, q) if q is not None else best
    if best is None:
        return None
    q = best[1]
    m = .012 * max(H, W)
    if sum((q[:, 0] < m) | (q[:, 1] < m) | (q[:, 0] > W - m) | (q[:, 1] > H - m)) >= 2:         # pegado al borde: es el propio cartel
        return None
    d = np.roll(q, -1, 0) - q
    slant = [abs(d[0][1] / (d[0][0] or 1)), abs(d[1][0] / (d[1][1] or 1)), abs(d[2][1] / (d[2][0] or 1)), abs(d[3][0] / (d[3][1] or 1))]
    if max(slant) < .02:                                                                           # un recuadro derecho es parte del dibujo
        return None
    return q / k


def straighten(bgr: np.ndarray, corners) -> np.ndarray:
    """El cartel de frente. La proporción sale de sus lados: en una foto muy de lado es aproximada."""
    q = order(corners)
    side = lambda i, j: float(np.hypot(*(q[i] - q[j])))                      # noqa: E731
    w, h = max(40, round(max(side(0, 1), side(3, 2)))), max(40, round(max(side(0, 3), side(1, 2))))
    M = cv2.getPerspectiveTransform(q, np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    return cv2.warpPerspective(bgr, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


# ------------------------------------------------------------------ leer
MONTHS = r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre|diciembre)"
_AS_NUM = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8", "Z": "2", "t": "1"})
_AS_WORD = str.maketrans({"0": "o", "1": "l", "5": "s", "8": "B"})


_BEFORE_TEN = set("de a en con por para hasta desde solo sólo los las unos unas día y o cada son hace más entre tras otros otras hay calle planta sala mesa "
                  "tiene tienes total los casi mínimo máximo".split())


def norm(s: str) -> str:
    return re.sub(r"[^\w€%&+]", "", s.lower())


def rules(text: str) -> list[Doubt]:
    """Lo que huele a mal leído: precios, fechas, cifras con letras y signos en medio de una palabra."""
    out = []

    def add(a, b, why, hint):
        if not any(a < d.b and d.a < b for d in out):
            out.append(Doubt(a, b, why, hint))
    for m in re.finditer(r"(?<![\w.,])\d+(?:[.,]\d{1,2})?\s*([eEcCÉé£¢])(?![\w€])", text):
        add(m.start(1), m.end(1), PRICE, "€")
    for m in re.finditer(r"(?<![\w])([Il|])(?=\s+(?:de\s+" + MONTHS + r"|al\s+\d))", text, re.I):
        if m.group(1) != "i":
            add(m.start(1), m.end(1), DATE, "1")
    for m in re.finditer(r"\b10(?=\s+(?:que|más|mismo|mejor|demás|de siempre)\b)", text):
        add(m.start(), m.end(), ODD, "lo")
    for m in re.finditer(r"\b([^\W\d]+) (10)(?=\s+[a-záéíóú])", text):        # «el café 10 ponemos nosotros»; «de 10 años» está bien
        if m.group(1).lower() not in _BEFORE_TEN:
            add(m.start(2), m.end(2), ODD, "lo")
    for m in re.finditer(r"(?<=\d )(0)(?= \d)", text):           # «3 0 4»
        add(m.start(1), m.end(1), ODD, "o")
    for m in re.finditer(r"(?<!\S)(['‘’`´])(?=\w)", text):
        add(m.start(1), m.end(1), ODD, "¡" if "!" in text[m.end():] else "¿" if "?" in text[m.end():] else "")
    for m in re.finditer(r"[^\s·•()«»\"“”–-]+", text):
        t = m.group().strip(".,;:!¡?¿")
        a = m.start() + m.group().find(t) if t else m.start()
        if t[:1] in ("/", "\\"):
            add(a, a + len(t), ODD, "")
        if not t or t[0] == "#" or "@" in t or "/" in t or "www" in t.lower() or re.search(r"\.\w{2,4}$", t):
            continue
        num, let = sum(c.isdigit() for c in t), sum(c.isalpha() for c in t)
        if num and let and not re.fullmatch(r"(?:\d+[.,:]?\d*\s?(?:h|H|hs?|km|kg|g|ml|cl|l|L|cm|mm|m|min|x|X|K|º|ª|er|ro|D|px|GB|MP|s|W|V|€)|\d+[xX]\d+|[A-Z]{1,3}-?\d+\w?|\d+[A-Z])", t):
            fix = t.translate(_AS_NUM) if num >= let else t.translate(_AS_WORD)
            add(a, a + len(t), DATE if num >= let else ODD, fix if fix != t and (num >= let or fix.isalpha()) else "")
        elif re.search(r"\w[;|~^_\\{}<>=*,:]\w", t) and let >= 2 and not num:
            add(a, a + len(t), ODD, "")
        elif re.search(r"[|~^_\\{}<>=]", t):
            add(a, a + len(t), ODD, "")
        elif re.search(r"[a-záéíóúñ][A-ZÁÉÍÓÚÑ][a-záéíóúñ]*[a-záéíóúñ]?$", t) and not t[:1].isupper():
            add(a, a + len(t), ODD, "")
    return sorted(out, key=lambda d: d.a)


def _big(im, k: float, blur: float = 0.0):
    out = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC) if k != 1 else im
    return cv2.GaussianBlur(out, (0, 0), blur) if blur else out


def turn(im: np.ndarray, angle: float) -> tuple[np.ndarray, np.ndarray]:
    """La imagen girada `angle` grados en contra de las agujas, entera, y la matriz que devuelve sus puntos a la de partida."""
    h, w = im.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
    c, s = abs(m[0, 0]), abs(m[0, 1])
    W, H = int(h * s + w * c), int(h * c + w * s)
    m[:, 2] += [(W - w) / 2, (H - h) / 2]
    return cv2.warpAffine(im, m, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), cv2.invertAffineTransform(m)


def _split(line) -> list[list]:
    """Una línea que en realidad son varias columnas («Qué      18 retratos»)."""
    out = [[line[0]]]
    for a, b in zip(line, line[1:]):
        gap = b.box[0] - (a.box[0] + a.box[2])
        (out.append([b]) if gap > 1.5 * max(a.box[3], b.box[3]) else out[-1].append(b))
    return out


def _bb(ws) -> tuple:
    x0, y0 = min(w.box[0] for w in ws), min(w.box[1] for w in ws)
    return x0, y0, max(w.box[0] + w.box[2] for w in ws), max(w.box[1] + w.box[3] for w in ws)


def _cover(a, b) -> float:
    """Qué parte de `a` tapa `b`."""
    x = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return x / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))


def _good(ws, strict: bool) -> bool:
    t = "".join(w.text for w in ws)
    n = sum(c.isalnum() for c in t)
    if strict:                        # sacado de una imagen forzada: solo si parece una palabra
        return n >= 4 and n >= .8 * len(t) and sum(c.lower() in "aeiouáéíóú" for c in t) >= n * .2
    return n >= 2 or t[:1].isdigit()


def _clean(t: str) -> bool:
    """Parece una palabra o una cifra de verdad, no un dibujo leído como letras."""
    return bool(re.fullmatch(r"[¿¡(«]?(?:[^\W\d_]{3,}|\d{2,4}|\d{1,2}[:.,]\d{2}|\d+\s?€)[.,:;!?)»]?", t)) and (any(c.isdigit() for c in t) or bool(re.search("[aeiouáéíóú]", t.lower())))


def _mix(a, b, *more):
    """Las líneas de la primera lectura con sus dudas, más las que solo salieron en otra. → [(palabras, {palabra: lo que leyó la segunda})…]"""
    out = []
    bw = [w for ln in b for w in ln]
    for ln in a:
        if not _good(ln, False):
            continue
        bad = {}
        for i, w in enumerate(ln):
            x, y, ww, hh = w.box
            same = [v for v in bw if _cover((v.box[0], v.box[1], v.box[0] + v.box[2], v.box[1] + v.box[3]), (x, y, x + ww, y + hh)) > .5]
            other = " ".join(v.text for v in sorted(same, key=lambda v: v.box[0]))
            if norm(other) != norm(w.text):
                bad[i] = other
        out.append((ln, bad))
    for n, extra in enumerate((b, *more)):
        for ln in extra:
            if _good(ln, n > 0 or len(ln) == 1) and all(_cover(_bb(ln), _bb(o)) < .3 and _cover(_bb(o), _bb(ln)) < .3 for o, _d in out):
                out.append((ln, dict.fromkeys(range(len(ln)), "")))
    return out


def _long(r) -> int:
    return sum(sum(c.isalpha() for c in w.text) > 2 for ln in r.lines for w in ln)


def read_poster(bgr: np.ndarray, rd, progress=None, cancelled=None) -> tuple[np.ndarray, list[Piece], int]:
    """(la imagen —girada si estaba de lado—, sus textos, cuánto se ha girado: 0, 90, 180 o −90). `rd` = `flat_reader.reader()`."""
    from flat_reader import Word

    def step(n):
        if cancelled is not None and cancelled():
            raise Cancelled()
        if progress is not None:
            progress(n, 5)
    step(0)
    k = min(2.5, max(1.0, 1500 / max(bgr.shape[:2]))) if max(bgr.shape[:2]) < 900 else 1.0
    base, turned = _big(bgr, k), 0
    first = rd.read(base)
    if _long(first) < 4:                                       # ¿de lado o del revés?
        found = [(1.3 * _long(first), 0, first)]
        for r, code in ((90, cv2.ROTATE_90_CLOCKWISE), (-90, cv2.ROTATE_90_COUNTERCLOCKWISE), (180, cv2.ROTATE_180)):
            step(1)
            x = rd.read(cv2.rotate(base, code))
            found.append((_long(x), r, x))
        n, turned, first = max(found, key=lambda f: f[0])
        if turned:
            code = {90: cv2.ROTATE_90_CLOCKWISE, -90: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180}[turned]
            bgr, base = cv2.rotate(bgr, code), cv2.rotate(base, code)
    step(2)
    angle, back = 0.0, None
    if 1.0 <= abs(first.angle) <= 40:                          # letra inclinada: se endereza para leer y cada texto conserva su giro
        up, m = turn(base, first.angle)
        x = rd.read(up)
        if _long(x) >= _long(first):
            angle, back, base, first = first.angle, m, up, x
    step(3)
    f = 1.45
    second = rd.read(_big(base, f, .8))
    step(4)
    gray = cv2.cvtColor(base, cv2.COLOR_BGR2GRAY)
    n = max(15, round(max(gray.shape) * .055)) | 1
    hat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (n, n)))      # letra clara sobre una foto
    third = rd.read(cv2.cvtColor(255 - cv2.normalize(hat, None, 0, 255, cv2.NORM_MINMAX), cv2.COLOR_GRAY2BGR))
    step(5)
    cols = lambda r, f=1.0: [p for ln in r.lines for p in _split([Word(w.text, tuple(v / f for v in w.box)) for w in ln])]      # noqa: E731
    lines = _mix(cols(first), cols(second, f), cols(third))
    pieces = [_piece(base, g, k, angle, back) for g in _groups(base, lines)]
    return bgr, [p for p in pieces if p is not None], turned


# ------------------------------------------------------------------ la tinta
def ink(patch: np.ndarray, core: tuple | None = None) -> tuple[np.ndarray, np.ndarray, str]:
    """(la tinta 0/1, todo lo que hay que tapar 0/1, el color de la letra) de un recorte con texto; `core` = donde el lector vio las letras."""
    h, w = patch.shape[:2]
    lab = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).astype(np.float32)
    x0, y0, x1, y1 = core or (w * .06, h * .1, w * .94, h * .9)
    edge = np.ones((h, w), bool)
    edge[max(0, int(y0)):int(np.ceil(y1)), max(0, int(x0)):int(np.ceil(x1))] = False
    if edge.sum() < 30:
        edge[:] = False
        edge[[0, -1]] = edge[:, [0, -1]] = True
    d = np.linalg.norm(lab - np.median(lab[edge], 0), axis=2)
    d8 = np.clip(d, 0, 255).astype(np.uint8)
    cut, _ = cv2.threshold(d8[max(0, int(y0)):int(np.ceil(y1)), max(0, int(x0)):int(np.ceil(x1))], 0, 255, cv2.THRESH_OTSU)
    cut = max(9.0, cut)
    m, out = _inside((d8 > cut).astype(np.uint8), (x0, y0, x1, y1))
    if out > .04 * h * w:                                       # hay un dibujo que entra desde fuera: las letras, por su color, sin él
        m, near_of = _by_colour(lab, (d8 > cut), (x0, y0, x1, y1), m)
        d8 = np.minimum(d8, near_of)
    if m.any():
        core_px = cv2.erode(m, np.ones((3, 3), np.uint8)) > 0
        core_px = core_px if core_px.sum() > 20 else m > 0
        top = core_px & (d >= np.percentile(d[core_px], 40))
        b, g, r = (int(round(v)) for v in np.median(patch[top], 0))
    else:
        b, g, r = 0, 0, 0
    weak = (d8 > max(5.0, cut * .3)).astype(np.uint8)
    rad = max(2, round((y1 - y0) * .05))
    near = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rad + 1, 2 * rad + 1)))
    hide = cv2.dilate(cv2.max(m, cv2.min(weak, near)), np.ones((3, 3), np.uint8), iterations=2 if rad > 2 else 1)
    return m, hide, f"#{r:02X}{g:02X}{b:02X}"


def _inside(m: np.ndarray, core) -> tuple[np.ndarray, int]:
    """Las manchas que están donde el lector vio las letras, y cuántos píxeles tenían las que vienen de fuera (el borde de una foto, un marco)."""
    x0, y0, x1, y1 = core
    H, W = m.shape
    n, lb, st, _c = cv2.connectedComponentsWithStats(m, connectivity=8)
    good, lost = np.zeros(n, np.uint8), 0
    for i in range(1, n):
        a, b, cw, ch, area = st[i]
        inside = max(0, min(a + cw, x1) - max(a, x0)) * max(0, min(b + ch, y1) - max(b, y0)) / max(1, cw * ch)
        edge = a <= 0 or b <= 0 or a + cw >= W or b + ch >= H
        good[i] = area >= 3 and inside >= (.97 if edge else .6)
        lost += 0 if good[i] else int(area)
    return good[lb], lost


def _by_colour(lab, on, core, before) -> tuple[np.ndarray, np.ndarray]:
    """(la tinta, 255 donde el color es el suyo): se separa lo que no es fondo en colores y vale el que más llena el sitio de las letras sin salirse."""
    px = lab[on]
    if len(px) < 60:
        return before, np.full(on.shape, 255, np.uint8)
    cv2.setRNGSeed(3)
    _e, _l, mid = cv2.kmeans(px[::max(1, len(px) // 20000)], 4, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, .5), 2, cv2.KMEANS_PP_CENTERS)
    who = np.argmin(((lab[..., None, :] - mid) ** 2).sum(-1), -1)
    best = None
    for i in range(len(mid)):
        m = (on & (who == i)).astype(np.uint8)
        total = int(m.sum())
        got, _lost = _inside(m, core)
        n = int(got.sum())
        if total and (best is None or n * n / total > best[0]):
            best = n * n / total, got, mid[i]
    far = np.linalg.norm(lab - best[2], axis=2)
    return best[1], np.where(far < 45, 255, 0).astype(np.uint8)


def _far(a: str, b: str) -> float:
    x, y = (np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], float) for c in (a, b))
    return float(np.linalg.norm(x - y))


def _lost_euro(im, ws, box, col: str, lines) -> tuple | None:
    """Un signo suelto justo detrás de una cifra, de su color y de su alto, que el lector no ha visto: suele ser el «€». → x, y, ancho, alto."""
    H, W = im.shape[:2]
    x1, y0, y1 = int(box[2]), int(box[1]), int(np.ceil(box[3]))
    h = y1 - y0
    a, b, c, d = x1 + 1, max(0, y0 - h // 4), min(W, int(x1 + 2.6 * h)), min(H, y1 + h // 4)
    if h < 8 or c - a < .4 * h or any(o is not ws and _cover((a, y0, a + 1.4 * h, y1), _bb(o)) > .05 for o, _b in lines):
        return None
    want = np.array([int(col[i:i + 2], 16) for i in (5, 3, 1)], np.float32)
    m = (np.linalg.norm(im[b:d, a:c].astype(np.float32) - want, axis=2) < 70).astype(np.uint8)
    n, _lb, st, _c = cv2.connectedComponentsWithStats(m, connectivity=8)
    big = sorted((s for s in st[1:] if s[3] > .25 * h), key=lambda s: s[0])
    if not big or not .5 * h < big[0][3] < 1.25 * h or not .35 * h < big[0][2] < 1.15 * h or big[0][0] > .75 * h:
        return None
    if len(big) > 1 and big[1][0] < big[0][0] + big[0][2] + .6 * h:              # detrás hay más: es otra palabra
        return None
    return a + big[0][0], b + big[0][1], big[0][2], big[0][3]


def _ems(t: str) -> float:
    """Lo ancho que es un texto en cuerpos de letra, a ojo: para saber si dos líneas son del mismo tamaño aunque una no tenga letras altas."""
    return max(.3, sum(.27 if c in " iljtfr.,:;'|!¡()·" else .85 if c in "mwMW@" else .66 if c.isupper() else .53 for c in t))


def _groups(im, lines) -> list[list]:
    """Líneas seguidas, del mismo tamaño y color y con el mismo borde = un solo texto."""
    H, W = im.shape[:2]
    todo = []
    for ws, bad in lines:
        x0, y0, x1, y1 = _bb(ws)
        hh = y1 - y0
        a, b = max(0, int(x0 - .35 * hh)), max(0, int(y0 - .3 * hh))
        patch = im[b:min(H, int(y1 + .3 * hh) + 1), a:min(W, int(x1 + .35 * hh) + 1)]
        if min(patch.shape[:2]) < 4:
            continue
        core = (x0 - a - .12 * hh, y0 - b - .12 * hh, x1 - a + .12 * hh, y1 - b + .12 * hh)
        m, _hide, col = ink(patch, core)
        ys, xs = np.nonzero(m)
        box = (a + xs.min(), b + ys.min(), a + xs.max() + 1, b + ys.max() + 1) if len(xs) else (x0, y0, x1, y1)
        if box[2] - box[0] < .5 * (x1 - x0) or box[3] - box[1] < .4 * hh:
            box = (x0, y0, x1, y1)
        euro = _lost_euro(im, ws, box, col, lines) if ws[-1].text[-1:].isdigit() else None
        if euro is not None:
            ws, bad = [*ws, type(ws[-1])("€", tuple(float(v) for v in euro))], {**bad, len(ws): "€"}
            box = (box[0], min(box[1], euro[1]), euro[0] + euro[2], max(box[3], euro[1] + euro[3]))
        todo.append({"ws": ws, "bad": bad, "box": tuple(float(v) for v in box), "ocr": (x0, y0, x1, y1), "col": col,
                     "em": (x1 - x0) / _ems(" ".join(w.text for w in ws))})
    todo.sort(key=lambda o: (o["ocr"][1], o["ocr"][0]))
    out: list[list] = []
    for o in todo:
        x0, y0, x1, y1 = o["ocr"]
        for g in reversed(out):
            p = g[-1]
            a0, b0, a1, b1 = p["ocr"]
            hh = min(y1 - y0, b1 - b0)
            step_ = g[-1]["ocr"][1] - g[-2]["ocr"][1] if len(g) > 1 else None
            if not .8 < o["em"] / p["em"] < 1.25 or not .68 < (y1 - y0) / max(1, b1 - b0) < 1.47 or not -.25 * hh < y0 - b1 < 1.0 * hh or _far(o["col"], p["col"]) > 60:
                continue
            if step_ is not None and abs((y0 - b0) - step_) > .3 * hh:
                continue
            left, mid, right = abs(x0 - a0), abs((x0 + x1 - a0 - a1) / 2), abs(x1 - a1)
            if min(left, mid, right) < .4 * hh:
                g.append(o)
                break
        else:
            out.append([o])
    return out


def _piece(im, g: list, k: float, angle: float, back) -> Piece | None:
    text, doubts = "", []
    ghost = all(len(o["bad"]) == len(o["ws"]) and not any(o["bad"].values()) and not all(_clean(w.text) for w in o["ws"]) for o in g)
    for i, o in enumerate(g):
        at = len(text) + (1 if i else 0)
        text += ("\n" if i else "") + " ".join(w.text.replace("•", "·") for w in o["ws"])
        pos = at
        for n, w in enumerate(o["ws"]):
            if n in o["bad"]:
                doubts.append(Doubt(pos, pos + len(w.text), ONCE if ghost else TWICE, o["bad"][n] if norm(o["bad"][n]) else ""))
            pos += len(w.text) + 1
    if not text.strip():
        return None
    lost = [d for d in doubts if text[d.a:d.b] == "€" and d.why != ONCE]
    for d in lost:
        d.why, d.hint = PRICE, ""
    seen = rules(text)                                         # la regla sabe decir qué podría ser: gana a «no sale lo mismo»
    doubts = sorted(seen + [d for d in doubts if not any(d.a < r.b and r.a < d.b for r in seen)], key=lambda d: d.a)
    boxes = [o["box"] for o in g]
    x0, y0, x1, y1 = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if back is not None:
        cx, cy = back @ np.array([cx, cy, 1.0])
    rows = [tuple(v / k for v in (b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0)) for b in boxes]
    longest = max(g, key=lambda o: o["box"][2] - o["box"][0])
    return Piece(text, cx / k, cy / k, (x1 - x0) / k, (y1 - y0) / k, angle, rows, longest["col"], _align(boxes, im.shape[1]), doubts, ghost=ghost)


def _align(boxes, width: float) -> str:
    hh = np.mean([b[3] - b[1] for b in boxes])
    if len(boxes) == 1:
        x0, _, x1, _ = boxes[0]
        return "center" if abs((x0 + x1) / 2 - width / 2) < .02 * width else "right" if width - x1 < .1 * width < x0 - .2 * width else "left"
    sp = {n: np.ptp([f(b) for b in boxes]) for n, f in (("left", lambda b: b[0]), ("center", lambda b: (b[0] + b[2]) / 2), ("right", lambda b: b[2]))}
    return "left" if sp["left"] < .25 * hh else min(sp, key=sp.get)


# ------------------------------------------------------------------ una pieza
def crop(bgr: np.ndarray, p: Piece, pad: float = 0.0) -> np.ndarray:
    """La pieza derecha, con `pad` píxeles de aire."""
    W, H = max(2, round(p.w + 2 * pad)), max(2, round(p.h + 2 * pad))
    return cv2.warpAffine(bgr, _to(p, W, H), (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _to(p: Piece, W: int, H: int) -> np.ndarray:
    r = np.deg2rad(p.rot)
    c, s = np.cos(r), np.sin(r)
    return np.float64([[c, s, W / 2 - c * p.cx - s * p.cy], [-s, c, H / 2 + s * p.cx - c * p.cy]])


def pad_of(p: Piece) -> float:
    return max(5.0, .3 * (np.mean([r[3] - r[1] for r in p.rows]) if p.rows else p.h))


def hand_piece(bgr: np.ndarray, box: tuple, rd=None) -> Piece | None:
    """Un texto marcado con un recuadro (x0, y0, x1, y1). Si el lector saca algo de ahí se propone, dudoso; si no, queda en blanco para escribirlo."""
    H, W = bgr.shape[:2]
    x0, x1 = sorted((min(max(0, box[0]), W), min(max(0, box[2]), W)))
    y0, y1 = sorted((min(max(0, box[1]), H), min(max(0, box[3]), H)))
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    im = bgr[int(y0):int(np.ceil(y1)), int(x0):int(np.ceil(x1))]
    m, _hide, col = ink(im)
    rows = _rows(m)
    if not rows:
        rows = [(0.0, 0.0, float(im.shape[1]), float(im.shape[0]))]
    a, b = min(r[0] for r in rows), min(r[1] for r in rows)
    c, d = max(r[2] for r in rows), max(r[3] for r in rows)
    text = ""
    if rd is not None and not rd.why():
        big = _big(im, max(1.0, min(3.0, 400 / max(1, min(im.shape[:2])))))
        pad = max(20, big.shape[0] // 6)
        r = rd.read(cv2.copyMakeBorder(big, pad, pad, pad, pad, cv2.BORDER_REPLICATE))
        text = "\n".join(" ".join(w.text for w in ln) for ln in r.lines if _good(ln, False))
    boxes = [(x0 + r[0], 0, x0 + r[2], r[3] - r[1]) for r in rows]
    p = Piece(text, int(x0) + (a + c) / 2, int(y0) + (b + d) / 2, c - a, d - b, 0.0, [(r[0] - a, r[1] - b, r[2] - a, r[3] - b) for r in rows], col,
              _align(boxes, W), hand=True)
    p.doubts = [Doubt(0, len(text), HAND)]
    return p


def _rows(m: np.ndarray) -> list[tuple]:
    """Las líneas de una tinta: franjas con algo, sin partir la tilde ni el punto de la i."""
    on = m.sum(1) > 0
    runs, start = [], None
    for y, v in enumerate([*on, False]):
        if v and start is None:
            start = y
        elif not v and start is not None:
            runs.append([start, y])
            start = None
    if not runs:
        return []
    tall = max(b - a for a, b in runs)
    out = []
    for a, b in runs:
        if out and (b - a < .4 * tall or out[-1][1] - out[-1][0] < .4 * tall) and a - out[-1][1] < .35 * tall:
            out[-1][1] = b
        elif b - a >= .12 * tall:
            out.append([a, b])
    got = []
    for a, b in out:
        xs = np.nonzero(m[a:b].sum(0))[0]
        got.append((float(xs.min()), float(a), float(xs.max() + 1), float(b)))
    return got


def retext(p: Piece, text: str) -> None:
    """La persona escribe: lo que ha cambiado deja de ser dudoso; lo demás sigue en su sitio."""
    if text == p.text:
        return
    n = 0
    while n < min(len(text), len(p.text)) and text[n] == p.text[n]:
        n += 1
    m = 0
    while m < min(len(text), len(p.text)) - n and text[-1 - m] == p.text[-1 - m]:
        m += 1
    end, move = len(p.text) - m, len(text) - len(p.text)
    keep = []
    for d in p.doubts:
        if d.why == HAND:
            continue
        if d.b <= n:
            keep.append(d)
        elif d.a >= end:
            keep.append(Doubt(d.a + move, d.b + move, d.why, d.hint))
    p.text, p.doubts, p.ghost = text, keep, False


def take_hint(p: Piece, d: Doubt) -> None:
    """«¿Es 8,50 €?» → sí."""
    retext(p, p.text[:d.a] + d.hint + p.text[d.b:])


# ------------------------------------------------------------------ el fondo
def hide_mask(bgr: np.ndarray, p: Piece) -> tuple[np.ndarray, tuple]:
    """Lo que hay que tapar de una pieza: (0/1 a su trozo de la imagen, x0, y0, x1, y1)."""
    H, W = bgr.shape[:2]
    pad = pad_of(p)
    im = crop(bgr, p, pad)
    off = pad * .55
    _m, hide, _c = ink(im, (pad - off, pad - off, im.shape[1] - pad + off, im.shape[0] - pad + off))
    q = Piece("", p.cx, p.cy, im.shape[1], im.shape[0], p.rot).corners()
    x0, y0 = np.floor(q.min(0)).astype(int).clip(0)
    x1, y1 = np.ceil(q.max(0)).astype(int)
    x1, y1 = min(W, x1), min(H, y1)
    back = cv2.invertAffineTransform(_to(p, im.shape[1], im.shape[0]))
    back[:, 2] -= [x0, y0]
    full = cv2.warpAffine(hide * 255, back, (max(1, x1 - x0), max(1, y1 - y0)), flags=cv2.INTER_LINEAR)
    return (full > 60).astype(np.uint8), (x0, y0, x1, y1)


def _near(m: np.ndarray, box: tuple) -> tuple[np.ndarray, tuple]:
    """El mismo trozo, ceñido a lo que se tapa: lo que hay más allá no decide si el fondo es liso."""
    if not m.any():
        return m, box
    ys, xs = np.nonzero(m)
    a, b, c, d = max(0, xs.min() - 4), max(0, ys.min() - 4), min(m.shape[1], xs.max() + 5), min(m.shape[0], ys.max() + 5)
    return m[b:d, a:c], (box[0] + a, box[1] + b, box[0] + c, box[1] + d)


def _smooth(im: np.ndarray, m: np.ndarray) -> np.ndarray | None:
    """Un fondo liso o en degradado, por mínimos cuadrados sobre lo que rodea a las letras; None si ahí hay algo más."""
    ring = m == 0
    if ring.sum() < 40:
        return None
    H, W = m.shape
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    x, y = x / max(1, W) - .5, y / max(1, H) - .5
    A = np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], -1).reshape(-1, 6)
    px, on = im.reshape(-1, 3).astype(np.float32), ring.reshape(-1)
    idx = np.nonzero(on)[0]
    idx = idx[::max(1, len(idx) // 20000)]
    if len(idx) < 12:
        return None
    sol = np.linalg.lstsq(A[idx], px[idx], rcond=None)[0]
    err = np.abs(px[idx] - A[idx] @ sol).max(1)
    if np.percentile(err, 97) > 7:
        return None
    out = im.copy()
    fill = np.clip(A @ sol, 0, 255).reshape(H, W, 3)
    if np.percentile(err, 50) > 1.0:                             # con grano o JPG: que no quede una mancha más lisa que lo demás
        sd = (px[idx] - A[idx] @ sol).std(0)
        fill = fill + np.random.default_rng(7).normal(0, 1, fill.shape) * sd * .8
    out[m > 0] = np.clip(np.round(fill), 0, 255).astype(np.uint8)[m > 0]
    return out


def clean(bgr: np.ndarray, pieces, ai: bool | None = None, progress=None, cancelled=None) -> tuple[np.ndarray, int]:
    """(la imagen sin los textos que pasan al diseño, cuántos se han tapado con el relleno simple). `ai` None = con LaMa si ya está bajado."""
    import edits_engine as EE
    todo = [p for p in pieces if not p.stays()]
    ai = EE.lama_ready() if ai is None else ai
    out, simple = bgr.copy(), 0
    H, W = bgr.shape[:2]
    masks = [_near(*hide_mask(bgr, p)) for p in todo]
    every = np.zeros((H, W), np.uint8)
    for m, (x0, y0, x1, y1) in masks:
        every[y0:y1, x0:x1] |= m
    for n, (p, (m, (x0, y0, x1, y1))) in enumerate(zip(todo, masks)):
        if cancelled is not None and cancelled():
            raise Cancelled()
        if progress is not None:
            progress(n, len(todo))
        if not m.any():
            continue
        got = _smooth(out[y0:y1, x0:x1], every[y0:y1, x0:x1])
        if got is not None:
            out[y0:y1, x0:x1][m > 0] = got[m > 0]
            continue
        hard = np.zeros((H, W), np.uint8)
        hard[y0:y1, x0:x1] = m
        side = int(min(max(H, W), max(256, max(x1 - x0, y1 - y0) * 1.7)))
        X0, Y0 = int(min(max(0, p.cx - side / 2), max(0, W - side))), int(min(max(0, p.cy - side / 2), max(0, H - side)))
        X1, Y1 = min(W, X0 + side), min(H, Y0 + side)
        zone, hole = out[Y0:Y1, X0:X1], hard[Y0:Y1, X0:X1]
        if ai:
            rgb = cv2.cvtColor(zone, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
            res = cv2.cvtColor((np.clip(EE.lama_inpaint(rgb, hole.astype(np.float32)), 0, 1) * 255).round().astype(np.uint8), cv2.COLOR_RGB2BGR)
        else:
            simple += 1
            f = min(1.0, 900 / side)
            sm = cv2.resize(zone, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else zone
            sh = cv2.dilate(cv2.resize(hole, sm.shape[1::-1], interpolation=cv2.INTER_NEAREST), np.ones((3, 3), np.uint8)) if f < 1 else hole
            res = cv2.inpaint(sm, sh, 4, cv2.INPAINT_TELEA)
            res = cv2.resize(res, zone.shape[1::-1], interpolation=cv2.INTER_CUBIC) if f < 1 else res
        a = cv2.max(hole.astype(np.float32), cv2.GaussianBlur(hole.astype(np.float32), (0, 0), 1.5))[..., None]
        out[Y0:Y1, X0:X1] = (zone * (1 - a) + res * a).round().astype(np.uint8)
    if progress is not None:
        progress(len(todo), len(todo))
    return out, simple


# ------------------------------------------------------------------ el diseño
def save_back(bgr: np.ndarray, ddir: str) -> str:
    """El fondo, en un archivo nuevo. PNG; si pesa mucho (una foto), JPG de máxima calidad."""
    d = os.path.join(ddir, "carteles")
    os.makedirs(d, exist_ok=True)
    name = os.path.join(d, uuid.uuid4().hex[:12])
    ok, data = cv2.imencode(".png", bgr)
    ext = ".png"
    if len(data) > 12_000_000:
        ok, data = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 97, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444])
        ext = ".jpg"
    if not ok:
        raise OSError("No se ha podido guardar el fondo del cartel.")
    with open(name + ext + ".part", "wb") as f:
        f.write(data.tobytes())
    os.replace(name + ext + ".part", name + ext)
    return name + ext


def build(back: str, size: tuple, texts: list[dict], name: str) -> dict:
    """El diseño: el fondo bloqueado y, encima, los textos (`flat_fonts.element`)."""
    import graphics_engine as G
    w, h = size
    d = G.new_design(w, h, "px", name or "Cartel")
    im = G.image_el(d, back, w / h)
    im.update(x=0.0, y=0.0, w=float(w), h=float(h), locked=True, name="Fondo del cartel")
    d["elements"].extend([im, *texts])
    return d


# ------------------------------------------------------------------ ¿es un cartel?
def looks_flat(bgr: np.ndarray, rd) -> bool:
    """Una mirada rápida al soltar una imagen: ¿lleva textos grandes, como un cartel? Una foto con un dorsal o un rótulo al fondo, no."""
    if rd.why():
        return False
    k = min(1.0, 1100 / max(bgr.shape[:2]))
    im = cv2.resize(bgr, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else bgr
    r = rd.read(im)
    lines = [ln for ln in r.lines if _good(ln, False) and sum(c.isalpha() for w in ln for c in w.text) >= 3]
    area = sum((b[2] - b[0]) * (b[3] - b[1]) for b in map(_bb, lines)) / (im.shape[0] * im.shape[1])
    return len(lines) >= 3 and _long(r) >= 5 and area > .02

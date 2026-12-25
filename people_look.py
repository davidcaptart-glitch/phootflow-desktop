"""Personas en los presets de eventos (sin Qt; D-391, D-402): la piel se protege y lo que mira la gente se ve nítido.

- `zones(img)`: piel, rasgos (ojos, pestañas, cejas, labios), pelo y caras, con la IA local de `masks` (segmentación y malla).
- `protect(antes, después, zonas)`: el estilo cambia ropa, fondo y contraste; la piel conserva su propio tono —cada cara el
  suyo, clara u oscura— y solo una pequeña parte del estilo. Si la cara ya venía fuera de lo natural (`SKIN_HUE`: hacia magenta
  o hacia verde), se acerca al borde de esa franja, nunca a un tono «ideal».
- `crisp(img, zonas)`: nitidez por zonas en dos detalles, sin halos (no pasa de lo que hay alrededor) y sin levantar el grano:
  ojos, cejas, labios y pelo; la piel, muy poco; el fondo, nada.

Las zonas se miden en la foto entera; una ampliación pasa el trozo que le toca."""
from __future__ import annotations

import math

import cv2
import numpy as np

SKIN_HUE, MARGIN = (38.0, 64.0), 3.0      # los de portrait.skin_color
WARM_TOP = 60.0                           # el tono medio de la piel en los JPEG de las cámaras
KEEP = 0.82                               # cuánto manda la piel de partida sobre el estilo
MAX_SHIFT = 20.0                          # lo más que se mueve una piel mal iluminada (Lab)
WORK = 1600


def _lab(y):
    return cv2.cvtColor(np.ascontiguousarray(np.clip(y, 0, 1), np.float32), cv2.COLOR_RGB2Lab)


def _rgb(lab):
    return np.clip(cv2.cvtColor(np.ascontiguousarray(lab, np.float32), cv2.COLOR_Lab2RGB), 0, 1)


def _poly(shape, pts, soft):
    a = np.zeros(shape, np.float32)
    cv2.fillPoly(a, [np.round(pts).astype(np.int32)], 1.0, cv2.LINE_AA)
    return cv2.GaussianBlur(a, (0, 0), max(0.6, soft))


def zones(img: np.ndarray, key: str = "") -> dict:
    """{skin, feat, hair: mapas 0..1 a ≤ WORK px; faces: [mapa de cada cara]; found}. Sin caras ni personas, vacío."""
    import masks as M
    h, w = img.shape[:2]
    f = min(1.0, WORK / max(h, w))
    small = cv2.resize(img, (max(2, round(w * f)), max(2, round(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else img
    small = np.ascontiguousarray(np.clip(small, 0, 1), np.float32)
    sh = small.shape[:2]
    zero = np.zeros(sh, np.float32)
    try:
        faces = [p for p in M.face_points(small, key + "#gente" if key else "") if len(p) >= 468]
    except Exception:  # noqa: BLE001 — sin el modelo, el preset sale sin esta parte
        return {"skin": zero, "feat": zero, "hair": zero, "faces": [], "found": False}
    try:
        g = min(1.0, 1024 / max(sh))
        s2 = cv2.resize(small, None, fx=g, fy=g, interpolation=cv2.INTER_AREA) if g < 1 else small
        pr = cv2.resize(M.segment(s2, key + "#gente2" if key else ""), (sh[1], sh[0]), interpolation=cv2.INTER_LINEAR)
        skin, hair = np.clip(pr[..., 2] + pr[..., 3], 0, 1), np.clip(pr[..., 1], 0, 1)
    except Exception:  # noqa: BLE001
        skin, hair = zero.copy(), zero.copy()
    feat, ovals = zero.copy(), []
    for p in faces:
        fw = float(np.ptp(p[:, 0]))
        ov = _poly(sh, p[M.FACE_OVAL], 0.02 * fw)
        ovals.append(ov)
        skin = np.maximum(skin, ov)
        for part, grow in (("eyes", 0.035), ("brows", 0.015), ("lips", 0.008)):
            for idx in M.FACE_PARTS[part][1]:
                a = np.zeros(sh, np.uint8)
                q = np.round(p[idx]).astype(np.int32)
                cv2.fillPoly(a, [q], 255)
                r = max(1, int(round(grow * fw)))               # las pestañas salen del ojo
                a = cv2.dilate(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
                feat = np.maximum(feat, cv2.GaussianBlur(a.astype(np.float32) / 255, (0, 0), max(0.6, 0.012 * fw)))
    # de lo que el modelo llama piel, lo que tiene color de piel (no el vestido rosa ni la barandilla)
    lab = _lab(small)
    hue = np.degrees(np.arctan2(lab[..., 2], lab[..., 1]))
    like = np.clip((75 - np.abs((hue - 45 + 180) % 360 - 180)) / 20, 0, 1)
    inside = np.max(ovals, 0) if ovals else zero
    skin = skin * np.maximum(like, inside * 0.9)
    hair = np.clip(hair - feat, 0, 1)
    return {"skin": skin.astype(np.float32), "feat": feat, "hair": hair.astype(np.float32), "faces": ovals, "found": bool(faces)}


def cut(z: dict, box) -> dict:
    """Las zonas de un trozo: `box` = (x0, y0, x1, y1) en fracciones de la foto."""
    h, w = z["skin"].shape
    x0, y0, x1, y1 = int(box[0] * w), int(box[1] * h), int(math.ceil(box[2] * w)), int(math.ceil(box[3] * h))
    c = lambda a: a[y0:max(y1, y0 + 2), x0:max(x1, x0 + 2)]  # noqa: E731
    return dict(z, skin=c(z["skin"]), feat=c(z["feat"]), hair=c(z["hair"]), faces=[c(f) for f in z["faces"]])


def _to(a, shape):
    return a if a.shape == shape else cv2.resize(a, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)


def natural_shift(a: float, b: float, turn: float = 0.0) -> tuple[float, float]:
    """Lo que hay que sumar al color (a, b) de una cara para que quede en la franja natural. `turn`: grados que se gira hacia lo
    dorado una cara rosada, sin pasar nunca de `WARM_TOP`; las que ya son así no cambian."""
    c, h = math.hypot(a, b), math.degrees(math.atan2(b, a))
    d = (h - sum(SKIN_HUE) / 2 + 180) % 360 - 180
    half = (SKIN_HUE[1] - SKIN_HUE[0]) / 2 - MARGIN
    if abs(d) <= half + MARGIN and c <= 36:
        t = math.radians(max(0.0, min(turn, WARM_TOP - h)) if h > 0 else 0.0)
        return a * math.cos(t) - b * math.sin(t) - a, a * math.sin(t) + b * math.cos(t) - b
    goal = math.radians(sum(SKIN_HUE) / 2 + min(max(d, -half), half))
    cc = min(max(c * (1.0 if abs(d) < 60 else 0.7), 11.0), 32.0)
    da, db = cc * math.cos(goal) - a, cc * math.sin(goal) - b
    n = math.hypot(da, db)
    k = min(1.0, MAX_SHIFT / n) if n else 0
    return da * k, db * k


def base_shift(before: np.ndarray, z: dict, turn: float = 0.0) -> np.ndarray | None:
    """Mapa (h, w, 2) de la corrección de cada cara mal iluminada, a la escala de las zonas. None si no hace falta."""
    if not z["faces"]:
        return None
    sh = z["skin"].shape
    lab = _lab(cv2.resize(before, (sh[1], sh[0]), interpolation=cv2.INTER_AREA))
    num, den, some = np.zeros((*sh, 2), np.float32), np.full(sh, 1e-4, np.float32), False
    for f in z["faces"]:
        m = (f > 0.7) & (z["feat"] < 0.2) & (lab[..., 0] > 12) & (lab[..., 0] < 94)
        if m.sum() < 25:
            continue
        L = lab[..., 0][m]
        lo, hi = np.percentile(L, (25, 85))
        px = lab[m][(L >= lo) & (L <= hi)]
        s = natural_shift(float(np.median(px[:, 1])), float(np.median(px[:, 2])), turn)
        some = some or math.hypot(*s) > 0.3
        fw = math.sqrt(float(f.sum()) + 1)
        near = cv2.GaussianBlur(f, (0, 0), max(2.0, 0.8 * fw)) + f      # el cuello y las manos de al lado, con su cara
        num += near[..., None] * np.array(s, np.float32)
        den += near
    if not some:
        return None
    return num / den[..., None] * np.clip(den[..., None] / 0.05, 0, 1)


def protect(before: np.ndarray, after: np.ndarray, z: dict, keep: float = KEEP, chroma: float = 1.0,
            shift: np.ndarray | None = None) -> np.ndarray:
    """`after` con el color de la piel de `before` (y su corrección, `shift`). La luz es la del estilo."""
    if not z["found"] or keep <= 0:
        return after
    sh = after.shape[:2]
    m = _to(z["skin"], sh)
    lips = _to(z["feat"], sh)
    m = np.clip(m * (1 - 0.4 * lips), 0, 1) * keep
    a, b = _lab(before), _lab(after)
    g = np.clip((b[..., 0] + 6) / (a[..., 0] + 6), 0.5, 1.6) ** 0.45 * chroma        # más clara, algo más de color: como la luz
    for i in (1, 2):
        want = a[..., i]
        if shift is not None:
            want = want + _to(shift[..., i - 1], sh) * np.clip(a[..., 0] / 25, 0, 1)
        b[..., i] += (want * g - b[..., i]) * m
    return _rgb(b)


def crisp(y: np.ndarray, z: dict, feat: float = 1.0, hair: float = 0.7, skin: float = 0.12, radius: float = 1.1,
          noise: float = 0.006) -> np.ndarray:
    """Nitidez por zonas. `radius` en píxeles de `y`; `noise` = lo que se mueve el grano (0..1): por debajo no se toca."""
    if not z["found"] or not (feat or hair or skin):
        return y
    sh = y.shape[:2]
    ft = _to(z["feat"], sh)
    k = np.maximum(np.maximum(ft * feat, _to(z["hair"], sh) * hair), _to(z["skin"], sh) * (1 - ft) * skin)
    if k.max() < 0.02:
        return y
    l = cv2.cvtColor(np.ascontiguousarray(y, np.float32), cv2.COLOR_RGB2GRAY)
    g1, g2 = cv2.GaussianBlur(l, (0, 0), radius), cv2.GaussianBlur(l, (0, 0), radius * 2.6)
    d1, d2 = l - g1, g1 - g2
    amp = np.sqrt(cv2.GaussianBlur(d1 * d1 + d2 * d2, (0, 0), radius * 2))
    gate = np.clip((amp - noise) / (2.5 * noise), 0, 1)
    out = l + k * gate * (1.5 * d1 + 0.75 * d2)
    r = 2 * int(math.ceil(radius * 1.5)) + 1
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r, r))
    lo, hi = cv2.erode(l, ker), cv2.dilate(l, ker)                  # sin halos: nada más claro ni más oscuro que su entorno
    room = 0.06 * (hi - lo)
    out = np.clip(out, lo - room, hi + room)
    return np.clip(y + (out - l)[..., None], 0, 1).astype(np.float32)


def calm(before: np.ndarray, after: np.ndarray, z: dict, amount: float, radius: float) -> np.ndarray:
    """La piel conserva la textura que tenía: lo que el estilo le ha marcado de más (poros, asperezas) se retira."""
    if not z["found"] or amount <= 0:
        return after
    sh = after.shape[:2]
    m = _to(z["skin"], sh) * (1 - _to(z["feat"], sh)) * amount
    la, lb = (cv2.cvtColor(np.ascontiguousarray(v, np.float32), cv2.COLOR_RGB2GRAY) for v in (after, before))
    ha, hb = la - cv2.GaussianBlur(la, (0, 0), radius), lb - cv2.GaussianBlur(lb, (0, 0), radius)
    more = np.sign(ha) * np.maximum(np.abs(ha) - np.abs(hb), 0)
    return np.clip(after - (more * m)[..., None], 0, 1).astype(np.float32)


def lift(y: np.ndarray, z: dict, amount: float) -> np.ndarray:
    """Aclara las caras (`amount` en L de Lab) con un borde muy suave; lo ya claro apenas se mueve."""
    if not z["faces"] or not amount:
        return y
    sh = z["skin"].shape
    a = np.zeros(sh, np.float32)
    for f in z["faces"]:
        a = np.maximum(a, cv2.GaussianBlur(f, (0, 0), max(1.5, 0.16 * math.sqrt(float(f.sum()) + 1))))
    a = _to(np.clip(a * 1.15, 0, 1) * np.clip(0.35 + z["skin"], 0, 1), y.shape[:2])
    lab = _lab(y)
    L = lab[..., 0]
    lab[..., 0] = L + amount * a * np.clip((90 - L) / 30, 0, 1) * np.clip(L / 25, 0, 1)
    return _rgb(lab)


def apply(before: np.ndarray, after: np.ndarray, z: dict, opts: dict, radius: float = 1.1, noise: float = 0.006,
          shift: np.ndarray | None = None) -> np.ndarray:
    """Todo junto. `opts`: keep, chroma, face, smooth, feat, hair, skin. `radius` = nitidez en píxeles de la imagen."""
    y = calm(before, after, z, opts.get("smooth", 0), radius * 4)
    y = protect(before, y, z, opts.get("keep", 0), opts.get("chroma", 1.0), shift)
    y = lift(y, z, opts.get("face", 0))
    return crisp(y, z, opts.get("feat", 0), opts.get("hair", 0), opts.get("skin", 0), radius, noise)


RASGOS = dict(keep=0.85, smooth=0.75, feat=0.85, hair=0.65, skin=0.06)


def finish(before: np.ndarray, after: np.ndarray, styled: bool, key: str = "", opts: dict | None = None) -> np.ndarray:
    """Lo que EVENTS hace al final de una foto entera (`Settings.feature_sharp`): con un look o un preset puesto, la piel conserva
    su color y su textura; y siempre, ojos, cejas, labios y pelo nítidos. Por franjas, para no llenar la memoria."""
    o = dict(RASGOS, **(opts or {}))
    z = zones(before, key)
    if not z["found"]:
        return after
    h = after.shape[0]
    if styled:
        s = after[::16, ::16]
        styled = float(np.abs(s.max(-1) - s.min(-1)).mean()) > 0.02            # en blanco y negro no hay color que guardar
    if not styled:
        o.update(keep=0, smooth=0)
    out = np.empty_like(after)
    long = max(after.shape[:2])
    radius = 1.1 if long > 4000 else 0.8 if long < 2000 else 0.95
    pad = 32
    for y0 in range(0, h, 1024):
        a, b = max(0, y0 - pad), min(h, y0 + 1024 + pad)
        zc = {k: (_rows(v, a / h, b / h, (b - a, after.shape[1])) if k in ("skin", "feat", "hair") else v) for k, v in z.items()}
        part = apply(before[a:b], after[a:b], zc, o, radius)
        out[y0:min(h, y0 + 1024)] = part[y0 - a:y0 - a + min(1024, h - y0)]
    return out


def _rows(m: np.ndarray, t0: float, t1: float, shape) -> np.ndarray:
    """Las filas t0..t1 (fracciones) de un mapa, a `shape`, sin saltos entre franjas."""
    h, w = m.shape
    y = np.linspace(t0 * h, t1 * h, shape[0], endpoint=False, dtype=np.float32) + (t1 - t0) * h / shape[0] / 2 - 0.5
    x = (np.arange(shape[1], dtype=np.float32) + 0.5) * w / shape[1] - 0.5
    return cv2.remap(m, *np.meshgrid(x, y.astype(np.float32)), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

"""Motor de perspectiva y geometría para arquitectura e interiores (sin Qt). Lo usan Studio, Events y los
workspaces (REAL ESTATE STUDIO); docs/real_estate_studio_arquitectura.md §4.

Modelo: una **cámara virtual** que gira sobre su centro. Corregir las verticales es inclinar la cámara (cabeceo),
las horizontales es girarla (guiñada) y enderezar es rodar. La homografía es H = K · R · K⁻¹ con la focal de la
toma (`focal_px`): a diferencia de deformar las esquinas a mano, así se corrige lo que hizo la cámara y no se
inventan proporciones. Lo que aún cambia (la imagen se estira donde la cámara «se acerca») se mide
(`proportion_report`) y se avisa; `aspect` lo compensa a mano.

Ajustes (dict, como los de Studio; todo 0 = nada):

    vertical     grados de cabeceo (verticales que convergen arriba o abajo)
    horizontal   grados de guiñada (horizontales que convergen a un lado)
    rotate       grados de giro (positivo = antihorario, convención de OpenCV)
    distortion   distorsión de lente en % (k1·100: positivo corrige el barril del gran angular, negativo el cojín)
    aspect       -100..100: estira en vertical (+) u horizontal (−) para devolver las proporciones
    scale        % sobre el recorte automático (100 = el mayor rectángulo sin bordes)
    focal35      focal equivalente en 35 mm de la toma (0 = la de los datos EXIF o 24 mm)
    crop         "auto" (sin bordes, misma proporción), "free" (sin bordes, la mayor) o "none" (todo, con bordes)

`auto(img, mode)` propone vertical/horizontal/rotate a partir de las líneas de la foto:
    "level"     solo enderezar (giro)
    "vertical"  verticales paralelas + enderezar (lo habitual en inmobiliaria)
    "full"      además las horizontales (fachadas frontales)
    guías       2+ líneas que deben quedar verticales y/o horizontales (como el Upright guiado de Lightroom)
"""
from __future__ import annotations

import math

import cv2
import numpy as np
from textos import coma

DEFAULTS = {"vertical": 0.0, "horizontal": 0.0, "rotate": 0.0, "distortion": 0.0, "aspect": 0.0, "scale": 100.0,
            "focal35": 0.0, "crop": "auto"}
CROPS = {"auto": "Sin bordes, misma proporción", "free": "Sin bordes, la mayor posible", "none": "Sin recortar"}
MODES = {"level": "Enderezar", "vertical": "Verticales", "full": "Verticales y horizontales"}
DEFAULT_FOCAL35 = 24.0
LIMITS = {"vertical": 40.0, "horizontal": 40.0, "rotate": 45.0, "distortion": 30.0, "aspect": 100.0}
STRETCH_WARN = 1.2     # más de un 20 % de diferencia entre ejes en alguna zona: se avisa
WORK_PX = 1024         # análisis de líneas a este lado largo


def params(p: dict | None = None) -> dict:
    """Ajustes completos y dentro de sus límites."""
    out = dict(DEFAULTS)
    for k, v in (p or {}).items():
        if k in DEFAULTS:
            out[k] = v
    for k, lim in LIMITS.items():
        try:
            out[k] = float(max(-lim, min(lim, float(out[k]))))
        except (TypeError, ValueError):
            out[k] = 0.0
    try:
        out["scale"] = float(max(50.0, min(200.0, float(out["scale"]))))
    except (TypeError, ValueError):
        out["scale"] = 100.0
    try:
        out["focal35"] = float(max(0.0, min(800.0, float(out["focal35"]))))
    except (TypeError, ValueError):
        out["focal35"] = 0.0
    if out["crop"] not in CROPS:
        out["crop"] = "auto"
    return out


def is_identity(p: dict | None) -> bool:
    q = params(p)
    return all(abs(q[k]) < 1e-6 for k in LIMITS) and abs(q["scale"] - 100) < 1e-6


def focal_px(w: int, h: int, focal35: float = 0.0) -> float:
    """Focal en píxeles (la diagonal de 35 mm mide 43,27 mm)."""
    f35 = focal35 if focal35 and focal35 > 0 else DEFAULT_FOCAL35
    return f35 / 43.2666 * math.hypot(w, h)


def exif_focal35(path: str) -> float:
    """Focal equivalente en 35 mm de los datos EXIF (0 si no la hay). Para RAW no siempre está: 0 y se usa 24."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            ex = im.getexif()
            sub = ex.get_ifd(0x8769) if hasattr(ex, "get_ifd") else {}
            v = sub.get(0xA405) or ex.get(0xA405)
            return float(v) if v else 0.0
    except Exception:
        return 0.0


# ------------------------------------------------------------------ geometría
def _rot(pitch: float, yaw: float, roll: float) -> np.ndarray:
    a, b, c = (math.radians(x) for x in (pitch, yaw, roll))
    rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    rz = np.array([[math.cos(c), math.sin(c), 0], [-math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return rz @ rx @ ry


def matrix(w: int, h: int, p: dict | None = None) -> np.ndarray:
    """Homografía (píxeles de la foto → píxeles del plano corregido, centrado en el centro de la foto)."""
    q = params(p)
    f = focal_px(w, h, q["focal35"])
    cx, cy = w / 2.0, h / 2.0
    K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])
    H = K @ _rot(q["vertical"], q["horizontal"], q["rotate"]) @ np.linalg.inv(K)
    a = q["aspect"] / 100.0 * 0.5          # ±50 % como mucho
    sx, sy = (1.0, 1.0 + a) if a >= 0 else (1.0 - a, 1.0)
    S = np.array([[sx, 0, cx * (1 - sx)], [0, sy, cy * (1 - sy)], [0, 0, 1.0]])
    H = S @ H
    return H / H[2, 2]


def _apply_h(H: np.ndarray, pts: np.ndarray) -> np.ndarray:
    pts = np.asarray(pts, np.float64).reshape(-1, 2)
    v = np.c_[pts, np.ones(len(pts))] @ H.T
    return v[:, :2] / v[:, 2:3]


def undistort_points(pts: np.ndarray, w: int, h: int, k1: float) -> np.ndarray:
    """Dónde acaba cada punto de la foto tras quitar la distorsión (modelo radial de un término)."""
    if abs(k1) < 1e-9:
        return np.asarray(pts, np.float64).reshape(-1, 2)
    pts = np.asarray(pts, np.float64).reshape(-1, 2)
    r0 = math.hypot(w, h) / 2
    c = np.array([w / 2, h / 2])
    d = (pts - c) / r0
    r2 = (d ** 2).sum(1, keepdims=True)
    return c + d * (1 + k1 * r2) * r0


def _distort_map(w: int, h: int, k1: float):
    """Mapa inverso para remap: por cada píxel de salida, dónde leer en la foto (Newton sobre el radio)."""
    r0 = math.hypot(w, h) / 2
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = (xx - w / 2) / r0, (yy - h / 2) / r0
    ru = np.sqrt(dx * dx + dy * dy)
    r = ru.copy()
    for _ in range(6):            # r·(1 + k1·r²) = ru
        g = r * (1 + k1 * r * r) - ru
        r -= g / (1 + 3 * k1 * r * r)
    s = np.where(ru > 1e-9, r / np.maximum(ru, 1e-9), 1.0)
    return (dx * s * r0 + w / 2).astype(np.float32), (dy * s * r0 + h / 2).astype(np.float32)


def _quad(w: int, h: int, q: dict, H: np.ndarray) -> np.ndarray:
    """Contorno de la foto en el plano corregido (con la distorsión, los bordes se muestrean, no solo esquinas)."""
    n = 24
    t = np.linspace(0, 1, n, endpoint=False)
    edge = np.concatenate([np.c_[t * w, np.zeros(n)], np.c_[np.full(n, w), t * h],
                           np.c_[(1 - t) * w, np.full(n, h)], np.c_[np.zeros(n), (1 - t) * h]])
    return _apply_h(H, undistort_points(edge, w, h, q["distortion"] / 100.0))


def _inside(poly: np.ndarray, pts: np.ndarray) -> bool:
    c = poly.reshape(-1, 1, 2).astype(np.float32)
    return all(cv2.pointPolygonTest(c, (float(x), float(y)), False) >= 0 for x, y in pts)


def crop_rect(w: int, h: int, p: dict | None = None) -> tuple:
    """Rectángulo (x0, y0, x1, y1) en el plano corregido: el mayor sin bordes vacíos centrado en la foto."""
    q = params(p)
    H = matrix(w, h, q)
    poly = _quad(w, h, q, H)
    if q["crop"] == "none":
        x0, y0 = poly.min(0)
        x1, y1 = poly.max(0)
        return float(x0), float(y0), float(x1), float(y1)
    c = _apply_h(H, [[w / 2, h / 2]])[0]

    def fits(rw, rh):
        x0, y0, x1, y1 = c[0] - rw / 2, c[1] - rh / 2, c[0] + rw / 2, c[1] + rh / 2
        pts = np.r_[[[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                    np.c_[np.linspace(x0, x1, 9), np.full(9, y0)], np.c_[np.linspace(x0, x1, 9), np.full(9, y1)],
                    np.c_[np.full(9, x0), np.linspace(y0, y1, 9)], np.c_[np.full(9, x1), np.linspace(y0, y1, 9)]]
        return _inside(poly, pts)

    def biggest(aspect):
        lo, hi = 0.0, 4.0
        for _ in range(40):
            m = (lo + hi) / 2
            if fits(w * m, w * m / aspect):
                lo = m
            else:
                hi = m
        return w * lo, w * lo / aspect

    if q["crop"] == "free":
        best, ba = (0, 0), w / h
        for a in np.geomspace(w / h / 1.6, w / h * 1.6, 25):
            rw, rh = biggest(a)
            if rw * rh > best[0] * best[1]:
                best, ba = (rw, rh), a
        rw, rh = best
    else:
        rw, rh = biggest(w / h)
    s = 100.0 / q["scale"]
    rw, rh = rw * s, rh * s
    return float(c[0] - rw / 2), float(c[1] - rh / 2), float(c[0] + rw / 2), float(c[1] + rh / 2)


def output_size(w: int, h: int, p: dict | None = None) -> tuple:
    x0, y0, x1, y1 = crop_rect(w, h, p)
    return max(1, int(round(x1 - x0))), max(1, int(round(y1 - y0)))


def apply(img: np.ndarray, p: dict | None = None, out_size: tuple | None = None) -> np.ndarray:
    """La foto corregida (uint8, uint16 o float32, 1 o 3 canales). `out_size` = (ancho, alto) para reescalar el
    resultado sin otro remuestreo (vista previa). Con todo a 0 devuelve la misma foto."""
    q = params(p)
    if is_identity(q) and q["crop"] != "free":
        if out_size and tuple(out_size) != (img.shape[1], img.shape[0]):
            return cv2.resize(img, tuple(out_size), interpolation=cv2.INTER_AREA)
        return img
    h, w = img.shape[:2]
    src = img
    k1 = q["distortion"] / 100.0
    if abs(k1) > 1e-9:
        mx, my = _distort_map(w, h, k1)
        src = cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    H = matrix(w, h, q)
    x0, y0, x1, y1 = crop_rect(w, h, q)
    cw, ch = max(1, int(round(x1 - x0))), max(1, int(round(y1 - y0)))
    T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.0]])
    M = T @ H
    if out_size:
        ow, oh = int(out_size[0]), int(out_size[1])
        M = np.diag([ow / cw, oh / ch, 1.0]) @ M
        cw, ch = ow, oh
    interp = cv2.INTER_LINEAR if (out_size or src.dtype in (np.float32, np.float64)) else cv2.INTER_LANCZOS4
    return cv2.warpPerspective(src, M, (cw, ch), flags=interp, borderMode=cv2.BORDER_CONSTANT)


def proportion_report(w: int, h: int, p: dict | None = None) -> dict:
    """Cuánto se deforma la imagen: `stretch` = mayor relación entre ejes de la deformación local (1 = nada),
    `area` = (mín., máx.) del cambio de área relativo al centro y un aviso si las proporciones dejan de ser fiables
    (la habitación parecería más alta, ancha o grande de lo que es)."""
    q = params(p)
    H = matrix(w, h, q)
    k1 = q["distortion"] / 100.0

    def fwd(pts):
        return _apply_h(H, undistort_points(pts, w, h, k1))

    gx, gy = np.meshgrid(np.linspace(0.1 * w, 0.9 * w, 7), np.linspace(0.1 * h, 0.9 * h, 7))
    e = 0.5
    worst, areas = 1.0, []
    for x, y in zip(gx.ravel(), gy.ravel()):
        trio = fwd([[x, y], [x + e, y], [x, y + e]])
        J = np.array([(trio[1] - trio[0]) / e, (trio[2] - trio[0]) / e]).T
        s = np.linalg.svd(J, compute_uv=False)
        worst = max(worst, float(s[0] / max(s[1], 1e-9)))
        areas.append(abs(float(np.linalg.det(J))))
    areas = np.array(areas) / areas[len(areas) // 2]
    warn = ""
    if worst > STRETCH_WARN:
        warn = (f"La corrección estira la imagen hasta un {round((worst - 1) * 100)} % más en un eje que en otro: "
                "revisa que las proporciones del espacio sigan siendo reales (Aspecto lo compensa).")
    return {"stretch": round(worst, 3), "area": (round(float(areas.min()), 3), round(float(areas.max()), 3)),
            "warning": warn}


# ------------------------------------------------------------------ líneas y corrección automática
def segments(gray8: np.ndarray) -> np.ndarray:
    """Segmentos rectos (N × 4: x1, y1, x2, y2) en píxeles de `gray8`."""
    h, w = gray8.shape[:2]
    g = cv2.GaussianBlur(gray8, (3, 3), 0)
    edges = cv2.Canny(g, 40, 120)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 1800, 50, minLineLength=int(0.06 * max(h, w)), maxLineGap=5)
    return np.zeros((0, 4)) if lines is None else lines.reshape(-1, 4).astype(np.float64)


def _work_gray(img: np.ndarray) -> tuple[np.ndarray, float]:
    h, w = img.shape[:2]
    s = min(1.0, WORK_PX / max(h, w))
    a = img
    if a.dtype != np.uint8:
        a = np.clip(a.astype(np.float32) / (65535.0 if a.dtype == np.uint16 else 1.0), 0, 1)
        a = (np.power(a, 1 / 2.2) * 255).astype(np.uint8) if img.dtype != np.uint16 else (a * 255).astype(np.uint8)
    if a.ndim == 3:
        a = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    if s < 1:
        a = cv2.resize(a, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
    return a, s


def _dev(segs: np.ndarray, H: np.ndarray, axis: str) -> np.ndarray:
    """Desviación en grados de cada segmento transformado respecto a la vertical o la horizontal."""
    a = _apply_h(H, segs[:, :2])
    b = _apply_h(H, segs[:, 2:])
    d = b - a
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180
    return (ang - 90) if axis == "v" else ((ang + 90) % 180 - 90)


def _solve(w, h, focal35, vsegs, vwt, hsegs, hwt, free: tuple, rng: dict) -> tuple[dict, float]:
    """Busca (vertical, horizontal, rotate) que dejen los segmentos rectos: rejilla gruesa y luego fina."""
    cap = 6.0

    def cost(v, hz, r):
        H = matrix(w, h, {"vertical": v, "horizontal": hz, "rotate": r, "focal35": focal35})
        c = 0.0
        if len(vsegs):
            c += float((vwt * np.minimum(_dev(vsegs, H, "v") ** 2, cap ** 2)).sum())
        if len(hsegs):
            c += float((hwt * np.minimum(_dev(hsegs, H, "h") ** 2, cap ** 2)).sum())
        return c

    best = {"vertical": 0.0, "horizontal": 0.0, "rotate": 0.0}
    for step in (2.0, 0.5, 0.1):
        axes = []
        for k in ("vertical", "horizontal", "rotate"):
            if k in free:
                lo, hi = (-rng[k], rng[k]) if step == 2.0 else (best[k] - step * 4, best[k] + step * 4)
                axes.append(np.arange(lo, hi + 1e-9, step))
            else:
                axes.append(np.array([0.0]))
        bc = None
        for v in axes[0]:
            for hz in axes[1]:
                for r in axes[2]:
                    c = cost(v, hz, r)
                    if bc is None or c < bc:
                        bc, cand = c, {"vertical": float(v), "horizontal": float(hz), "rotate": float(r)}
        best = cand
    return {k: round(v, 2) for k, v in best.items()}, bc


def auto(img: np.ndarray, mode: str = "vertical", focal35: float = 0.0, guides: list | None = None) -> dict:
    """Propone {vertical, horizontal, rotate} y explica qué hizo («why») o por qué no («why» con ok=False).

    `guides`: [{"axis": "v"|"h", "p": [x1, y1, x2, y2]}] en coordenadas 0..1 de la foto (corrección guiada)."""
    h, w = img.shape[:2]
    out = {"vertical": 0.0, "horizontal": 0.0, "rotate": 0.0, "ok": False, "why": ""}
    if guides:
        vs = np.array([[g["p"][0] * w, g["p"][1] * h, g["p"][2] * w, g["p"][3] * h]
                       for g in guides if g.get("axis") == "v" and len(g.get("p", [])) == 4], np.float64)
        hs = np.array([[g["p"][0] * w, g["p"][1] * h, g["p"][2] * w, g["p"][3] * h]
                       for g in guides if g.get("axis") == "h" and len(g.get("p", [])) == 4], np.float64)
        vs, hs = vs.reshape(-1, 4), hs.reshape(-1, 4)
        free = ["rotate"]
        if len(vs) >= 2:
            free.append("vertical")
        if len(hs) >= 2 or (len(hs) >= 1 and len(vs) >= 2):
            free.append("horizontal")
        if not len(vs) and not len(hs):
            out["why"] = "Dibuja al menos una guía."
            return out
        if len(vs) == 0 and "vertical" not in free and len(hs) == 1:
            pass
        res, _ = _solve(w, h, focal35, vs, np.ones(len(vs)), hs, np.ones(len(hs)), tuple(free),
                        {"vertical": 35, "horizontal": 35, "rotate": 30})
        out.update(res, ok=True, why=f"Guiada con {len(vs)} vertical(es) y {len(hs)} horizontal(es).")
        return out

    g, s = _work_gray(img)
    segs = segments(g) / s
    if not len(segs):
        out["why"] = "No hay líneas rectas claras en la foto."
        return out
    d = segs[:, 2:] - segs[:, :2]
    length = np.hypot(d[:, 0], d[:, 1])
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180
    vmask = np.abs(ang - 90) < 25
    hmask = (np.minimum(ang, 180 - ang) < 12) & ~vmask
    vs, vw = segs[vmask], length[vmask] / max(w, h)
    xs = (vs[:, 0] + vs[:, 2]) / 2 / w - 0.5 if len(vs) else np.zeros(0)
    both = len(vs) >= 6 and (xs < -0.1).sum() >= 2 and (xs > 0.1).sum() >= 2
    if len(vs) < 3:
        out["why"] = "Hay muy pocas líneas verticales para corregir con seguridad."
        return out
    if mode == "level" or not both:
        # solo giro: desviación = giro + convergencia·x (la convergencia de la perspectiva no es inclinación)
        dev = ((np.degrees(np.arctan2(vs[:, 3] - vs[:, 1], vs[:, 2] - vs[:, 0])) % 180) - 90)
        wt = vw.copy()
        for _ in range(6):
            A = np.stack([np.ones_like(xs), xs], 1) * np.sqrt(wt)[:, None]
            roll, conv = np.linalg.lstsq(A, dev * np.sqrt(wt), rcond=None)[0]
            res = np.abs(dev - (roll + conv * xs))
            wt = vw / np.maximum(1.0, res / 0.7) ** 2
        if np.average(res, weights=vw) > 2.0 or abs(roll) > 12:
            out["why"] = "Las líneas de la foto no coinciden en un giro claro."
            return out
        out.update(rotate=round(float(roll), 2), ok=True,
                   why=f"Enderezada {coma(abs(roll)):.1f}° con {len(vs)} líneas verticales." +
                   ("" if mode == "level" else " Solo se endereza: faltan verticales a los dos lados para corregir "
                    "la convergencia."))
        return out
    free = ["rotate"]
    if mode in ("vertical", "full"):
        free.append("vertical")
    hs, hw = (segs[hmask], length[hmask] / max(w, h) * 0.5) if mode == "full" else (np.zeros((0, 4)), np.zeros(0))
    if mode == "full" and len(hs) >= 4:
        free.append("horizontal")
    res, _ = _solve(w, h, focal35, vs, vw, hs, hw, tuple(free), {"vertical": 35, "horizontal": 30, "rotate": 12})
    # comprobar que de verdad endereza (las líneas que no son verticales se ignoran)
    H = matrix(w, h, dict(res, focal35=focal35))
    after = np.abs(_dev(vs, H, "v"))
    good = after < 1.5
    if good.sum() < max(3, 0.3 * len(vs)):
        out["why"] = "Las líneas de la foto no coinciden en una corrección clara (¿curvas, reflejos?)."
        return out
    names = {"rotate": "enderezar", "vertical": "verticales", "horizontal": "horizontales"}
    why = "Corregido: " + ", ".join(names[k] for k in free) + f" ({int(good.sum())} líneas de referencia)."
    out.update(res, ok=True, why=why)
    return out

"""Luz de escena para interiores y exteriores (sin Qt). Lo usa REAL ESTATE STUDIO (fase 3) y está pensado para
PRODUCT y FOOD; docs/real_estate_studio_arquitectura.md §F3.

Todo trabaja en sRGB **lineal** float32 0..1 (como `engine.load_linear`) y nunca toca archivos.

- **Ventanas** (`window_mask`, `window_pull`): los huecos quemados de un interior (luminancia muy por encima de la
  sala, zonas grandes y compactas; una lámpara es pequeña y no entra). Con una toma más oscura de la misma escena
  (la de la serie del HDR), la vista se trae de ella, alineada con `stack.align` y llevada a un nivel claro sin
  quemar: es luz real de la toma. Sin toma oscura no hay nada que recuperar donde está quemado: solo se suaviza el
  paso al blanco, y el informe lo dice.
- **Paredes neutras** (`wall_neutral`): el tinte de la luz (bombillas cálidas junto a una ventana fría) se mide en
  las superficies lisas y casi neutras (paredes, techo) y se quita **por zonas**, con un mapa suave; los objetos de
  color (poca superficie lisa o saturados) casi no cambian.
- **Cielo** (`sky_mask`, `replace_sky`): cielo aproximado sin IA (`masks._sky`) y sustitución por un degradado
  (`SKIES`) o una imagen. Es una composición: quien lo use debe marcar el resultado como tal.
"""
from __future__ import annotations

import cv2
import numpy as np

WORK_PX = 1024
WINDOW_OVER = 3.0        # la vista de una ventana tiene al menos estas veces la luz mediana de la foto; una pared iluminada, unas 2
HULL_FULL = 0.85         # una ventana con muescas pequeñas es entera
KNEE = 0.6               # desde aquí se comprime la vista para que no se queme
LIGHT_DEFAULTS = {"windows": True, "win_level": 60, "walls": 60, "sky": "", "sky_amount": 100}
SKIES = {"clear": ("Azul despejado", (0.10, 0.25, 0.62), (0.50, 0.66, 0.85)),
         "soft": ("Azul suave", (0.22, 0.36, 0.62), (0.72, 0.78, 0.86)),
         "golden": ("Atardecer suave", (0.22, 0.30, 0.55), (0.95, 0.68, 0.42)),
         "overcast": ("Nublado claro", (0.55, 0.58, 0.62), (0.80, 0.81, 0.82))}


def params(p: dict | None = None) -> dict:
    q = dict(LIGHT_DEFAULTS)
    q.update({k: v for k, v in (p or {}).items() if k in LIGHT_DEFAULTS})
    q["windows"] = bool(q["windows"])
    for k in ("win_level", "walls", "sky_amount"):
        q[k] = float(np.clip(float(q[k]), 0, 100))
    q["sky"] = q["sky"] if isinstance(q["sky"], str) else ""
    return q


def luma(lin: np.ndarray) -> np.ndarray:
    return (0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]).astype(np.float32)


def _small(x: np.ndarray, px: int = WORK_PX) -> tuple[np.ndarray, float]:
    h, w = x.shape[:2]
    s = min(1.0, px / max(h, w))
    if s >= 1:
        return x, 1.0
    return cv2.resize(x, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA), s


def _up(a: np.ndarray, shape) -> np.ndarray:
    return cv2.resize(a, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)


def _refine(alpha: np.ndarray, guide: np.ndarray, r: float) -> np.ndarray:
    """Filtro guiado: el borde de la máscara sigue a los bordes de la foto (marcos de ventana)."""
    g = guide.astype(np.float32)
    mg, ma = cv2.GaussianBlur(g, (0, 0), r), cv2.GaussianBlur(alpha, (0, 0), r)
    cov = cv2.GaussianBlur(g * alpha, (0, 0), r) - mg * ma
    var = cv2.GaussianBlur(g * g, (0, 0), r) - mg * mg
    a = cov / (var + 1e-3)
    b = ma - a * mg
    return np.clip(cv2.GaussianBlur(a, (0, 0), r) * g + cv2.GaussianBlur(b, (0, 0), r), 0, 1)


# ------------------------------------------------------------------ ventanas
def _gain(lin: np.ndarray, dark: np.ndarray) -> float:
    """Cuántas veces más luz tiene `lin` que `dark`, medido solo donde ninguna de las dos está quemada ni es ruido."""
    y, d = luma(lin), luma(dark)
    ok = (lin.max(-1) < 0.9) & (y > 0.02) & (d > 0.002)
    if ok.mean() < 0.02:
        return float((np.median(y) + 1e-4) / (np.median(d) + 1e-4))
    return float(np.median(y[ok] / d[ok]))


def match_dark(lin: np.ndarray, dark: np.ndarray) -> tuple[np.ndarray, bool]:
    """La toma oscura al tamaño de `lin` y puesta en su sitio. (imagen, si se ha podido alinear)."""
    import stack as ST
    if dark.shape[:2] != lin.shape[:2]:
        dark = cv2.resize(dark, (lin.shape[1], lin.shape[0]), interpolation=cv2.INTER_AREA)
    dark, _, ok = ST.align(dark.astype(np.float32), lin.astype(np.float32), float(np.clip(_gain(lin, dark), 1, 4096)))
    return dark, bool(ok)


def window_mask(lin: np.ndarray, min_area: float = 0.003, dark: np.ndarray | None = None) -> tuple[np.ndarray, list]:
    """(alfa 0..1 a tamaño de `lin`, cajas (x0, y0, x1, y1) en 0..1) de las ventanas quemadas o casi. En una toma clara también se
    quema la pared de alrededor: con `dark` (otra más oscura de la serie) se ve cuál es la ventana y cuál la pared."""
    small, s = _small(lin)
    y = luma(small)
    med = float(np.median(y)) + 1e-4
    thr = min(0.80, max(0.35, 6.0 * med))          # muy por encima de la sala, o casi blanco
    seed = (y >= thr).astype(np.uint8)
    g = np.clip(y, 0, 1) ** (1 / 2.2)              # por dónde va el borde: lo dice la foto
    if dark is not None:
        d = cv2.resize(dark, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_AREA)
        gain = max(_gain(small, d), 1.0)
        real = d.max(-1) * gain                     # la luz que había de verdad, sin el tope del blanco; por el canal más alto: un cielo azul da poca luminancia
        over = min(WINDOW_OVER * float(np.median(real)), 0.9 * gain)
        seed &= (real >= over).astype(np.uint8)
        g = np.clip(real / (1.5 * over), 0, 1) ** (1 / 2.2)     # en la foto clara el marco también está quemado y no hay borde que seguir
    k = max(3, int(round(min(y.shape) * 0.012)) | 1)
    seed = cv2.morphologyEx(seed, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))   # parteluces y cortinas finas
    n, lab, st, _ = cv2.connectedComponentsWithStats(seed, 8)
    h, w = y.shape
    keep = np.zeros_like(y)
    boxes = []
    for i in range(1, n):
        x0, y0, bw, bh, area = st[i]
        if area < min_area * h * w:
            continue
        if area / float(bw * bh) < 0.35:           # una mancha alargada y torcida no es una ventana
            continue
        comp = (lab == i).astype(np.uint8)
        # rellenar los huecos de dentro (lo que se ve por la ventana y no está quemado)
        cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(comp, cnts, -1, 1, -1)
        hull = np.zeros_like(comp)                  # un edificio oscuro que toca el marco le hace una muesca
        cv2.fillConvexPoly(hull, cv2.convexHull(np.vstack(cnts)), 1)
        if comp.sum() >= HULL_FULL * hull.sum():
            comp = hull
        keep = np.maximum(keep, comp.astype(np.float32))
        boxes.append((x0 / w, y0 / h, (x0 + bw) / w, (y0 + bh) / h))
    if not boxes:
        return np.zeros(lin.shape[:2], np.float32), []
    a = _refine(keep, g, max(2.0, 0.004 * max(h, w)))
    a = cv2.GaussianBlur(a, (0, 0), max(1.0, 0.002 * max(h, w)))
    return np.clip(_up(a, lin.shape[:2]), 0, 1), boxes


def window_pull(lin: np.ndarray, mask: np.ndarray, dark: np.ndarray | None = None, level: float = 60, aligned: bool | None = None) -> tuple:
    """La vista por la ventana. `dark` = toma más oscura de la misma escena (lineal, mismo tamaño o no: se alinea,
    salvo que venga ya de `match_dark` con lo que dijo, `aligned`).
    `level` 0..100 = lo clara que queda la ventana. Devuelve (imagen, informe)."""
    out = lin.astype(np.float32).copy()
    rep = {"windows": int(mask.max() > 0.5), "source": "", "aligned": None}
    if mask.max() <= 0.01:
        rep["note"] = "No se ha encontrado ninguna ventana quemada."
        return out, rep
    a = mask[..., None]
    target = 0.25 + 0.55 * level / 100            # mediana de la vista, en lineal
    if dark is not None:
        if aligned is None:
            dark, aligned = match_dark(lin, dark)
        inside = mask > 0.5
        rep["aligned"] = aligned
        dy = luma(dark)[inside]
        g = target / (float(np.median(dy)) + 1e-4)
        view = dark * g
        # rodilla suave: lo que aún pasara de 1 se comprime en lugar de quemarse; los tres canales a la vez, que si no el cielo se vuelve rosa
        top = view.max(-1, keepdims=True)
        soft = KNEE + (1 - KNEE) * (1 - np.exp(-(np.maximum(top, KNEE) - KNEE) / (1 - KNEE)))
        view = np.where(top > KNEE, view * soft / (top + 1e-6), view)
        out = out * (1 - a) + view * a
        rep["source"] = "dark"
        rep["gain"] = round(g, 3)
    else:
        y = luma(out)
        k = 1 - 0.35 * level / 100
        comp = np.where(y > 0.5, 0.5 + (y - 0.5) * k, y) / (y + 1e-6)
        out = out * (1 - a) + out * comp[..., None] * a
        rep["source"] = "soften"
        rep["note"] = ("Sin una toma más oscura no hay vista que recuperar donde está quemado: solo se suaviza el "
                       "paso al blanco. Para traer la vista, haz el HDR con la serie o elige la toma oscura.")
    return np.clip(out, 0, 1), rep


# ------------------------------------------------------------------ paredes neutras
def cast_map(lin: np.ndarray, exclude: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, float]:
    """(log(r/g), log(b/g)) suaves a WORK_PX medidos en superficies lisas y casi neutras, y la fracción de la foto
    que se ha podido medir. `exclude` (ventanas) no cuenta."""
    small, _ = _small(lin, 512)
    eps = 1e-3
    y = luma(small)
    r, g, b = small[..., 0] + eps, small[..., 1] + eps, small[..., 2] + eps
    lr, lb = np.log(r / g), np.log(b / g)
    gray = np.clip(y, 0, 1) ** (1 / 2.2)
    tex = cv2.GaussianBlur(np.abs(cv2.Laplacian(gray, cv2.CV_32F)), (0, 0), 2)
    sat = np.maximum(np.abs(lr), np.abs(lb))
    # una pared blanca bajo bombillas de 2700 K llega a log(b/g) ≈ −0,45: el límite es para objetos de color
    wgt = (np.clip(1 - tex / 0.04, 0, 1) * np.clip((0.75 - sat) / 0.3, 0, 1) *
           np.clip((y - 0.02) / 0.06, 0, 1) * np.clip((0.9 - y) / 0.1, 0, 1)).astype(np.float32)
    if exclude is not None:
        wgt *= 1 - (_up(exclude, wgt.shape) if exclude.shape != wgt.shape else exclude)
    frac = float((wgt > 0.3).mean())
    sigma = 0.12 * max(wgt.shape)
    den = cv2.GaussianBlur(wgt, (0, 0), sigma) + 1e-4
    glob = wgt.sum() + 1e-4
    mr = cv2.GaussianBlur(wgt * lr, (0, 0), sigma) / den
    mb = cv2.GaussianBlur(wgt * lb, (0, 0), sigma) / den
    # donde no hay pared cerca, la media de toda la foto (no inventar un tinte local)
    trust = np.clip(cv2.GaussianBlur(wgt, (0, 0), sigma) / 0.15, 0, 1)
    gr, gb = float((wgt * lr).sum() / glob), float((wgt * lb).sum() / glob)
    mr = trust * mr + (1 - trust) * gr
    mb = trust * mb + (1 - trust) * gb
    return np.stack([mr, mb], -1).astype(np.float32), wgt, frac


def wall_neutral(lin: np.ndarray, amount: float = 60, exclude: np.ndarray | None = None) -> tuple:
    """Quita el tinte de la luz medido en paredes y techo, por zonas. `amount` 0..100. Lo de `exclude` (la vista por las ventanas) no se
    mide ni se cambia: tiene la luz de fuera. (imagen, informe)."""
    out = lin.astype(np.float32).copy()
    if amount <= 0:
        return out, {"cast": 0.0, "measured": 0.0}
    cm, _, frac = cast_map(lin, exclude)
    rep = {"measured": round(frac, 3)}
    if frac < 0.03:
        rep["cast"] = 0.0
        rep["note"] = "Casi no hay paredes lisas que medir: no se cambia el color."
        return out, rep
    cm = _up(cm, lin.shape[:2]) * (amount / 100)
    rep["cast"] = round(float(np.abs(cm).mean()), 4)
    k = 0.95                                        # nunca del todo: algo de calidez es la luz de la casa
    out[..., 0] *= np.exp(-k * cm[..., 0])
    out[..., 2] *= np.exp(-k * cm[..., 1])
    # el mismo brillo que antes
    y0, y1 = luma(lin), luma(out)
    out *= (y0 / (y1 + 1e-6))[..., None]
    if exclude is not None:
        a = (_up(exclude, lin.shape[:2]) if exclude.shape != lin.shape[:2] else exclude)[..., None]
        out = out * (1 - a) + lin * a
    return np.clip(out, 0, 1), rep


# ------------------------------------------------------------------ cielo
def sky_mask(lin: np.ndarray) -> np.ndarray:
    import masks
    small, _ = _small(lin)
    disp = np.clip(small, 0, 1) ** (1 / 2.2)
    return np.clip(_up(masks._sky(disp.astype(np.float32)), lin.shape[:2]), 0, 1)


def sky_image(kind: str, h: int, w: int) -> np.ndarray:
    """Degradado de cielo lineal (arriba → horizonte)."""
    _, top, bottom = SKIES[kind]
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None] ** 0.8
    col = np.array(top, np.float32) * (1 - t) + np.array(bottom, np.float32) * t
    return np.ascontiguousarray(np.broadcast_to(col, (h, w, 3))) ** 2.2


def replace_sky(lin: np.ndarray, mask: np.ndarray, sky: str | np.ndarray, amount: float = 100) -> tuple:
    """Sustituye el cielo (`sky` = clave de SKIES o imagen lineal). El brillo sigue al del cielo de la toma para que
    no parezca pegado. (imagen, informe)."""
    out = lin.astype(np.float32).copy()
    cover = float((mask > 0.5).mean())
    if cover < 0.01:
        return out, {"sky": 0.0, "note": "No se ha encontrado cielo (o es muy pequeño)."}
    h, w = lin.shape[:2]
    rows = np.where((mask > 0.5).any(axis=1))[0]
    y1 = int(rows.max()) + 1
    if isinstance(sky, str):
        src = sky_image(sky, y1, w)
    else:
        sh, sw = sky.shape[:2]
        s = max(w / sw, y1 / sh)
        big = cv2.resize(sky, (max(w, int(sw * s + 1)), max(y1, int(sh * s + 1))), interpolation=cv2.INTER_AREA)
        ox = (big.shape[1] - w) // 2
        src = big[big.shape[0] - y1:, ox:ox + w].astype(np.float32)
    full = np.zeros_like(out)
    full[:y1] = src
    inside = mask > 0.5
    ratio = float(np.median(luma(lin)[inside]) / (np.median(luma(full)[inside]) + 1e-4))
    full *= float(np.clip(ratio, 0.5, 1.6))
    a = (mask * amount / 100)[..., None]
    out = out * (1 - a) + full * a
    return np.clip(out, 0, 1), {"sky": round(cover, 3)}


# ------------------------------------------------------------------ todo junto
def interior(lin: np.ndarray, p: dict | None = None, dark: np.ndarray | None = None,
             sky_src: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    """Ventanas → paredes → cielo, en ese orden. `sky_src` = imagen lineal si `p["sky"]` es «image»."""
    q = params(p)
    rep: dict = {}
    out = lin.astype(np.float32)
    ok = None
    if dark is not None and (q["windows"] or q["walls"] > 0):
        dark, ok = match_dark(out, dark)
    win, boxes = window_mask(out, dark=dark) if q["windows"] or q["walls"] > 0 else (None, [])
    if q["windows"]:
        out, r = window_pull(out, win, dark, q["win_level"], ok)
        r["count"] = len(boxes)
        rep["windows"] = r
    if q["walls"] > 0:
        out, rep["walls"] = wall_neutral(out, q["walls"], exclude=win)
    if q["sky"]:
        m = sky_mask(out)
        src = sky_src if q["sky"] == "image" else q["sky"]
        if src is not None and (not isinstance(src, str) or src in SKIES):
            out, rep["sky"] = replace_sky(out, m, src, q["sky_amount"])
    return out, rep

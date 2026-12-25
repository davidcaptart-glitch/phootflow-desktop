"""Quitar el fondo a un grupo entero (un equipo: 10–25 personas en dos filas, balón, trofeo, pancarta). Sin Qt.

Ningún modelo solo basta: IS-Net (el de PRODUCT, `product.cutout`) mira la foto entera a 1024 px y deja fuera a
quien queda en un extremo o pierde los huecos entre piernas; las personas de EDITS (MediaPipe, `masks.segment`)
encuentran a todos pero a 256 px y sin balón. Aquí se combinan:

1. Quién hay: personas y balón con YOLOX (`smartcrop.Detector`, el del recorte inteligente de EVENTS).
2. Máscara gruesa de la foto entera: lo más de IS-Net y de las personas de EDITS.
3. Detalle por trozos: IS-Net otra vez en un recorte alrededor de cada persona y de cada balón (`crop_detail`), a su
   resolución; así salen el pelo, los dedos, las botas y los huecos entre brazos y piernas. Un trozo nunca añade
   nada fuera de su sitio: solo cuenta dentro de la zona del grupo (`region`) y cerca de lo grueso.
4. Borde ajustado a la foto (filtro guiado de `bokeh`), sin manchas sueltas lejos del grupo, y sin el cerco del
   color del fondo (`decontaminate`: el color de cada píxel del borde sin la parte del fondo).
5. Retoques a mano: los trazos de añadir y quitar de `product.cutout` (`strokes`).

`measure` da las cifras para juzgar sin mirar la foto: personas encontradas frente a personas dentro del recorte,
huecos (zonas transparentes rodeadas por el grupo), lo que sobra fuera de las personas y el ancho del borde.
"""
from __future__ import annotations

import os
import threading

import cv2
import numpy as np

WORK_SIDE = 3000          # lado largo con el que se trabaja (el resultado se escala a la foto si es mayor)
PAD = 0.22                # margen alrededor de cada persona en su trozo (brazos al aire, balón en la mano)
MIN_PERSON = 0.004        # personas más pequeñas que esto (área de la caja / foto) no son del grupo

_S = {"det": None, "lock": threading.Lock()}
from smartcrop import PERSON, BALL  # noqa: E402  (los nombres de las clases del detector)


def _models_dir() -> str:
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow", "modelos")


def detector():
    """YOLOX de EVENTS, si está en la carpeta de modelos (no se descarga aquí)."""
    with _S["lock"]:
        if _S["det"] is None:
            import smartcrop as SC
            p = os.path.join(_models_dir(), "yolox_tiny.onnx")
            _S["det"] = SC.Detector(p, threads=2) if os.path.exists(p) else False
        return _S["det"] or None


def detect(rgb: np.ndarray) -> list:
    """[[clase, confianza, x0, y0, x1, y1]…] normalizadas; solo personas y balones del grupo. La foto entera y en
    cuatro trozos que se solapan (YOLOX mira a 416 px: en un equipo de 25, los de la fila de abajo son pequeños)."""
    det = detector()
    if det is None:
        return []
    h, w = rgb.shape[:2]
    img = rgb.astype(np.float32) / 255.0
    found = list(det.detect(img))
    for ty in (0.0, 0.4):
        for tx in (0.0, 0.4):
            y0, x0 = int(ty * h), int(tx * w)
            y1, x1 = int(min(h, y0 + 0.6 * h)), int(min(w, x0 + 0.6 * w))
            for o in det.detect(img[y0:y1, x0:x1]):
                found.append([o[0], o[1], (x0 + o[2] * (x1 - x0)) / w, (y0 + o[3] * (y1 - y0)) / h,
                              (x0 + o[4] * (x1 - x0)) / w, (y0 + o[5] * (y1 - y0)) / h])
    out = []
    for cls in (PERSON, BALL):
        items = [o for o in found if o[0] == cls]
        if not items:
            continue
        boxes = [[o[2] * w, o[3] * h, (o[4] - o[2]) * w, (o[5] - o[3]) * h] for o in items]
        keep = cv2.dnn.NMSBoxes(boxes, [o[1] for o in items], 0.0, 0.5)
        for i in np.array(keep).ravel():
            o = items[i]
            if cls == PERSON and (o[4] - o[2]) * (o[5] - o[3]) < MIN_PERSON:
                continue
            if any(_inside(o, q) for q in out if q[0] == cls):
                continue                    # una caja casi entera dentro de otra: la misma persona partida
            out.append(o)
    return out


def _inside(a, b, frac=0.85) -> bool:
    ix = max(0.0, min(a[4], b[4]) - max(a[2], b[2]))
    iy = max(0.0, min(a[5], b[5]) - max(a[3], b[3]))
    return ix * iy >= frac * (a[4] - a[2]) * (a[5] - a[3])


def _isnet(rgb: np.ndarray) -> np.ndarray | None:
    import product.cutout as PC
    if not PC.model_ready():
        return None
    a = PC.predict(rgb)
    return cv2.resize(a, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)


def _people(rgb: np.ndarray) -> np.ndarray | None:
    try:
        import masks as M
        if not M._CFG.get("model_dir"):
            M.configure(_models_dir())
        p = M.segment(rgb.astype(np.float32) / 255.0)
        return np.clip(1.0 - p[..., 0], 0, 1).astype(np.float32)
    except Exception:
        return None


def _boxes_px(objs, w, h, pad=0.0, keep=(PERSON, BALL)):
    out = []
    for o in objs:
        if o[0] not in keep:
            continue
        x0, y0, x1, y1 = o[2] * w, o[3] * h, o[4] * w, o[5] * h
        bw, bh = x1 - x0, y1 - y0
        out.append((o[0], int(max(0, x0 - pad * bw)), int(max(0, y0 - pad * bh)),
                    int(min(w, x1 + pad * bw)), int(min(h, y1 + pad * bh))))
    return out


def region(objs, w, h) -> np.ndarray:
    """Dónde puede haber grupo: las cajas de personas y balones con aire (uint8 0/1)."""
    m = np.zeros((h, w), np.uint8)
    for _, x0, y0, x1, y1 in _boxes_px(objs, w, h, PAD):
        m[y0:y1, x0:x1] = 1
    return m


def tiles(objs, w, h) -> list[tuple]:
    """Trozos cuadrados que cubren el grupo, del alto de 1,5 personas y solapados un tercio: menos pasadas de IS-Net
    que una por persona (un equipo de 20 en dos filas, unas 6) y cada persona entera en alguno."""
    boxes = _boxes_px(objs, w, h, PAD)
    if not boxes:
        return []
    hs = sorted(y1 - y0 for _, x0, y0, x1, y1 in boxes if _ == PERSON) or [min(w, h) // 3]
    side = int(min(max(w, h), max(64, 1.5 * hs[len(hs) // 2])))
    X0, Y0 = min(b[1] for b in boxes), min(b[2] for b in boxes)
    X1, Y1 = max(b[3] for b in boxes), max(b[4] for b in boxes)
    step = max(32, int(side * 2 / 3))
    out = []
    ys = list(range(Y0, max(Y0 + 1, Y1 - side + step), step)) or [Y0]
    xs = list(range(X0, max(X0 + 1, X1 - side + step), step)) or [X0]
    for ty in ys:
        for tx in xs:
            x0, y0 = max(0, min(tx, w - side)), max(0, min(ty, h - side))
            out.append(("tile", x0, y0, min(w, x0 + side), min(h, y0 + side)))
    return out


def crop_detail(rgb: np.ndarray, objs, mode: str = "tiles") -> np.ndarray:
    """IS-Net en trozos a su resolución (`tiles`, o uno por persona y balón con `mode="people"`); lo más de todos."""
    h, w = rgb.shape[:2]
    out = np.zeros((h, w), np.float32)
    parts = tiles(objs, w, h) if mode == "tiles" else _boxes_px(objs, w, h, PAD)
    for cls, x0, y0, x1, y1 in parts:
        if x1 - x0 < 16 or y1 - y0 < 16:
            continue
        a = _isnet(rgb[y0:y1, x0:x1])
        if a is None:
            return out
        out[y0:y1, x0:x1] = np.maximum(out[y0:y1, x0:x1], a)
    return out


def _keep_group(a: np.ndarray, objs) -> np.ndarray:
    """Quita las manchas que no tocan a ninguna persona ni balón."""
    h, w = a.shape
    m = (a > 0.5).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 2:
        return a
    seeds = np.zeros_like(m)
    for _, x0, y0, x1, y1 in _boxes_px(objs, w, h, -0.25):   # el centro de cada caja
        seeds[y0:y1, x0:x1] = 1
    good = np.unique(lab[(seeds > 0) & (m > 0)])
    keep = np.isin(lab, good[good > 0])
    near = cv2.dilate(keep.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return np.where(near, a, 0).astype(np.float32)


def decontaminate(rgb: np.ndarray, a: np.ndarray, sig: float | None = None) -> np.ndarray:
    """El color del borde sin el del fondo: F = (I − (1 − α)·B) / α, con B = el fondo de alrededor. `sig`: el radio
    del fondo de alrededor (por defecto, según el tamaño; un trozo pasa el de la foto entera)."""
    img = rgb.astype(np.float32)
    bgw = (1.0 - a) ** 2
    sig = sig or max(2.0, max(a.shape) / 300.0)
    num = cv2.GaussianBlur(img * bgw[..., None], (0, 0), sig)
    den = cv2.GaussianBlur(bgw, (0, 0), sig)[..., None]
    B = num / np.maximum(den, 1e-4)
    edge = (a > 0.02) & (a < 0.98)
    al = np.clip(a, 0.15, 1.0)[..., None]
    F = np.clip((img - (1.0 - al) * B) / al, 0, 255)
    out = img.copy()
    out[edge] = F[edge]
    return out.astype(np.uint8)


def alpha(rgb: np.ndarray, objs=None, strokes=None, method: str = "group", detail: str = "tiles") -> np.ndarray:
    """Alfa float32 0..1 al tamaño de `rgb` (uint8 RGB). `method`: group (la combinación), isnet, people o graphics
    (lo de antes, para comparar)."""
    rgb = np.ascontiguousarray(rgb[..., :3]).astype(np.uint8)
    h, w = rgb.shape[:2]
    if method == "graphics":
        import graphics_engine as G
        out, _ = G.remove_background(rgb, "auto", feather=0)
        a = out[..., 3].astype(np.float32) / 255.0
    elif method == "isnet":
        a = _isnet(rgb)
        a = np.zeros((h, w), np.float32) if a is None else a
    elif method == "people":
        a = _people(rgb)
        a = np.zeros((h, w), np.float32) if a is None else a
    else:
        objs = detect(rgb) if objs is None else objs
        coarse = [x for x in (_isnet(rgb), _people(rgb)) if x is not None]
        g = np.maximum.reduce(coarse) if coarse else np.zeros((h, w), np.float32)
        if objs:
            reg = region(objs, w, h).astype(np.float32)
            fine = crop_detail(rgb, objs, detail)
            near = cv2.dilate((g > 0.25).astype(np.uint8),
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))).astype(np.float32)
            # el detalle manda dentro del grupo; lo grueso solo rellena a quien el trozo no vio
            # el detalle manda dentro del grupo (ahí están los huecos entre piernas); lo grueso solo rellena a quien
            # ningún trozo vio
            a = np.where(reg > 0, np.where(fine > 0.05, fine * near, g * (g > 0.6)), 0)
        else:
            a = g
        import bokeh as BK
        a = np.clip(BK.subject_alpha(rgb.astype(np.float32) / 255.0, a.astype(np.float32)), 0, 1)
        if objs:
            a = _keep_group(a, objs)
    if strokes:
        import product.cutout as PC
        a = PC.apply_strokes(a, strokes)
    return np.clip(a, 0, 1).astype(np.float32)


def cutout(rgb: np.ndarray, objs=None, strokes=None, method: str = "group", detail: str = "tiles") -> np.ndarray:
    """RGBA uint8 con el fondo transparente y el borde sin cerco."""
    a = alpha(rgb, objs, strokes, method, detail)
    col = decontaminate(rgb[..., :3], a)
    return np.dstack([col, np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)])


def load(path: str, side: int = WORK_SIDE) -> np.ndarray | None:
    """La foto (también RAW) en RGB uint8, con el lado largo ≤ `side`."""
    import graphics_engine as G
    return G.load_rgb(path, side)


def consensus(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """Donde IS-Net y las personas de EDITS están de acuerdo: (seguro grupo, seguro fondo). Para medir sin mirar."""
    i, p = _isnet(rgb), _people(rgb)
    if i is None or p is None:
        return None
    return (i > 0.6) & (p > 0.6), (i < 0.15) & (p < 0.15)


def measure(a: np.ndarray, objs, cons=None) -> dict:
    """Las cifras del recorte: personas (encontradas y dentro), balones, huecos, lo que sobra y el borde."""
    h, w = a.shape
    m = a > 0.5
    people = _boxes_px(objs, w, h, -0.3, (PERSON,))
    inside = sum(1 for _, x0, y0, x1, y1 in people if x1 > x0 and y1 > y0 and m[y0:y1, x0:x1].mean() >= 0.5)
    balls = _boxes_px(objs, w, h, -0.2, (BALL,))
    balls_in = sum(1 for _, x0, y0, x1, y1 in balls if x1 > x0 and y1 > y0 and m[y0:y1, x0:x1].mean() >= 0.5)
    reg = region(objs, w, h) if objs else np.ones((h, w), np.uint8)
    out_reg = float((m & (reg == 0)).sum()) / max(1, m.sum())
    # huecos: zonas transparentes que el grupo rodea (entre brazos y piernas)
    inv = (~m).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
    holes = [i for i in range(1, n) if i not in border and st[i, cv2.CC_STAT_AREA] >= 0.00002 * h * w]
    semi = (a > 0.05) & (a < 0.95)
    edge = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    agree = {}
    if cons is not None:
        fg, bg = cons
        agree = {"missing": round(float((fg & ~m).sum()) / max(1, fg.sum()), 4),
                 "extra": round(float((bg & m).sum()) / max(1, bg.sum()), 4)}
    return {**agree, "people": len(people), "people_in": inside, "balls": len(balls), "balls_in": balls_in,
            "holes": len(holes), "coverage": round(float(m.mean()), 4), "outside": round(out_reg, 4),
            "edge_px": round(float(semi.sum()) / max(1, edge.sum()), 2)}

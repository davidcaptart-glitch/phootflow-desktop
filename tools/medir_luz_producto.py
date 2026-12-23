"""Mide la luz de PRODUCT STUDIO con fotos sintéticas de productos difíciles y dice dónde falla (prueba aparte,
sin sección en la ventana; David la probará con fotos suyas).

    python tools/medir_luz_producto.py                 # tabla
    python tools/medir_luz_producto.py --isnet         # también con IS-Net (si el modelo ya está descargado)
    python tools/medir_luz_producto.py --guardar CARPETA   # guarda foto, recorte y escena de cada caso
    python tools/medir_luz_producto.py --fotos CARPETA     # tus fotos: solo lo que no necesita la verdad

Cada foto sintética lleva su verdad (qué es producto y cuánto deja ver el fondo), así que se mide:
- recorte: coincidencia con la silueta (IoU), error en el borde, brillos perdidos (reflejos que el recorte toma
  por fondo) y el fondo viejo que queda dentro de lo transparente;
- luz de la escena: si la sombra cae al lado contrario de la luz, y si la luz de la foto contradice la de la
  escena (PhootFlow no vuelve a iluminar el producto: solo pone fondo, sombras y reflejo);
- fidelidad: el producto sale igual que en el recorte.
Nada sale del equipo.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import product.cutout as C  # noqa: E402
import product.scene as SC  # noqa: E402

H, W = 900, 700
BG = np.array([228, 226, 222], np.float32)


def _shade(mask, left=0.25, right=-0.2):
    """Luz de izquierda a derecha dentro de la máscara (la de la foto)."""
    xs = np.linspace(left, right, W, dtype=np.float32)[None, :, None]
    return 1 + xs * mask[..., None]


def _compose(color, alpha, extra=None):
    """Foto = producto sobre el fondo de estudio con viñeteo suave y ruido de cámara."""
    yy, xx = np.mgrid[:H, :W].astype(np.float32)
    vig = 1 - 0.06 * (((xx - W / 2) / W) ** 2 + ((yy - H / 2) / H) ** 2) * 4
    bg = BG[None, None] * vig[..., None]
    img = color * alpha[..., None] + bg * (1 - alpha[..., None])
    if extra is not None:
        img = extra(img)
    rng = np.random.default_rng(3)
    img = img + rng.normal(0, 1.8, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def caja():
    m = np.zeros((H, W), np.float32)
    cv2.rectangle(m, (190, 260), (510, 800), 1, -1)
    col = np.full((H, W, 3), (70, 120, 160), np.float32) * _shade(m)
    cv2.rectangle(col, (230, 420), (470, 560), (235, 230, 220), -1)
    return _compose(col, m), m, "mate y opaca"


def botella():
    m = np.zeros((H, W), np.float32)
    cv2.rectangle(m, (270, 330), (430, 820), 1, -1)
    cv2.ellipse(m, (350, 330), (80, 70), 0, 180, 360, 1, -1)
    cv2.rectangle(m, (320, 170), (380, 270), 1, -1)
    col = np.full((H, W, 3), (25, 70, 40), np.float32) * _shade(m, 0.5, -0.4)
    spec = np.zeros((H, W), np.float32)
    cv2.rectangle(spec, (292, 300), (312, 790), 1, -1)                 # reflejo largo del softbox
    spec = cv2.GaussianBlur(spec, (0, 0), 4)
    col = col * (1 - spec[..., None]) + 252 * spec[..., None]
    return _compose(col, m), m, "brillante (reflejo casi blanco junto al fondo claro)"


def vaso():
    m = np.zeros((H, W), np.float32)
    cv2.rectangle(m, (230, 250), (470, 800), 0.25, -1)                 # cristal: deja ver el 75 % del fondo
    cv2.rectangle(m, (230, 250), (470, 800), 0.9, 8)                   # el canto se ve más
    cv2.rectangle(m, (236, 700), (464, 800), 0.8, -1)                  # base gruesa
    col = np.full((H, W, 3), (200, 215, 220), np.float32)
    return _compose(col, m), m, "transparente (vaso de cristal)"


def planta():
    m = np.zeros((H, W), np.float32)
    rng = np.random.default_rng(7)
    cv2.rectangle(m, (270, 640), (430, 820), 1, -1)                    # maceta
    for _ in range(14):
        a = rng.uniform(-2.6, -0.5)
        L = rng.uniform(220, 420)
        x1, y1 = 350 + int(math.cos(a) * L), 640 + int(math.sin(a) * L)
        cv2.line(m, (350, 640), (x1, y1), 1, 3)                        # tallos finos
        cv2.ellipse(m, (x1, y1), (int(rng.uniform(22, 40)), 10), math.degrees(a), 0, 360, 1, -1)
    col = np.full((H, W, 3), (60, 140, 70), np.float32) * _shade(m)
    col[640:] = (180, 110, 80)
    return _compose(col, m), m, "irregular (hojas y tallos finos)"


def blanco():
    m = np.zeros((H, W), np.float32)
    cv2.ellipse(m, (330, 520), (150, 230), 0, 0, 360, 1, -1)
    cv2.ellipse(m, (500, 520), (70, 90), 0, 0, 360, 1, 26)             # asa
    col = np.full((H, W, 3), (240, 238, 235), np.float32) * _shade(m, 0.04, -0.08)
    return _compose(col, m), m, "blanco sobre fondo claro"


def anillo():
    m = np.zeros((H, W), np.float32)
    cv2.circle(m, (350, 470), 210, 1, -1)
    cv2.circle(m, (350, 470), 150, 0, -1)                              # el agujero deja ver el fondo
    col = np.full((H, W, 3), (190, 160, 70), np.float32) * _shade(m, -0.3, 0.4)   # luz por la derecha
    return _compose(col, m), m, "con agujero (anillo)"


CASES = (("Caja", caja), ("Botella", botella), ("Vaso", vaso), ("Planta", planta), ("Taza blanca", blanco),
         ("Anillo", anillo))


# ------------------------------------------------------------------ medidas
def recorte(rgb, method):
    base = C.classic(rgb) if method == "classic" else C.predict(rgb)
    return C.refine(rgb, base, {})


def medir_recorte(rgb, truth, a):
    t = truth > 0.5
    p = a > 0.5
    iou = (t & p).sum() / max(1, (t | p).sum())
    ring = cv2.dilate(t.astype(np.uint8), np.ones((9, 9))) - cv2.erode(t.astype(np.uint8), np.ones((9, 9)))
    edge = float(np.abs(a - truth)[ring > 0].mean()) if ring.any() else 0.0
    lum = rgb.astype(np.float32).mean(2)
    hi = t & (lum > 235)
    lost = float((a[hi] < 0.5).mean()) if hi.any() else 0.0
    semi = (truth > 0.05) & (truth < 0.6)
    # lo transparente: cuánto fondo viejo queda (el recorte lo toma opaco con el gris del estudio dentro)
    left = float(np.clip(a[semi] - truth[semi], 0, 1).mean()) if semi.any() else 0.0
    return {"iou": iou, "edge": edge, "lost": lost, "semi": left, "has_hi": bool(hi.any()), "has_semi": bool(semi.any())}


def luz_de_la_foto(rgb, mask):
    """Lado de la luz de la foto: pendiente izquierda→derecha de la luminancia dentro del producto (−1..1)."""
    lum = rgb.astype(np.float32).mean(2)
    ys, xs = np.nonzero(mask > 0.5)
    if len(xs) < 100:
        return 0.0
    k = np.polyfit((xs - xs.mean()) / max(1, xs.std()), lum[ys, xs], 1)[0]
    return float(np.clip(k / 20, -1, 1))          # + = más claro a la derecha


def medir_escena(cut_rgba):
    """Sombra con la luz a la izquierda y a la derecha: debe caer al otro lado. Fidelidad del producto."""
    out = {}
    for side, az in (("izq", -70.0), ("der", 70.0)):
        s = dict(SC.DEFAULTS, background="white", azimuth=az, contact=0, cast=80, elevation=35)
        img, lay = SC.render(cut_rgba, s)
        prod = np.zeros(img.shape[:2], bool)
        cut = SC.crop_to_alpha(cut_rgba)
        prod[lay["y0"]:lay["y0"] + lay["ph"], lay["x0"]:lay["x0"] + lay["pw"]] = cut[..., 3] > 8
        dark = (255 - img.astype(np.float32).mean(2)) * (~prod)
        xs = np.arange(img.shape[1])[None, :]
        cx = float((dark * xs).sum() / max(1e-6, dark.sum())) if dark.sum() > 0 else lay["x0"] + lay["pw"] / 2
        out[side] = cx - (lay["x0"] + lay["pw"] / 2)
        out["fid_" + side] = SC.fidelity(img, cut_rgba, lay)
    out["ok"] = out["izq"] > 0 > out["der"]
    return out


def donde_falla(name, r, e, photo_side):
    msg = []
    if r["iou"] < 0.95:
        msg.append(f"el recorte coincide solo un {r['iou'] * 100:.0f} % con la silueta")
    if r["edge"] > 0.12:
        msg.append(f"borde impreciso ({r['edge']:.2f})")
    if r["has_hi"] and r["lost"] > 0.05:
        msg.append(f"pierde el {r['lost'] * 100:.0f} % de los brillos (los toma por fondo)")
    if r["has_semi"] and r["semi"] > 0.15:
        msg.append(f"lo transparente sale opaco con el fondo viejo dentro ({r['semi'] * 100:.0f} % de más)")
    if not e["ok"]:
        msg.append("la sombra no cae al lado contrario de la luz")
    if max(e["fid_izq"], e["fid_der"]) > 0:
        msg.append(f"el producto cambia ({max(e['fid_izq'], e['fid_der'])}/255)")
    az = SC.DEFAULTS["azimuth"]
    if abs(photo_side) > 0.2 and photo_side * az < 0:
        lado = "izquierda" if photo_side < 0 else "derecha"
        msg.append(f"la foto tiene la luz por la {lado} y la escena por el otro lado: se nota "
                   "(no se vuelve a iluminar el producto)")
    return msg


def run(isnet=False, save=None):
    methods = ["classic"] + (["isnet"] if isnet and C.model_ready() else [])
    if isnet and len(methods) == 1:
        print("IS-Net no está descargado: solo el recorte clásico.")
    rows = []
    print(f"{'Caso':12} {'Método':8} {'IoU':>5} {'Borde':>6} {'Brillos':>8} {'Transp.':>8} {'Sombra':>7} {'Fiel':>5}")
    for name, fn in CASES:
        rgb, truth, kind = fn()
        for m in methods:
            a = recorte(rgb, m)
            r = medir_recorte(rgb, truth, a)
            rgba = np.dstack([rgb, (a * 255 + 0.5).astype(np.uint8)])
            e = medir_escena(rgba)
            side = luz_de_la_foto(rgb, truth)
            rows.append((name, kind, m, r, e, donde_falla(name, r, e, side)))
            lost = f"{r['lost'] * 100:.0f}%" if r["has_hi"] else "—"
            semi = f"{r['semi'] * 100:.0f}%" if r["has_semi"] else "—"
            print(f"{name:12} {m:8} {r['iou'] * 100:4.0f}% {r['edge']:6.2f} {lost:>8} {semi:>8} "
                  f"{'bien' if e['ok'] else 'MAL':>7} {max(e['fid_izq'], e['fid_der']):>5}")
            if save:
                os.makedirs(save, exist_ok=True)
                base = os.path.join(save, f"{name.replace(' ', '_')}_{m}")
                cv2.imwrite(base + "_foto.png", rgb[..., ::-1])
                cv2.imwrite(base + "_recorte.png", cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
                img, _ = SC.render(rgba, dict(SC.DEFAULTS, background="white"))
                cv2.imwrite(base + "_escena.png", img[..., ::-1])
    print("\nDónde falla:")
    for name, kind, m, _, _, msg in rows:
        print(f"- {name} ({kind}, {m}): " + ("; ".join(msg) if msg else "bien"))
    return rows


def run_photos(folder):
    """Tus fotos: sin la verdad no hay IoU; se mide la sombra, la fidelidad y la luz de la foto."""
    for n in sorted(os.listdir(folder)):
        if not n.lower().endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff")):
            continue
        rgb = C.load(os.path.join(folder, n), 1600)
        a = recorte(rgb, "isnet" if C.model_ready() else "classic")
        rgba = np.dstack([rgb, (a * 255 + 0.5).astype(np.uint8)])
        e = medir_escena(rgba)
        side = luz_de_la_foto(rgb, a)
        print(f"- {n}: sombra {'bien' if e['ok'] else 'MAL'} · fiel {max(e['fid_izq'], e['fid_der'])}/255 · "
              f"luz de la foto {'izquierda' if side < -0.2 else 'derecha' if side > 0.2 else 'de frente'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--isnet", action="store_true")
    ap.add_argument("--guardar")
    ap.add_argument("--fotos")
    a = ap.parse_args()
    if a.fotos:
        run_photos(a.fotos)
    else:
        run(a.isnet, a.guardar)

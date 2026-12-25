"""Mejorar una foto de un plato (sin Qt): qué le pasa, qué propongo y el resultado. D-360.

Todo sale de motores que ya existen: el recorte de PRODUCT (`product.cutout`: el plato y lo que hay encima), el desenfoque
con el sujeto nítido (`bokeh`), los fondos de estudio y la sombra de contacto (`backdrops`), el enderezado y la nitidez de
Events (`engine`) y el relleno de OpenCV que usa el corrector de Edits (`cv2.inpaint`). Aquí solo se juntan.

    a = analyze(ruta)                  # medidas en caché de memoria (por ruta, tamaño y fecha)
    plan = propose(plan, a)            # enciende lo que hace falta, con cuánto
    rgb = render(ruta, plan, side)     # float32 sRGB 0..1; side = 0: resolución completa

Reglas (D-360):
- **Nunca se añade comida**: limpiar solo rellena manchas del plato y la mesa, fuera de la comida; la textura solo realza
  lo que hay; el color se corrige con el plato como gris de referencia.
- Lo que está pegado a la comida (puede ser una semilla del pan) se deja (`near_food`, `keep`): lo quitas tú.
- Un fondo nuevo es un montaje (`food.model.is_montage`): lo dice la ventana y queda apuntado en el archivo.
- Lo que acierta todo esto solo se comprobará con fotos reales.
"""
from __future__ import annotations

import os
import threading

import cv2
import numpy as np

import food.model as FM

WORK_SIDE = 1200          # lado largo de las medidas (`analyze`)
PLATE_CHROMA = 14.0       # croma (Lab) por debajo del cual un píxel claro es plato
PLATE_L = 55.0
FOOD_DE = 22.0            # lo que se separa del plato al menos esto (ΔE76) es comida… o una mancha
SPOT_DE = 16.0
SPOT_MIN, SPOT_MAX = 1.5e-5, 4e-3      # tamaño de una miga o mancha, en parte de la foto
STAIN_AREA = 5e-4
NEAR_FOOD = 0.025         # más cerca que esto (parte del lado largo) de la comida: puede ser de la comida
TARGET_L = 0.86          # luces del plato (percentil 95 de la luminancia sRGB) que se buscan: el blanco del plato, blanco
DARK_L, BRIGHT_L = 0.74, 0.97
CAST_MIN = 4.0            # dominante (a*, b*) que se nota
SHARP_MIN = 0.008         # por debajo, la comida está movida (`engine.sharpness`; medido con el plato sintético desenfocado
                          # σ = 3 px a 1200 px: hay que confirmarlo con fotos reales)
PRINT_PX = 1800           # menos que esto de lado largo: para web y redes, no para imprimir (15 cm a 300 ppp)
BACKDROPS = {"light": ("paper", {"color": "#ece8e1", "vignette": 18, "floor": 20, "grain": 5}),
             "slate": ("painted", {"color": "#3b3e42", "color2": "#1c1e21", "scale": 28, "vignette": 40, "grain": 30}),
             "cream": ("paper", {"color": "#e8d9bd", "vignette": 25, "floor": 25, "grain": 8})}

_CACHE: dict = {}
_LOCK = threading.Lock()
# las pruebas (y quien ya tenga la máscara) la pueden dar: f(ruta, rgb uint8) -> alfa float32 al tamaño de rgb
subject_fn = None


# ------------------------------------------------------------------ cargar y separar
def load(path: str, side: int = 0) -> np.ndarray:
    """La foto como sRGB float32 0..1 (los RAW, revelados como en Events)."""
    import product.cutout as CO
    return CO.load(path, side).astype(np.float32) / 255.0


def subject_alpha(path: str, rgb8: np.ndarray) -> np.ndarray:
    """El plato con lo que lleva encima (float32 0..1 al tamaño de `rgb8`): el recorte de PRODUCT, con la IA si el modelo
    está y si no el clásico."""
    if subject_fn is not None:
        return np.asarray(subject_fn(path, rgb8), np.float32)
    import product.cutout as CO
    import product.model as PM
    method = "ai" if CO.model_ready() else "classic"
    base = CO.base_alpha(path, method, rgb8 if max(rgb8.shape[:2]) <= CO.WORK_PX else None)
    return CO.refine(rgb8, base, dict(PM.CUTOUT_DEFAULTS, method=method))


def _lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(np.clip(rgb, 0, 1).astype(np.float32), cv2.COLOR_RGB2LAB)


def plate_color(lab: np.ndarray, sub: np.ndarray):
    """Color Lab del plato: lo más claro y menos saturado del sujeto, si ocupa una parte grande (con una dominante de
    luz el plato blanco ya no es gris: por eso se mide relativo y no con un umbral fijo de croma). None sin plato."""
    n = int(sub.sum())
    L, chroma = lab[..., 0][sub], np.hypot(lab[..., 1], lab[..., 2])[sub]
    bright = L >= np.percentile(L, 50)
    if bright.sum() < 64:
        return None
    pale = bright & (chroma <= np.percentile(chroma[bright], 50))
    if pale.sum() < 64:
        return None
    ref = np.median(lab[sub][pale], axis=0)
    if ref[0] < PLATE_L or np.hypot(ref[1], ref[2]) > PLATE_CHROMA * 2.5:
        return None
    de = np.linalg.norm(lab[sub] - ref[None, :], axis=1)
    return ref if (de < FOOD_DE * 0.6).sum() >= 0.15 * n else None


def food_mask(rgb: np.ndarray, alpha: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """(comida 0/1 float32, color Lab del plato o None). La comida = lo del sujeto que no es del color del plato, en
    piezas grandes; sin un plato claro que se vea, todo el sujeto."""
    lab = _lab(rgb)
    sub = alpha > 0.5
    n = int(sub.sum())
    if n < 64:
        return sub.astype(np.float32), None
    ref = plate_color(lab, sub)
    if ref is None:
        return sub.astype(np.float32), None
    de = np.linalg.norm(lab - ref[None, None, :], axis=2)
    f = (sub & (de > FOOD_DE)).astype(np.uint8)
    k = max(3, int(0.006 * max(f.shape)) | 1)
    f = cv2.morphologyEx(f, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    f = cv2.morphologyEx(f, cv2.MORPH_CLOSE, np.ones((k * 2 + 1,) * 2, np.uint8))
    cnt, lab_i, st, _ = cv2.connectedComponentsWithStats(f, connectivity=8)
    keep = [i for i in range(1, cnt) if st[i, cv2.CC_STAT_AREA] >= 0.02 * n]
    return np.isin(lab_i, keep).astype(np.float32), ref


def find_spots(rgb: np.ndarray, alpha: np.ndarray, food: np.ndarray, plate_lab) -> list[dict]:
    """Migas y manchas en el plato: trozos pequeños de otro color dentro del plato y fuera de la comida. Lo que está pegado
    a la comida se marca `near_food` y se deja (`keep`)."""
    if plate_lab is None:
        return []
    h, w = alpha.shape[:2]
    side, area = max(h, w), float(h * w)
    lab = _lab(rgb)
    de = np.linalg.norm(lab - np.asarray(plate_lab)[None, None, :], axis=2)
    er = max(3, int(0.01 * side))
    zone = cv2.erode((alpha > 0.5).astype(np.uint8), np.ones((er, er), np.uint8)) > 0
    zone &= food < 0.5
    cand = (zone & (de > SPOT_DE)).astype(np.uint8)
    dist = cv2.distanceTransform((food < 0.5).astype(np.uint8), cv2.DIST_L2, 5)
    cnt, lab_i, st, cen = cv2.connectedComponentsWithStats(cand, connectivity=8)
    out = []
    for i in range(1, cnt):
        a = st[i, cv2.CC_STAT_AREA] / area
        if not SPOT_MIN <= a <= SPOT_MAX:
            continue
        x, y = cen[i]
        bw, bh = st[i, cv2.CC_STAT_WIDTH], st[i, cv2.CC_STAT_HEIGHT]
        near = float(dist[int(y), int(x)]) < NEAR_FOOD * side
        out.append({"id": FM.new_id("sp"), "u": float(x / w), "v": float(y / h),
                    "r": float(max(bw, bh) / 2 / side * 1.4 + 0.002),
                    "kind": "stain" if a >= STAIN_AREA else "crumb", "near_food": near, "keep": near})
    out.sort(key=lambda s: (s["v"], s["u"]))
    return out


# ------------------------------------------------------------------ medir
def _key(path: str, side: int):
    import product.cutout as CO
    os.stat(path)                                   # si no está, que lo diga aquí
    return os.path.normcase(os.path.abspath(path)), side, CO.look(path)     # también lo repasado en Edits


def masks(path: str, side: int = WORK_SIDE) -> dict:
    """La foto a `side` con sus máscaras: {rgb, alpha, food, plate}. En caché de memoria."""
    k = _key(path, side)
    with _LOCK:
        if k in _CACHE:
            return _CACHE[k]
    rgb = load(path, side)
    rgb8 = np.clip(rgb * 255 + 0.5, 0, 255).astype(np.uint8)
    a = cv2.resize(subject_alpha(path, rgb8), (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
    food, plate = food_mask(rgb, a)
    out = {"rgb": rgb, "alpha": np.clip(a, 0, 1).astype(np.float32), "food": food, "plate": plate}
    with _LOCK:
        if len(_CACHE) > 8:
            _CACHE.clear()
        _CACHE[k] = out
    return out


def _luma(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722


def analyze(path: str) -> dict:
    """Lo que le pasa a la foto: luz, dominante, giro, nitidez, tamaño y lo que hay en el plato."""
    import engine as E
    from PIL import Image
    m = masks(path)
    rgb, a, food = m["rgb"], m["alpha"], m["food"]
    sub = a > 0.5
    lab = _lab(rgb)
    if m["plate"] is not None:
        ref = sub & (food < 0.5) & (np.linalg.norm(lab - m["plate"][None, None, :], axis=2) < FOOD_DE * 0.6)
    else:
        ref = np.ones(sub.shape, bool)
    cast = [float(np.median(lab[..., 1][ref])), float(np.median(lab[..., 2][ref]))] if ref.sum() > 64 else [0.0, 0.0]
    g8 = np.clip(_luma(rgb) * 255, 0, 255).astype(np.uint8)
    region = food > 0.5 if food.sum() > 256 else sub
    ys, xs = np.nonzero(region)
    sharp = 0.0
    if len(ys):
        crop = g8[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32) / 255.0
        if min(crop.shape) >= 48:
            sharp = E.sharpness(crop)
    try:
        with Image.open(path) as im:
            px = list(im.size)
    except Exception:  # noqa: BLE001 - un RAW: el tamaño del revelado
        px = list(load(path).shape[1::-1])
    try:
        angle = float(E.detect_tilt(g8))
    except Exception:  # noqa: BLE001
        angle = 0.0
    return {"light": _level(rgb, a),
            "cast": cast, "angle": round(angle, 1), "sharp": round(float(sharp), 4), "px": px,
            "plate": m["plate"] is not None, "spots": find_spots(rgb, a, food, m["plate"]),
            "food": float(food.mean()), "subject": float(sub.mean())}


def _cast_word(a: float, b: float) -> str:
    if abs(a) < CAST_MIN and abs(b) < CAST_MIN:
        return ""
    if abs(a) >= abs(b):
        return "magenta" if a > 0 else "verdoso"
    return "amarillento" if b > 0 else "azulado"


def texts(an: dict, plan: dict) -> dict:
    """Debajo de cada propuesta (lámina, paso 1), lo que se ha visto."""
    spots = [s for s in plan["spots"] if not s["keep"]]
    crumbs = sum(1 for s in spots if s["kind"] == "crumb")
    stains = len(spots) - crumbs
    bits = []
    if crumbs:
        bits.append(f"{crumbs} {'miga' if crumbs == 1 else 'migas'}")
    if stains:
        bits.append("una mancha" if stains == 1 else f"{stains} manchas")
    light = an.get("light", TARGET_L)
    word = _cast_word(*an.get("cast", (0, 0)))
    return {"clean": " y ".join(bits) if bits else "No he visto nada que quitar",
            "light": "Estaba oscura" if light < DARK_L else "Estaba clara" if light > BRIGHT_L else "Bien de luz",
            "color": f"Tenía un tono {word}" if word else "El color está bien",
            "texture": "Solo en la comida",
            "background": {"own": "Tu fondo, tal cual", "dark": "Más oscuro y borroso"}.get(
                plan["bg"]["kind"], f"Fondo «{FM.BACKGROUNDS[plan['bg']['kind']][0]}» (montaje)"),
            "straighten": f"Estaba torcida {abs(an.get('angle', 0)):.1f}°".replace(".", ",")
            if abs(an.get("angle", 0)) >= 0.5 else "Está derecha"}


def propose(plan: dict, an: dict) -> dict:
    """Enciende lo que hace falta según lo medido (solo la primera vez: lo que tú cambias manda)."""
    plan = FM.clean_plan(plan)
    if plan["proposed"]:
        return plan
    plan["spots"] = [dict(s) for s in an.get("spots", [])]
    light = an.get("light", TARGET_L)
    plan["on"]["clean"] = any(not s["keep"] for s in plan["spots"])
    plan["on"]["light"] = not DARK_L <= light <= BRIGHT_L
    plan["amount"]["light"] = 70.0
    word = _cast_word(*an.get("cast", (0, 0)))
    plan["on"]["color"] = bool(word)
    plan["amount"]["color"] = 70.0
    plan["on"]["texture"] = an.get("food", 0) > 0.01
    plan["amount"]["texture"] = 45.0
    plan["on"]["background"] = an.get("subject", 0) < 0.85
    plan["bg"]["kind"] = "dark"
    plan["amount"]["background"] = 55.0
    plan["angle"] = float(an.get("angle", 0.0))
    plan["on"]["straighten"] = abs(plan["angle"]) >= 0.5
    plan["proposed"] = True
    return plan


def problems(an: dict) -> list[dict]:
    """«Si la foto no da para más» (lámina, paso 2): lo que no tiene arreglo aquí."""
    out = []
    if 0 < an.get("sharp", 1) < SHARP_MIN:
        out.append({"kind": "blurry", "level": "bad", "title": "Esta foto está movida",
                    "text": "No tiene buen arreglo. Mejor repítela."})
    long_px = max(an.get("px") or [0])
    if 0 < long_px < PRINT_PX:
        out.append({"kind": "small", "level": "warn", "title": "Es muy pequeña para imprimir",
                    "text": f"Vale para web y redes: {long_px} px."})
    return out


ADVICE = ("Apoya los codos o usa un trípode; si hay poca luz, acércate a la ventana.",
          "Enfoca en lo de delante del plato y dispara dos o tres veces.",
          "Sube la velocidad (1/125 o más) antes que subir mucho el ISO.")


def warnings(plan: dict) -> list[str]:
    out = []
    if plan["level"] == "strong":
        out.append("«Fuerte» puede engañar a quien pide: si el plato llega distinto de la foto, reclaman. Puedes usarlo, "
                   "pero te lo digo.")
    if FM.is_montage(plan):
        out.append("Es un montaje: queda apuntado en la foto. Para la carta está bien; para un concurso o la prensa, "
                   "dilo.")
    return out


# ------------------------------------------------------------------ hacer
def _spot_mask(shape, spots, scale_side: int) -> np.ndarray:
    h, w = shape[:2]
    m = np.zeros((h, w), np.uint8)
    for s in spots:
        if s["keep"]:
            continue
        cv2.circle(m, (int(round(s["u"] * w)), int(round(s["v"] * h))), max(2, int(round(s["r"] * scale_side))), 255,
                   -1, cv2.LINE_AA)
    return m


def clean(rgb: np.ndarray, spots: list, food: np.ndarray | None = None) -> np.ndarray:
    """Rellena las manchas que no se dejan con lo de alrededor (como el corrector de Edits). Nunca dentro de la comida."""
    m = _spot_mask(rgb.shape, spots, max(rgb.shape[:2]))
    if food is not None:
        m[food > 0.5] = 0
    if not m.any():
        return rgb
    r = max(3, int(0.004 * max(rgb.shape[:2])))
    out = rgb.copy()
    pad = 3 * r + 8                             # solo alrededor de cada mancha: el resto de la foto ni se toca
    near = cv2.dilate(m, np.ones((2 * r + 1, 2 * r + 1), np.uint8))
    for x, y, w, h, _a in cv2.connectedComponentsWithStats((near > 0).astype(np.uint8))[2][1:]:
        s = np.s_[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad]
        u8 = np.clip(rgb[s] * 255 + 0.5, 0, 255).astype(np.uint8)
        f = min(1.0, 8 / r)                     # una mancha grande se rellena en pequeño: el relleno es liso
        if f < 1:
            sz = (max(8, round(u8.shape[1] * f)), max(8, round(u8.shape[0] * f)))
            sm = (cv2.resize(cv2.dilate(m[s], np.ones((3, 3), np.uint8)), sz, interpolation=cv2.INTER_AREA) > 0)
            fill = cv2.inpaint(cv2.resize(u8, sz, interpolation=cv2.INTER_AREA), sm.astype(np.uint8), 8, cv2.INPAINT_TELEA)
            fill = cv2.resize(fill, u8.shape[1::-1], interpolation=cv2.INTER_CUBIC)
        else:
            fill = cv2.inpaint(u8, m[s], r, cv2.INPAINT_TELEA)
        fill = fill.astype(np.float32) / 255.0
        one = np.zeros_like(m[s])               # la mancha de al lado la rellena su propia vuelta
        yy, xx = y - max(0, y - pad), x - max(0, x - pad)
        one[yy:yy + h, xx:xx + w] = m[s][yy:yy + h, xx:xx + w]
        soft = cv2.GaussianBlur(one.astype(np.float32) / 255.0, (0, 0), 1.0)[..., None]
        out[s] = out[s] * (1 - soft) + fill * soft
    return out


def _level(rgb: np.ndarray, alpha: np.ndarray) -> float:
    """Las luces del plato: percentil 95 de la luminancia del sujeto (de toda la foto si no hay sujeto)."""
    y = _luma(rgb)
    sub = alpha > 0.5
    return float(np.percentile(y[sub] if sub.sum() > 64 else y, 95))


def light(rgb: np.ndarray, alpha: np.ndarray, t: float) -> np.ndarray:
    """Sube o baja la luz para que las luces del plato queden en `TARGET_L`, en lineal y con hombro."""
    cur = _level(rgb, alpha)
    gain = (TARGET_L / max(cur, 0.02)) ** (2.2 * t)
    lin = np.power(np.clip(rgb, 0, 1), 2.2) * gain
    lin = lin / (1 + np.maximum(lin - 0.8, 0) * 1.5)           # hombro
    return np.power(np.clip(lin, 0, 1), 1 / 2.2).astype(np.float32)


def color(rgb: np.ndarray, cast, t: float, strong: bool = False, food: np.ndarray | None = None) -> np.ndarray:
    """Quita la dominante medida en el plato (a*, b* hacia 0); «Fuerte» además satura la comida."""
    lab = _lab(rgb)
    lab[..., 1] -= float(cast[0]) * min(t, 1.0)
    lab[..., 2] -= float(cast[1]) * min(t, 1.0)
    if strong and food is not None:
        f = cv2.GaussianBlur(food, (0, 0), 3)
        lab[..., 1:] *= (1 + 0.35 * f)[..., None]
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1).astype(np.float32)


def texture(rgb: np.ndarray, food: np.ndarray, t: float) -> np.ndarray:
    """Realza el detalle que ya hay (miga, costra, brillo) solo en la comida."""
    side = max(rgb.shape[:2])
    ys, xs = np.nonzero(cv2.resize(food, None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA) > 0) \
        if side > 1600 else np.nonzero(food > 0)
    if not len(ys):
        return rgb
    if side > 1600:                             # a tamaño completo, solo la zona de la comida (con su margen)
        pad = int(side * 0.05)
        s = np.s_[max(0, ys.min() * 8 - pad):ys.max() * 8 + 8 + pad, max(0, xs.min() * 8 - pad):xs.max() * 8 + 8 + pad]
        out = rgb.copy()
        out[s] = _texture(rgb[s], food[s], t, side)
        return out
    return _texture(rgb, food, t, side)


def _texture(rgb: np.ndarray, food: np.ndarray, t: float, side: int) -> np.ndarray:
    fine = rgb - cv2.GaussianBlur(rgb, (0, 0), max(0.8, side * 0.0015))
    mid = rgb - cv2.GaussianBlur(rgb, (0, 0), max(2.0, side * 0.012))
    f = cv2.GaussianBlur(food.astype(np.float32), (0, 0), max(1.0, side * 0.003))[..., None]
    return np.clip(rgb + f * t * (fine * 0.9 + mid * 0.25), 0, 1).astype(np.float32)


def background(rgb: np.ndarray, alpha: np.ndarray, bg: dict, t: float) -> np.ndarray:
    """«Oscuro y borroso» = tu fondo desenfocado y apagado; los demás, un fondo nuevo con la sombra debajo."""
    import backdrops as BD
    import bokeh as BK
    kind = bg["kind"]
    side = max(rgb.shape[:2])
    if kind == "own":
        return rgb
    lum = 0.55 + 0.9 * bg["light"] / 100.0           # «normal» = 50 → ×1
    if kind == "dark":
        blurred = BK.bokeh(rgb, 8 + 60 * t * bg["blur"] / 100.0 * 2, subject="mask", alpha=alpha, highlights=20)
        dark = 1 - 0.45 * t
        a = alpha[..., None]
        return np.clip(rgb * a + blurred * (1 - a) * dark * lum, 0, 1).astype(np.float32)
    h, w = rgb.shape[:2]
    if kind == "photo":
        back = _cover(load(bg["photo"], max(h, w)), w, h) * lum
    else:
        k, p = BACKDROPS[kind]
        back = BD.render(k, h, w, p, seed=7) * lum
    if bg["blur"] > 0:
        back = cv2.GaussianBlur(back, (0, 0), max(0.5, side * 0.004 * bg["blur"] / 100.0 * 4))
    return BD.compose(rgb, alpha, np.clip(back, 0, 1), shadow=bg["shadow"], softness=55, match=25)


def _cover(img: np.ndarray, w: int, h: int) -> np.ndarray:
    """La foto del fondo llenando w × h (recorta lo que sobra, centrada)."""
    ih, iw = img.shape[:2]
    f = max(w / iw, h / ih)
    img = cv2.resize(img, (max(w, round(iw * f)), max(h, round(ih * f))), interpolation=cv2.INTER_AREA)
    y0, x0 = (img.shape[0] - h) // 2, (img.shape[1] - w) // 2
    return img[y0:y0 + h, x0:x0 + w]


def render(path: str, plan: dict, side: int = 0, level: str | None = None) -> np.ndarray:
    """La foto con el plan (float32 sRGB 0..1). `level` = otro nivel para comparar (paso 2) sin tocar el plan."""
    plan = FM.clean_plan(plan)
    on, am = plan["on"], plan["amount"]
    k = FM.LEVELS[level or plan["level"]][2]
    if side and side <= WORK_SIDE:
        m = masks(path, WORK_SIDE)
        rgb = m["rgb"]
        f = side / max(rgb.shape[:2])
        if f < 1:
            sz = (max(1, round(rgb.shape[1] * f)), max(1, round(rgb.shape[0] * f)))
            rgb = cv2.resize(rgb, sz, interpolation=cv2.INTER_AREA)
        else:
            sz = (rgb.shape[1], rgb.shape[0])
        alpha = cv2.resize(m["alpha"], sz, interpolation=cv2.INTER_LINEAR)
        food = cv2.resize(m["food"], sz, interpolation=cv2.INTER_LINEAR)
    else:
        m = masks(path, WORK_SIDE)
        rgb = load(path, side)
        sz = (rgb.shape[1], rgb.shape[0])
        alpha = cv2.resize(m["alpha"], sz, interpolation=cv2.INTER_LINEAR)
        food = cv2.resize(m["food"], sz, interpolation=cv2.INTER_LINEAR)
    import engine as E
    if on["straighten"] and abs(plan["angle"]) >= 0.1:
        rgb = E.rotate(rgb, plan["angle"])
        alpha, food = E.rotate(alpha, plan["angle"]), E.rotate(food, plan["angle"])
        # el recorte sin bordes cambia el sitio de las manchas: se pasan al nuevo encuadre
        spots = _rotate_spots(plan["spots"], plan["angle"], sz, (rgb.shape[1], rgb.shape[0]))
    else:
        spots = plan["spots"]
    if on["clean"]:
        rgb = clean(rgb, spots, food)
    if on["light"]:
        rgb = light(rgb, alpha, am["light"] / 100.0 * k)
    if on["color"]:
        an_cast = _cast_of(path, plan)
        rgb = color(rgb, an_cast, am["color"] / 100.0 * k, strong=(level or plan["level"]) == "strong", food=food)
    elif (level or plan["level"]) == "strong":
        rgb = color(rgb, (0, 0), 0, strong=True, food=food)
    if on["texture"]:
        rgb = texture(rgb, food, am["texture"] / 100.0 * k)
    if on["background"]:
        rgb = background(rgb, alpha, plan["bg"], min(1.0, am["background"] / 100.0 * k))
    return np.clip(rgb, 0, 1).astype(np.float32)


def _rotate_spots(spots, angle, before, after):
    """Las manchas (u, v) de la foto entera al encuadre girado y recortado de `engine.rotate`."""
    w, h = before
    W, H = after
    a = np.radians(angle)
    out = []
    for s in spots:
        x, y = s["u"] * w - w / 2, s["v"] * h - h / 2
        xr = x * np.cos(a) + y * np.sin(a)
        yr = -x * np.sin(a) + y * np.cos(a)
        out.append(dict(s, u=float((xr + W / 2) / W), v=float((yr + H / 2) / H)))
    return out


def _cast_of(path: str, plan: dict):
    try:
        return analyze_cached(path)["cast"]
    except Exception:  # noqa: BLE001
        return (0.0, 0.0)


_AN: dict = {}


def analyze_cached(path: str) -> dict:
    k = _key(path, WORK_SIDE)
    if k not in _AN:
        _AN[k] = analyze(path)
    return _AN[k]


def subject_box(path: str, plan: dict, center: str = "plate") -> tuple[float, float, float, float] | None:
    """Caja (0..1) del plato entero (o solo de la comida) en el encuadre que sale de `render` (enderezado incluido)."""
    import engine as E
    m = masks(path, WORK_SIDE)
    a = m["food"] if center == "food" and m["food"].sum() > 64 else m["alpha"]
    if plan["on"]["straighten"] and abs(plan["angle"]) >= 0.1:
        a = E.rotate(a, plan["angle"])
    ys, xs = np.nonzero(a > 0.5)
    if not len(ys):
        return None
    h, w = a.shape[:2]
    return xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h


def to8(rgb: np.ndarray) -> np.ndarray:
    return np.clip(rgb * 255 + 0.5, 0, 255).astype(np.uint8)


def forget() -> None:
    """Vacía las cachés (la foto cambió en el disco o las pruebas empiezan de cero)."""
    with _LOCK:
        _CACHE.clear()
    _AN.clear()

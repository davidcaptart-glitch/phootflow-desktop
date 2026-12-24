"""Varias tomas → una foto (sin Qt): HDR con horquillado de exposición y apilado de enfoque.
Lo usan REAL ESTATE STUDIO (interiores con ventanas) y, más adelante, FOOD y PRODUCT (apilado de enfoque);
docs/real_estate_studio_arquitectura.md §4.

Los originales no se tocan nunca: se leen en sRGB lineal (`engine.load_linear`, RAW incluidos) y el resultado es
un archivo nuevo. El proceso:

1. **Agrupar** (`group_brackets`): tomas seguidas (≤ `GAP_S` s entre una y otra), del mismo tamaño y con
   exposiciones distintas forman una serie. El brillo de cada toma sale de los EXIF (tiempo × ISO / f²).
2. **Alinear** (`align`): la toma de exposición media es la referencia; las demás se igualan a su brillo y se
   alinean con ECC (homografía, o traslación si no converge) sobre la luminancia en log a ≤ `ALIGN_PX`.
   Pulso de trípode o cámara en mano: corrige desplazamientos pequeños, no paralaje.
3. **Fusionar**:
   - `merge_hdr` («natural»): radiancia en lineal (cada toma ÷ su exposición, con pesos que evitan lo quemado y
     el ruido de las sombras) y **antifantasmas**: donde una toma no coincide con la referencia (alguien pasó,
     una cortina se movió), cuenta solo la referencia. La relación de exposición real se mide en la propia foto
     (los JPEG no son lineales del todo); los EXIF solo son el punto de partida.
     `tonemap` la devuelve a una foto normal: compresión local en log con filtro guiado (respeta los bordes, sin
     halos en los marcos de las ventanas) + controles de luces, sombras, contraste, detalle y saturación.
   - `fuse` («fusión»): fusión de exposiciones de Mertens (OpenCV): aspecto natural, sin controles de tono.
4. `focus_stack`: misma alineación (homografía: el «respirar» del enfoque cambia la escala) y mezcla por
   pirámide laplaciana con el mapa de nitidez de cada toma.

Todo trabaja a la resolución que se le da: la vista previa pasa tomas reducidas (`max_px` al leer).
"""
from __future__ import annotations

import math
import os

import cv2
import numpy as np

GAP_S = 3.0          # segundos como mucho entre dos tomas de la misma serie
ALIGN_PX = 800       # lado largo de la alineación (subpíxel a esta escala: ±1,5 px en 26 MP)
MIN_EV_STEP = 0.3    # tomas con menos diferencia de exposición no son un horquillado
HDR_DEFAULTS = {"method": "natural", "highlights": 90.0, "shadows": 50.0, "contrast": 0.0, "detail": 30.0,
                "saturation": 0.0, "deghost": True, "align": True, "exposure": 0.0}
METHODS = {"natural": "Natural (radiancia + tono local)", "fusion": "Fusión de exposiciones"}


def hdr_params(p: dict | None = None) -> dict:
    out = dict(HDR_DEFAULTS)
    for k, v in (p or {}).items():
        if k in out:
            out[k] = v
    if out["method"] not in METHODS:
        out["method"] = "natural"
    for k, lo, hi in (("highlights", 0, 100), ("shadows", 0, 100), ("contrast", -100, 100), ("detail", 0, 100),
                      ("saturation", -100, 100), ("exposure", -3, 3)):
        try:
            out[k] = float(max(lo, min(hi, float(out[k]))))
        except (TypeError, ValueError):
            out[k] = HDR_DEFAULTS[k]
    out["deghost"], out["align"] = bool(out["deghost"]), bool(out["align"])
    return out


# ------------------------------------------------------------------ metadatos y series
def _ratio(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
        if v is None:
            return None
    try:
        if hasattr(v, "num") and hasattr(v, "den"):
            return float(v.num) / float(v.den) if v.den else None
        s = str(v).strip("[] ")
        if "/" in s:
            a, b = s.split("/", 1)
            return float(a) / float(b) if float(b) else None
        return float(s)
    except (TypeError, ValueError):
        return None


def shot(path: str) -> dict:
    """{path, time (s o None), exposure (s), fnumber, iso, ev (log2 del brillo relativo o None), size}."""
    import engine as E
    ph = E.Photo(path=path)
    E.read_meta(ph)
    t = _ratio(ph.meta.get("exposure"))
    n = _ratio(ph.meta.get("fnumber"))
    iso = float(ph.iso) if getattr(ph, "iso", 0) else None
    ev = None
    if t and t > 0:
        ev = math.log2(t * (iso or 100) / 100 / ((n or 1.0) ** 2))
    when = ph.when.timestamp() if getattr(ph, "when", None) else None
    return {"path": path, "time": when, "exposure": t, "fnumber": n, "iso": iso, "ev": ev}


def group_brackets(shots: list[dict], gap: float = GAP_S) -> list[list[dict]]:
    """Series de horquillado: tomas seguidas en el tiempo con exposiciones distintas. Las sueltas no salen.
    Sin hora en los EXIF no se adivina nada: esas tomas no se agrupan."""
    timed = sorted((s for s in shots if s.get("time") is not None and s.get("ev") is not None),
                   key=lambda s: (s["time"], s["path"]))
    groups, cur = [], []
    for s in timed:
        if cur and (s["time"] - cur[-1]["time"] > gap or any(abs(s["ev"] - c["ev"]) < 1e-3 for c in cur)):
            groups.append(cur)
            cur = []
        cur.append(s)
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        evs = [s["ev"] for s in g]
        if len(g) >= 2 and max(evs) - min(evs) >= MIN_EV_STEP:
            out.append(sorted(g, key=lambda s: s["ev"]))
    return out


def reference_index(evs: list[float]) -> int:
    """La toma de exposición media (con número par, la más clara de las dos centrales: menos ruido)."""
    order = sorted(range(len(evs)), key=lambda i: evs[i])
    return order[len(order) // 2]


# ------------------------------------------------------------------ alineación
def _luma(lin: np.ndarray) -> np.ndarray:
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722 if lin.ndim == 3 else lin


def _small(a: np.ndarray, px: int) -> tuple[np.ndarray, float]:
    h, w = a.shape[:2]
    s = min(1.0, px / max(h, w))
    if s < 1:
        a = cv2.resize(a, (max(1, int(round(w * s))), max(1, int(round(h * s)))), interpolation=cv2.INTER_AREA)
    return a, s


def exposure_ratio(lin: np.ndarray, ref: np.ndarray, guess: float = 1.0, trust_guess: bool = True) -> float:
    """Cuánto más clara es `lin` que `ref` (lineal), medido en los píxeles bien expuestos de las dos. Si hay pocos
    o la medida se aleja más de un paso de `guess` (los EXIF), manda `guess`."""
    a, _ = _small(_luma(lin), 512)
    b, _ = _small(_luma(ref), 512)
    ok = (a > 0.01) & (a < 0.85) & (b > 0.01) & (b < 0.85)
    if ok.sum() < max(200, 0.02 * ok.size):
        return guess
    r = float(np.exp(np.median(np.log(a[ok] / b[ok]))))
    if not (1 / 1000 < r < 1000) or (trust_guess and abs(math.log2(r / guess)) > 1.0):
        return guess
    return r


def align(img: np.ndarray, ref: np.ndarray, gain: float = 1.0) -> tuple[np.ndarray, np.ndarray, bool]:
    """Alinea `img` con `ref` (lineales, mismo tamaño). `gain` iguala el brillo (img·gain ≈ ref).
    Grueso → fino: desplazamiento por correlación de fase y luego homografía con ECC a ≤ `ALIGN_PX`.
    Devuelve (img alineada, homografía 3×3 a resolución completa, si convergió)."""
    h, w = ref.shape[:2]
    a, s = _small(_luma(img) * gain, ALIGN_PX)
    b, _ = _small(_luma(ref), ALIGN_PX)
    la = cv2.GaussianBlur(np.log(np.clip(a, 1e-4, 1.0)).astype(np.float32), (0, 0), 1.0)
    lb = cv2.GaussianBlur(np.log(np.clip(b, 1e-4, 1.0)).astype(np.float32), (0, 0), 1.0)
    # bordes (gradiente) en vez de valores: lo quemado o negro en una toma no empuja la correlación
    ga = cv2.magnitude(cv2.Sobel(la, cv2.CV_32F, 1, 0), cv2.Sobel(la, cv2.CV_32F, 0, 1))
    gb = cv2.magnitude(cv2.Sobel(lb, cv2.CV_32F, 1, 0), cv2.Sobel(lb, cv2.CV_32F, 0, 1))
    win = cv2.createHanningWindow(gb.shape[::-1], cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(gb, ga, win)
    init = np.array([[1, 0, dx], [0, 1, dy], [0, 0, 1]], np.float32)
    mask = (((b > 0.003) & (b < 0.95)) & ((a > 0.003) & (a < 0.95))).astype(np.uint8)
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 1e-4)
    M, ok = init, False
    try:
        _, W = cv2.findTransformECC(lb, la, init.copy(), cv2.MOTION_HOMOGRAPHY, crit, mask, 3)
        M, ok = W, True
    except cv2.error:
        if resp < 0.3:          # ni ECC ni una correlación clara: mejor no mover nada
            M = np.eye(3, dtype=np.float32)
    # una alineación que mueve más de un 5 % o deforma más de un 5 % no es pulso: se descarta
    lim = 0.05 * max(a.shape)
    if np.abs(M[:2, 2]).max() > lim or np.abs(M[:2, :2] - np.eye(2)).max() > 0.05 or abs(M[2, :2]).max() > 1e-3:
        M, ok = (init, True) if max(abs(dx), abs(dy)) < lim else (np.eye(3, dtype=np.float32), False)
    # solo si de verdad mejora la coincidencia de bordes (los patrones repetidos engañan a la correlación)
    if ok or not np.allclose(M, np.eye(3)):
        hh, ww = gb.shape
        moved = cv2.warpPerspective(ga, M, (ww, hh), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        inner = (slice(hh // 20, -hh // 20 or None), slice(ww // 20, -ww // 20 or None))

        def score(x):
            x, y = x[inner].ravel(), gb[inner].ravel()
            return float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else 0.0
        if score(moved) <= score(ga) + 1e-3 and not np.allclose(M, np.eye(3), atol=1e-3):
            M, ok = np.eye(3, dtype=np.float32), False
    S = np.diag([s, s, 1.0])
    Mf = np.linalg.inv(S) @ M.astype(np.float64) @ S
    if np.allclose(Mf, np.eye(3), atol=1e-4):
        return img, np.eye(3), ok
    out = cv2.warpPerspective(img, Mf, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                              borderMode=cv2.BORDER_REPLICATE)
    return out, Mf, ok


# ------------------------------------------------------------------ HDR
def _weight(v: np.ndarray) -> np.ndarray:
    """Confianza de un valor lineal: nada en lo quemado ni en el negro del ruido; máxima en los medios."""
    g = np.power(np.clip(v, 0, 1), 1 / 2.2)
    return np.clip(np.minimum((g - 0.02) / 0.25, (0.97 - g) / 0.25), 0, 1) ** 2 + 1e-4


def merge_hdr(frames, evs: list[float] | None = None, p: dict | None = None, progress=None) -> dict:
    """Radiancia HDR (lineal, en la escala de la toma de referencia) de `frames` (arrays lineales float32 o
    funciones sin argumentos que los devuelven, para no tener todas en memoria).
    Devuelve {"hdr", "ref", "gains", "aligned", "ghost"}: `ghost` = fracción de píxeles tomados solo de la
    referencia por movimiento."""
    q = hdr_params(p)
    n = len(frames)
    if n < 2:
        raise ValueError("Hacen falta al menos dos tomas.")
    get = [f if callable(f) else (lambda f=f: f) for f in frames]
    evs = list(evs) if evs and len(evs) == n and all(e is not None for e in evs) else None
    ri = reference_index(evs) if evs else n // 2
    ref = get[ri]().astype(np.float32)
    h, w = ref.shape[:2]
    rl = _luma(ref)
    acc = ref * _weight(rl)[..., None]
    wsum = _weight(rl)[..., None].astype(np.float32)
    gains, aligned, moved = [1.0] * n, [True] * n, np.zeros((h, w), np.float32)
    done = 1
    for i in range(n):
        if i == ri:
            continue
        img = get[i]().astype(np.float32)
        if img.shape[:2] != (h, w):
            raise ValueError("Las tomas de una serie tienen que tener el mismo tamaño.")
        guess = 2 ** (evs[i] - evs[ri]) if evs else 1.0
        r = exposure_ratio(img, ref, guess, trust_guess=bool(evs))  # sin EXIF manda lo medido
        gains[i] = 1.0 / r
        if q["align"]:
            img, _, aligned[i] = align(img, ref, 1.0 / r)
        rad = img / r
        wt = _weight(_luma(img))
        if q["deghost"]:
            # donde la referencia es fiable y no coincide, la toma no cuenta (movimiento)
            il = _luma(img)
            okr = (rl > 0.004) & (rl < 0.9) & (il > 0.02) & (il < 0.9)   # fiables en las dos
            diff = np.abs(np.log(np.maximum(_luma(rad), 1e-4)) - np.log(np.maximum(rl, 1e-4)))
            ghost = okr & (diff > 0.35)
            ghost = cv2.dilate(ghost.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
            ghost = cv2.GaussianBlur(ghost.astype(np.float32), (0, 0), 4)
            wt = wt * (1 - ghost)
            moved = np.maximum(moved, ghost)
        acc += rad * wt[..., None]
        wsum += wt[..., None]
        done += 1
        if progress:
            progress(done, n)
        del img, rad, wt
    hdr = acc / wsum
    # lo quemado en todas las tomas (el sol): lo de la más oscura
    return {"hdr": hdr.astype(np.float32), "ref": ri, "gains": gains, "aligned": aligned,
            "ghost": round(float((moved > 0.5).mean()), 4)}


def _guided(I: np.ndarray, p: np.ndarray, r: int, eps: float) -> np.ndarray:
    k = (2 * r + 1, 2 * r + 1)
    mI = cv2.boxFilter(I, -1, k)
    mp = cv2.boxFilter(p, -1, k)
    a = (cv2.boxFilter(I * p, -1, k) - mI * mp) / (cv2.boxFilter(I * I, -1, k) - mI * mI + eps)
    b = mp - a * mI
    return cv2.boxFilter(a, -1, k) * I + cv2.boxFilter(b, -1, k)


def tonemap(hdr: np.ndarray, p: dict | None = None) -> np.ndarray:
    """HDR lineal → lineal en 0..1 (una foto normal que luego revela Studio). Compresión local en log con filtro
    guiado sobre la propia luminancia (preserva los bordes: sin halos en ventanas ni marcos)."""
    q = hdr_params(p)
    L = np.maximum(_luma(hdr), 1e-6).astype(np.float32)
    logL = np.log2(L)
    h, w = L.shape
    small, s = _small(logL, 1024)
    r = max(4, int(round(min(small.shape) * 0.04)))
    base_s = _guided(small, small, r, 0.25)
    base = cv2.resize(base_s, (w, h), interpolation=cv2.INTER_LINEAR) if s < 1 else base_s
    base = _guided(logL, base, max(2, int(round(r / max(s, 1e-6) * 0.15))), 0.04) if s < 1 else base
    detail = logL - base
    mid = float(np.percentile(base, 50))
    span_hi = max(float(np.percentile(base, 99.5)) - mid, 1e-3)
    span_lo = max(mid - float(np.percentile(base, 0.5)), 1e-3)
    # compresión en log de la base (Durand), distinta por arriba y por abajo: con `highlights` = 100 las luces
    # (la ventana) caben en 2 pasos sobre el medio; con `shadows` = 100 las sombras en 3,5 por debajo
    k_hi = min(1.0, 2.0 / span_hi) ** (q["highlights"] / 100.0)
    k_lo = min(1.0, 3.5 / span_lo) ** (q["shadows"] / 100.0)
    b = base - mid
    newbase = (np.maximum(b, 0) * k_hi + np.minimum(b, 0) * k_lo) * (1 + q["contrast"] / 200.0) + math.log2(0.18)
    newL = np.exp2(newbase + detail * (1 + q["detail"] / 100.0 * 0.8) + q["exposure"])
    ratio = (newL / L)[..., None]
    out = hdr * ratio
    sat = q["saturation"] / 100.0
    if sat:
        y = _luma(out)[..., None]
        out = y + (out - y) * (1 + sat)
    # suaviza lo que aún pasa de 1 (hombro) sin recortar en seco
    m = out.max(axis=2, keepdims=True)
    knee = 0.85
    over = m > knee
    if over.any():
        sc = np.where(over, (knee + (1 - knee) * np.tanh((m - knee) / (1 - knee))) / np.maximum(m, 1e-6), 1.0)
        out = out * sc
    return np.clip(out, 0, 1).astype(np.float32)


def fuse(frames) -> np.ndarray:
    """Fusión de exposiciones (Mertens) de tomas lineales ya alineadas → lineal 0..1."""
    # OpenCV la espera en escala 0..255 aunque sea float
    imgs = [np.power(np.clip(f() if callable(f) else f, 0, 1), 1 / 2.2).astype(np.float32) * 255 for f in frames]
    res = cv2.createMergeMertens().process(imgs)
    res = np.clip(res, 0, 1)
    return np.power(res, 2.2).astype(np.float32)


def hdr(frames, evs: list[float] | None = None, p: dict | None = None, progress=None) -> tuple[np.ndarray, dict]:
    """Todo el HDR: (foto lineal 0..1, informe). `frames` como en `merge_hdr`."""
    q = hdr_params(p)
    m = merge_hdr(frames, evs, q, progress)
    if q["method"] == "fusion":
        ref = m["hdr"]
        n = len(frames)
        # tomas sintéticas desde la radiancia (ya alineadas y sin fantasmas) para Mertens
        stops = sorted(set([-2.0, 0.0, 2.0] if n < 3 else np.linspace(-2, 2, min(n, 5)).tolist()))
        out = fuse([np.clip(ref * 2 ** s, 0, 1) for s in stops])
        if q["exposure"]:
            out = np.clip(out * 2 ** q["exposure"], 0, 1)
    else:
        out = tonemap(m["hdr"], q)
    rep = {k: m[k] for k in ("ref", "gains", "aligned", "ghost")}
    rep["method"] = q["method"]
    return out, rep


# ------------------------------------------------------------------ apilado de enfoque
def _sharpness(lin: np.ndarray) -> np.ndarray:
    g = np.power(np.clip(_luma(lin), 0, 1), 1 / 2.2).astype(np.float32)
    lap = np.abs(cv2.Laplacian(cv2.GaussianBlur(g, (0, 0), 1.0), cv2.CV_32F, ksize=3))
    return cv2.GaussianBlur(lap, (0, 0), 3.0)


def _pyr_blend(imgs: list[np.ndarray], weights: list[np.ndarray], levels: int) -> np.ndarray:
    acc = None
    for img, wt in zip(imgs, weights):
        gp = [wt]
        for _ in range(levels):
            gp.append(cv2.pyrDown(gp[-1]))
        lp, cur = [], img
        for _ in range(levels):
            down = cv2.pyrDown(cur)
            lp.append(cur - cv2.pyrUp(down, dstsize=(cur.shape[1], cur.shape[0])))
            cur = down
        lp.append(cur)
        part = [l * g[..., None] for l, g in zip(lp, gp)]
        acc = part if acc is None else [a + b for a, b in zip(acc, part)]
    out = acc[-1]
    for l in reversed(acc[:-1]):
        out = cv2.pyrUp(out, dstsize=(l.shape[1], l.shape[0])) + l
    return out


def focus_stack(frames, p: dict | None = None, progress=None) -> tuple[np.ndarray, dict]:
    """Varias tomas con el enfoque en distintos planos → una con todo enfocado. (foto lineal, informe)."""
    get = [f if callable(f) else (lambda f=f: f) for f in frames]
    n = len(get)
    if n < 2:
        raise ValueError("Hacen falta al menos dos tomas.")
    ri = n // 2
    ref = get[ri]().astype(np.float32)
    imgs, aligned = [], []
    for i in range(n):
        img = ref if i == ri else get[i]().astype(np.float32)
        if img.shape[:2] != ref.shape[:2]:
            raise ValueError("Las tomas tienen que tener el mismo tamaño.")
        ok = True
        if i != ri:
            img, _, ok = align(img, ref, exposure_ratio(ref, img, trust_guess=False))
        imgs.append(img)
        aligned.append(ok)
        if progress:
            progress(i + 1, n)
    sh = [_sharpness(x) for x in imgs]
    stack = np.stack(sh)
    # pesos casi «el más nítido gana», suavizados para que las transiciones no se vean
    k = 8.0 / (stack.mean() + 1e-6)
    ex = np.exp((stack - stack.max(0, keepdims=True)) * k)
    wts = ex / ex.sum(0, keepdims=True)
    wts = [cv2.GaussianBlur(w.astype(np.float32), (0, 0), 2.0) for w in wts]
    tot = sum(wts) + 1e-6
    wts = [w / tot for w in wts]
    levels = max(3, min(7, int(math.log2(min(ref.shape[:2]))) - 4))
    out = _pyr_blend(imgs, wts, levels)
    return np.clip(out, 0, None).astype(np.float32), {"ref": ri, "aligned": aligned}


# ------------------------------------------------------------------ guardar
def to_srgb16(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin, 0, 1)
    s = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return np.round(s * 65535).astype(np.uint16)


def save_tiff16(lin: np.ndarray, path: str) -> str:
    """Guarda en TIFF de 16 bits sRGB (lo abren Studio, Edits y Lightroom). Nunca pisa: si existe, error."""
    if os.path.exists(path):
        raise FileExistsError(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    img = to_srgb16(lin)
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    import disco
    disco.require(path, img.nbytes, "el resultado")
    try:
        if not cv2.imwrite(path, img):
            raise OSError(f"No se pudo escribir {path}")
    except BaseException:
        if os.path.exists(path):            # a medias: no estaba antes, lo ha creado esto
            os.remove(path)
        raise
    return path

"""Corrección de lente (sin Qt): viñeteo y aberración cromática lateral, sobre el sRGB lineal y antes del revelado.

Lo usa Studio (`studio_engine.render` llama a `lens_stage` al principio; el panel «Corrección de lente»). Todo en
coordenadas relativas a la foto entera (centro y radio de la esquina), así que da lo mismo en la vista reducida que
al exportar. Una zona ampliada se corrige sobre la foto entera antes de recortarla (`studio.StudioView._tile`).

- Viñeteo de la lente: ganancia en EV que sube hacia las esquinas, 2^(cantidad · r^p), r = 0 en el centro y 1 en
  la esquina; el punto medio decide p (0 = curva ancha, r², 100 = solo las esquinas, r⁸). +100 = +1 EV en la esquina.
- Aberración cromática lateral: el rojo y el azul se ven un poco más grandes o más pequeños que el verde. Se
  reescalan desde el centro (`CA_STEP` por paso: ±100 = ±0,2 %, ≈ ±6 px en la esquina de una foto de 6000 px).
  `estimate_ca` la mide en la foto (bordes de la zona exterior) para «Quitar la aberración cromática».
"""
from __future__ import annotations

import math

import cv2
import numpy as np

CA_STEP = 0.00002        # ca_red/ca_blue ±100 -> escala del canal ±0,002
CA_MAX = 150             # lo que busca estimate_ca (±0,3 %)
KEYS = ("lens_vig", "lens_vig_mid", "ca_red", "ca_blue")
DEFAULTS = {"lens_vig": 0, "lens_vig_mid": 50, "ca_red": 0, "ca_blue": 0, "lens_ca": False}
CTRLS = [("lens_vig", "Viñeteo de la lente", -100, 100, 1, 0), ("lens_vig_mid", "Punto medio", 0, 100, 1, 50),
         ("ca_red", "Rojo / cian", -100, 100, 1, 0), ("ca_blue", "Azul / amarillo", -100, 100, 1, 0)]


def _num(s: dict, k: str) -> float:
    try:
        return float(s.get(k, DEFAULTS.get(k, 0)) or 0)
    except (TypeError, ValueError):
        return 0.0


def active(s: dict) -> bool:
    return bool(_num(s, "lens_vig") or _num(s, "ca_red") or _num(s, "ca_blue")
                or (s.get("lens_prof") and isinstance(s.get("lens_prof_data"), dict)))


def _radius(h: int, w: int, rows: slice | None = None) -> np.ndarray:
    """r = 0 en el centro, 1 en la esquina (filas `rows` de la foto)."""
    r0 = math.hypot(w, h) / 2
    ys = np.arange(h, dtype=np.float32)[rows if rows is not None else slice(None)]
    xx = ((np.arange(w, dtype=np.float32) - (w - 1) / 2) / r0) ** 2
    yy = ((ys - (h - 1) / 2) / r0) ** 2
    return np.sqrt(yy[:, None] + xx[None, :])


def vignette(lin: np.ndarray, amount: float, mid: float = 50) -> np.ndarray:
    """Quita (amount > 0, aclara las esquinas) o añade (< 0) el viñeteo de la lente."""
    if not amount:
        return lin
    h, w = lin.shape[:2]
    p = 2.0 + 6.0 * min(max(mid, 0.0), 100.0) / 100.0
    k = float(amount) / 100.0 * math.log(2.0)
    out = np.empty_like(lin, dtype=np.float32)
    for a in range(0, h, 512):
        b = min(h, a + 512)
        g = np.exp(k * _radius(h, w, slice(a, b)) ** p).astype(np.float32)
        out[a:b] = lin[a:b] * (g[..., None] if lin.ndim == 3 else g)
    return out


def _scale_map(h: int, w: int, m: float, a: int, b: int):
    """Mapa de remap para leer el canal escalado `m` desde el centro (filas a..b)."""
    cx, cy = (w - 1) / 2, (h - 1) / 2
    xs = (np.arange(w, dtype=np.float32) - cx) * m + cx
    ys = (np.arange(a, b, dtype=np.float32) - cy) * m + cy
    return np.broadcast_to(xs[None, :], (b - a, w)).copy(), np.broadcast_to(ys[:, None], (b - a, w)).copy()


def scale_channel(ch: np.ndarray, m: float) -> np.ndarray:
    """El canal leído en c + (p − c)·m: con m > 1 encoge lo que se veía más grande. Por franjas."""
    if abs(m - 1) < 1e-9:
        return ch
    h, w = ch.shape[:2]
    out = np.empty((h, w), np.float32)
    src = np.ascontiguousarray(ch, np.float32)
    for a in range(0, h, 512):
        b = min(h, a + 512)
        mx, my = _scale_map(h, w, m, a, b)
        out[a:b] = cv2.remap(src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


def chromatic(lin: np.ndarray, red: float, blue: float) -> np.ndarray:
    """Aberración cromática lateral: `red`/`blue` en pasos de `CA_STEP` (positivo = ese canal se veía mayor)."""
    if not red and not blue:
        return lin
    out = np.array(lin, np.float32, copy=True)
    if red:
        out[..., 0] = scale_channel(lin[..., 0], 1 + red * CA_STEP)
    if blue:
        out[..., 2] = scale_channel(lin[..., 2], 1 + blue * CA_STEP)
    return out


def lens_stage(lin: np.ndarray, s: dict) -> np.ndarray:
    """Todo lo de la lente sobre el lineal de la foto entera (Studio: al principio de `render`): el perfil y
    después lo manual."""
    if not active(s):
        return lin
    y = profile_stage(lin, s)            # perfil del objetivo (.lcp): viñeteo, distorsión y aberración medidos
    y = chromatic(y, _num(s, "ca_red"), _num(s, "ca_blue"))
    return vignette(y, _num(s, "lens_vig"), _num(s, "lens_vig_mid"))


# ------------------------------------------------------------------ medir la aberración cromática
def _edges(c: np.ndarray) -> np.ndarray:
    c = np.log(np.maximum(c, 1e-4))
    gx = cv2.Sobel(c, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(c, cv2.CV_32F, 0, 1, ksize=3)
    return gx, gy


def _best_scale(ch: np.ndarray, g: np.ndarray, weight: np.ndarray) -> float:
    """Paso (en `CA_STEP`) que alinea los bordes de `ch` con los del verde. Mínimos cuadrados sobre el desplazamiento
    radial (si el canal se ve M veces mayor, ch − g ≈ −(M − 1)·∇g·(p − c), en logaritmo para que no importe el
    brillo de cada canal) y unas vueltas reescalando con lo medido."""
    h, w = g.shape[:2]
    ch = cv2.GaussianBlur(ch, (0, 0), 1.5)
    lg = np.log(np.maximum(cv2.GaussianBlur(g, (0, 0), 1.5), 1e-4))
    gx = cv2.Sobel(lg, cv2.CV_32F, 1, 0, ksize=3) / 8
    gy = cv2.Sobel(lg, cv2.CV_32F, 0, 1, ksize=3) / 8
    xs = np.arange(w, dtype=np.float32) - (w - 1) / 2
    ys = np.arange(h, dtype=np.float32) - (h - 1) / 2
    q = gx * xs[None, :] + gy * ys[:, None]
    den = float((weight * q * q).sum())
    if den < 1e-9:
        return 0.0
    v = 0.0
    for _ in range(4):
        d = np.log(np.maximum(scale_channel(ch, 1 + v * CA_STEP), 1e-4)) - lg
        d -= float((weight * d).sum() / max(weight.sum(), 1e-9))
        v += -float((weight * d * q).sum()) / den / CA_STEP
        v = max(-CA_MAX, min(CA_MAX, v))
    return v


def estimate_ca(lin: np.ndarray, size: int = 1600) -> tuple[int, int]:
    """(ca_red, ca_blue) que quitan la aberración cromática lateral de la foto. 0, 0 si no hay bordes."""
    h, w = lin.shape[:2]
    k = min(1.0, size / max(h, w))
    small = cv2.resize(np.ascontiguousarray(lin[..., :3], np.float32), (max(8, int(w * k)), max(8, int(h * k))),
                       interpolation=cv2.INTER_AREA) if k < 1 else np.asarray(lin[..., :3], np.float32)
    r, g, b = small[..., 0], small[..., 1], small[..., 2]
    gx, gy = _edges(g)
    mag = np.sqrt(gx * gx + gy * gy)
    rad = _radius(*small.shape[:2])
    weight = (mag > np.percentile(mag, 90)) * np.clip((rad - 0.35) / 0.3, 0, 1)
    if weight.sum() < 50:
        return 0, 0
    weight = weight.astype(np.float32)
    # el paso se mide en la foto pequeña: la escala relativa es la misma a cualquier tamaño
    return int(round(_best_scale(r, g, weight))), int(round(_best_scale(b, g, weight)))


# ------------------------------------------------------------------ perfiles de lente de Adobe (.lcp)
# Los que instala el Adobe DNG Converter o Lightroom (como los DCP de dcp.py) y los que el usuario copie a
# `%AppData%\PhootFlow\perfiles_lente`. No se incluye ninguna base de datos de lentes: solo se leen los instalados.
# Modelo («Adobe Camera Model»): coordenadas normalizadas x = (u − cx)/fx con fx = FocalLengthX·máx(ancho, alto) y
# cx = ImageXCenter·ancho; distorsión radial k1..k3 y tangencial; viñeteo 1 + a1·r² + a2·r⁴ + a3·r⁶; aberración =
# rojo y azul reescalados (ScaleFactor y su radial) respecto a donde cae el verde. Sin FocalLengthX, la focal de la
# toma sobre 35 mm equivalentes (como RawTherapee).
import json
import os
import re
import xml.etree.ElementTree as ET

LCP_EXT = ".lcp"
PROFILE_CTRLS = [("lens_prof_dist", "Distorsión del perfil", 0, 200, 1, 100),
                 ("lens_prof_vig", "Viñeteo del perfil", 0, 200, 1, 100)]
CTRLS += PROFILE_CTRLS
KEYS = KEYS + ("lens_prof", "lens_prof_dist", "lens_prof_vig", "lens_prof_data")
DEFAULTS.update({"lens_prof": False, "lens_prof_dist": 100, "lens_prof_vig": 100, "lens_prof_data": None})
_ST = "{http://ns.adobe.com/photoshop/1.0/camera-profile}"
_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
_HEAD = re.compile(r'stCamera:(Make|Model|Lens|LensPrettyName|CameraRawProfile)(?:="([^"]*)"|>([^<]*)<)')
_INDEX: dict = {}


def lcp_dirs() -> list[str]:
    pd = os.environ.get("ProgramData", r"C:\ProgramData")
    ad = os.environ.get("APPDATA", os.path.expanduser("~"))
    return [os.path.join(pd, "Adobe", "CameraRaw", "LensProfiles", "1.0"),
            os.path.join(ad, "Adobe", "CameraRaw", "LensProfiles", "1.0"),
            os.path.join(ad, "PhootFlow", "perfiles_lente")]


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "", (t or "").lower().replace("f/", "f"))


def _head(path: str) -> dict | None:
    try:
        with open(path, "rb") as f:
            txt = f.read(6000).decode("utf-8", "replace")
    except OSError:
        return None
    d = {}
    for k, a, b in _HEAD.findall(txt):
        d.setdefault(k, (a or b).strip())
    if not d:
        return None
    return {"make": d.get("Make", ""), "model": d.get("Model", ""), "lens": d.get("Lens", ""),
            "pretty": d.get("LensPrettyName", ""), "raw": d.get("CameraRawProfile", "True").lower() == "true"}


def index(dirs: list[str] | None = None, cache: str | None = None) -> list[dict]:
    """Todos los perfiles instalados: [{path, make, model, lens, pretty, raw}]. Solo se lee el principio de cada
    archivo; con `cache` (JSON) se recuerda por ruta, fecha y tamaño."""
    dirs = lcp_dirs() if dirs is None else dirs
    old = {}
    if cache and os.path.exists(cache):
        try:
            with open(cache, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = {}
    out, new = [], {}
    for d in dirs:
        for root, _dirs, files in os.walk(d):
            for n in files:
                if not n.lower().endswith(LCP_EXT):
                    continue
                p = os.path.join(root, n)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                sig = [int(st.st_mtime), st.st_size]
                e = old.get(p)
                h = e[1] if e and e[0] == sig else _head(p)
                if h:
                    new[p] = [sig, h]
                    out.append(dict(h, path=p))
    if cache and new != old:
        try:
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(cache, "w", encoding="utf-8") as f:
                json.dump(new, f)
        except OSError:
            pass
    return out


def find(entries: list[dict], make: str, model: str, lens: str, raw: bool = True) -> dict | None:
    """El perfil del objetivo `lens` (nombre EXIF LensModel); mejor el de esta cámara y el de RAW si es RAW."""
    nl = _norm(lens)
    if not nl:
        return None
    best, score = None, 0
    for e in entries:
        s = 0
        if _norm(e["lens"]) == nl:
            s = 100
        elif nl and (_norm(e["pretty"]).endswith(nl) or nl.endswith(_norm(e["lens"]) or "\0")):
            s = 60
        if not s:
            continue
        if make and _norm(e["make"]) and _norm(make).startswith(_norm(e["make"])[:4]):
            s += 10
        if model and _norm(e["model"]) == _norm(model):
            s += 5
        if e["raw"] == raw:
            s += 20
        if s > score:
            best, score = e, s
    return best


def _props(el) -> dict:
    """Propiedades stCamera de un elemento en cualquiera de las tres formas del RDF (atributos, hijos con texto,
    rdf:Description anidado); los modelos (PerspectiveModel…) quedan como dicts anidados."""
    d = {k[len(_ST):]: v for k, v in el.attrib.items() if k.startswith(_ST)}
    for ch in el:
        if ch.tag == _RDF + "Description":
            d.update(_props(ch))
        elif ch.tag.startswith(_ST):
            name = ch.tag[len(_ST):]
            if name.endswith("Model"):
                d[name] = _props(ch)
            elif len(ch) == 0:
                d[name] = (ch.text or "").strip()
    return d


def _f(d: dict, k: str, default=None):
    try:
        return float(d[k])
    except (KeyError, TypeError, ValueError):
        return default


def parse(path: str) -> list[dict]:
    """Las tomas medidas del perfil: [{focal, aperture, dist, raw, persp, vig, green, red, blue}]."""
    with open(path, "rb") as f:
        data = f.read()
    if b"<!ENTITY" in data or b"<!DOCTYPE" in data:
        raise ValueError("perfil de lente no válido")
    root = ET.fromstring(data)
    out = []
    for li in root.iter(_RDF + "li"):
        d = _props(li)
        pm = d.get("PerspectiveModel")
        if not isinstance(pm, dict):
            continue
        out.append({"focal": _f(d, "FocalLength"), "aperture": _f(d, "ApertureValue"),
                    "dist": _f(d, "FocusDistance"), "crop": _f(d, "SensorFormatFactor", 1.0),
                    "raw": str(d.get("CameraRawProfile", "True")).lower() == "true",
                    "name": d.get("LensPrettyName") or d.get("Lens") or "",
                    "persp": pm, "vig": pm.get("VignetteModel"), "green": pm.get("ChromaticGreenModel"),
                    "red": pm.get("ChromaticRedGreenModel"), "blue": pm.get("ChromaticBlueGreenModel")})
    return out


def _model(m: dict | None, focal: float, crop: float, kind: str) -> list | None:
    """Un modelo del perfil como lista de números (para interpolar): [fx, fy, cx, cy, k1, k2, k3, t1, t2, escala]."""
    if not isinstance(m, dict):
        return None
    f0 = (focal or 35.0) * (crop or 1.0) / 35.0                 # sin FocalLengthX: focal en 35 mm / 35
    fx = _f(m, "FocalLengthX", f0)
    p = "VignetteModelParam" if kind == "vig" else "RadialDistortParam"
    return [fx, _f(m, "FocalLengthY", fx), _f(m, "ImageXCenter", 0.5), _f(m, "ImageYCenter", 0.5),
            _f(m, p + "1", 0.0), _f(m, p + "2", 0.0), _f(m, p + "3", 0.0),
            _f(m, "TangentialDistortParam1", 0.0), _f(m, "TangentialDistortParam2", 0.0),
            _f(m, "ScaleFactor", 1.0)]


def _pick(entries: list[dict], focal: float, aperture: float, need: str) -> list | None:
    """El modelo `need` a esta focal y diafragma: entre las dos focales medidas más cercanas (lineal en la focal),
    y en cada una la toma de diafragma más parecido y la de enfoque más lejano."""
    have = [e for e in entries if e.get(need)]
    if not have:
        return None
    fs = sorted({e["focal"] or 0.0 for e in have})
    f = focal or fs[len(fs) // 2]
    lo = max([x for x in fs if x <= f], default=fs[0])
    hi = min([x for x in fs if x >= f], default=fs[-1])

    def at(fl):
        c = [e for e in have if (e["focal"] or 0.0) == fl]
        av = 2 * math.log2(aperture) if aperture else None   # ApertureValue (APEX) del número f
        c.sort(key=lambda e: (abs((e["aperture"] or 0) - av) if av is not None and need == "vig" else 0,
                              -(e["dist"] or 0)))
        return _model(c[0][need], fl, c[0]["crop"], need)
    a, b = at(lo), at(hi)
    if hi == lo or a is None or b is None:
        return a or b
    t = (f - lo) / (hi - lo)
    return [x + (y - x) * t for x, y in zip(a, b)]


def resolve(path: str, focal: float, fnumber: float, raw: bool = True) -> dict | None:
    """Los modelos del perfil `path` para una toma (focal en mm, número f): lo que guarda Studio en
    `lens_prof_data`."""
    entries = parse(path)
    same = [e for e in entries if e["raw"] == raw] or entries
    if not same:
        return None
    data = {"profile": os.path.basename(path), "name": same[0]["name"], "focal": focal, "fnumber": fnumber}
    for k in ("persp", "vig", "green", "red", "blue"):
        data[k] = _pick(same, focal, fnumber, k)
    return data if data["persp"] or data["vig"] else None


def _num_meta(v) -> float:
    try:
        while isinstance(v, (list, tuple)):      # exifread: [Ratio], a veces [(18.0,)]
            v = v[0] if v else 0
        if hasattr(v, "num") and hasattr(v, "den"):
            return v.num / v.den if v.den else 0.0
        s = str(v)
        if "/" in s:
            a, b = s.split("/")
            return float(a) / float(b)
        return float(s)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def profile_for_photo(photo_path: str, cache: str | None = None) -> tuple[dict | None, str]:
    """(datos del perfil, por qué) para la foto: objetivo, focal y diafragma de sus EXIF."""
    import engine as E
    if photo_path.lower().endswith(".dng"):               # el DNG manda: trae el perfil de su objetivo
        data = dng_profile(photo_path)
        if data:
            data.update({"for": os.path.basename(photo_path), "name": "Perfil del DNG"})
            return data, "Perfil que trae el DNG."
    ph = E.Photo(path=photo_path, name=os.path.basename(photo_path))
    E.read_meta(ph)
    m = ph.meta
    lens = str(m.get("lens") or "").strip()
    if not lens:
        return None, "La foto no dice qué objetivo se usó."
    entries = _INDEX.get("entries")
    if entries is None:
        entries = _INDEX["entries"] = index(cache=cache)
    hit = find(entries, str(m.get("make") or ""), str(m.get("model") or ""), lens, E.is_raw(photo_path))
    if hit is None:
        why = ("No hay perfiles de lente instalados (los instala el Adobe DNG Converter)." if not entries
               else f"No hay perfil instalado para «{lens}».")
        return None, why
    try:
        data = resolve(hit["path"], _num_meta(m.get("focal")), _num_meta(m.get("fnumber")),
                       E.is_raw(photo_path))
    except (OSError, ValueError, ET.ParseError):
        return None, "El perfil de lente no se puede leer."
    if data is None:
        return None, f"El perfil de «{lens}» no trae correcciones."
    data["for"] = os.path.basename(photo_path)
    return data, f"Perfil: {data['name'] or hit['pretty']}."


# ------------------------------------------------------------------ aplicar un perfil
def _coords(m: list, w: int, h: int):
    D = max(w, h)
    return m[0] * D, m[1] * D, m[2] * w, m[3] * h


def _dist_fn(m: list, w: int, h: int, amount: float = 1.0):
    """(x, y) de la foto corregida -> (x, y) en la foto tal cual (Adobe Camera Model)."""
    fx, fy, cx, cy = _coords(m, w, h)
    k1, k2, k3, t1, t2 = (v * amount for v in m[4:9])

    def f(x, y):
        xd, yd = (x - cx) / fx, (y - cy) / fy
        r2 = xd * xd + yd * yd
        c = ((k3 * r2 + k2) * r2 + k1) * r2 + 1 + 2 * (t1 * yd + t2 * xd)
        return (xd * c + t2 * r2) * fx + cx, (yd * c + t1 * r2) * fy + cy
    return f


def _ca_fn(m: list, w: int, h: int, amount: float = 1.0):
    """Dónde leer un canal (rojo o azul) a partir de dónde se lee el verde."""
    fx, fy, cx, cy = _coords(m, w, h)
    k1, k2, k3 = (v * amount for v in m[4:7])
    sc = 1 + (m[9] - 1) * amount

    def f(x, y):
        xd, yd = (x - cx) / fx, (y - cy) / fy
        r2 = xd * xd + yd * yd
        c = sc * (((k3 * r2 + k2) * r2 + k1) * r2 + 1)
        return xd * c * fx + cx, yd * c * fy + cy
    return f


def _fill_zoom(dist, w: int, h: int) -> float:
    """Zoom ≤ 1,5 que deja la foto corregida sin bordes vacíos (el mayor que cabe)."""
    t = np.linspace(0, 1, 33)
    bx = np.r_[t * (w - 1), t * (w - 1), np.zeros(33), np.full(33, w - 1.0)]
    by = np.r_[np.zeros(33), np.full(33, h - 1.0), t * (h - 1), t * (h - 1)]
    cx, cy = (w - 1) / 2, (h - 1) / 2

    def inside(z):
        x, y = dist(cx + (bx - cx) * z, cy + (by - cy) * z)
        return bool((x >= -1e-6).all() and (x <= w - 1 + 1e-6).all() and (y >= -1e-6).all()
                    and (y <= h - 1 + 1e-6).all())
    lo, hi = 0.3, 1.5
    if inside(hi):
        return hi
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if inside(mid) else (lo, mid)
    return 1.0 if abs(lo - 1) < 2e-3 and inside(1.0) else lo     # sin distorsión: la foto tal cual


def profile_vignette(lin: np.ndarray, m: list, amount: float = 1.0) -> np.ndarray:
    h, w = lin.shape[:2]
    fx, fy, cx, cy = _coords(m, w, h)
    a1, a2, a3 = m[4:7]
    out = np.empty_like(lin, dtype=np.float32)
    xs = ((np.arange(w, dtype=np.float32) - cx) / fx) ** 2
    for a in range(0, h, 512):
        b = min(h, a + 512)
        r2 = ((np.arange(a, b, dtype=np.float32) - cy) / fy)[:, None] ** 2 + xs[None, :]
        v = 1 + r2 * (a1 + r2 * (a2 + r2 * a3))
        g = np.exp(-np.log(np.clip(v, 0.05, None)) * amount).astype(np.float32)   # 1/v elevado a la cantidad
        out[a:b] = lin[a:b] * g[..., None]
    return out


def profile_geometry(lin: np.ndarray, data: dict, amount: float = 1.0, ca: bool = True) -> np.ndarray:
    """Distorsión (con el zoom que la deja sin bordes vacíos) y aberración cromática del perfil, por franjas."""
    h, w = lin.shape[:2]
    persp = data.get("persp")
    dist = _dist_fn(persp, w, h, amount) if persp and amount else (lambda x, y: (x, y))
    z = _fill_zoom(dist, w, h) if persp and amount else 1.0
    red = _ca_fn(data["red"], w, h) if ca and data.get("red") else None
    blue = _ca_fn(data["blue"], w, h) if ca and data.get("blue") else None
    src = np.ascontiguousarray(lin, np.float32)
    out = np.empty((h, w, lin.shape[2]), np.float32)
    cx, cy = (w - 1) / 2, (h - 1) / 2
    xs = np.arange(w, dtype=np.float32)
    for a in range(0, h, 256):
        b = min(h, a + 256)
        xx, yy = np.meshgrid(cx + (xs - cx) * z, cy + (np.arange(a, b, dtype=np.float32) - cy) * z)
        mx, my = dist(xx, yy)
        mx, my = mx.astype(np.float32), my.astype(np.float32)
        out[a:b] = cv2.remap(src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).reshape(b - a, w, -1)
        for ch, fn in ((0, red), (2, blue)):
            if fn is not None:
                rx, ry = fn(mx, my)
                out[a:b, :, ch] = cv2.remap(src[..., ch], rx.astype(np.float32), ry.astype(np.float32),
                                            cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


def profile_stage(lin: np.ndarray, s: dict) -> np.ndarray:
    data = s.get("lens_prof_data")
    if not s.get("lens_prof") or not isinstance(data, dict):
        return lin
    vig = _num(s, "lens_prof_vig") / 100.0
    dist = _num(s, "lens_prof_dist") / 100.0
    if data.get("dng_vig") or data.get("dng_warp"):       # el perfil que trae el propio DNG
        if data.get("dng_vig") and vig:
            lin = dng_vignette(lin, data["dng_vig"], vig)
        if data.get("dng_warp") and dist:
            lin = dng_warp(lin, data, dist)
        return lin
    if data.get("vig") and vig:
        lin = profile_vignette(lin, data["vig"], vig)
    if (data.get("persp") and dist) or data.get("red") or data.get("blue"):
        lin = profile_geometry(lin, data, dist)
    return lin


def ensure(s: dict, photo_path: str) -> dict:
    """Con «Usar el perfil del objetivo», los datos del perfil son los de esta foto (los ajustes pueden venir de otra
    foto copiados o propagados). Devuelve `s` (cambiado en su sitio)."""
    if s.get("lens_prof"):
        data = s.get("lens_prof_data")
        if not isinstance(data, dict) or data.get("for") != os.path.basename(photo_path):
            s["lens_prof_data"] = profile_for_photo(photo_path, default_cache())[0]
    return s


def default_cache() -> str:
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow", "lentes_lcp.json")


# ------------------------------------------------------------------ perfiles que trae el propio DNG (opcodes)
# DNG 1.3+: OpcodeList3 (tag 51022, tras el revelado) con WarpRectilinear (id 1: distorsión radial y tangencial por
# plano, así que también la aberración cromática) y FixVignetteRadial (id 3). Los traen muchos DNG de móvil y de
# cámaras con objetivo fijo. Se leen del IFD principal y de sus SubIFD, sin librerías.
import struct

_TYPES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
DNG_TAGS = (51022, 51009, 51008)        # OpcodeList3, 2, 1


def _tiff_tags(path: str, want=DNG_TAGS, max_ifds: int = 16) -> dict:
    """{tag: bytes} de los tags `want` del TIFF/DNG (IFD0, los siguientes y los SubIFD). Vacío si no es TIFF."""
    try:
        with open(path, "rb") as f:
            b = f.read()
    except OSError:
        return {}
    if b[:2] not in (b"II", b"MM") or len(b) < 8:
        return {}
    e = "<" if b[:2] == b"II" else ">"
    if struct.unpack_from(e + "H", b, 2)[0] != 42:
        return {}
    out, seen, todo = {}, set(), [struct.unpack_from(e + "I", b, 4)[0]]
    while todo and len(seen) < max_ifds:
        off = todo.pop(0)
        if off in seen or off <= 0 or off + 2 > len(b):
            continue
        seen.add(off)
        n = struct.unpack_from(e + "H", b, off)[0]
        for i in range(n):
            p = off + 2 + 12 * i
            if p + 12 > len(b):
                break
            tag, typ, cnt = struct.unpack_from(e + "HHI", b, p)
            size = _TYPES.get(typ, 1) * cnt
            pos = struct.unpack_from(e + "I", b, p + 8)[0] if size > 4 else p + 8
            if tag in want and tag not in out and pos + size <= len(b):
                out[tag] = b[pos:pos + size]
            elif tag == 330:                                   # SubIFDs
                k = 4 if typ in (4, 13) else 2
                fmt = "I" if k == 4 else "H"
                todo += [struct.unpack_from(e + fmt, b, pos + k * j)[0] for j in range(min(cnt, 8))
                         if pos + k * (j + 1) <= len(b)]
        nxt = off + 2 + 12 * n
        if nxt + 4 <= len(b):
            todo.append(struct.unpack_from(e + "I", b, nxt)[0])
    return out


def parse_opcodes(data: bytes) -> list[tuple[int, bytes]]:
    """[(id, parámetros)] de una OpcodeList (siempre big-endian)."""
    out = []
    if len(data) < 4:
        return out
    n = struct.unpack_from(">I", data, 0)[0]
    p = 4
    for _ in range(min(n, 64)):
        if p + 16 > len(data):
            break
        oid, _ver, _flags, size = struct.unpack_from(">IIII", data, p)
        out.append((oid, data[p + 16:p + 16 + size]))
        p += 16 + size
    return out


def dng_profile(path: str) -> dict | None:
    """Distorsión y viñeteo que el DNG trae para su objetivo: {"dng_warp": [[kr0..kr3, kt0, kt1]…], "dng_center":
    [cx, cy], "dng_vig": [k0..k4, cx, cy]} o None."""
    tags = _tiff_tags(path)
    data = {}
    for tag in DNG_TAGS:
        for oid, prm in parse_opcodes(tags.get(tag, b"")):
            if oid == 1 and "dng_warp" not in data and len(prm) >= 4:
                planes = struct.unpack_from(">I", prm, 0)[0]
                if 1 <= planes <= 4 and len(prm) >= 4 + planes * 48 + 16:
                    data["dng_warp"] = [list(struct.unpack_from(">6d", prm, 4 + 48 * i)) for i in range(planes)]
                    data["dng_center"] = list(struct.unpack_from(">2d", prm, 4 + 48 * planes))
            elif oid == 3 and "dng_vig" not in data and len(prm) >= 56:
                data["dng_vig"] = list(struct.unpack_from(">7d", prm, 0))
    return data or None


def _dng_m(w: int, h: int, cx: float, cy: float) -> float:
    """Distancia del centro a la esquina más lejana (la unidad de los opcodes)."""
    return max(math.hypot(x - cx, y - cy) for x in (0, w - 1) for y in (0, h - 1)) or 1.0


def dng_vignette(lin: np.ndarray, k: list, amount: float = 1.0) -> np.ndarray:
    h, w = lin.shape[:2]
    cx, cy = k[5] * (w - 1), k[6] * (h - 1)
    m = _dng_m(w, h, cx, cy)
    out = np.empty_like(lin, dtype=np.float32)
    xs = ((np.arange(w, dtype=np.float32) - cx) / m) ** 2
    for a in range(0, h, 512):
        b = min(h, a + 512)
        r2 = ((np.arange(a, b, dtype=np.float32) - cy) / m)[:, None] ** 2 + xs[None, :]
        g = 1 + r2 * (k[0] + r2 * (k[1] + r2 * (k[2] + r2 * (k[3] + r2 * k[4]))))
        out[a:b] = lin[a:b] * np.exp(np.log(np.clip(g, 0.05, None)) * amount)[..., None].astype(np.float32)
    return out


def _warp_fn(kp: list, cx: float, cy: float, m: float, amount: float = 1.0):
    kr0, kr1, kr2, kr3, kt0, kt1 = kp
    kr0 = 1 + (kr0 - 1) * amount
    kr1, kr2, kr3, kt0, kt1 = (v * amount for v in (kr1, kr2, kr3, kt0, kt1))

    def f(x, y):
        dx, dy = (x - cx) / m, (y - cy) / m
        r2 = dx * dx + dy * dy
        fr = kr0 + r2 * (kr1 + r2 * (kr2 + r2 * kr3))
        return (cx + m * (fr * dx + kt0 * 2 * dx * dy + kt1 * (r2 + 2 * dx * dx)),
                cy + m * (fr * dy + kt1 * 2 * dx * dy + kt0 * (r2 + 2 * dy * dy)))
    return f


def dng_warp(lin: np.ndarray, data: dict, amount: float = 1.0) -> np.ndarray:
    """WarpRectilinear: un plano para todos los canales o uno por canal (aberración), con el zoom sin bordes."""
    h, w = lin.shape[:2]
    cx, cy = data["dng_center"][0] * (w - 1), data["dng_center"][1] * (h - 1)
    m = _dng_m(w, h, cx, cy)
    planes = data["dng_warp"]
    fns = [_warp_fn(planes[min(c, len(planes) - 1)], cx, cy, m, amount) for c in range(lin.shape[2])]
    z = min(_fill_zoom(fn, w, h) for fn in fns[:3])
    src = np.ascontiguousarray(lin, np.float32)
    out = np.empty_like(src)
    xs = np.arange(w, dtype=np.float32)
    ccx, ccy = (w - 1) / 2, (h - 1) / 2
    for a in range(0, h, 256):
        b = min(h, a + 256)
        xx, yy = np.meshgrid(ccx + (xs - ccx) * z, ccy + (np.arange(a, b, dtype=np.float32) - ccy) * z)
        for c in range(lin.shape[2]):
            mx, my = fns[c](xx, yy)
            out[a:b, :, c] = cv2.remap(src[..., c], mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR,
                                       borderMode=cv2.BORDER_REPLICATE)
    return out

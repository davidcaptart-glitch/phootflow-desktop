"""Herramientas de STUDIO con parámetros (D-249 a D-252): leer, medir y revelar una foto con llamadas, sin ventana.

Funciones puras sobre los ajustes de una foto: `fn(ajustes, ctx, **params)` devuelve un `Change` con unos ajustes
**nuevos** (los de entrada no se tocan) o, si solo mira, un dict. Las usan la ventana (`studio.StudioView` y
`studio_actions`) y quien trabaje sin ella (`Host`): el mismo código en los dos. Nada de IA, de red ni de Qt aquí.

- Los nombres y los límites de los parámetros son los de los deslizadores (`studio_engine.PANELS`, `masks.ADJ`).
- Un valor malo lanza `ToolError` con lo que sí vale, **antes** de cambiar nada.
- El archivo de la foto solo se lee. Lo que se guarda son sus ajustes, como siempre (`SE.save`).
- Las medidas se hacen en este equipo con la foto revelada: son números, nunca la imagen. Sirven para revelar sin
  verla (las fotos con caras no salen del equipo, D-165). Ningún resultado lleva rutas.
"""
from __future__ import annotations

import copy
import json
import math
import os
from collections import OrderedDict
from typing import NamedTuple

import cv2
import numpy as np

import engine as E
import masks as M
import studio_engine as SE

PROXY_PX = 1600            # el proxy de la ventana (`studio.FULL_PX`; lo comprueba la prueba)
MEASURE_PX = 1024          # lado de la imagen en la que se mide
FULL = [0.0, 0.0, 1.0, 1.0]
MARKS = ("rating", "flag", "label", "client")   # = ratings.MARK_KEYS: nunca las cambia un ajuste
ZONES = (("blacks", 0, 10), ("shadows", 10, 30), ("midtones", 30, 70), ("lights", 70, 90), ("whites", 90, 101))
CAST_MIN = 4.0             # por debajo, no hay una dominante que se note
CAST_NAMES = {"warm": "cálida (amarilla)", "cool": "fría (azul)", "green": "verde", "magenta": "magenta"}


class ToolError(ValueError):
    """Lo que se ha pedido mal: el mensaje dice lo que sí vale. Nada ha cambiado."""


class Change(NamedTuple):
    settings: dict         # los ajustes nuevos
    label: str             # el nombre del paso en el historial
    info: dict             # lo que se devuelve a quien llama


def _list(xs, n: int = 20) -> str:
    xs = [str(x) for x in xs]
    return ", ".join(xs[:n]) + (f"… (y {len(xs) - n} más)" if len(xs) > n else "")


def _r(v, n: int = 1) -> float:
    return round(float(v), n)


# ------------------------------------------------------------------ la foto
def load_proxy(path: str, kind: int = 0) -> np.ndarray:
    """La foto en lineal al tamaño del proxy de la ventana (lo mismo que `StudioView._load_proxy`)."""
    kw = {"scene": True} if kind == 2 else {"clip": False} if kind else {}
    lin = E.load_linear(path, half=True, **kw)
    f = PROXY_PX / max(lin.shape[:2])
    if f < 1:
        lin = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    return lin.astype(np.float32)


class Ctx:
    """Una foto para medirla y revelarla. `lin_of(ajustes)` puede venir de la ventana (su proxy); si no, se carga
    aquí la primera vez que hace falta."""

    def __init__(self, path: str, name: str = "", lin_of=None):
        self.path = path
        self.name = name or os.path.basename(path)
        self._lin_of = lin_of
        self._lin: dict = {}
        self._seen: OrderedDict = OrderedDict()
        self._native = 0

    def lin(self, s: dict | None = None) -> np.ndarray:
        try:
            if self._lin_of is not None:
                return self._lin_of(s)
            wide = SE.source(s)
            if wide not in self._lin:
                self._lin[wide] = load_proxy(self.path, wide)
            return self._lin[wide]
        except ToolError:
            raise
        except Exception as ex:  # noqa: BLE001 — sin la ruta en el mensaje
            raise ToolError(f"No se pudo abrir «{self.name}» ({type(ex).__name__}).") from None

    @property
    def native(self) -> int:
        if not self._native:
            self._native = SE.native_long(self.path) or max(self.lin().shape[:2])
        return self._native

    def size(self) -> tuple[int, int]:
        w, h = E.full_size(self.path)
        if not w or not h:
            h, w = self.lin().shape[:2]
        return int(w), int(h)

    def render(self, s: dict, flat: bool = False) -> np.ndarray:
        """La foto revelada (sRGB 0..1) a `MEASURE_PX`. `flat`: sin giro, perspectiva ni recorte, para comparar dos
        revelados punto por punto."""
        s = {k: v for k, v in s.items() if k not in MARKS and not k.startswith("_")}
        if flat:
            s.update(angle=0, crop=list(FULL), **{k: SE.DEFAULTS[k] for k in SE.GEO_KEYS})
        key = (flat, json.dumps(s, sort_keys=True, default=str))
        if key not in self._seen:
            img = SE.render(self.lin(s), s, seed=SE.seed_of(self.path), key=self.path, native=self.native,
                            display=SE.is_display(self.path))
            f = MEASURE_PX / max(img.shape[:2])
            small = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else img
            self._seen[key] = (np.clip(small, 0, 1), _noise(img))
            while len(self._seen) > 4:
                self._seen.popitem(last=False)
        self._seen.move_to_end(key)
        return self._seen[key][0]

    def quick(self, s: dict) -> np.ndarray:
        """Revelado rápido y pequeño, sin giro ni recorte: para igualar la luz entre fotos probando varias veces."""
        lin = self.lin(s)
        f = 640 / max(lin.shape[:2])
        if f < 1:
            lin = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        s = dict(s, angle=0, crop=list(FULL), nr_luma=0, grain=0, **{k: SE.DEFAULTS[k] for k in SE.GEO_KEYS})
        return SE.render(lin, s, seed=0, key=self.path, native=self.native, display=SE.is_display(self.path))

    def noise(self, s: dict, flat: bool = False) -> float:
        """Ruido del revelado en niveles de 0 a 255, medido en el proxy (reducir la foto lo escondería)."""
        self.render(s, flat)
        return next(reversed(self._seen.values()))[1]


def _noise(img: np.ndarray) -> float:
    return E.noise_sigma(E._luma(img)) * 255


CAM_START = {"nr_luma": 25, "nr_color": 35}      # como la cámara, que también limpia el ruido


def initial(ctx: Ctx, ph=None) -> dict:
    """Los ajustes con los que Studio abre una foto por primera vez: los del análisis de Events si lo hay y, si no,
    los neutros con la exposición automática."""
    import color_prefs as CP
    s = SE.auto_settings(ph) if ph is not None and getattr(ph, "thumb", None) else SE.new_settings()
    s["ws"] = CP.work_space()
    if ph is None or not getattr(ph, "thumb", None):
        import camera_look
        s["cam_look"] = camera_look.look_for(ctx.path)
        if s["cam_look"]:
            s.update(CAM_START)
    if ph is None and s["exposure"] == 0 and not s["cam_look"]:
        s["exposure"] = round(float(E.estimate_ev(ctx.lin())[0]), 2)
    return s


# ------------------------------------------------------------------ medir
def neutral_of(lin: np.ndarray) -> tuple[np.ndarray, float, float]:
    """(color lineal de lo que debería ser gris, qué parte de la foto lo comparte, cuánto se aparta de la media).

    Parte de la media de la foto y se acerca al color que más se repite alrededor (los grises de la escena se
    parecen entre sí; los objetos de color, no). Sin contar lo quemado ni lo casi negro."""
    f = 256 / max(lin.shape[:2])
    x = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else lin
    x = np.asarray(x, np.float64).reshape(-1, 3)
    y = x @ np.array([0.2126, 0.7152, 0.0722])
    ok = (x.max(1) < 0.97 * max(1.0, float(x.max()))) & (y > max(1e-4, float(np.percentile(y, 10)))) & (x.min(1) > 1e-6)
    x = x[ok]
    if len(x) < 50:
        return np.ones(3), 0.0, 0.0
    uv = np.log2(x[:, (0, 2)] / x[:, 1:2])
    mean = x.mean(0)
    start = np.log2(mean[[0, 2]] / mean[1])
    e = start.copy()
    for rad in (0.6, 0.5, 0.4, 0.3, 0.25, 0.25, 0.25, 0.25):
        near = np.hypot(*(uv - e).T) < rad
        if near.sum() < 20:
            break
        e = np.median(uv[near], axis=0)
    share = float((np.hypot(*(uv - e).T) < 0.25).mean())
    return np.array([2 ** e[0], 1.0, 2 ** e[1]]), share, float(np.hypot(*(e - start)))


def balanced(ctx: Ctx, s: dict) -> np.ndarray:
    """La foto en lineal con el balance de blancos de `s` (temperatura, matiz y los kelvin de un preset)."""
    lin = ctx.lin(s) * SE._wb_gains(float(s.get("temp", 0)), float(s.get("tint", 0)))
    g = SE.WB.stage_gains(s)
    return np.clip(lin * g if g is not None else lin, 0, None)


def cast(ctx: Ctx, s: dict) -> dict:
    """La dominante de color con los ajustes de ahora y la Temperatura y el Matiz que la quitarían. `confidence`
    baja cuando el color puede ser de la escena (cielo, campo) y no de la luz."""
    from portrait import skin_color as SK
    n, share, apart = neutral_of(balanced(ctx, s))
    lab = SK.lab_of(np.clip(n / max(float(E._luma(n)), 1e-6) * 0.3, 0, 1))
    strength = math.hypot(lab[1], lab[2])
    dt, dg = SK.solve_wb(n, np.ones(3))
    kind = "none"
    if strength >= CAST_MIN:
        kind = ("warm" if dt < 0 else "cool") if abs(dt) * 0.45 >= abs(dg) * 0.30 else ("green" if dg > 0 else "magenta")
    conf = "high" if share > 0.35 and apart < 0.2 else "medium" if share > 0.15 else "low"
    why = ""
    if kind == "cool" and float(M._sky(ctx.render(s)).mean()) > 0.15:
        conf, why = "low", "Hay mucho cielo: el azul puede ser suyo."
    elif kind == "green" and conf == "high":
        conf, why = "medium", "Puede ser vegetación y no la luz."
    return {"cast": kind, "strength": _r(strength), "confidence": conf, "note": why,
            "neutral_temp": float(round(np.clip(float(s.get("temp", 0)) + dt, -100, 100))),
            "neutral_tint": float(round(np.clip(float(s.get("tint", 0)) + dg, -100, 100)))}


def horizon_tilt(gray8: np.ndarray) -> float | None:
    """Giro que pone horizontal la línea casi horizontal más larga (el mar, el borde de una mesa), o None si ninguna
    cruza casi media foto."""
    f = 1000 / max(gray8.shape)
    g = cv2.resize(gray8, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else gray8
    edges = cv2.Canny(cv2.GaussianBlur(g, (3, 3), 0), 40, 120)
    mid, span = np.pi / 2, math.radians(15)
    lines = cv2.HoughLines(edges, 1, np.pi / 1800, int(0.45 * g.shape[1]), min_theta=mid - span, max_theta=mid + span)
    return None if lines is None else float(math.degrees(lines[0].ravel()[1] - mid))


def tilt(img: np.ndarray) -> dict:
    """Cuánto falta por girar la imagen: con sus verticales y, si no las hay, con el horizonte."""
    import perspective as PSP
    r = PSP.auto(img, "level")
    if r.get("ok"):
        return {"found": "verticals", "degrees": _r(r["rotate"], 2)}
    a = horizon_tilt((np.clip(E._luma(img), 0, 1) * 255).astype(np.uint8))
    return {"found": "horizon", "degrees": _r(a, 2)} if a is not None else {"found": "none", "degrees": 0.0}


def _cheeks(img: np.ndarray, p: np.ndarray) -> np.ndarray | None:
    """Color lineal de la piel en las mejillas, con los cinco puntos de la cara (ojos, nariz, comisuras), sin lo más
    oscuro ni lo más claro."""
    from portrait import skin_color as SK
    iod = float(np.linalg.norm(p[0] - p[1]))
    m = np.zeros(img.shape[:2], np.uint8)
    for eye, mouth, other in ((p[0], p[3], p[1]), (p[1], p[4], p[0])):
        c = (eye + mouth) / 2 + (eye - other) * 0.08
        cv2.circle(m, (int(c[0]), int(c[1])), max(1, int(0.18 * iod)), 1, -1)
    px = SK._lin(img[m > 0])
    if len(px) < 12:
        return None
    y = E._luma(px)
    lo, hi = np.percentile(y, (20, 90))
    return np.median(px[(y >= lo) & (y <= hi)], axis=0)


def faces_of(img: np.ndarray) -> list[dict]:
    """Las caras de la imagen (de mayor a menor): caja 0..1 y cómo se ve la piel. Solo detecta: no reconoce a nadie."""
    from portrait import skin_color as SK
    h, w = img.shape[:2]
    out = []
    for f in sorted(E.faces_raw_shared(img), key=lambda r: -r[2] * r[3])[:12]:
        d = {"box": [_r(f[0] / w, 3), _r(f[1] / h, 3), _r((f[0] + f[2]) / w, 3), _r((f[1] + f[3]) / h, 3)]}
        raw = _cheeks(img, np.asarray(f[4:14], np.float32).reshape(5, 2))
        if raw is not None:
            i = SK.describe(raw, {})
            d.update(lightness=_r(i["lab"][0]), hue=i["hue"], chroma=i["chroma"], skin=i["state"])
        out.append(d)
    return out


def tone_stats(img: np.ndarray) -> dict:
    """Luz de una imagen revelada, en % (0 negro, 100 blanco): reparto por zonas de tono, cuadrícula 3 × 3 y lo que
    se ha quedado sin detalle."""
    y = E._luma(img) * 100
    h, w = y.shape
    p = np.percentile(y, (1, 5, 50, 95, 99))
    hi, lo = img >= 250 / 255, img <= 3 / 255        # la curva apaga las luces: a partir de 250 ya no hay detalle
    grid = [[_r(np.median(y[r * h // 3:(r + 1) * h // 3, c * w // 3:(c + 1) * w // 3]), 0) for c in range(3)]
            for r in range(3)]
    return {"median": _r(p[2]), "mean": _r(y.mean()), "p1": _r(p[0]), "p5": _r(p[1]), "p95": _r(p[3]), "p99": _r(p[4]),
            "zones": {k: _r(((y >= a) & (y < b)).mean() * 100) for k, a, b in ZONES}, "grid": grid,
            "clipped_highlights": _r(hi.all(-1).mean() * 100, 2), "clipped_shadows": _r(lo.all(-1).mean() * 100, 2),
            "clipped_channels": {c: _r(hi[..., i].mean() * 100, 2) for i, c in enumerate("rgb")}}


def color_stats(img: np.ndarray) -> dict:
    lab = cv2.cvtColor(np.ascontiguousarray(img, np.float32), cv2.COLOR_RGB2Lab)
    c = np.hypot(lab[..., 1], lab[..., 2])
    return {"chroma": _r(np.median(c)), "chroma_p95": _r(np.percentile(c, 95))}


def out_size(ctx: Ctx, s: dict) -> tuple[int, int]:
    """Tamaño de la foto entregada, con su geometría y su recorte."""
    w, h = SE.geo_size(*ctx.size(), s)
    x0, y0, x1, y1 = SE.fit_ratio(s.get("crop") or FULL, s.get("crop_ratio"), w, h)
    return max(1, int(round((x1 - x0) * w))), max(1, int(round((y1 - y0) * h)))


def measure(s: dict, ctx: Ctx) -> dict:
    """Todo lo medible de la foto tal como queda con los ajustes `s`."""
    img = ctx.render(s)
    w, h = ctx.size()
    ow, oh = out_size(ctx, s)
    col = {**cast(ctx, s), **color_stats(img)}
    col["cast_name"] = CAST_NAMES.get(col["cast"], "ninguna")
    t = tilt(img)
    if t["found"] != "none" and not SE.geo_active(s):
        t["angle"] = _r(np.clip(float(s.get("angle", 0) or 0) + t["degrees"], -45, 45), 2)
    f = faces_of(img)
    out = {"size": {"width": w, "height": h, "megapixels": _r(w * h / 1e6), "output_width": ow, "output_height": oh},
           "raw": E.is_raw(ctx.path), "tone": tone_stats(img), "color": col, "tilt": t,
           "noise": _r(ctx.noise(s), 2), "sharpness": _r(E.sharpness(E._luma(img)) * 100, 2),
           "faces": {"count": len(f), "faces": f}}
    ph = E.Photo(path=ctx.path, name=ctx.name)
    try:
        E.read_meta(ph)
        out["iso"] = int(ph.iso or 0)
    except Exception:  # noqa: BLE001 — sin EXIF no pasa nada
        out["iso"] = 0
    return out


# ------------------------------------------------------------------ leer los ajustes
def sliders() -> dict:
    """{clave: (nombre, mínimo, máximo, paso, neutro)} de todos los deslizadores generales de Studio."""
    out = {k: (label, lo, hi, st, neu) for _t, cs in SE.PANELS for k, label, lo, hi, st, neu in cs}
    for b, label, _h in SE.HSL_BANDS:
        for p, n in (("h", "tono"), ("s", "saturación"), ("l", "luminancia")):
            out[f"hsl_{b}_{p}"] = (f"{label} · {n}", -100, 100, 1, 0)
    out["lut_strength"] = ("Intensidad del LUT", 0, 100, 1, 100)
    return out


SLIDERS = sliders()
_READ = ("cam_look", "crop", "crop_ratio", "bw", "bw_style", "lut", "lut_strength", "masks", "ws", "profile", "persp_focal",
         "lens_prof_data", "wb_asshot", *SE.CURVE_KEYS, *MARKS)


def points_text(pts) -> str:
    """Puntos de una curva como texto: «0:0, 25:20, 100:100» (entrada:salida en %)."""
    return ", ".join(f"{x * 100:g}:{y * 100:g}" for x, y in
                     ([round(a, 4), round(b, 4)] for a, b in SE.clean_points(pts)))


def mask_info(i: int, m: dict) -> dict:
    out = {"index": i, "name": m.get("name", ""), "kind": m.get("type", ""), "on": bool(m.get("enabled", True)),
           "amount": _r(m.get("amount", 100)), "invert": bool(m.get("invert")),
           "adjust": {k: v for k, v in (m.get("adj") or {}).items() if v != M.NEUTRAL_ADJ.get(k, 0)}}
    if m.get("parts"):
        out["parts"] = len(m["parts"])
    return out


def read(s: dict, ctx: Ctx, luts: dict | None = None) -> dict:
    """Los ajustes de la foto: los deslizadores que no están en su neutro, con su clave, y lo demás por su nombre."""
    s = dict(SE.DEFAULTS, **s)
    w, h = ctx.size()
    ow, oh = out_size(ctx, s)
    lut = s.get("lut") or ""
    names = {os.path.normcase(p): n for n, p in (luts or {}).items()}
    other = [k for k, v in s.items() if k not in SLIDERS and k not in _READ and not k.startswith("_")
             and k in SE.DEFAULTS and v != SE.DEFAULTS[k]]
    return {"sliders": {k: s[k] for k, c in SLIDERS.items() if k != "lut_strength" and s.get(k, c[4]) != c[4]},
            "curves": {k: points_text(s[k]) for k in SE.CURVE_KEYS if not SE.is_identity(s.get(k))},
            "bw": bool(s.get("bw")), "bw_style": s.get("bw_style") or "Editorial",
            "lut": names.get(os.path.normcase(lut), os.path.splitext(os.path.basename(lut))[0]) if lut else "",
            "lut_strength": s.get("lut_strength", 100), "crop": [_r(v, 4) for v in s.get("crop") or FULL],
            "crop_ratio": s.get("crop_ratio") or "Original", "masks": [mask_info(i, m) for i, m in
                                                                        enumerate(s.get("masks") or [])],
            "other": sorted(other), "width": w, "height": h, "output_width": ow, "output_height": oh}


# ------------------------------------------------------------------ cambiar: comprobar lo pedido
def _value(key: str, v, spec: tuple) -> float:
    """`v` como lo dejaría el deslizador (mismo paso), o ToolError si no cabe en sus límites."""
    label, lo, hi, st, _neu = spec
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ToolError(f"{key} ({label}): se esperaba un número de {lo:g} a {hi:g}.")
    if not lo <= v <= hi:
        raise ToolError(f"{key} ({label}): {v:g} se sale; va de {lo:g} a {hi:g}.")
    k = int(round(1 / st)) if st < 1 else 1
    return round(float(v), 2) if key == "angle" else round(v * k) / k      # el giro automático da centésimas


def _wanted(params: dict, specs: dict, relative: bool = False, now: dict | None = None) -> dict:
    """Los valores pedidos, ya comprobados. `relative`: se suman a los de ahora (y se quedan en el límite)."""
    bad = [k for k in params if k not in specs]
    if bad:
        raise ToolError(f"No existe {_list(bad)}. Vale: {_list(specs, 60)}.")
    out = {}
    for k, v in params.items():
        if v is None:
            continue
        spec = specs[k]
        if relative:
            span = spec[2] - spec[1]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > span:
                raise ToolError(f"{k} ({spec[0]}): para sumar, un número de {-span:g} a {span:g}.")
            v = min(spec[2], max(spec[1], float((now or {}).get(k, spec[4]) or 0) + v))
        out[k] = _value(k, v, spec)
    if not out:
        raise ToolError(f"Falta qué cambiar: {_list(specs, 60)}.")
    return out


def _one(v, valid, what: str):
    if v not in valid:
        raise ToolError(f"{what}: «{v}» no vale. Hay: {_list(valid, 60)}.")
    return v


def _fmt(k: str, v, specs: dict | None = None) -> str:
    c = (specs or SLIDERS).get(k)
    return f"{c[0] if c else k} {v:+g}" if c and c[1] < 0 else f"{c[0] if c else k} {v:g}"


def _names(got: dict, specs: dict | None = None) -> str:
    parts = [_fmt(k, v, specs) for k, v in got.items()]
    return ", ".join(parts[:3]) + (f" y {len(parts) - 3} más" if len(parts) > 3 else "")


def settle(s: dict, ctx: Ctx) -> dict:
    """Lo que depende de la foto y no del ajuste: el perfil del objetivo y la temperatura de la toma (los ajustes
    pueden venir de otra foto o de un preset)."""
    SE.LN.ensure(s, ctx.path)
    SE.WB.ensure(s, ctx.path)
    return s


# ------------------------------------------------------------------ cambiar: deslizadores
def _panel(*names) -> tuple:
    return tuple(c[0] for t, cs in SE.PANELS if t in names for c in cs)


LIGHT = ("exposure", "contrast", "highlights", "shadows", "whites", "blacks")
COLOR = ("temp", "tint", "vibrance", "saturation")
PRESENCE = ("texture", "clarity", "dehaze")
TONE_CURVE = _panel("Curva tonal")
GRADE = _panel("Gradación de color")
CALIBRATION = _panel("Calibración de cámara")
DETAIL = _panel("Detalle")
EFFECTS = _panel("Efectos")
GEOMETRY = _panel("Geometría")
BANDS = tuple(b for b, _l, _h in SE.HSL_BANDS)


def set_sliders(s: dict, ctx: Ctx, title: str, keys: tuple, relative: bool = False, **params) -> Change:
    got = _wanted(params, {k: SLIDERS[k] for k in keys}, relative, s)
    new = settle(dict(copy.deepcopy(s), **got), ctx)
    if set(got) & set(SE.GEO_KEYS):
        photo_focal(new, ctx)
    return Change(new, f"{title}: {_names(got)}", {"set": got})


def photo_focal(s: dict, ctx: Ctx) -> None:
    """Al tocar la perspectiva por primera vez se guarda la focal de la toma (la cámara virtual la usa)."""
    if SE.geo_active(s) and not s.get("persp_focal"):
        import perspective as PSP
        f = PSP.exif_focal35(ctx.path)
        if f:
            s["persp_focal"] = f


def set_hsl(s: dict, ctx: Ctx, band: str, relative: bool = False, hue=None, saturation=None, luminance=None) -> Change:
    _one(band, BANDS, "Color")
    ask = {f"hsl_{band}_{k}": v for k, v in (("h", hue), ("s", saturation), ("l", luminance)) if v is not None}
    return set_sliders(s, ctx, "Mezcla de color", tuple(f"hsl_{band}_{k}" for k in "hsl"), relative, **ask)


CHANNELS = {"all": "curve_pts", "red": "curve_r", "green": "curve_g", "blue": "curve_b"}


def parse_points(text: str) -> list:
    """«0:0, 25:20, 100:100» (entrada:salida, de 0 a 100) → puntos de curva. Vacío = la diagonal."""
    if not str(text or "").strip():
        return [list(p) for p in SE.IDENTITY]
    out = []
    for part in str(text).replace(";", ",").split(","):
        if not part.strip():
            continue
        try:
            x, y = (float(v) for v in part.split(":"))
        except ValueError:
            raise ToolError(f"Curva: «{part.strip()}» no es un punto; usa entrada:salida, p. ej. "
                            "«0:0, 25:20, 75:82, 100:100».") from None
        if not (0 <= x <= 100 and 0 <= y <= 100):
            raise ToolError(f"Curva: el punto {part.strip()} se sale; los dos números van de 0 a 100.")
        out.append([round(x / 100, 4), round(y / 100, 4)])
    xs = [p[0] for p in out]
    if len(out) < 2 or len(out) > 16:
        raise ToolError("Curva: hacen falta de 2 a 16 puntos.")
    if len(set(xs)) != len(xs):
        raise ToolError("Curva: hay dos puntos con la misma entrada.")
    return SE.clean_points(out)


def set_curve(s: dict, ctx: Ctx, points: str = "", channel: str = "all") -> Change:
    key = CHANNELS[_one(channel, tuple(CHANNELS), "Canal")]
    pts = parse_points(points)
    name = {"all": "Curva", "red": "Curva del rojo", "green": "Curva del verde", "blue": "Curva del azul"}[channel]
    return Change(dict(copy.deepcopy(s), **{key: pts}), name, {"channel": channel, "points": points_text(pts)})


# ------------------------------------------------------------------ cambiar: encuadre
RATIOS = ("Original", "Libre", "1:1", "4:5", "3:2", "4:3", "16:9", "5:7")    # = cropview.RATIOS
MIN_CROP = 0.03


def _ratio_rect(ctx: Ctx, s: dict, ratio: str, vertical: bool | None, cx: float, cy: float, zoom: float) -> list:
    """El mayor marco de esa proporción que cabe (÷ zoom), centrado en (cx, cy) sin salirse de la foto."""
    w, h = SE.geo_size(*ctx.size(), s)
    if ratio == "Original":
        v = w / h
        flip = vertical is not None and vertical != (v < 1) and abs(v - 1) > 1e-6
    else:
        a, b = ratio.split(":")
        v = float(a) / float(b)
        tall = (h > w) if vertical is None else vertical
        flip = v != 1 and tall != (v < 1)
    rn = (1 / v if flip else v) * h / w                         # proporción en fracciones de la foto
    rw, rh = (1.0, 1.0 / rn) if rn >= 1 else (rn, 1.0)
    rw, rh = rw / zoom, rh / zoom
    x0, y0 = min(max(0.0, cx - rw / 2), 1 - rw), min(max(0.0, cy - rh / 2), 1 - rh)
    return [x0, y0, x0 + rw, y0 + rh]


def set_crop(s: dict, ctx: Ctx, ratio: str = "Original", orientation: str = "auto", center_x: float = 0.5,
             center_y: float = 0.5, zoom: float = 1.0, box: str = "") -> Change:
    """Recorte por proporción (el marco más grande que cabe, ÷ `zoom`, centrado donde se diga) o a mano con `box`
    («x0, y0, x1, y1» de 0 a 1 sobre la foto ya girada), que con una proporción se ajusta a ella."""
    _one(ratio, RATIOS, "Proporción")
    _one(orientation, ("auto", "horizontal", "vertical"), "Orientación")
    for k, v, lo, hi in (("center_x", center_x, 0, 1), ("center_y", center_y, 0, 1), ("zoom", zoom, 1, 10)):
        _value(k, v, (k, lo, hi, 0.0001, 0))
    if box.strip():
        try:
            r = [float(v) for v in box.replace(";", ",").split(",")]
        except ValueError:
            r = []
        if len(r) != 4 or not all(math.isfinite(v) and 0 <= v <= 1 for v in r):
            raise ToolError("box: cuatro números de 0 a 1 separados por comas (izquierda, arriba, derecha, abajo).")
        if r[2] - r[0] < MIN_CROP or r[3] - r[1] < MIN_CROP:
            raise ToolError(f"box: la derecha y el abajo tienen que pasar en {MIN_CROP:g} o más a la izquierda y el "
                            "arriba.")
        r = SE.fit_ratio(r, ratio, *SE.geo_size(*ctx.size(), s))
    elif ratio == "Libre":
        raise ToolError("Con la proporción Libre hace falta box (el recorte a mano).")
    else:
        r = _ratio_rect(ctx, s, ratio, None if orientation == "auto" else orientation == "vertical", center_x,
                        center_y, zoom)
    r = [round(float(v), 4) for v in r]
    new = dict(copy.deepcopy(s), crop=r, crop_ratio=ratio)
    ow, oh = out_size(ctx, new)
    return Change(new, f"Recorte {ratio}", {"crop": r, "crop_ratio": ratio, "output_width": ow, "output_height": oh})


def reset_crop(s: dict, ctx: Ctx) -> Change:
    return Change(dict(copy.deepcopy(s), crop=list(FULL), crop_ratio="Original"), "Quitar el recorte",
                  {"crop": list(FULL)})


GEO_MODES = {"straighten": "Enderezar", "horizon": "Enderezar", "level": "Nivel", "vertical": "Perspectiva automática",
             "full": "Perspectiva automática", "off": "Quitar perspectiva"}


def vertical_tilt(lin: np.ndarray) -> float:
    """El giro del botón «Enderezar»: solo si hay verticales claras a los dos lados (si no, 0)."""
    f = 1600 / max(lin.shape[:2])
    if f < 1:
        lin = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.maximum(lin, 0), 1 / 2.4) - 0.055)
    return E.detect_tilt((np.clip(cv2.cvtColor(srgb.astype(np.float32), cv2.COLOR_RGB2GRAY), 0, 1) * 255)
                         .astype(np.uint8))


def horizon_angle(lin: np.ndarray) -> float:
    """El giro que pone recto el horizonte, o 0 si no se ve o ya está recto."""
    h = horizon_tilt((np.clip(SE._srgb(E._luma(lin)), 0, 1) * 255).astype(np.uint8))
    return round(h, 2) if h is not None and 0.2 <= abs(h) <= 12 else 0.0


def auto_geometry(s: dict, ctx: Ctx, mode: str) -> Change:
    """Enderezar (con las verticales, o con el horizonte en «horizon») o corregir la perspectiva con las líneas de la
    foto. Sin una corrección clara no cambia nada y lo dice en `why`. «off» quita la perspectiva y deja el giro."""
    _one(mode, tuple(GEO_MODES), "Modo")
    new = copy.deepcopy(s)
    if mode == "off":
        got, why = {k: SE.DEFAULTS[k] for k in SE.GEO_KEYS}, "Geometría restablecida (el giro se queda)."
    elif mode in ("straighten", "horizon"):
        a = horizon_angle(ctx.lin()) if mode == "horizon" else vertical_tilt(ctx.lin())
        got = {"angle": a} if a else {}
        why = f"Girada {a:+.2f}°." if a else "No hay " + (
            "un horizonte claro" if mode == "horizon" else "verticales claras") + ": la foto se queda como está."
    else:
        photo_focal(new, ctx)
        got, why = SE.geo_auto(ctx.lin(), new, mode)
    if not got:
        return Change(copy.deepcopy(s), GEO_MODES[mode], {"set": {}, "why": why or "No hay una corrección clara."})
    return Change(dict(new, **got), GEO_MODES[mode], {"set": got, "why": why})


# ------------------------------------------------------------------ cambiar: blanco y negro, presets y LUT
BW_STYLES = tuple(E.BW_STYLES)


def set_bw(s: dict, ctx: Ctx, on: bool = True, style: str = "") -> Change:
    if not isinstance(on, bool):
        raise ToolError("on: se esperaba sí o no.")
    new = copy.deepcopy(s)
    if style:
        new["bw_style"] = _one(style, BW_STYLES, "Estilo de B/N")
    new["bw"] = on
    if on:
        new["splash"] = False                                   # B/N entero: fuera el color selectivo
    return Change(new, f"Blanco y negro: {new.get('bw_style') or 'Editorial'}" if on else "Volver a color",
                  {"bw": on, "bw_style": new.get("bw_style") or "Editorial"})


def presets(cfg_dir: str) -> "OrderedDict[str, dict]":
    """{nombre: ajustes}, con los nombres del desplegable de Studio: los tuyos tal cual y los incluidos con su grupo
    delante («LightCraft · …», «Noche · …», «Noche · Color · …»)."""
    import night_looks as NL
    out = OrderedDict(SE.list_presets(cfg_dir))
    out.update(("LightCraft · " + n, v) for n, v in SE.LIGHTCRAFT_PRESETS.items())
    out.update(("Noche · " + n, v) for n, v in NL.PRESETS.items())
    out.update(("Noche · Color · " + n, NL.color_look(n)) for n in NL.COLORS)
    return out


def luts(cfg_dir: str) -> "OrderedDict[str, str]":
    """{nombre: ruta} de los LUT, con los nombres del desplegable de Studio."""
    L, out = SE.L, OrderedDict()
    root = os.path.join(cfg_dir, "luts")
    if os.path.isdir(root):
        for kind in sorted(os.listdir(root)):
            for label, path in L.available(cfg_dir, kind) if kind != L.COMMON else []:
                if not label.startswith("Común: "):
                    out[f"{kind}: {label}"] = path
    for label, path in L.available(cfg_dir, L.COMMON):
        out[label] = path
    return out


def find_name(name: str, valid, what: str) -> str:
    """El nombre tal cual o, si solo hay uno así, sin su grupo («Moody» → «LightCraft · Moody»)."""
    name = str(name or "").strip()
    if name in valid:
        return name
    low = name.casefold()
    hit = [n for n in valid if low and low in (n.casefold(), n.split(" · ")[-1].casefold())]
    if len(hit) == 1:
        return hit[0]
    if hit:
        raise ToolError(f"{what}: hay varios «{name}»: {_list(hit)}.")
    near = [n for n in valid if low and low in n.casefold()]
    raise ToolError(f"{what}: no hay ninguno «{name}». " + (f"Parecidos: {_list(near)}." if near else
                                                           f"Hay {len(valid)}; mira la lista."))


def apply_preset(s: dict, ctx: Ctx, name: str, cfg_dir: str) -> Change:
    """El preset encima de los ajustes, como al elegirlo en Studio (sus máscaras se añaden)."""
    ps = presets(cfg_dir)
    name = find_name(name, ps, "Preset")
    return Change(settle(SE.merge_preset(copy.deepcopy(s), ps[name]), ctx), f"Preset {name}", {"preset": name})


def set_lut(s: dict, ctx: Ctx, cfg_dir: str, name: str = "", strength: float | None = None) -> Change:
    """Un LUT por su nombre y su intensidad. Sin nombre cambia solo la intensidad; «none» lo quita."""
    new, info = copy.deepcopy(s), {}
    if strength is not None:
        new["lut_strength"] = info["strength"] = _value("strength", strength, SLIDERS["lut_strength"])
    if name.strip().casefold() == "none":
        new["lut"] = info["lut"] = ""
    elif name.strip():
        ls = luts(cfg_dir)
        info["lut"] = find_name(name, ls, "LUT")
        new["lut"] = ls[info["lut"]]
    elif strength is None:
        raise ToolError("Falta name (un LUT, o none para quitarlo) o strength.")
    elif not s.get("lut"):
        raise ToolError("La foto no tiene ningún LUT: di también cuál (name).")
    return Change(new, "Quitar el LUT" if info.get("lut") == "" else f"LUT {info.get('lut') or 'más o menos fuerte'}",
                  info)


# ------------------------------------------------------------------ cambiar: máscaras
MASK_KINDS = {"subject": "person", "background": "background", "sky": "sky", "face": "face", "skin": "skin",
              "hair": "hair", "clothes": "clothes"}
MASK_ADJ = {k: (label, lo, hi, st, neu) for k, label, lo, hi, st, neu in M.ADJ}
MASK_MIN = 0.5             # % de la foto: por debajo, no se ha encontrado


def _mask_ready(kind: str) -> None:
    """Las máscaras de personas usan un modelo local. Si no está, no se descarga desde aquí."""
    if kind == "sky":
        return
    p = os.path.join(M._CFG["model_dir"] or "", M.SEG_FILE)
    if not M._CFG["model_dir"] or not os.path.exists(p):
        raise ToolError("El modelo que separa a las personas no está en este equipo: se descarga al usar por primera "
                        "vez una máscara de persona en Studio. De momento vale «sky» (cielo).")


def _mask_at(s: dict, index) -> dict:
    ms = s.get("masks") or []
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(ms):
        have = _list(f"{i} ({m.get('name', '')})" for i, m in enumerate(ms))
        raise ToolError(f"No hay máscara {index}. " + (f"Hay: {have}." if ms else "La foto no tiene ninguna."))
    return ms[index]


def add_mask(s: dict, ctx: Ctx, target: str, amount: float = 100, invert: bool = False, **adjust) -> Change:
    """Una máscara de sujeto, fondo, cielo… con sus ajustes. Si no se encuentra en la foto, no la crea."""
    kind = MASK_KINDS[_one(target, tuple(MASK_KINDS), "Qué")]
    amount = _value("amount", amount, ("Cantidad", 0, 100, 1, 100))
    got = _wanted(adjust, MASK_ADJ)
    _mask_ready(kind)
    m = M.new_mask(kind)
    m["adj"].update(got)
    base = ctx.render(dict(s, masks=[]), flat=True)
    area = float(M.build_one(m, base, ctx.path + "#mide").mean() * 100)
    if area < MASK_MIN:
        raise ToolError(f"No se encuentra «{m['name']}» en la foto: la máscara no cogería nada.")
    m["amount"], m["invert"] = amount, bool(invert)
    new = copy.deepcopy(s)
    new["masks"] = list(new.get("masks") or []) + [m]
    i = len(new["masks"]) - 1
    return Change(new, f"Máscara {m['name']}: {_names(got, MASK_ADJ)}",
                  {"mask": mask_info(i, m), "area": _r(100 - area if invert else area)})


def set_mask(s: dict, ctx: Ctx, index: int, amount: float | None = None, on: bool | None = None,
             invert: bool | None = None, relative: bool = False, **adjust) -> Change:
    _mask_at(s, index)
    new = copy.deepcopy(s)
    m = new["masks"][index]
    adjust = {k: v for k, v in adjust.items() if v is not None}
    if not adjust and amount is None and on is None and invert is None:
        raise ToolError(f"Falta qué cambiar: amount, on, invert, {_list(MASK_ADJ)}.")
    got = _wanted(adjust, MASK_ADJ, relative, m.get("adj")) if adjust else {}
    if amount is not None:
        m["amount"] = _value("amount", amount, ("Cantidad", 0, 100, 1, 100))
    if on is not None:
        m["enabled"] = bool(on)
    if invert is not None:
        m["invert"] = bool(invert)
    m.setdefault("adj", {}).update(got)
    return Change(new, f"Máscara {m.get('name', '')}" + (f": {_names(got, MASK_ADJ)}" if got else ""),
                  {"mask": mask_info(index, m)})


def remove_mask(s: dict, ctx: Ctx, index: int) -> Change:
    name = _mask_at(s, index).get("name", "")
    d = dict(SE.DEFAULTS, **s)
    for on, key, what in ((d["splash"] and d["splash_mode"] != "color", "splash_mask", "el color selectivo"),
                          (d["bokeh"] or d["speed"], "blur_mask", "el desenfoque") if d["blur_subject"] == "mask"
                          else (False, "blur_mask", ""), (d["grain"], "grain_mask", "el grano")):
        if on and d[key] == index:
            raise ToolError(f"La máscara {index} ({name}) la usa {what} de esta foto: quítalo antes en Studio.")
    new = copy.deepcopy(s)
    del new["masks"][index]
    for k in ("splash_mask", "blur_mask", "grain_mask"):        # las que apuntan a una máscara por su número
        v = new.get(k)
        if isinstance(v, int) and v > index:
            new[k] = v - 1
    return Change(new, f"Quitar la máscara {name}", {"removed": name, "masks": len(new["masks"])})


def reset(s: dict) -> dict:
    """Los ajustes neutros con la valoración de la foto (que no es un ajuste)."""
    return SE.new_settings(cam_look=s.get("cam_look"), ws=s.get("ws") or SE.CS.DEFAULT,
                           **{k: s[k] for k in (*MARKS, "_events_override") if k in s})


# ------------------------------------------------------------------ comprobar: qué ha empeorado
def _white_edge(s: dict, ctx: Ctx) -> float:
    """% de la foto entregada que queda fuera de la imagen (blanco) por la geometría."""
    if not SE.geo_active(s):
        return 0.0
    w, h = ctx.size()
    f = 512 / max(w, h)
    y = SE.geometry_stage(np.zeros((max(2, int(h * f)), max(2, int(w * f)), 3), np.float32), s)
    y = SE._cut(y, SE.fit_ratio(s.get("crop") or FULL, s.get("crop_ratio"), y.shape[1], y.shape[0]))
    return float((y[..., 0] > 0.5).mean() * 100)


def _facts(s: dict, ctx: Ctx, skin_at: list | None = None) -> tuple[dict, list]:
    img = ctx.render(s, flat=True)
    faces = E.faces_raw_shared(img) if skin_at is None else skin_at
    skins = []
    from portrait import skin_color as SK
    for f in faces[:6]:
        raw = _cheeks(img, np.asarray(f[4:14], np.float32).reshape(5, 2))
        if raw is not None:
            skins.append(SK.describe(raw, {}))
    return {"tone": tone_stats(img), "color": {**cast(ctx, s), **color_stats(img)}, "noise": ctx.noise(s, flat=True),
            "sharpness": E.sharpness(E._luma(img)) * 100, "skins": skins}, faces


def compare(before: dict, after: dict, ctx: Ctx) -> dict:
    """Qué ha empeorado de unos ajustes a otros: `issues` = [{rule, severity error|warn|info, text, before, after}],
    lo más grave primero. Las dos versiones se miran sin giro ni recorte, punto por punto; el encuadre, aparte."""
    b, faces = _facts(before, ctx)
    a, _ = _facts(after, ctx, faces)
    issues = []

    def add(rule, sev, text, x, y):
        issues.append({"rule": rule, "severity": sev, "text": text, "before": _r(x, 2), "after": _r(y, 2)})
    tb, ta, bw = b["tone"], a["tone"], bool(after.get("bw"))
    for key, rule, what, warn, err in (("clipped_highlights", "highlights", "luces quemadas, sin detalle", 0.5, 4),
                                       ("clipped_shadows", "shadows", "sombras empastadas, sin detalle", 1, 8)):
        d = ta[key] - tb[key]
        if d > warn:
            add(rule, "error" if d > err else "warn", f"Hay más {what}: del {tb[key]:g} % al {ta[key]:g} % de la "
                "foto.", tb[key], ta[key])
    ch = max(ta["clipped_channels"][c] - tb["clipped_channels"][c] for c in "rgb")
    if ch > 3 and ch > 2 * (ta["clipped_highlights"] - tb["clipped_highlights"]) and not bw:
        x, y = (max(t["clipped_channels"].values()) for t in (tb, ta))
        add("channel", "warn", f"Un color se satura y pierde detalle en el {y:g} % de la foto (antes, {x:g} %).", x, y)
    if ta["median"] > 80 and ta["median"] > tb["median"] + 5:
        add("too_bright", "warn", f"La foto queda muy clara: tono medio {ta['median']:g} de 100.", tb["median"], ta["median"])
    if ta["median"] < 18 and ta["median"] < tb["median"] - 5:
        add("too_dark", "warn", f"La foto queda muy oscura: tono medio {ta['median']:g} de 100.", tb["median"], ta["median"])
    rb, ra = tb["p95"] - tb["p5"], ta["p95"] - ta["p5"]
    if ra < 0.7 * rb:
        add("flat", "info", "La foto queda más plana: hay menos distancia entre las sombras y las luces.", rb, ra)
    cb, ca = b["color"], a["color"]
    if not bw:
        if ca["strength"] > max(6.0, cb["strength"] + 3):
            add("cast", "warn", f"Aparece una dominante {CAST_NAMES.get(ca['cast'], '')}.", cb["strength"], ca["strength"])
        if ca["chroma_p95"] > max(45.0, cb["chroma_p95"] * 1.5):
            add("oversaturated", "warn", "Los colores más vivos quedan demasiado saturados.", cb["chroma_p95"], ca["chroma_p95"])
        for i, (x, y) in enumerate(zip(b["skins"], a["skins"])):
            who = "de la cara" if len(b["skins"]) == 1 else f"de la cara {i + 1}"
            if y["state"] != "ok" and x["state"] != y["state"]:
                add("skin", "error", f"La piel {who} se va hacia el {'magenta' if y['state'] == 'magenta' else 'verde'}.",
                    x["hue"], y["hue"])
            elif x["chroma"] >= 6 and y["chroma"] < 0.5 * x["chroma"]:
                add("skin", "warn", f"La piel {who} pierde el color.", x["chroma"], y["chroma"])
    for i, (x, y) in enumerate(zip(b["skins"], a["skins"])):
        lx, ly = x["lab"][0], y["lab"][0]
        who = "La cara" if len(b["skins"]) == 1 else f"La cara {i + 1}"
        if ly > 80 and ly > lx + 5:                             # la curva frena la piel sobre L 83
            add("face_light", "error", f"{who} queda quemada.", lx, ly)
        elif ly < 35 and ly < lx - 3:
            add("face_light", "warn", f"{who} queda oscura.", lx, ly)
    if a["noise"] > 1.5 and a["noise"] > 1.4 * b["noise"]:
        add("noise", "warn" if a["noise"] > 3 else "info", "Se nota más el ruido.", b["noise"], a["noise"])
    if a["sharpness"] < 0.75 * b["sharpness"]:
        add("soft", "info", "La foto queda más blanda.", b["sharpness"], a["sharpness"])
    frame_b, frame_a = out_size(ctx, before), out_size(ctx, after)
    moved = any(before.get(k, SE.DEFAULTS.get(k)) != after.get(k, SE.DEFAULTS.get(k)) for k in GEOMETRY)
    if moved:
        x, y = tilt(ctx.render(before)), tilt(ctx.render(after))
        if y["found"] != "none" and abs(y["degrees"]) > abs(x["degrees"]) + 0.3:
            add("tilt", "warn", f"La foto queda más torcida ({abs(y['degrees']):g}°).", x["degrees"], y["degrees"])
        import perspective as PSP
        r = PSP.proportion_report(*ctx.size(), SE.geo_params(after))
        if r.get("warning"):
            add("stretch", "info", r["warning"], 1, r["stretch"])
    edge = _white_edge(after, ctx)
    if edge > 0.1:
        add("white_edge", "error", f"Se ve un borde blanco en el {edge:.1f} % de la foto: la geometría la ha sacado del "
            "marco.", _white_edge(before, ctx), edge)
    mb, ma = (w * h / 1e6 for w, h in (frame_b, frame_a))
    if ma < 0.5 * mb:
        add("crop", "info", f"El recorte deja {ma:.1f} de {mb:.1f} megapíxeles.", mb, ma)
    if max(frame_a) < 2000 <= max(frame_b):
        add("small", "warn", f"Quedan {frame_a[0]} × {frame_a[1]} píxeles: poco para imprimir.", max(frame_b), max(frame_a))
    order = {"error": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: order[i["severity"]])

    def brief(x, size):
        return {"median": x["tone"]["median"], "clipped_highlights": x["tone"]["clipped_highlights"],
                "clipped_shadows": x["tone"]["clipped_shadows"], "cast": x["color"]["cast"],
                "cast_strength": x["color"]["strength"], "chroma": x["color"]["chroma"], "noise": _r(x["noise"], 2),
                "sharpness": _r(x["sharpness"], 2), "skin_hue": [k["hue"] for k in x["skins"]], "output_width": size[0],
                "output_height": size[1]}
    return {"worse": any(i["severity"] != "info" for i in issues), "issues": issues,
            "before": brief(b, frame_b), "after": brief(a, frame_a)}


# ------------------------------------------------------------------ varias fotos
GROUPS = ("light", "exposure", "color", "detail", "effects", "profile", "splash", "masks", "lens", "geometry")
GROUPS_DEFAULT = "light, color, detail, effects, profile"          # lo que «Propagar» marca de fábrica
MATCH_EV, MATCH_WB = 2.0, 40.0                                       # lo más que se cambia para igualar una foto


def copy_groups(s: dict, ctx: Ctx, source: dict, groups: str = GROUPS_DEFAULT) -> Change:
    """Los grupos de ajustes de otra foto (los de «Propagar la edición»), sin tocar lo demás ni la valoración."""
    import propagate as PG
    got = [g.strip() for g in str(groups).replace(";", ",").split(",") if g.strip()]
    if not got:
        raise ToolError(f"Falta qué copiar: {_list(GROUPS)}.")
    for g in got:
        _one(g, GROUPS, "Grupo")
    new = dict(copy.deepcopy(s), **PG.studio_patch(dict(SE.DEFAULTS, **source), got))
    names = [n.split(":")[0] for g, n, _k, _d in PG.STUDIO_GROUPS if g in got]
    return Change(settle(new, ctx), "Copiar de otra foto: " + ", ".join(names), {"groups": got})


def look_of(s: dict, ctx: Ctx) -> dict:
    """Lo que hay que igualar entre fotos: la luz (de las caras si las hay) y el color de los grises o de la piel."""
    img = ctx.quick(s)
    skins = [f for f in faces_of(img) if f.get("lightness") is not None]
    lab = cv2.cvtColor(np.ascontiguousarray(img, np.float32), cv2.COLOR_RGB2Lab)
    return {"median": float(np.median(lab[..., 0])), "face": float(np.median([f["lightness"] for f in skins])) if skins
            else None, "neutral": neutral_of(balanced(ctx, s))[0]}


def match(s: dict, ctx: Ctx, ref: dict, light: bool = True, color: bool = True) -> Change:
    """Exposición, Temperatura y Matiz que dejan esta foto parecida a la de referencia (`ref` = su `look_of`).
    Solo mueve esos tres deslizadores, y como mucho `MATCH_EV` pasos y `MATCH_WB` puntos."""
    from portrait import skin_color as SK
    if not light and not color:
        raise ToolError("Di qué igualar: light (la luz), color o los dos.")
    new, limited = copy.deepcopy(s), []
    first = look_of(s, ctx)
    if color:
        dt, dg = SK.solve_wb(first["neutral"], ref["neutral"])
        for k, d in (("temp", dt), ("tint", dg)):
            lim = float(np.clip(d, -MATCH_WB, MATCH_WB))
            limited += [k] if abs(d) > MATCH_WB else []
            new[k] = float(round(np.clip(float(s.get(k, 0)) + lim, SLIDERS[k][1], SLIDERS[k][2])))
    if light:
        by = "face" if first["face"] is not None and ref["face"] is not None else "median"
        e0 = float(s.get("exposure", 0))
        lo, hi = max(SLIDERS["exposure"][1], e0 - MATCH_EV), min(SLIDERS["exposure"][2], e0 + MATCH_EV)
        img = lambda e: ctx.quick(dict(new, exposure=e))  # noqa: E731
        mask = None

        def lum(e):
            y = img(e)
            if by == "median":
                return float(np.median(cv2.cvtColor(np.ascontiguousarray(y, np.float32), cv2.COLOR_RGB2Lab)[..., 0]))
            v = [SK.lab_of(c)[0] for c in (_cheeks(y, np.asarray(f[4:14], np.float32).reshape(5, 2)) for f in mask)
                 if c is not None]
            return float(np.median(v)) if v else 0.0
        if by == "face":
            mask = E.faces_raw_shared(img(e0))
        goal, (a, b) = ref[by], (lo, hi)                       # más exposición = más luz: se busca por mitades
        for _ in range(7):
            mid = (a + b) / 2
            a, b = (mid, b) if lum(mid) < goal else (a, mid)
        new["exposure"] = round(round((a + b) / 2 * 20) / 20, 2)
        if new["exposure"] in (round(lo, 2), round(hi, 2)) and abs(lum(new["exposure"]) - goal) > 2:
            limited.append("exposure")
    last = look_of(new, ctx)

    def far(x):
        n = np.abs(np.log2(x["neutral"] / ref["neutral"]))[[0, 2]].max()
        k = "face" if x["face"] is not None and ref["face"] is not None else "median"
        return {"light": _r(x[k] - ref[k]), "color": _r(n * 100, 0)}
    got = {k: new[k] for k in ("exposure", "temp", "tint") if new.get(k) != s.get(k)}
    return Change(new, "Igualar a otra foto", {"set": got, "before": far(first), "after": far(last), "limited": limited})


# ------------------------------------------------------------------ las fotos abiertas
class Host:
    """Una carpeta de fotos sin ventana, con sus ajustes en memoria: para trabajar en segundo plano sobre una copia y
    enseñarla antes de guardar nada (D-251). `save()` escribe los ajustes de las fotos cambiadas donde siempre los
    guarda Studio. La ventana tiene el suyo (`studio_actions.ViewHost`), con lo mismo que usa `Tools`."""
    MAX_STEPS = 100
    KEEP_CTX = 4           # fotos reveladas que se guardan en memoria

    def __init__(self, folder: str, cfg_dir: str, active: str = "", lookup=None):
        self.folder, self.cfg_dir = folder, cfg_dir
        self.lookup = lookup or (lambda path: None)             # el análisis de Events, si lo hay
        self._ctx: OrderedDict = OrderedDict()
        self._items = [_Photo(p.path, n, SE.load(folder, p.path, n)) for p in E.list_photos(folder)
                       for n in (0, *SE.list_copies(folder, p.path))]
        self._active = next((i for i in self._items if photo_id(i) == active), self._items[0] if self._items else None)
        self._edited: set = set()

    # lo que usa Tools (igual en ViewHost)
    def items(self) -> list:
        return self._items

    def active(self):
        return self._active

    def ctx(self, it) -> Ctx:
        c = self._ctx.pop(it.path, None) or Ctx(it.path)
        self._ctx[it.path] = c
        while len(self._ctx) > self.KEEP_CTX:
            self._ctx.popitem(last=False)
        return c

    def settings(self, it) -> dict:
        """Los ajustes de la foto; si no se había abierto nunca, los de partida (sin apuntar ningún paso)."""
        if it.settings is None:
            it.settings = initial(self.ctx(it), self.lookup(it.path))
        return it.settings

    def write(self, changes: list, label: str) -> None:
        """Un paso con nombre: `changes` = [(foto, ajustes nuevos)]."""
        for it, new in changes:
            it.history = (it.history + [copy.deepcopy(self.settings(it))])[-self.MAX_STEPS:]
            it.labels = (it.labels + [label])[-self.MAX_STEPS:]
            it.settings = new
            self._edited.add(photo_id(it))

    # lo propio de trabajar sin ventana
    def open(self, pid: str) -> None:
        self._active = find_photo(self, pid)

    def undo(self, pid: str = "") -> bool:
        it = find_photo(self, pid) if pid else self._active
        if it is None or not it.history:
            return False
        it.settings = it.history.pop()
        it.labels.pop()
        return True

    def token(self) -> str:
        """El estado de todas las fotos, para el punto de control de quien llama."""
        return json.dumps({photo_id(i): i.settings for i in self._items if photo_id(i) in self._edited}, sort_keys=True,
                          default=str)

    def rollback(self, token: str) -> bool:
        was = json.loads(token)
        back = []
        for it in self._items:
            pid = photo_id(it)
            if pid in self._edited:
                old = was.get(pid) or (it.history[0] if it.history else it.settings)
                if old != it.settings:
                    back.append((it, copy.deepcopy(old)))
        if back:
            self.write(back, "Deshacer")
        return True

    def save(self) -> list[str]:
        """Guarda los ajustes de las fotos cambiadas (nunca toca las fotos). Devuelve cuáles."""
        done = [i for i in self._items if photo_id(i) in self._edited]
        for it in done:
            SE.save(self.folder, it.path, it.settings, it.copy)
        return [photo_id(i) for i in done]


class _Photo:
    def __init__(self, path: str, n: int = 0, settings: dict | None = None):
        self.path, self.copy, self.settings = path, n, settings
        self.history: list = []
        self.labels: list = []


def photo_id(it) -> str:
    """El id de una foto en las llamadas: el nombre de su archivo («DSC01.ARW»; una copia virtual, «DSC01.ARW#1»)."""
    return os.path.basename(it.path) + (f"#{it.copy}" if getattr(it, "copy", 0) else "")


def find_photo(host, pid: str):
    """La foto de ese id; vacío = la que está abierta."""
    if not str(pid or "").strip():
        it = host.active()
        if it is None:
            raise ToolError("No hay ninguna foto abierta en Studio: abre una carpeta.")
        return it
    pid = str(pid).strip()
    for it in host.items():
        if photo_id(it) == pid:
            return it
    raise ToolError(f"No hay ninguna foto «{pid}». Hay: {_list(photo_id(i) for i in host.items()) or 'ninguna'}.")


def find_photos(host, text: str) -> list:
    """«a.ARW; b.ARW» → fotos, sin repetir. «all» = todas."""
    if str(text or "").strip().casefold() == "all":
        return list(host.items())
    ids = {photo_id(i) for i in host.items()}
    parts = []
    for p in str(text or "").replace("\n", ";").split(";"):
        p = p.strip()
        parts += [p] if p in ids else [q.strip() for q in p.split(",")]    # un nombre puede llevar comas
    out = [find_photo(host, p) for p in dict.fromkeys(parts) if p]
    if not out:
        raise ToolError("Faltan las fotos: sus nombres separados por «;», o «all» para todas.")
    return out


# ------------------------------------------------------------------ las llamadas
MAX_PHOTOS = 40            # por llamada: abrir cada RAW tarda en torno a un segundo


class Tools:
    """Las llamadas, sobre la ventana (`studio_actions.ViewHost`) o sin ella (`Host`). Cada cambio es un paso de
    deshacer con su nombre en cada foto que cambia; si algo no vale, no cambia ninguna."""

    def __init__(self, host):
        self.h = host

    def _change(self, photo: str, fn, *a, **kw) -> dict:
        it = find_photo(self.h, photo)
        s = self.h.settings(it)
        ch = fn(s, self.h.ctx(it), *a, **kw)
        changed = ch.settings != s
        if changed:
            self.h.write([(it, ch.settings)], ch.label)
        return {"photo": photo_id(it), "changed": changed, "step": ch.label if changed else "", **ch.info}

    # ---- leer
    def photos(self) -> dict:
        now = self.h.active()
        return {"photos": [{"id": photo_id(i), "open": i is now, "edited": bool(i.history) or
                            os.path.exists(SE.settings_file(self.h.folder, i.path, i.copy)),
                            "rating": int((i.settings or {}).get("rating", 0) or 0),
                            "flag": int((i.settings or {}).get("flag", 0) or 0)} for i in self.h.items()]}

    def read(self, photo: str = "") -> dict:
        it = find_photo(self.h, photo)
        return {"photo": photo_id(it), "settings": read(self.h.settings(it), self.h.ctx(it), luts(self.h.cfg_dir))}

    def measure(self, photo: str = "") -> dict:
        it = find_photo(self.h, photo)
        return {"photo": photo_id(it), "measures": measure(self.h.settings(it), self.h.ctx(it))}

    def check(self, photo: str = "", steps: int = 0) -> dict:
        it = find_photo(self.h, photo)
        s = self.h.settings(it)
        if isinstance(steps, bool) or not isinstance(steps, int) or steps < 0:
            raise ToolError("steps: un número entero, 0 o más.")
        if steps > len(it.history):
            raise ToolError(f"steps: esta foto solo tiene {len(it.history)} pasos hacia atrás (0 = la foto sin revelar).")
        before = it.history[-steps] if steps else SE.new_settings(ws=s.get("ws", SE.DEFAULTS["ws"]))
        return {"photo": photo_id(it), "against": f"hace {steps} pasos" if steps else "sin revelar",
                **compare(dict(SE.DEFAULTS, **before), dict(SE.DEFAULTS, **s), self.h.ctx(it))}

    def presets(self, search: str = "") -> dict:
        return {"presets": _search(presets(self.h.cfg_dir), search)}

    def luts(self, search: str = "") -> dict:
        return {"luts": _search(luts(self.h.cfg_dir), search)}

    # ---- cambiar una foto
    def _sliders(self, title: str, keys: tuple):
        def fn(photo: str = "", relative: bool = False, **params):
            return self._change(photo, set_sliders, title, keys, relative, **params)
        return fn

    def hsl(self, band: str, photo: str = "", relative: bool = False, **kw) -> dict:
        return self._change(photo, set_hsl, band, relative, **kw)

    def curve(self, points: str = "", channel: str = "all", photo: str = "") -> dict:
        return self._change(photo, set_curve, points, channel)

    def crop(self, photo: str = "", **kw) -> dict:
        return self._change(photo, set_crop, **kw)

    def uncrop(self, photo: str = "") -> dict:
        return self._change(photo, reset_crop)

    def auto_geometry(self, mode: str, photo: str = "") -> dict:
        return self._change(photo, auto_geometry, mode)

    def bw(self, on: bool = True, style: str = "", photo: str = "") -> dict:
        return self._change(photo, set_bw, on, style)

    def preset(self, name: str, photo: str = "") -> dict:
        return self._change(photo, apply_preset, name, self.h.cfg_dir)

    def lut(self, name: str = "", strength: float | None = None, photo: str = "") -> dict:
        return self._change(photo, set_lut, self.h.cfg_dir, name, strength)

    def add_mask(self, target: str, photo: str = "", **kw) -> dict:
        return self._change(photo, add_mask, target, **kw)

    def set_mask(self, index: int, photo: str = "", **kw) -> dict:
        return self._change(photo, set_mask, index, **kw)

    def remove_mask(self, index: int, photo: str = "") -> dict:
        return self._change(photo, remove_mask, index)

    # ---- varias fotos
    def _many(self, source: str, photos: str, label: str, fn) -> dict:
        src = find_photo(self.h, source)
        todo = [i for i in find_photos(self.h, photos) if i is not src]
        if not todo:
            raise ToolError("Hace falta al menos una foto distinta de la de partida.")
        if len(todo) > MAX_PHOTOS:
            raise ToolError(f"Son {len(todo)} fotos; como mucho {MAX_PHOTOS} por llamada.")
        changes, rows = [], []
        for it in todo:                                         # primero todo calculado; luego, todo de una vez
            s = self.h.settings(it)
            ch = fn(s, self.h.ctx(it))
            if ch.settings != s:
                changes.append((it, ch.settings))
            rows.append({"photo": photo_id(it), "changed": ch.settings != s, **ch.info})
        if changes:
            self.h.write(changes, label.format(photo_id(src)))
        return {"source": photo_id(src), "changed": len(changes), "photos": rows}

    def apply_to(self, photos: str, source: str = "", groups: str = GROUPS_DEFAULT) -> dict:
        src = self.h.settings(find_photo(self.h, source))
        return self._many(source, photos, "Ajustes de {}", lambda s, c: copy_groups(s, c, src, groups))

    def match(self, photos: str, source: str = "", light: bool = True, color: bool = True) -> dict:
        it = find_photo(self.h, source)
        ref = look_of(self.h.settings(it), self.h.ctx(it))
        return self._many(source, photos, "Igualar a {}", lambda s, c: match(s, c, ref, light, color))


def _search(names, text: str) -> list[str]:
    low = str(text or "").strip().casefold()
    return [n for n in names if low in n.casefold()]


def handlers(host) -> dict:
    """id de acción → función con los parámetros de su esquema (`actions/studio.py`, `DEVELOP`)."""
    t = Tools(host)
    return {
        "studio.photos.list": t.photos, "studio.photo.read": t.read, "studio.photo.measure": t.measure,
        "studio.photo.check": t.check, "studio.presets.list": t.presets, "studio.luts.list": t.luts,
        "studio.light.set": t._sliders("Luz", LIGHT), "studio.color.set": t._sliders("Color", COLOR),
        "studio.presence.set": t._sliders("Presencia", PRESENCE), "studio.curve.tone": t._sliders("Curva tonal", TONE_CURVE),
        "studio.curve.set": t.curve, "studio.color.hsl": t.hsl, "studio.color.grade": t._sliders("Gradación", GRADE),
        "studio.color.calibrate": t._sliders("Calibración", CALIBRATION),
        "studio.detail.set": t._sliders("Detalle", DETAIL), "studio.effects.set": t._sliders("Efectos", EFFECTS),
        "studio.crop.set": t.crop, "studio.crop.reset": t.uncrop,
        "studio.geometry.set": t._sliders("Geometría", GEOMETRY), "studio.geometry.auto": t.auto_geometry,
        "studio.bw.set": t.bw, "studio.preset.apply": t.preset, "studio.lut.set": t.lut,
        "studio.mask.add": t.add_mask, "studio.mask.set": t.set_mask, "studio.mask.remove": t.remove_mask,
        "studio.photos.apply": t.apply_to, "studio.photos.match": t.match,
    }

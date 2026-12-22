"""Definición de pincel (`BrushDef`, JSON con `schema` 1) y su traducción a los parámetros del trazo.

Un pincel es un dict; aquí se valida (`clean`), se resuelve un preset (`based_on` + `over`, como los estilos de
párrafo de Flow) y se pasa a los parámetros planos que usan `draw.dabs` y `draw.paint` (`params_of`).

Campos (todos opcionales salvo `id` y `name`; lo que falta toma `DEFAULTS`):

- `engine`: "dab" (raster). El motor «cinta» (los pinceles vectoriales de Vector) sigue en `vector_brush`.
- `tip`: `{"kind": "round"|"image"|"builtin", "src", "name", "hardness", "ratio", "angle"}`. `image` = PNG en gris
  (blanco = tinta) junto al pincel; `builtin` = punta generada (`draw.tips.BUILTIN_TIPS`).
- `grain`: `{"name"|"src", "scale", "depth", "space": "canvas"}` o None. Textura del papel: el grano baja el alfa de
  cada toque donde el papel es «hondo» (`draw.grain`).
- `size` (diámetro en px), `opacity` (tope del trazo), `flow` (tinta por toque), `spacing` (fracción del diámetro),
  `scatter` (dispersión en diámetros), `count` (toques por paso), `jitter` {size, angle, flow, ratio} (0..1 de
  variación aleatoria), `stab` (estabilizador), `blend` ("normal" o "erase").
- `dynamics`: lista de `{"in", "out", "curve", "min", "max"}`. Entradas `INPUTS` (presión, velocidad, inclinación,
  dirección de la inclinación, dirección del trazo, giro del lápiz, aleatorio, desvanecer a lo largo del trazo);
  salidas `OUTPUTS`. `curve` = puntos [[x, y]…] de 0..1 a 0..1 (por defecto la recta); el valor final es
  `min + (max − min) · curva(entrada)`. Tamaño, flujo, redondez y dispersión **multiplican**; el ángulo **suma**
  grados (con `max` = 360 sigue la dirección).
- `mix`: `{"load", "pull"}` = pintura con color que se mezcla con lo de debajo (`draw.wet.MixStroke`): `load` =
  cuánta pintura nueva lleva cada toque (0 = difuminar), `pull` = cuánto arrastra el color que ya lleva el pincel.
- `water`: `{"edge", "bleed", "multiply"}` = acuarela (`draw.wet.WaterStroke`): borde más oscuro al secar, sangrado
  (en diámetros del pincel) y capas que se multiplican.
- Ficha: `category`, `tags`, `origin` (incluido/propio/importado), `pack`, `license`, `author`, `premium`, `schema`.

Claves desconocidas se conservan (`clean` no las quita), como en Academy.
"""
from __future__ import annotations

import copy
import math

SCHEMA = 1
ENGINES = ("dab",)
TIP_KINDS = ("round", "image", "builtin")
INPUTS = ("pressure", "speed", "tilt", "tilt_dir", "direction", "rotation", "random", "fade")
OUTPUTS = ("size", "flow", "angle", "ratio", "scatter")
BLENDS = ("normal", "erase")
ORIGINS = ("incluido", "propio", "importado")
INPUT_NAMES = {"pressure": "Presión", "speed": "Velocidad", "tilt": "Inclinación", "tilt_dir": "Dirección de la "
               "inclinación", "direction": "Dirección del trazo", "rotation": "Giro del lápiz",
               "random": "Aleatorio", "fade": "Desvanecer"}
OUTPUT_NAMES = {"size": "Tamaño", "flow": "Flujo", "angle": "Ángulo", "ratio": "Redondez", "scatter": "Dispersión"}

DEFAULTS = {
    "engine": "dab",
    "tip": {"kind": "round", "hardness": 0.8, "ratio": 1.0, "angle": 0.0},
    "grain": None,
    "size": 12.0, "opacity": 1.0, "flow": 1.0, "spacing": 0.12, "scatter": 0.0, "count": 1,
    "jitter": {"size": 0.0, "angle": 0.0, "flow": 0.0, "ratio": 0.0},
    "dynamics": [],
    "stab": 0, "blend": "normal", "fade_len": 400.0, "speed_max": 3000.0,
    "mix": None, "water": None,
}
MIX_KEYS = {"load": 1.0, "pull": 0.0}                       # mezcla de color (difuminar, óleo, gouache)
WATER_KEYS = {"edge": 0.6, "bleed": 0.0, "multiply": True}  # acuarela
LIMITS = {"size": (0.5, 2000.0), "opacity": (0.0, 1.0), "flow": (0.0, 1.0), "spacing": (0.02, 4.0),
          "scatter": (0.0, 10.0), "count": (1, 16), "stab": (0, 20), "fade_len": (1.0, 100000.0),
          "speed_max": (10.0, 100000.0)}


def _num(v, lo, hi, default):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if math.isnan(f):
        return default
    return min(hi, max(lo, f))


def _curve(c) -> list[list[float]] | None:
    """Puntos de 0..1, ordenados por x; None = la recta."""
    if not isinstance(c, (list, tuple)) or len(c) < 2:
        return None
    pts = []
    for p in c:
        if isinstance(p, (list, tuple)) and len(p) == 2:
            pts.append([_num(p[0], 0, 1, 0.0), _num(p[1], 0, 1, 0.0)])
    if len(pts) < 2:
        return None
    pts.sort(key=lambda p: p[0])
    return pts


def eval_curve(curve, x: float) -> float:
    if not curve:
        return min(1.0, max(0.0, x))
    if x <= curve[0][0]:
        return curve[0][1]
    for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
        if x <= x1:
            return y0 if x1 - x0 < 1e-9 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return curve[-1][1]


def clean(b: dict) -> tuple[dict, list[str]]:
    """Copia válida del pincel y avisos de lo que se corrigió o no se conoce (lo desconocido se conserva)."""
    out = copy.deepcopy(b) if isinstance(b, dict) else {}
    warn: list[str] = []
    out["schema"] = SCHEMA
    out["id"] = str(out.get("id") or "").strip()
    out["name"] = str(out.get("name") or out["id"] or "Pincel")
    if out.get("engine", "dab") not in ENGINES:
        warn.append(f"motor desconocido: {out.get('engine')}")
        out["engine"] = "dab"
    tip = out.get("tip")
    if tip is not None:
        tip = dict(tip) if isinstance(tip, dict) else {}
        if tip.get("kind", "round") not in TIP_KINDS:
            warn.append(f"punta desconocida: {tip.get('kind')}")
            tip["kind"] = "round"
        for k, lo, hi, d in (("hardness", 0, 1, 0.8), ("ratio", 0.02, 1, 1.0), ("angle", -360, 360, 0.0)):
            if k in tip:
                tip[k] = _num(tip[k], lo, hi, d)
        out["tip"] = tip
    g = out.get("grain")
    if g is not None and not isinstance(g, dict):
        out["grain"] = None
    elif isinstance(g, dict):
        g = dict(g)
        g["scale"] = _num(g.get("scale", 1.0), 0.05, 20.0, 1.0)
        g["depth"] = _num(g.get("depth", 0.5), 0.0, 1.0, 0.5)
        out["grain"] = g
    for k, (lo, hi) in LIMITS.items():
        if k in out:
            out[k] = _num(out[k], lo, hi, DEFAULTS[k])
    if "count" in out:
        out["count"] = int(out["count"])
    if "stab" in out:
        out["stab"] = int(out["stab"])
    if out.get("blend", "normal") not in BLENDS:
        warn.append(f"fusión desconocida: {out.get('blend')}")
        out["blend"] = "normal"
    if "jitter" in out:
        j = out["jitter"] if isinstance(out["jitter"], dict) else {}
        out["jitter"] = {k: _num(j.get(k, 0.0), 0, 1, 0.0) for k in ("size", "angle", "flow", "ratio")}
    dyn = []
    for d in out.get("dynamics") or []:
        if not isinstance(d, dict) or d.get("in") not in INPUTS or d.get("out") not in OUTPUTS:
            warn.append(f"dinámica no válida: {d}")
            continue
        e = dict(d)
        e["curve"] = _curve(d.get("curve"))
        hi_default = 360.0 if e["out"] == "angle" else 1.0
        e["min"] = _num(d.get("min", 0.0), -360, 360, 0.0)
        e["max"] = _num(d.get("max", hi_default), -360, 360, hi_default)
        dyn.append(e)
    out["dynamics"] = dyn
    for part, keys in (("mix", MIX_KEYS), ("water", WATER_KEYS)):
        v = out.get(part)
        if v is None:
            continue
        if not isinstance(v, dict):
            out[part] = None
            continue
        e = dict(v)
        for k, d in keys.items():
            if isinstance(d, bool):
                e[k] = bool(e.get(k, d))
            else:
                e[k] = _num(e.get(k, d), 0.0, 1.0 if k != "bleed" else 2.0, d)
        out[part] = e
    if out.get("origin") and out["origin"] not in ORIGINS:
        out["origin"] = "importado"
    return out, warn


def resolve(b: dict, lookup=None) -> dict:
    """Preset → definición completa: `based_on` (id de otro pincel, por `lookup(id)`) + `over` encima.
    Sin `lookup` o sin base, el propio pincel. Las cadenas se siguen hasta 8 niveles."""
    chain, cur, seen = [b], b, set()
    while lookup and cur.get("based_on") and len(chain) < 8 and cur["based_on"] not in seen:
        seen.add(cur["based_on"])
        base = lookup(cur["based_on"])
        if base is None:
            break
        chain.append(base)
        cur = base
    out: dict = {}
    for x in reversed(chain):
        _deep_update(out, {k: v for k, v in x.items() if k not in ("over", "based_on")})
        if isinstance(x.get("over"), dict):
            _deep_update(out, x["over"])
    out["id"], out["name"] = b.get("id", out.get("id")), b.get("name", out.get("name"))
    if b.get("based_on"):
        out["based_on"] = b["based_on"]
    return out


def _deep_update(a: dict, b: dict) -> None:
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            a[k] = dict(a[k])
            _deep_update(a[k], v)
        else:
            a[k] = copy.deepcopy(v)


def legacy_dynamics(b: dict) -> list[dict]:
    """Los pinceles de la fase 1 (`min_size`, `min_flow`) como dinámicas de presión."""
    out = []
    if "min_size" in b and float(b["min_size"]) < 1.0:
        out.append({"in": "pressure", "out": "size", "curve": None, "min": float(b["min_size"]), "max": 1.0})
    if "min_flow" in b and float(b["min_flow"]) < 1.0:
        out.append({"in": "pressure", "out": "flow", "curve": None, "min": float(b["min_flow"]), "max": 1.0})
    return out


def params_of(b: dict | None) -> dict:
    """Parámetros planos del trazo (lo que leen `DabPath` y `Stroke`). Admite también los dicts de la fase 1."""
    b = b or {}
    c, _ = clean(dict(b, id=b.get("id") or "x"))
    p = copy.deepcopy(DEFAULTS)
    for k in DEFAULTS:
        if k in c and c[k] is not None or k == "grain":
            p[k] = copy.deepcopy(c.get(k, p[k]))
    tip = dict(DEFAULTS["tip"])
    tip.update(c.get("tip") or {})
    for k in ("hardness", "ratio", "angle"):   # forma de la fase 1: hardness/ratio/angle sueltos
        if k in b and not (isinstance(b.get("tip"), dict) and k in b["tip"]):
            tip[k] = _num(b[k], *{"hardness": (0, 1, 0.8), "ratio": (0.02, 1, 1.0), "angle": (-360, 360, 0)}[k])
    p["tip"] = tip
    j = dict(DEFAULTS["jitter"])
    j.update(c.get("jitter") or {})
    p["jitter"] = j
    p["dynamics"] = list(c.get("dynamics") or []) or legacy_dynamics(b)
    p["count"] = int(p["count"])
    p["stab"] = int(p["stab"])
    # atajos para el código del trazo
    p["hardness"], p["ratio"], p["angle"] = tip["hardness"], tip["ratio"], tip["angle"]
    p["erase"] = p.get("blend") == "erase"
    return p


def summary(b: dict) -> str:
    """Una línea para la biblioteca: qué hace la presión y qué punta lleva."""
    p = params_of(b)
    bits = []
    for d in p["dynamics"]:
        if d["in"] == "pressure":
            bits.append(f"presión → {OUTPUT_NAMES[d['out']].lower()}")
    tip = p["tip"]
    kind = {"round": "redonda", "image": "de imagen", "builtin": tip.get("name", "propia")}[tip.get("kind", "round")]
    if p["grain"]:
        bits.append("con grano")
    return f"{round(p['size'])} px, punta {kind}" + (": " + ", ".join(bits) if bits else "")

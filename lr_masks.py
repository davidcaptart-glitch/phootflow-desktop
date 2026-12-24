"""Máscaras de los presets de Lightroom / Camera Raw → máscaras de Studio (`masks.py`), S9.

Se leen las tres formas del XMP: `crs:GradientBasedCorrections` (filtro graduado), `crs:CircularGradientBasedCorrections`
(filtro radial) y `crs:MaskGroupBasedCorrections` (máscaras de Lightroom 11+). Cada corrección trae sus ajustes locales
(`crs:LocalExposure2012`… normalizados a −1..1, la exposición ×4 EV) y sus zonas en `crs:CorrectionMasks`:

- `Mask/Gradient` (ZeroX/ZeroY → FullX/FullY) → máscara lineal (de lleno a nada).
- `Mask/CircularGradient` (Top, Left, Bottom, Right, Feather) → radial. El giro (`Angle`) no lo tiene la radial de
  Studio: se cuenta como aproximado. El radial antiguo afecta por fuera salvo `Flipped`; el nuevo, por dentro salvo
  `MaskInverted`.
- `Mask/Image` con `MaskSubType` 1 (sujeto) o 2 (cielo) → máscaras de IA «Persona» y «Cielo».
- Pinceladas (`Mask/Paint`), rangos y demás: no tienen equivalente fiel y se cuentan como ignoradas.

Las zonas de más de una corrección se suman como componentes (`parts`, modo `add`; `MaskInverted` en un componente
lo invierte). Sin Qt.
"""
from __future__ import annotations

import re

# ajuste local de Lightroom -> (clave de la máscara de Studio, escala del valor −1..1)
LOCAL = {"LocalExposure2012": ("exposure", 4.0), "LocalExposure": ("exposure", 4.0),
         "LocalContrast2012": ("contrast", 100.0), "LocalContrast": ("contrast", 100.0),
         "LocalHighlights2012": ("highlights", 100.0), "LocalShadows2012": ("shadows", 100.0),
         "LocalTemperature": ("temp", 100.0), "LocalTint": ("tint", 100.0),
         "LocalSaturation": ("saturation", 100.0), "LocalClarity2012": ("clarity", 100.0),
         "LocalClarity": ("clarity", 100.0), "LocalSharpness": ("sharpness", 100.0),
         "LocalTexture": ("texture", 100.0), "LocalDehaze": ("dehaze", 100.0)}
_RANGES = {"exposure": (-3.0, 3.0)}
BLOCKS = ("GradientBasedCorrections", "CircularGradientBasedCorrections", "MaskGroupBasedCorrections",
          "PaintBasedCorrections", "RetouchAreas")
_NAMES = {"GradientBasedCorrections": "Graduado", "CircularGradientBasedCorrections": "Radial",
          "MaskGroupBasedCorrections": "Máscara"}


class Ignored(int):
    """Cuántos ajustes de un preset no se han traído (un número, como siempre) y cuáles: `names`, sin repetir y en
    palabras de quien edita."""
    names: tuple

    def __new__(cls, n: int = 0, names=()):
        x = super().__new__(cls, n)
        x.names = tuple(dict.fromkeys(names))
        return x


_LOST = {"PaintBasedCorrections": "el pincel", "RetouchAreas": "quitar manchas"}


def _lost(a: dict) -> str:
    """Cómo se llama una zona sin equivalente."""
    w = a.get("What", "")
    if w == "Mask/Paint":
        return "el pincel"
    if "Range" in w:
        return "el rango de color o de luz"
    return "una máscara"


def _attrs(s: str) -> dict:
    """Atributos `crs:X="…"` y elementos `<crs:X>…</crs:X>` sencillos de un trozo de XMP."""
    out = {k: v for k, v in re.findall(r'crs:(\w+)="([^"]*)"', s)}
    for k, v in re.findall(r"<crs:(\w+)>([^<]*)</crs:\1>", s):
        out.setdefault(k, v.strip())
    return out


def _num(d: dict, k: str, default: float = 0.0) -> float:
    try:
        return float(str(d.get(k, default)).replace("+", ""))
    except ValueError:
        return default


def _true(d: dict, k: str) -> bool:
    return str(d.get(k, "")).lower() == "true"


def _block(text: str, name: str) -> str:
    m = re.search(rf"<crs:{name}>(.*?)</crs:{name}>", text, re.S)
    return m.group(1) if m else ""


def _items(seq: str) -> list[str]:
    """Los `<rdf:li>` de primer nivel de un trozo (los anidados van dentro de su padre)."""
    out, depth, start = [], 0, None
    for m in re.finditer(r"<rdf:li\b[^>]*?(/?)>|</rdf:li>", seq):
        tok = m.group(0)
        if tok.startswith("</"):
            depth -= 1
            if depth == 0 and start is not None:
                out.append(seq[start:m.end()])
                start = None
        elif m.group(1) == "/":                      # <rdf:li … /> sin hijos
            if depth == 0:
                out.append(tok)
        else:
            if depth == 0:
                start = m.start()
            depth += 1
    return out


def strip(text: str) -> str:
    """El XMP sin los bloques de correcciones locales (para que sus `crs:` no se lean como ajustes globales)."""
    for b in BLOCKS:
        text = re.sub(rf"<crs:{b}>.*?</crs:{b}>", "", text, flags=re.S)
    return text


def _zone(a: dict, old_radial: bool) -> tuple[dict | None, bool]:
    """(zona de Studio {type, params, invert} o None, aproximada)."""
    what = a.get("What", "")
    if what == "Mask/Gradient":
        return {"type": "linear", "params": {"x0": _num(a, "FullX"), "y0": _num(a, "FullY"),
                                             "x1": _num(a, "ZeroX"), "y1": _num(a, "ZeroY")},
                "invert": _true(a, "MaskInverted")}, False
    if what == "Mask/CircularGradient":
        t, l_, b, r = _num(a, "Top"), _num(a, "Left"), _num(a, "Bottom", 1), _num(a, "Right", 1)
        inside = _true(a, "Flipped") if old_radial else not _true(a, "MaskInverted")
        p = {"cx": (l_ + r) / 2, "cy": (t + b) / 2, "rx": max(abs(r - l_) / 2, 0.01),
             "ry": max(abs(b - t) / 2, 0.01), "feather": max(2.0, min(100.0, _num(a, "Feather", 50)))}
        return {"type": "radial", "params": p, "invert": not inside}, abs(_num(a, "Angle")) > 0.5
    if what == "Mask/Image":
        kind = {"1": "person", "2": "sky"}.get(str(a.get("MaskSubType", "")))
        if kind:
            return {"type": kind, "params": {}, "invert": _true(a, "MaskInverted")}, True
    return None, False


def parse(text: str) -> tuple[list[dict], int, int]:
    """(máscaras de Studio, zonas o correcciones ignoradas (`Ignored`: cuántas y cuáles), máscaras aproximadas)."""
    import masks as M
    out, ignored, approx = [], 0, 0
    lost: list[str] = []
    for b in BLOCKS:
        body = _block(text, b)
        if not body:
            continue
        if b not in _NAMES:                               # pinceladas y retoques: sin equivalente
            ignored += max(1, len(_items(body)))
            lost.append(_LOST[b])
            continue
        for n, corr in enumerate(_items(body), start=1):
            head = re.split(r"<crs:CorrectionMasks>", corr, maxsplit=1)
            a = _attrs(re.sub(r"<crs:CorrectionRangeMask.*?</crs:CorrectionRangeMask>", "", head[0], flags=re.S))
            if a.get("CorrectionActive", "true").lower() == "false":
                continue
            zones = []
            if len(head) > 1:
                for li in _items(head[1]):
                    z, ap = _zone(_attrs(li), b == "CircularGradientBasedCorrections")
                    if z is None:
                        ignored += 1
                        lost.append(_lost(_attrs(li)))
                    else:
                        zones.append(z)
                        approx += ap
            if not zones:
                ignored += 1
                if len(head) < 2:
                    lost.append("una máscara")
                continue
            adj = {k: v for k, _, _, _, _, v in M.ADJ}
            for lr, (key, scale) in LOCAL.items():
                if lr in a:
                    lo, hi = _RANGES.get(key, (-100.0, 100.0))
                    adj[key] = round(min(max(_num(a, lr) * scale, lo), hi), 3)
            first = zones[0]
            m = {"name": a.get("CorrectionName") or f"{_NAMES[b]} {n}", "type": first["type"],
                 "invert": first["invert"], "amount": round(100 * min(max(_num(a, "CorrectionAmount", 1), 0), 1)),
                 "params": first["params"], "adj": adj, "from_lightroom": True}
            if len(zones) > 1:
                m["parts"] = [dict(z, mode="add", enabled=True) for z in zones[1:]]
            out.append(m)
    return out, Ignored(ignored, lost), approx

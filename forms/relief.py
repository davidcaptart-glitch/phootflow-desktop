"""«Grabar y relieve» en FORMS, en datos (sin Qt ni OCCT; D-386, D-392).

Operación `relief`: {"face": la cara, "p": dónde se tocó, "center": centrado en la cara, "move": [x, y] en mm del dibujo desde ahí, "angle",
"to": [-1|0|1, -1|0|1] = pegado a un borde de la cara (y no al centro) a "gap" mm, "around": mm que se dejan sin tocar alrededor de cada agujero (0 = no los rodea),
"deep": hundido, "depth": mm de hondo o de alto, "way": wrap/straight, "art": el texto o el dibujo (`relief_art`), "shapes": sus manchas}.

`shapes` se guarda ya hecho: en otro ordenador, sin esa letra instalada, la pieza sale igual. Se rehace al cambiar `art` (`relief_art.regions`).
"""
from __future__ import annotations

import math

from . import params as PA

START = {"deep": True, "depth": 1.0, "angle": 0.0, "way": "wrap", "center": True, "move": [0.0, 0.0], "to": [0, 0], "gap": 5.0, "around": 0.0}
WAYS = {"wrap": "Envolver", "straight": "Recto, como un sello"}
CURVED = {"cylinder": "un cilindro", "cone": "un cono", "sphere": "una esfera", "torus": "un rosco", "free": "una curva libre"}
MOST = 6000


def resolve(f: dict, vals: dict) -> dict:
    """Los números de la operación. `ValueError` con lo que no vale."""
    if not isinstance(f.get("face"), dict):
        raise ValueError("Falta tocar la cara donde va")
    d, a = PA.number(f.get("depth"), vals), PA.number(f.get("angle") or 0, vals)
    if not math.isfinite(d) or not 0.01 <= d <= 1000:
        raise ValueError(("Lo hondo" if f.get("deep", True) else "El alto") + " va de 0,01 a 1000 mm")
    if not math.isfinite(a):
        raise ValueError("El giro no es un número")
    at, mv = [float(x) for x in f["p"]], [PA.number(x, vals) for x in f.get("move") or (0, 0)]
    if len(at) != 3 or len(mv) != 2 or not all(math.isfinite(x) and abs(x) < 1e5 for x in (*at, *mv)):
        raise ValueError("El sitio del dibujo no es válido")
    to, gap, air = list(f.get("to") or (0, 0)), PA.number(f.get("gap", START["gap"]), vals), PA.number(f.get("around") or 0, vals)
    if len(to) != 2 or any(x not in (-1, 0, 1) for x in to):
        raise ValueError("No se entiende a qué borde va")
    if not 0 <= gap <= 1e4:
        raise ValueError("Lo que se deja hasta el borde no puede ser negativo")
    if not 0 <= air <= 100:
        raise ValueError("Lo que se deja alrededor de un agujero va de 0 a 100 mm")
    if f.get("way", "wrap") not in WAYS:
        raise ValueError("No se entiende cómo sigue la cara")
    return {"face": f["face"], "at": at, "center": bool(f.get("center")), "move": mv, "to": to, "gap": gap, "around": air, "angle": a, "deep": bool(f.get("deep", True)), "depth": d,
            "way": f.get("way", "wrap"), "shapes": shapes(f.get("shapes"))}


def shapes(regs) -> list[dict]:
    """Las manchas de un documento, comprobadas: contornos cerrados de rectas y curvas con números de verdad."""
    if not isinstance(regs, list) or not regs:
        raise ValueError("Falta el texto o el dibujo")
    n = 0
    for r in regs:
        for lp in (r["outer"], *r["holes"]):
            n += len(lp)
            if not lp or n > MOST:
                raise ValueError("El dibujo tiene demasiado detalle" if lp else "Un contorno del dibujo está vacío")
            for a, b in zip(lp, lp[1:] + lp[:1]):
                if len(a) not in (2, 4) or not all(len(p) == 2 and all(isinstance(x, (int, float)) and abs(x) < 1e5 for x in p) for p in a):
                    raise ValueError("Un contorno del dibujo está dañado")
                if math.dist(a[-1], b[0]) > 2e-3:
                    raise ValueError("Un contorno del dibujo no se cierra")
    return [{"outer": weld(r["outer"]), "holes": [weld(h) for h in r["holes"]]} for r in regs]


def weld(lp: list) -> list:
    """Cada trozo empieza justo donde acaba el anterior, y sin trozos de nada."""
    out = [[list(map(float, p)) for p in s] for s in lp if max(math.dist(s[0], p) for p in s[1:]) > 1e-4]
    for a, b in zip(out, out[1:] + out[:1]):
        b[0] = list(a[-1])
    return out


def packed(regs: list[dict]) -> list[dict]:
    """Como se guardan: a la diezmilésima de milímetro."""
    r = lambda lp: weld([[[round(x, 4) for x in p] for p in s] for s in lp])  # noqa: E731
    return [{"outer": r(x["outer"]), "holes": [r(h) for h in x["holes"]]} for x in regs]


def scaled(regs: list[dict], k: float) -> list[dict]:
    r = lambda lp: [[[x * k for x in p] for p in s] for s in lp]  # noqa: E731
    return [{"outer": r(x["outer"]), "holes": [r(h) for h in x["holes"]]} for x in regs]


def mm(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def warn(info: dict, stroke: float | None = None, least: float | None = None, wall: float | None = None, what: str = "El texto") -> list[dict]:
    """Los avisos antes de grabar: [{"key", "title", "text", "bad", …lo que hace falta para arreglarlo}]. `least` (trazo) y `wall` (pared) los pone
    el taller; sin ellos no se avisa: PhootFlow no se los inventa."""
    out = []
    (w, h), (W, H) = info["size"], info["face"]
    if info["past"]:
        k = min(W / w, H / h, 1.0) * 0.92
        wide = W / w <= H / h
        text = f"{what} mide {mm(w if wide else h)} mm de {'ancho' if wide else 'alto'} y la cara, {mm(W if wide else H)}." if k < 0.92 else "Se sale de la cara por un lado."
        out.append({"key": "past", "title": "No cabe", "text": text, "bad": True, "scale": k if k < 0.92 else None, "size": [w * k, h * k], "lines": wide})
    if info["holes"]:
        n = info["holes"]
        out.append({"key": "holes", "title": "Pisa un agujero" if n == 1 else f"Pisa {n} agujeros", "text": "El dibujo entra en " + ("él." if n == 1 else "ellos."), "bad": True})
    if least and stroke and stroke < least * 0.97:
        out.append({"key": "thin", "title": "Trazo demasiado fino", "text": f"Tiene {mm(stroke)} mm. Tu máquina hace {mm(least)} o más.", "bad": False, "least": least})
    left = info.get("left")
    if info["deep"] and left is not None and not info["past"]:           # lo que sale de la cara no dice nada de la pared
        if left <= 1e-3:
            out.append({"key": "wall", "title": "Atraviesa la pieza", "text": "No queda material debajo.", "bad": False, "depth": None})
        elif wall and left < wall:
            most = info["depth"] + left - wall
            out.append({"key": "wall", "title": "Queda poca pared", "text": f"Quedarían {mm(left)} mm. Tu mínimo es {mm(wall)}.", "bad": False,
                        "depth": math.floor(most * 10) / 10 if most >= 0.1 else None})
    return out


def fine(info: dict) -> str:
    """Lo que se dice cuando todo va bien."""
    if info["deep"]:
        return f"Quedan {mm(info['left'])} mm de material debajo." if info.get("left") else "Cabe en la cara."
    return "Cabe en la cara."


def dodge(info: dict, air: float = 0.5) -> list[float] | None:
    """Lo que hay que moverlo, en los ejes del dibujo, para que no toque ningún agujero y siga dentro de la cara; None si no hay sitio."""
    (w, h), (lo, hi), holes = info["size"], info["span"], info["near"]
    if w > hi[0] - lo[0] or h > hi[1] - lo[1]:
        return None
    best = None
    for k in (1, 0):                                            # primero, subir o bajar
        half = (w / 2, h / 2)
        for box in holes:
            for d in (box[k] - half[k] - air, box[k + 2] + half[k] + air):
                m = [0.0, 0.0]
                m[k] = d
                a = [m[0] - half[0], m[1] - half[1], m[0] + half[0], m[1] + half[1]]
                if a[0] < lo[0] or a[1] < lo[1] or a[2] > hi[0] or a[3] > hi[1]:
                    continue
                if all(a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3] for b in holes) and (best is None or abs(d) < abs(best[k])):
                    best = m
        if best:
            return [round(math.copysign(math.ceil(abs(x) * 10 - 1e-9) / 10, x), 1) + 0.0 for x in best]
    return None

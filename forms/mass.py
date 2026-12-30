"""Peso y centro de gravedad (D-295), sin Qt ni OCCT: de una pieza, de una chapa, de una pieza soldada y de un ensamblaje.

Parte de lo que mide el motor en el sólido **ya acabado** (`rebuild` → `bodies`: volumen, superficie y centro de cada cuerpo), así que taladros,
refrentados e ingletes ya están descontados (con roscas modeladas, `rebuild` se pide con `mass`; las simplificadas y las del ensamblaje no cuentan la
hélice: `simple` en la respuesta). La densidad sale del material; **nunca se supone una**: a lo que no tiene material, o tiene uno que
no se conoce, no se le pone peso, el total es parcial y `missing` dice qué falta.

Lo comprado o importado puede llevar su peso a mano, en su pieza: `part["weight"]` = {"kg": 0.45, "center": [x, y, z] | None}, con el centro en los
ejes de esa pieza y solo si se da. Una pieza de varios cuerpos puede llevar un material distinto en alguno: `part["materials"]` = {cuerpo: material}.

`Report`: `rows` = una fila por cuerpo o por copia {id, name, material, density, volume (mm³), area (mm²), center (mm), kg | None, by: «calc» | «hand» |
«»}; `kg`, `center` = del total, de lo que se sabe; `partial`; `missing` = lo que no pesa por falta de material; `loose` = lo que pesa pero no
tiene centro (el total lo cuenta; su centro, no). Las medidas, en milímetros; el peso, en kilos.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import weld as W


@dataclass
class Report:
    rows: list = field(default_factory=list)
    volume: float = 0.0
    area: float = 0.0
    kg: float | None = None
    center: tuple | None = None
    missing: list = field(default_factory=list)
    loose: list = field(default_factory=list)
    partial: bool = False


def density(material: str, densities: dict | None = None) -> float | None:
    """kg/m³, o None si no se sabe."""
    d = W.density(material, densities)
    return float(d) if d and math.isfinite(d) and d > 0 else None


def set_weight(part: dict, kg, center=None) -> None:
    """Pone a mano el peso de una pieza; None lo quita."""
    if kg is None:
        part.pop("weight", None)
        return
    w = {"kg": kg, "center": None if center is None else list(center)}
    if hand({"weight": w}) is None:
        raise ValueError("El peso tiene que ser un número mayor que cero, en kilos, y el centro, tres medidas")
    part["weight"] = w


def hand(part: dict) -> tuple[float, tuple | None] | None:
    """(kilos, centro o None) puestos a mano; None si no hay o no valen."""
    w = part.get("weight")
    num = lambda v: type(v) in (int, float) and math.isfinite(v)  # noqa: E731
    if not isinstance(w, dict) or not num(w.get("kg")) or not 0 < w["kg"] < 1e6:
        return None
    c = w.get("center")
    if c is None:
        return float(w["kg"]), None
    return (float(w["kg"]), tuple(map(float, c))) if isinstance(c, (list, tuple)) and len(c) == 3 and all(map(num, c)) else None


def total(rows: list[dict]) -> Report:
    """La suma: el centro es el de cada uno, contado según lo que pesa."""
    r = Report(rows, math.fsum(x["volume"] for x in rows), math.fsum(x["area"] for x in rows))
    known = [x for x in rows if x["kg"] is not None]
    r.missing, r.loose = [x["name"] for x in rows if x["kg"] is None], [x["name"] for x in known if x["center"] is None]
    r.partial = bool(r.missing)
    if known:
        r.kg = math.fsum(x["kg"] for x in known)
        at = [x for x in known if x["center"] is not None]
        m = math.fsum(x["kg"] for x in at)
        if m > 0:
            r.center = tuple(math.fsum(x["kg"] * x["center"][k] for x in at) / m for k in range(3))
    return r


def _row(i: str, name: str, material: str, d: float | None, b: dict) -> dict:
    return {"id": i, "name": name, "material": material or "", "density": d, "volume": b["volume"], "area": b["area"], "center": tuple(b["center"]) if b.get("center") else None,
            "kg": None if d is None or b.get("open") else b["volume"] * d * 1e-9, "by": "" if d is None or b.get("open") else "calc", **({"open": True} if b.get("open") else {})}


def body_material(part: dict, body: str) -> str:
    """De qué es un cuerpo: en una pieza soldada, lo de su trozo o su placa; si no, lo suyo o lo de la pieza."""
    w = part.get("weld")
    if w:
        own = next((x.get("material", "") for k in ("members", "plates") for x in w[k] if x["id"] == body), None)
        if own is not None:
            return own
    return (part.get("materials") or {}).get(body) or part.get("material") or ""


def part(p: dict, bodies: list[dict], densities: dict | None = None, pick=None) -> Report:
    """El peso de una pieza a partir de los cuerpos que da el motor; `pick` = solo esos cuerpos. Un peso a mano es el de la pieza entera."""
    names = W.names(p["weld"]) if p.get("weld") else {}
    many = len(bodies) > 1
    if any("center" not in b and not b.get("open") for b in bodies):
        raise ValueError("Falta el centro de los cuerpos: pide `rebuild` con `mass`")
    h = hand(p) if pick is None else None
    if h:
        return total([{"id": "", "name": p["name"], "material": p.get("material") or "", "density": None, "volume": math.fsum(b["volume"] for b in bodies),
                       "area": math.fsum(b["area"] for b in bodies), "center": h[1], "kg": h[0], "by": "hand"}])
    rows = []
    for n, b in enumerate(bodies, 1):
        if pick is None or b["id"] in pick:
            m = body_material(p, b["id"])
            rows.append(_row(b["id"], names.get(b["id"]) or (f"{p['name']} · cuerpo {n}" if many else p["name"]), m, density(m, densities), b))
    return total(rows)


def _to(m, p) -> tuple:
    """Un punto de la pieza, donde lo pone la matriz de 3 × 4 de su copia."""
    return tuple(m[4 * i] * p[0] + m[4 * i + 1] * p[1] + m[4 * i + 2] * p[2] + m[4 * i + 3] for i in range(3))


def assembly(doc: dict, parts: dict[str, dict], bodies: dict[str, list], densities: dict | None = None, pick=None, names: dict | None = None) -> Report:
    """El peso de un ensamblaje: una fila por copia, con su centro en su sitio. `parts` = la receta de cada pieza (`assembly.recipe`), `bodies` = lo
    que mide el motor de cada una; la que falte o no se pueda medir sale en `missing`. Lo que se ponga en el ensamblaje (material con `own_material`, o peso) manda
    sobre lo que traiga la pieza. `pick` = solo esas copias."""
    from . import assembly as A
    names, one, rows = names or A.copy_names(doc), {}, []
    for q in doc["parts"]:
        base = parts.get(q["id"])
        if base is None or not bodies.get(q["id"]):
            h = hand(q)
            one[q["id"]] = Report(kg=h[0], center=h[1]) if h else None
            continue
        mix = {**base, "name": q["name"], **({"weight": q["weight"]} if q.get("weight") else {})}
        if q.get("own_material") and not base.get("weld"):
            mix.update(material=q.get("material") or "", materials={})
        one[q["id"]] = part(mix, bodies[q["id"]], densities)
    of = {q["id"]: q for q in doc["parts"]}
    for c in doc["copies"]:
        if pick is not None and c["id"] not in pick:
            continue
        r, q = one[c["part"]], of[c["part"]]
        row = {"id": c["id"], "name": names[c["id"]], "part": c["part"], "material": q.get("material") or "", "density": None, "volume": 0.0, "area": 0.0,
               "center": None, "kg": None, "by": "", "missing": []}
        if r is not None:
            mats = {x["material"] for x in r.rows}
            row.update(volume=r.volume, area=r.area, kg=r.kg, center=None if r.center is None or r.loose else _to(c["m"], r.center),
                       by="hand" if hand(q) or hand(parts.get(q["id"]) or {}) else "calc" if r.kg is not None else "", missing=r.missing,
                       material=next(iter(mats)) if len(mats) == 1 else "")
        rows.append(row)
    out = total(rows)
    for row in rows:                                           # una pieza de varios cuerpos con alguno sin material: pesa a medias, y se dice
        if row["kg"] is not None and row["missing"]:
            out.partial = True
            out.missing += [f"{row['name']}: {n}" for n in row["missing"]]
    return out


# ------------------------------------------------------------------------------------------------- en las listas
def in_cutlist(cut: dict, r: Report) -> dict:
    """La lista de corte con lo que pesa cada cosa ya acabada, en lugar de lo que pesaba antes de taladrar y refrentar. Una fila con algo sin
    material queda sin peso (None)."""
    kg = {x["id"]: x["kg"] for x in r.rows}

    def of(row):
        v = [kg.get(i) for i in row["ids"]]
        return {**row, "kg": None if None in v else math.fsum(v)}
    rows, plates = [of(x) for x in cut["rows"]], [of(x) for x in cut["plates"]]
    every = [x["kg"] for x in (*rows, *plates)]
    return {**cut, "rows": rows, "plates": plates, "kg": math.fsum(k for k in every if k is not None), "partial": None in every}


def in_materials(rows: list[dict], r: Report) -> list[dict]:
    """La lista de materiales de un ensamblaje con `each` = lo que pesa una y `kg` = todas las suyas (None si no se sabe), y `by`."""
    first = {}
    for x in r.rows:
        first.setdefault(x["part"], x)
    out = []
    for row in rows:
        x = first.get(row["part"])
        one = x["kg"] if x and not x["missing"] else None
        out.append({**row, "each": one, "kg": None if one is None else one * row["count"], "by": x["by"] if one is not None else ""})
    return out


def beads(w: dict, lines: dict[str, list], densities: dict | None = None) -> dict:
    """Los cordones, **aparte** del peso: {mm, kg, unknown}. En ángulo, el triángulo de garganta `a` a 90° (a² de sección), sin sobreespesor ni
    salpicaduras, con la densidad de lo que une; de uno a tope solo se sabe el largo, porque lo que entra depende de la preparación: va en `unknown`."""
    mats = {x["id"]: x.get("material", "") for k in ("members", "plates") for x in w[k]}
    out = {"mm": 0.0, "kg": 0.0, "unknown": []}
    for b in w["beads"]:
        if b["id"] not in lines:
            out["unknown"].append(b["id"])
            continue
        mm = W.lay(b, lines[b["id"]])[1]
        d = density(mats.get(b["a"], ""), densities)
        out["mm"] += mm
        if b["type"] != "fillet" or d is None:
            out["unknown"].append(b["id"])
        else:
            out["kg"] += mm * float(b["size"]) ** 2 * d * 1e-9
    return out

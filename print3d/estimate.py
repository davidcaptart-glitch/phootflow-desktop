"""Material, tiempo y coste (sin Qt): **calculados, sin soportes** y con los datos de las fichas del usuario; nunca medidos.

    solid = plastic(pos, tri, shell_mm=1.2, infill=0.15)        # filamento: mm³ de plástico, piel + relleno
    got = cost([{"mm3": solid, "height": 50, "qty": 2}], printer, material, {"waste_pct": 5, "kwh_price": 0.2})
    # {"cm3", "grams", "seconds", "layers", "lines": [{"what", "value", "how"}], "total", "missing": [...], "partial"}

- El tiempo solo se calcula en resina: capas × (luz + espera). El de filamento depende de los movimientos: lo dice el laminador del
  usuario, y si lo escribe (`hours`) entra en el coste.
- Lo que falta para una parte del coste se nombra en `missing`, esa parte no se suma y el total sale marcado como incompleto (`partial`).
"""
from __future__ import annotations

import math

import numpy as np

from sculpt import mesh as M

from . import layers as L
from .hollow import depth


def plastic(p: np.ndarray, t: np.ndarray, shell_mm: float, infill: float, detail: float | None = None) -> float:
    """mm³ de una pieza de filamento con `shell_mm` de piel maciza y el resto al `infill` (0 a 1)."""
    if not M.closed(t):
        raise ValueError("Antes de calcular hay que arreglar la malla")
    if not 0 <= infill <= 1:
        raise ValueError("El relleno va de 0 a 100 %")
    vol = M.volume(p, t)
    if shell_mm <= 0:
        return vol * infill
    v = L.pitch(p, detail or max(shell_mm / 2.5, float(np.ptp(p, axis=0).max()) / 220), 12_000_000)
    ins = L.grid(p, t, v)["in"]
    f = (depth(ins, v, shell_mm + 2 * v) - v / 2 - shell_mm) / v
    core = float(np.clip(f + 0.5, 0, 1)[ins].sum()) / max(int(ins.sum()), 1) * vol
    return vol - core * (1 - infill)


def fills(p: np.ndarray, t: np.ndarray, line_mm: float, now: dict, density: float | None = None, walls=(2, 3, 4), infills=(0.05, 0.1, 0.15, 0.2)) -> list[dict]:
    """Filamento: lo que gastaría con otras paredes y otro relleno, frente a lo que se usa ahora (`now` = {"walls", "infill"}).

    [{"walls", "infill", "mm3", "grams", "saved": parte que se ahorra, "now"}], de lo que menos gasta a lo que más. Solo dice cuánto plástico
    lleva cada una: cuál aguanta lo que le vas a pedir no se calcula. Se pone en el laminador; la pieza no cambia.
    """
    todo = {(int(w), float(i)) for w in walls for i in infills} | {(int(now["walls"]), float(now["infill"]))}
    if line_mm <= 0 or min(w for w, _i in todo) < 1 or not all(0 <= i <= 1 for _w, i in todo):
        raise ValueError("Revisa las paredes y el relleno")
    solid = {w: plastic(p, t, w * line_mm, 0.0) for w in {w for w, _i in todo}}
    vol = M.volume(p, t)
    out = [{"walls": w, "infill": i, "mm3": solid[w] + i * (vol - solid[w])} for w, i in todo]
    ref = next(x["mm3"] for x in out if (x["walls"], x["infill"]) == (int(now["walls"]), float(now["infill"])))
    for x in out:
        x.update(grams=x["mm3"] / 1000 * density if density else None, saved=1 - x["mm3"] / ref, now=(x["walls"], x["infill"]) == (int(now["walls"]), float(now["infill"])))
    return sorted(out, key=lambda x: (x["mm3"], x["walls"]))


def resin_time(height: float, printer: dict, material: dict) -> dict:
    """{"layers", "seconds"} de una cuba de esa altura, o {"missing": [...]}."""
    from .cards import NAMES
    lack = [NAMES[k] for c, ks in ((printer, ("layer_mm", "lift_s")), (material, ("exposure_s", "bottom_exposure_s", "bottom_layers"))) for k in ks if c.get(k) is None]
    if lack:
        return {"missing": lack}
    n = math.ceil(height / printer["layer_mm"] - 1e-9)
    first = min(int(material["bottom_layers"]), n)
    return {"layers": n, "seconds": first * material["bottom_exposure_s"] + (n - first) * material["exposure_s"] + n * printer["lift_s"], "missing": []}


def cost(trays: list[dict], printer: dict, material: dict, job: dict | None = None) -> dict:
    """`trays`: una por bandeja o cuba, [{"mm3": lo que lleva entera, "height", "qty": veces que se repite}].

    `job`: {"waste_pct", "kwh_price", "hours" (filamento, de su laminador), "work_min", "work_price" (por hora), "fail_pct"}: todo opcional.
    """
    from .cards import NAMES
    job, lack = job or {}, []
    cm3 = sum(x["mm3"] * x.get("qty", 1) for x in trays) / 1000
    waste = job.get("waste_pct") or 0
    used = cm3 * (1 + waste / 100)
    dens, per, price = material.get("density"), material.get("per"), material.get("price")
    grams = used * dens if dens else None
    if grams is None:
        lack.append(NAMES["density"])
    lines, notes = [], ["Sin soportes"]
    amount = None if per is None else used / 1000 if per == "l" else grams / 1000 if grams is not None else None
    if price is None:
        lack.append(NAMES["price"])
    elif per is None:
        lack.append("si el precio es por kilo o por litro")
    elif amount is not None:
        lines.append({"what": "Material", "value": amount * price, "how": f"{amount:.3f} {per} × {price:g}".replace(".", ",")})
    seconds = layers = None
    if printer.get("kind") == "resin":
        parts = [(resin_time(x["height"], printer, material), x.get("qty", 1)) for x in trays]
        if parts and not parts[0][0]["missing"]:
            seconds, layers = sum(r["seconds"] * q for r, q in parts), sum(r["layers"] * q for r, q in parts)
        elif parts:
            lack += parts[0][0]["missing"]
    elif job.get("hours"):
        seconds = job["hours"] * 3600
        notes.append("El tiempo es el que has escrito de tu laminador")
    else:
        notes.append("El tiempo te lo dice tu laminador: escríbelo para sumarlo")
    hours = None if seconds is None else seconds / 3600
    for what, rate, unit in (("Uso de la impresora", printer.get("hour_price"), 1.0),
                             ("Luz", job.get("kwh_price"), None if printer.get("watts") is None else printer["watts"] / 1000)):
        if rate is None:
            continue
        if unit is None:
            lack.append("los vatios de la impresora")
        elif hours is None:
            lack.append("el tiempo de impresión")
        else:
            lines.append({"what": what, "value": hours * unit * rate, "how": f"{hours * unit:.2f} {'h' if unit == 1.0 and what != 'Luz' else 'kWh'} × {rate:g}".replace(".", ",")})
    if job.get("work_min"):
        if job.get("work_price") is None:
            lack.append("el precio de tu hora")
        else:
            lines.append({"what": "Tu trabajo", "value": job["work_min"] / 60 * job["work_price"], "how": f"{job['work_min']:g} min × {job['work_price']:g} la hora".replace(".", ",")})
    if job.get("fail_pct"):
        made = sum(x["value"] for x in lines if x["what"] != "Tu trabajo")
        lines.append({"what": "Impresiones fallidas", "value": made * job["fail_pct"] / 100, "how": f"{job['fail_pct']:g} % de lo anterior, sin tu trabajo".replace(".", ",")})
    lack = list(dict.fromkeys(lack))
    return {"cm3": cm3, "grams": grams, "seconds": seconds, "layers": layers, "lines": lines, "total": sum(x["value"] for x in lines) if lines else None,
            "missing": lack, "partial": bool(lack), "notes": notes}

"""Las tres versiones de una joya (D-355, JY-2), sin Qt ni OCCT. Solo se toca la primera; las otras dos salen de ella y del taller.

1. **Terminada**: lo que se diseña.
2. **Fundida**: la terminada más el metal que se irá al repasar y pulir. Por dentro se suma hacia el dedo, así que su hueco es menor. Las garras salen rectas.
3. **Para imprimir**: la fundida, agrandada lo que encoge el metal: se **divide** por (1 − encogimiento), igual en las tres direcciones.

El encogimiento de la resina no está aquí: es de la impresora y lo aplica Impresión 3D. Si falta un dato del taller, la versión que lo necesita
no sale y se dice cuál.
"""
from __future__ import annotations

import math

from textos import coma

from . import gems as G
from . import hand as HD
from . import pieces as PC
from . import quick_pieces as QP
from . import rings as R
from . import shop as SH


def missing(ring: dict, shop: dict, shape: bool = False) -> list[str]:
    """Lo que falta del taller para poder fundir este anillo, dicho como en su ficha. Con `shape`, solo lo que hace falta para la forma de la pieza
    fundida; lo que encoge el metal solo cambia el tamaño del modelo que se imprime."""
    r = R.clean(ring)
    need = (["polish_out"] if PC.ours(r) else ["polish_out", "polish_in"]) + (["extra"] if G.total(r) else [])
    out = [SH.DATA[k][0] for k in need if SH.get(shop, k) is None]
    if G.total(r) and SH.get(shop, "seat_mode") is None:
        out.append("Si el asiento de la piedra va hecho o lo corta quien engasta")
    if not shape and SH.get(shop, "shrink", r["metal"]) is None:
        out.append(SH.METAL["shrink"][0])
    return out


def cast(ring: dict, shop: dict) -> dict:
    """Lo que `rings.build(…, cast=)` necesita. `ValueError` si falta algún dato o si las garras se juntarían."""
    lost = missing(ring, shop, shape=True)
    if lost:
        raise ValueError("Falta de tu taller: " + "; ".join(lost))
    c = {"out": SH.get(shop, "polish_out"), "in": SH.get(shop, "polish_in") or 0.0, "extra": SH.get(shop, "extra") or 0.0, "seat": SH.get(shop, "seat_mode") or "cut"}
    gaps = [R.prong_gap(ring, c, gid) for gid in ["", *(g["id"] for g in R.clean(ring)["groups"])]]
    if any(gap is not None and gap < 0.05 for gap in gaps):
        raise ValueError("Con el metal de más para pulir, las garras se juntan por abajo: pon menos garras o más finas")
    return c


def scale(ring: dict, shop: dict) -> float:
    """Por cuánto se agranda la fundida para imprimirla."""
    s = SH.get(shop, "shrink", R.clean(ring)["metal"])
    if s is None:
        raise ValueError("Falta de tu taller: " + SH.METAL["shrink"][0])
    return 1 / (1 - s / 100)


def sizes(ring: dict, shop: dict) -> dict[str, float]:
    """El perímetro interior (mm) de cada versión: para medirlas con el lastre o el calibre. Sin saber cuánto encoge el metal, no hay «print»."""
    r = R.clean(ring)
    if PC.ours(r):
        c, inner = (QP.span(r, x)[1] for x in (None, cast(r, shop)))
        s = SH.get(shop, "shrink", r["metal"])
        return {"finished": c, "cast": inner, **({} if s is None else {"print": inner * scale(r, shop)})}
    c = r["size"]
    inner = c - 2 * math.pi * cast(ring, shop)["in"]
    out = {"finished": c, "cast": inner}
    if SH.get(shop, "shrink", R.clean(ring)["metal"]) is not None:
        out["print"] = inner * scale(ring, shop)
    return out


def applied(ring: dict, shop: dict) -> list[str]:
    """Lo que se ha aplicado, para la ficha: que nadie lo aplique otra vez."""
    c, m, z = cast(ring, shop), R.clean(ring)["metal"], sizes(ring, shop)
    mm = lambda v: f"{coma(v):.2f} mm"  # noqa: E731
    one = PC.ours(R.clean(ring))
    out = [f"Para pulir: {mm(c['out'])} de más " + ("por todas partes" if one else f"por fuera y {mm(c['in'])} por dentro"),
           f"Encogimiento del metal ya aplicado: {coma(SH.get(shop, 'shrink', m)):g} % (el modelo mide {coma(scale(ring, shop)):.4f} veces la pieza fundida)",
           f"{QP.span(R.clean(ring))[0] if one else 'Perímetro interior'}: {mm(z['print'])} impreso → {mm(z['cast'])} fundido → {mm(z['finished'])} terminado",
           "El encogimiento de la resina no está aplicado: es de la impresora"]
    r = R.clean(ring)
    kinds = {r["setting"]["type"], *(g.get("setting", {"type": "beads"})["type"] for g in r["groups"]), *(g["hold"] for g in r.get("extra") or ())}
    what = [t for k, t in (("prongs", "garras"), ("bezel", "chatón"), ("beads", "granos"), ("rail", "carriles")) if k in kinds]
    if HD.bent(r):
        what = []
        out.insert(1, "Su engaste está cambiado a mano en FORMS: lleva el metal de más por todas partes, y las garras no van rectas ni con largo de más")
    if what:
        text = " y ".join([", ".join(what[:-1]), what[-1]] if len(what) > 1 else what)
        out.insert(1, f"{SH.SEATS[c['seat']]}. {text[0].upper() + text[1:]} sin doblar, con {mm(c['extra'])} de más")
    if HD.relief(r):
        out.append("El relieve va como se esculpió, sin metal de más: al pulir se suaviza")
    if [x for x in HD.form(r).get("extras", ()) if x["type"] not in ("gems", "sketch", "stick")]:
        out.append("Lo añadido en FORMS que no son gemas (cortes, agujeros, volúmenes) va con sus medidas tal cual, sin metal de más para pulir")
    return out

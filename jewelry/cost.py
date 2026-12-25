"""Peso y coste (sin Qt). Los precios los escribe el usuario con su fecha: nunca se miran en internet (D-355, JY-6). Lo que falta se nombra y el total
queda «parcial»; no se sugiere precio de venta."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import gems as G
from . import metals as ME
from . import pieces as PC
from . import rings as R
from . import shop as SH


@dataclass
class Line:
    what: str
    low: float | None
    high: float | None
    note: str = ""


@dataclass
class Cost:
    finished: ME.Weight
    cast: ME.Weight
    melt: tuple[float, float] | None         # gramos que hay que fundir, con bebedero
    lines: list[Line] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def total(self) -> tuple[float, float]:
        got = [x for x in self.lines if x.low is not None]
        return sum(x.low for x in got), sum(x.high for x in got)

    @property
    def partial(self) -> bool:
        """¿Falta algún dato? Entonces no hay total: se dice «incompleto» y qué falta (D-366)."""
        return bool(self.missing)


def cost(ring: dict, shop: dict, finished_mm3: float, cast_mm3: float | None, stones: float | None = None, plating: bool = False, mark: bool = False, bought: float | None = None) -> Cost:
    """`stones` = lo que cuestan las piedras en total, escrito por el usuario; `bought` = lo que cuesta el cierre u otra cosa comprada hecha. `plating` y `mark`: si lleva baño y contraste.
    Sin `cast_mm3` (el taller no ha dicho cómo funde) sale lo que se sabe y se dice que falta."""
    r = R.clean(ring)
    m, alloy = r["metal"], SH.get(shop, "density", r["metal"])
    done = ME.weight(finished_mm3, m, alloy)
    raw = ME.Weight(None, None, "") if cast_mm3 is None else ME.weight(cast_mm3, m, alloy)
    c = Cost(done, raw, None)
    if cast_mm3 is None:
        c.missing.append("Cuánto metal se va al pulir y cómo van las garras")
    if SH.get(shop, "shrink", m) is None:                      # no cambia el dinero, pero sin él esta pieza no se puede fundir
        c.missing.append(SH.METAL["shrink"][0])
    sprue, loss, price = SH.get(shop, "sprue"), SH.get(shop, "loss"), SH.get(shop, "price", m)
    if raw.known and sprue is not None:
        c.melt = (raw.low * (1 + sprue / 100), raw.high * (1 + sprue / 100))
    lost = [t for t, v in ((SH.METAL["density"][0], done.low), (SH.METAL["price"][0], price), (SH.DATA["loss"][0], loss)) if v is None]
    if lost or not raw.known:
        c.lines.append(Line("Metal", None, None))
        c.missing += lost
    else:                                                      # el bebedero se vuelve a fundir: solo cuenta lo que no vuelve
        k = price * (1 + loss / 100)
        c.lines.append(Line("Metal", raw.low * k, raw.high * k, f"Precio del {_date(shop['metals'][m]['price'])}"))
    if sprue is None:
        c.missing.append(SH.DATA["sprue"][0])
    n = G.total(r)
    if n:
        c.lines.append(Line("Piedras", stones, stones))
        if stones is None:
            c.missing.append("Precio de las piedras")
    if PC.ours(r) and (what := PC.bought(r)):
        c.lines.append(Line(what, bought, bought, "Se compra hecho"))
        if bought is None:
            c.missing.append(f"Precio: {what.lower()}")
    for k, t in SH.TARIFFS.items():
        if (k == "set" and not n) or (k == "plating" and not plating) or (k == "mark" and not mark):
            continue
        v = SH.get(shop, k)
        many = n if k == "set" else 1                          # engastar se cobra por piedra
        c.lines.append(Line(t, v and v * many, v and v * many, f"{n} piedras" if many > 1 else ""))
        if v is None:
            c.missing.append(f"Tarifa: {t.lower()}")
    return c


def share(c: Cost) -> list[tuple[str, float]]:
    """En qué se va el dinero, en partes de 1: [("Piedra", …), ("Metal", …), ("Trabajo", …)]. Vacío si aún no hay nada con precio."""
    mid = lambda x: 0.0 if x.low is None else (x.low + x.high) / 2  # noqa: E731
    stone, metal = (sum(mid(x) for x in c.lines if x.what == k) for k in ("Piedras", "Metal"))
    work = sum(mid(x) for x in c.lines if x.what in SH.TARIFFS.values())
    whole = sum(mid(x) for x in c.lines)
    return [(t, v / whole) for t, v in (("Piedra", stone), ("Metal", metal), ("Trabajo", work), ("Comprado", whole - stone - metal - work)) if v > 1e-9] if whole else []


def _date(f: dict) -> str:
    y = f["date"].split("-")
    return "/".join(reversed(y)) if len(y) == 3 else f["date"] or "día sin apuntar"

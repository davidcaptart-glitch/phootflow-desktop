"""Peso y coste (sin Qt). Los precios los escribe el usuario con su fecha: nunca se miran en internet (D-355, JY-6). Lo que falta se nombra y el total
queda «parcial»; no se sugiere precio de venta."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import metals as ME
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
        return bool(self.missing)


def cost(ring: dict, shop: dict, finished_mm3: float, cast_mm3: float, stones: float | None = None, plating: bool = False, mark: bool = False) -> Cost:
    """`stones` = lo que cuestan las piedras en total, escrito por el usuario. `plating` y `mark`: si lleva baño y contraste."""
    r = R.clean(ring)
    m, alloy = r["metal"], SH.get(shop, "density", r["metal"])
    done, raw = ME.weight(finished_mm3, m, alloy), ME.weight(cast_mm3, m, alloy)
    c = Cost(done, raw, None)
    sprue, loss, price = SH.get(shop, "sprue"), SH.get(shop, "loss"), SH.get(shop, "price", m)
    if raw.known and sprue is not None:
        c.melt = (raw.low * (1 + sprue / 100), raw.high * (1 + sprue / 100))
    lost = [t for t, v in ((SH.METAL["density"][0], raw.low), (SH.METAL["price"][0], price), (SH.DATA["loss"][0], loss)) if v is None]
    if lost:
        c.lines.append(Line("Metal", None, None))
        c.missing += lost
    else:                                                      # el bebedero se vuelve a fundir: solo cuenta lo que no vuelve
        k = price * (1 + loss / 100)
        c.lines.append(Line("Metal", raw.low * k, raw.high * k, f"Precio del {_date(shop['metals'][m]['price'])}"))
    if sprue is None:
        c.missing.append(SH.DATA["sprue"][0])
    if r["stone"]:
        c.lines.append(Line("Piedras", stones, stones))
        if stones is None:
            c.missing.append("Precio de las piedras")
    for k, t in SH.TARIFFS.items():
        if (k == "set" and not r["stone"]) or (k == "plating" and not plating) or (k == "mark" and not mark):
            continue
        v = SH.get(shop, k)
        c.lines.append(Line(t, v, v))
        if v is None:
            c.missing.append(f"Tarifa: {t.lower()}")
    return c


def _date(f: dict) -> str:
    y = f["date"].split("-")
    return "/".join(reversed(y)) if len(y) == 3 else f["date"] or "día sin apuntar"

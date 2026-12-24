"""Metales de joyería y peso (sin Qt ni OCCT).

La ley (750, 925…) no fija la densidad: depende de con qué se alea. Por eso cada metal trae el **margen** de la tabla que cita
`assets/jewelry/metales.json`, y el peso sale como un margen. Con la densidad de la aleación del taller (`alloy`, en g/cm³) sale un solo número. Lo
que la tabla no dice queda sin peso: no se supone.
"""
from __future__ import annotations

import functools
import json
import math
import os
from dataclasses import dataclass

from textos import coma

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "jewelry", "metales.json")


@functools.lru_cache(1)
def _data() -> dict:
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)


def all_metals() -> list[dict]:
    return [dict(m) for m in _data()["metals"]]


def get(mid: str) -> dict:
    for m in _data()["metals"]:
        if m["id"] == mid:
            return dict(m)
    raise KeyError(mid)


@dataclass(frozen=True)
class Weight:
    """Gramos: de `low` a `high` (iguales si se sabe la aleación); None si no se sabe la densidad. `source` = de quién es la densidad."""
    low: float | None
    high: float | None
    source: str

    @property
    def known(self) -> bool:
        return self.low is not None

    def text(self) -> str:
        if self.low is None:
            return "Sin peso: falta la densidad de la aleación"
        a, b = (f"{coma(x):.2f}" for x in (self.low, self.high))
        return f"{a} g" if a == b else f"{a} – {b} g"


def weight(volume: float, mid: str, alloy: float | None = None) -> Weight:
    """El peso de `volume` mm³ de ese metal. `alloy` = densidad de la aleación del taller en g/cm³."""
    if not math.isfinite(volume) or volume < 0:
        raise ValueError("El volumen no es válido")
    m = get(mid)
    if alloy is not None:
        if type(alloy) not in (int, float) or not 1 < alloy < 25:
            raise ValueError("La densidad va en g/cm³ (la plata, unos 10; el platino, unos 20)")
        return Weight(volume * alloy / 1000, volume * alloy / 1000, "La aleación de tu taller")
    if not m["density"]:
        return Weight(None, None, "")
    lo, hi = m["density"]
    return Weight(volume * lo / 1000, volume * hi / 1000, _data()["source"]["name"])

"""Los materiales de partida para el cálculo de resistencia (D-552). Sin Qt.

Solo cifras de una norma, con su sitio, y siempre **propuestas**: la persona las confirma (`case.put`). Lo que cambia con la aleación, el estado o el fabricante se deja
vacío para que se mire en la ficha del material; no se rellena con un valor «típico»."""
from __future__ import annotations

import engineering.case as C

EC3 = "EN 1993-1-1, tabla 3.1 y 3.2.6 (hasta 40 mm de grueso)"
STEEL = {"young": (210000.0, "EN 1993-1-1, 3.2.6"), "poisson": (.3, "EN 1993-1-1, 3.2.6"), "density": (7.85, "EN 1991-1-1, tabla A.4")}
TABLE = {
    "S235": ("Acero S235", {**STEEL, "limit": (235.0, EC3)}, ""),
    "S275": ("Acero S275", {**STEEL, "limit": (275.0, EC3)}, ""),
    "S355": ("Acero S355", {**STEEL, "limit": (355.0, EC3)}, ""),
    "aluminio": ("Aluminio", {"young": (70000.0, "EN 1999-1-1, 3.2.5"), "poisson": (.3, "EN 1999-1-1, 3.2.5"), "density": (2.7, "EN 1999-1-1, 3.2.5")},
                 "Hasta dónde aguanta depende de la aleación y del tratamiento (6061-T6, 6082-T6…): míralo en la ficha de tu proveedor."),
    "otro": ("Otro", {}, "Míralo en la ficha del material. Si es una pieza impresa en 3D, aguanta menos entre capas y este cálculo no lo ve."),
}
YOURS = "Lo has puesto tú"


def take(c: dict, key: str) -> dict:
    """Otro caso con ese material y sus cifras propuestas, sin confirmar."""
    name, values, _note = TABLE[key]
    c = C.choose(c, name, "")
    for k in C.MATERIAL:
        v, src = values.get(k, (None, ""))
        c = C.put(c, "material", k, v, src)
    c["material"]["key"] = key
    return c


def confirm(c: dict) -> dict:
    """Otro caso con todo lo que tiene valor y fuente confirmado por la persona."""
    for k, x in C.clean(c)["material"]["values"].items():
        if k in C.MATERIAL and x["v"] is not None:
            c = C.put(c, "material", k, x["v"], x["source"] or YOURS, True)
    return c


def waiting(c: dict) -> bool:
    """¿Hay cifras puestas y sin confirmar?"""
    return any(x["v"] is not None and not x["ok"] for k, x in c["material"]["values"].items() if k in C.MATERIAL)

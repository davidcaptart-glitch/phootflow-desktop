"""Tornillería, tuercas, rodamientos e insertos, por medida (tanda 3: fichas 175, 176, 177 y 247). Sin ventana. Medidas en mm.

Una fila entra solo si coincide en dos fuentes publicadas; los insertos, con las del fabricante. Leídas el 29-12-2026 (`SOURCES`); las normas de pago no
se han leído. Fuera por eso: el rodamiento 626 (una sola fuente), los insertos M2,5 y M8 (sin tabla) y la tornillería de más de M10.
"""
from __future__ import annotations

import copy
import math

from sketch2d import model as M

from . import doc as D
from . import holes as HO
from . import store as ST
from . import threads as TH

SOURCES = {
    "screw": ("ISO 4762", ("https://www.fasten.it/es/norms/norm/din_en_iso_4762", "https://boltsparts.github.io/en/parts/standards/DIN912.html",
                           "https://torqbolt.com/din-912-socket-cap-screws-with-serration-dimensions-standards-specifications")),
    "nut": ("ISO 4032", ("https://wermac.org/bolts/dimensions_hex-nuts_across-flats-and-heights_din-iso.html",
                         "https://royasutton.github.io/omdl-snapshot/docs/html/omdl-v1.0/group__database__component__fastener__iso__4032.html")),
    "bearing": ("", ("https://www.igus.co.uk/ball-bearings/wiki/ball-bearing-dimension-table", "https://mrosupply.com/blog/ball-bearings-size-chart",
                     "https://uk.rs-online.com/web/p/ball-bearings/2867530", "https://uk.rs-online.com/web/p/ball-bearings/2850790",
                     "https://uk.rs-online.com/web/p/ball-bearings/2867811", "https://docs.rs-online.com/3dfa/0900766b8155d5af.pdf",
                     "https://kramp.com/shop-us/en/p/deep-groove-ball-bearing-8x16x4mm-ina-fag--688")),
    "insert": ("ruthex", ("https://www.3djake.com/ruthex/m2-m3-m4-m5-threaded-insert-assortment-box", "https://www.3djake.com/ruthex/threaded-inserts-m6-25-pieces",
                          "https://www.3djake.com/ruthex/hss-drill-bit-set-for-threaded-inserts")),
}
# tornillo de cabeza cilíndrica: ancho y alto de la cabeza, llave Allen y lo hondo de su hueco
CAPS = {"M3": (5.5, 3, 2.5, 1.3), "M4": (7, 4, 3, 2), "M5": (8.5, 5, 4, 2.5), "M6": (10, 6, 5, 3), "M8": (13, 8, 6, 4), "M10": (16, 10, 8, 5)}
# tuerca: entre caras y alto, los mayores
NUTS = {"M3": (5.5, 2.4), "M4": (7, 3.2), "M5": (8, 4.7), "M6": (10, 5.2), "M8": (13, 6.8), "M10": (16, 8.4)}
# rodamiento: por dentro, por fuera, ancho
BEARINGS = {"623": (3, 10, 4), "624": (4, 13, 5), "625": (5, 16, 5), "608": (8, 22, 7), "688": (8, 16, 5), "6000": (10, 26, 8), "6001": (12, 28, 8),
            "6200": (10, 30, 9), "6201": (12, 32, 10), "6202": (15, 35, 11)}
# inserto de latón que se mete en caliente: su agujero (la broca del fabricante), largo y pared mínima alrededor
INSERTS = {"M2": (3.2, 4, 1.3), "M3": (4, 5.7, 1.6), "M4": (5.6, 8.1, 2.1), "M5": (6.4, 9.5, 2.6), "M6": (8, 12.7, 3.3)}

KINDS = {"screw": "Tornillo", "nut": "Tuerca", "bearing": "Rodamiento"}
TABLES = {"screw": CAPS, "nut": NUTS, "bearing": BEARINGS}
LONGEST = 500.0


def _n(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def lip(name: str) -> float:
    """El paso que se deja detrás de un rodamiento: a media altura entre su agujero y su canto, para que solo apoye el aro de fuera. Es una cuenta nuestra."""
    d, wide, _b = BEARINGS[name]
    return (d + wide) / 2


def name_of(kind: str, size: str, length: float | None = None) -> str:
    if kind == "screw":
        return f"Tornillo {size} × {_n(length)} ISO 4762"
    return f"Tuerca {size} ISO 4032" if kind == "nut" else f"Rodamiento {size}"


def _fixed(sk: dict, ps: list) -> None:
    for p in ps:
        M.add_constraint(sk, "fixed", [p])


def _round(part: dict, z: float, op: str, long: float, *ds) -> None:
    """Un cilindro (o un tubo, con dos diámetros) que sube desde `z`."""
    sk = M.new_sketch()
    c = M.add_point(sk, 0, 0)
    _fixed(sk, [c])
    for d in ds:
        M.add_circle(sk, c, d / 2)
    D.add(part, "extrude", sketch=D.add(part, "sketch", plane="XY", offset=z, sketch=sk), op=op, distance=float(long))


def _hex(part: dict, z: float, op: str, long: float, flats: float, hole: float = 0.0) -> None:
    sk = M.new_sketch()
    r = flats / math.sqrt(3)
    ps = [M.add_point(sk, r * math.cos(math.radians(60 * k)), r * math.sin(math.radians(60 * k))) for k in range(6)]
    for a, b in zip(ps, ps[1:] + ps[:1]):
        M.add_line(sk, a, b)
    if hole:
        ps.append(M.add_point(sk, 0, 0))
        M.add_circle(sk, ps[-1], hole / 2)
    _fixed(sk, ps)
    D.add(part, "extrude", sketch=D.add(part, "sketch", plane="XY", offset=z, sketch=sk), op=op, distance=float(long))


def form(kind: str, size: str, length: float | None = None) -> dict:
    """La pieza, de pie sobre el suelo y sin hélice: el tornillo, con la punta abajo; su diámetro es el nominal."""
    if kind not in TABLES or size not in TABLES[kind]:
        raise ValueError("Esa medida no está en la tabla")
    if kind == "screw":
        if not isinstance(length, (int, float)) or not 1 <= length <= LONGEST:
            raise ValueError(f"El largo del tornillo va de 1 a {_n(LONGEST)} mm")
    doc = D.new_form(name_of(kind, size, length))
    p = D.first(doc)
    if kind == "bearing":
        d, wide, b = BEARINGS[size]
        _round(p, 0.0, "new", b, wide, d)
        return doc
    d = TH.find("M", size)["d"]
    if kind == "nut":
        s, m = NUTS[size]
        _hex(p, 0.0, "new", m, s, d)
        return doc
    dk, k, s, t = CAPS[size]
    _round(p, 0.0, "new", length, d)
    _round(p, length, "add", k, dk)
    _hex(p, length + k - t, "cut", t, s)
    return doc


def keep(cfg: str, kind: str, size: str, length: float | None = None) -> str:
    """El id de esa pieza entre las tuyas: la misma si ya estaba igual; si no, una nueva."""
    import re
    doc = form(kind, size, length)
    fid = re.sub(r"[^\w-]", "_", f"pieza-{kind}-{size}" + (f"x{length:g}" if kind == "screw" else ""))
    try:
        old = ST.STORE.read(ST.STORE.path_of(cfg, fid))
        if D.first(old)["features"] == D.first(D.clean(copy.deepcopy(doc)))["features"]:
            return fid
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        old = None
    if old is None:
        doc["id"] = fid                                        # la que tenga ese nombre y se haya cambiado, se deja como está
    ST.STORE.save(cfg, doc)
    return doc["id"]


def screw_of(fid: str | None, part: dict) -> dict | None:
    """La rosca de un tornillo hecho con `form` y sin cambiar, como la apuntaría el motor; se hace liso, así que él no la sabe."""
    import re
    m = re.fullmatch(r"pieza-screw-(M[\d_.,]+)x([\d_.]+)", fid or "")
    if not m or m[1] not in CAPS:
        return None
    long = float(m[2].replace("_", "."))
    if part["features"] != D.first(D.clean(form("screw", m[1], long)))["features"]:
        return None                                            # lo has cambiado: ya no se sabe
    r = TH.find("M", m[1])
    return {"label": HO.label({"kind": "M", "size": m[1], "pitch": r["pitch"]}), "left": False, "out": True, "r": r["d"] / 2, "at": [0.0, 0.0, 0.0], "n": [0.0, 0.0, 1.0],
            "from": 0.0, "to": long, "wall": ""}

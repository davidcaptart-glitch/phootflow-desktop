"""Colgantes, pendientes y pulseras como recetas de FORMS (sin Qt ni OCCT; D-383). Lo mismo que `rings` hace con el anillo, y se pide por ahí: `rings.clean`,
`values`, `base`, `title`, `stones_at`… miran `kind` y, si no es un anillo, vienen aquí.

    {"kind": "pendant" | "earrings" | "bracelet", "base": una de `BASES`, "metal", "size": mm de cadena o de muñeca, "stone", "setting", "groups": [la hilera],
     "body": {las medidas de su base}, "fit": {el asa, cómo se pone, o el cierre}, "hand", "extra"}

**Una pieza principal y sus piezas sueltas.** La principal (`base`) lleva la piedra, se sigue en FORMS y en SCULPT y se graba. Las sueltas (`others`: el asa, el
gancho, los eslabones) se funden aparte y las une el taller. `layout` dice cuántas hay de cada una y dónde van.

Ejes: X a la derecha, Y hacia arriba y Z hacia quien la mira. La muñeca va a lo largo de Y y la hilera de una pulsera queda delante. Lo que se da de partida es
un dibujo nuestro, **no un mínimo de taller**; lo que solo sabe el usuario (su cadena, su mano, lo que pesa el cierre) empieza vacío y se dice «sin comprobar».
"""
from __future__ import annotations

import copy
import functools
import json
import math

import numpy as np

from forms import doc as D
from forms import gems as GM
from forms import params as PA
from sketch2d import model as SK
from textos import coma

from . import heads as H
from . import metals as ME
from . import stones as ST

KINDS = {"pendant": "Colgante", "earrings": "Pendientes", "bracelet": "Pulsera"}
BASES = {"pendant": {"bezel": "Chatón", "prongs": "Garras", "medal": "Medalla", "bar": "Barra", "drop": "Gota", "blank": "Lisa"},
         "earrings": {"stud": "Botón", "hook": "Colgante", "hoop": "Aro", "long": "Largo", "blank": "Lisa"},
         "bracelet": {"open": "Abierta", "closed": "Cerrada", "links": "Eslabones", "plate": "Placa", "blank": "Lisa"}}
STONED = {"pendant": ("bezel", "prongs", "drop"), "earrings": ("stud", "hook", "long"), "bracelet": ()}
RIGID = ("open", "closed", "blank")
BAILS = {"drop": "Gota, con anilla", "hidden": "Escondida", "fixed": "Fija"}
FITS = {"post": "Palillo", "hook": "Gancho", "hoop": "Cierre de aro"}
PAIRS = {"mirror": "En espejo", "one": "Solo uno"}
BANDS = {"half_round": "Media caña", "flat": "Plana"}
OVAL = 1.2                                                     # una muñeca, vista de canto: cuánto más ancha que gruesa. Solo reparte el contorno que se mide con la cinta
#     medida: (de partida, de, a, cómo se dice)
DIMS = {
    ("pendant", "medal"): {"d": (16.0, 6, 60, "El diámetro"), "t": (1.4, 0.6, 6, "El grosor")},
    ("pendant", "bar"): {"w": (4.0, 1.5, 20, "El ancho"), "h": (24.0, 6, 70, "El alto"), "t": (1.8, 0.8, 8, "El grosor")},
    ("pendant", "drop"): {"h": (20.0, 10, 60, "El alto"), "wire": (1.5, 0.8, 5, "El hilo"), "t": (1.8, 0.8, 6, "El grosor")},
    ("pendant", "blank"): {"w": (14.0, 5, 60, "El ancho"), "h": (18.0, 5, 70, "El alto"), "t": (3.0, 1, 15, "El grosor")},
    ("earrings", "hoop"): {"d": (18.0, 8, 70, "El diámetro"), "wire": (2.2, 1.6, 6, "El grosor")},
    ("earrings", "long"): {"w": (1.8, 1, 8, "El ancho"), "h": (20.0, 6, 70, "El largo"), "t": (1.5, 0.8, 5, "El grosor")},
    ("earrings", "blank"): {"w": (9.0, 4, 40, "El ancho"), "h": (12.0, 4, 60, "El alto"), "t": (2.0, 0.8, 10, "El grosor")},
    **{("bracelet", b): {"width": (5.0, 1.5, 40, "El ancho"), "thick": (1.8, 0.8, 6, "El grosor"), "ease": (2.5, 0, 15, "La holgura")} for b in RIGID},
    ("bracelet", "links"): {"l": (10.4, 4, 30, "El largo del eslabón"), "w": (7.2, 3, 25, "El ancho del eslabón"), "wire": (1.6, 0.6, 5, "El hilo"), "ease": (20.0, 0, 60, "La holgura")}}
DIMS["bracelet", "open"] = {**DIMS["bracelet", "open"], "gap": (28.0, 8, 60, "La abertura")}
DIMS["bracelet", "plate"] = {**DIMS["bracelet", "links"], "l": (7.0, 3, 30, "El largo del eslabón"), "w": (5.0, 2.5, 25, "El ancho del eslabón"), "wire": (1.1, 0.6, 5, "El hilo"),
                             "pl": (34.0, 12, 60, "El largo de la placa"), "pw": (9.0, 5, 30, "El ancho de la placa"), "t": (1.4, 0.8, 5, "El grosor de la placa")}
FIT = {"pendant": {"h": (6.4, 2.5, 25, "El alto del asa"), "w": (2.4, 0.8, 15, "El ancho del asa"), "t": (0.7, 0.5, 3, "El grosor del asa"), "z": (0.0, -10, 10, "El asa, hacia delante o hacia atrás")},
       "earrings": {"wire": (0.8, 0.5, 1.6, "El grosor de lo que entra en la oreja"), "long": (10.0, 5, 16, "El largo del palillo"), "h": (18.0, 8, 40, "El alto del gancho")},
       "bracelet": {"clasp": (14.0, 0, 50, "El largo del cierre")}}
#      lo que solo sabe el usuario: (de, a, cómo se dice)
KNOWN = {"pendant": {"chain": (0.2, 20, "El grosor de tu cadena"), "end": (0.2, 30, "Lo más ancho del cierre de tu cadena")},
         "earrings": {"most": (0.1, 50, "Tu tope de peso en cada oreja")}, "bracelet": {"hand": (100, 350, "El contorno de la mano cerrada")}}
SIZE = {"pendant": (450.0, 300, 1200, "La cadena"), "earrings": (1.0, 1, 1, ""), "bracelet": (155.0, 90, 280, "El contorno de la muñeca")}
ROW = {"w": 2.0, "count": 9, "gap": 0.15}
SINK = 0.35                                                    # cuánto se mete un hilo redondo en la pieza que lo sujeta, de su grosor
PLAY = 0.15                                                    # mm libres alrededor de un hilo que pasa por otro
METIDA = 1.5                                                   # mm de aguja dentro de cada punta de un pendiente de aro


def ours(jewel: dict) -> bool:
    return jewel.get("kind", "ring") != "ring"


def _num(d: dict, k: str, spec: tuple, unit: str = " mm") -> float:
    v = d.get(k)
    start, lo, hi, what = spec
    v = start if v is None else v
    if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{what} va de {coma(lo):g} a {coma(hi):g}{unit}")
    return float(v)


def start(kind: str, base: str) -> dict:
    """La joya de partida de esa base."""
    return clean({"kind": kind, "base": base})


def clean(r: dict) -> dict:
    """Las elecciones completas. `ValueError` con lo que no vale; no toca lo que recibe."""
    from . import hand as HD
    kind, bases = r.get("kind"), BASES.get(r.get("kind"))
    if bases is None:
        raise ValueError(f"No conozco la joya «{kind}»")
    base = r.get("base") or next(iter(bases))
    if base not in bases:
        raise ValueError(f"No conozco la base «{base}»")
    metal = r.get("metal", "silver925")
    try:
        ME.get(metal)
    except KeyError:
        raise ValueError(f"No conozco el metal «{metal}»") from None
    body, fit = r.get("body") or {}, r.get("fit") or {}
    out = {"kind": kind, "base": base, "metal": metal, "size": _num(r, "size", SIZE[kind]), "stone": None, "setting": {"type": "none"}, "groups": [],
           "body": {k: _num(body, k, s) for k, s in DIMS.get((kind, base), {}).items()}, "fit": {k: _num(fit, k, s) for k, s in FIT[kind].items()}}
    b, f = out["body"], out["fit"]
    for k, (lo, hi, what) in KNOWN[kind].items():
        f[k] = None if fit.get(k) is None else _num(fit, k, (None, lo, hi, what), " g" if k == "most" else " mm")
    if base in STONED[kind]:
        _stone(r, out)
    elif r.get("stone"):
        raise ValueError(f"La base «{bases[base].lower()}» no lleva piedra central: se engasta en FORMS")
    if kind == "pendant":
        f["type"] = fit.get("type") or "drop"
        if f["type"] not in BAILS:
            raise ValueError(f"No conozco el asa «{f['type']}»")
        if hole(out) < 0.6:
            raise ValueError("El asa es tan baja que no le queda hueco")
        if base == "drop" and b["h"] < _outer(out) + b["wire"] + 3:
            raise ValueError("La gota es demasiado baja para su piedra")
    elif kind == "earrings":
        f["type"] = "hoop" if base == "hoop" else fit.get("type") or ("hook" if base == "hook" else "post")
        if f["type"] not in FITS or (f["type"] == "hoop") != (base == "hoop"):
            raise ValueError("Ese cierre no es de esta base")
        f["pair"] = fit.get("pair") or "mirror"
        if f["pair"] not in PAIRS:
            raise ValueError(f"No conozco «{f['pair']}»")
        if base == "hoop" and f["wire"] > b["wire"] - 0.6:
            raise ValueError("Lo que entra en la oreja tiene que ser más fino que el aro")
    elif base in RIGID:
        b["type"] = body.get("type") or "half_round"
        if b["type"] not in BANDS:
            raise ValueError(f"No conozco el aro «{b['type']}»")
        out["groups"] = _row(r.get("groups"), out)
    else:
        if b["wire"] * 2 + 0.4 > b["w"] or b["l"] <= b["w"] or b["l"] - 2 * b["wire"] < 2 * b["wire"] + PLAY:
            raise ValueError("Ese eslabón no deja pasar al siguiente: hazlo más largo, más ancho o de hilo más fino")
        if base == "plate" and b["pw"] < 3 * b["wire"] + 2:
            raise ValueError("La placa es muy estrecha para sus agujeros")
        if count(out) < 4:
            raise ValueError("Con esas medidas no caben ni cuatro eslabones")
        out["groups"] = []
    if r.get("groups") and not out["groups"]:
        raise ValueError("Esta base no lleva hilera: se engasta en FORMS")
    if r.get("hand") and (hand := HD.clean(r["hand"])):
        out["hand"] = hand
    if r.get("extra") and (extra := HD.clean_extra(r["extra"])):
        out["extra"] = extra
    return out


def _stone(r: dict, out: dict) -> None:
    base, st = out["base"], r.get("setting") or {}
    s = out["stone"] = ST.clean(r.get("stone") or {"w": {"pendant": 6.0, "earrings": 4.5}[out["kind"]] if base != "long" else 3.0})
    kind = {"bezel": "bezel", "prongs": "prongs", "drop": "bezel", "long": "bezel"}.get(base) or (st.get("type") if st.get("type") in ("prongs", "bezel") else "bezel")
    if s["cut"] not in ("brilliant", "oval"):
        raise ValueError(f"El engaste para la talla {ST.CUTS[s['cut']]['name'].lower()} aún no está: de momento, brillante redondo y oval")
    if s["cut"] == "oval" and base in ("drop", "long"):
        raise ValueError("Esta base lleva una piedra redonda")
    same = st if st.get("type") == kind else {"air": st.get("air")}
    out["setting"] = H.clean(kind, {**same, "air": same.get("air") if same.get("air") is not None else 0.8}, s)
    if out["kind"] == "earrings" and out["setting"]["air"] < BRIDGE["r"] + BRIDGE["z"]:
        raise ValueError("La piedra tiene que quedar más separada: por detrás pasa la barrita del palillo")


def _row(groups, out: dict) -> list[dict]:
    got = [g for g in groups or [] if isinstance(g, dict)]
    if len(got) > 1 or any(g.get("kind", "row") != "row" for g in got):
        raise ValueError("Una pulsera rígida lleva una hilera; lo demás se engasta en FORMS")
    if not got:
        return []
    g = got[0]
    s = ST.clean({"w": ROW["w"], **(g.get("stone") or {})})
    n = g.get("count", ROW["count"])
    if s["cut"] != "brilliant":
        raise ValueError("De momento, en una hilera solo hay brillante redondo")
    if type(n) is not int or not 1 <= n <= 60:
        raise ValueError("La hilera lleva de 1 a 60 gemas")
    one = {"id": str(g.get("id") or "g1"), "kind": "row", "side": "both", "at": 0.0, "stone": s, "count": n, "gap": H.number(g, "gap", ROW["gap"])}
    if _spread({**out, "groups": [one]}) is None:
        raise ValueError("Tantas gemas no caben delante: pon menos o más pequeñas")
    return [one]


# ------------------------------------------------------------------ cuentas cortas
def hole(r: dict) -> float:
    """mm libres dentro del asa: lo que puede pasar por ella."""
    f = r["fit"]
    return 0.42 * f["h"] if f["type"] == "drop" else f["h"] - 2 * f["t"]


def _outer(r: dict) -> float:
    """Del centro de la piedra al canto de su engaste, hacia arriba."""
    return H.half(r["stone"], r["setting"])[1] + r["setting"].get("wall", 0.0)


_FLAT = (OVAL - 1) / (math.sqrt(2) - 1)                         # radio grande menos chico, en medios gruesos


def wrist(mm: float) -> tuple[float, float]:
    """Medio ancho y medio grueso de una muñeca de ese contorno."""
    big, small = radii(mm)
    more = (big - small) * math.sqrt(0.5)
    return small + more, big - more


def radii(mm: float) -> tuple[float, float]:
    """Una muñeca es un óvalo de cuatro centros: arcos de 90°, los de delante y detrás de radio grande y los de los lados de radio chico. Su contorno es
    exacto, π × (grande + chico), y el de una pulsera con holgura, ese + 2π × holgura."""
    k = mm / (math.pi * (2 * OVAL + _FLAT * (1 - math.sqrt(2))))
    small = k * (OVAL - _FLAT * math.sqrt(0.5))
    return small + k * _FLAT, small


def within(r: dict, p) -> bool:
    """¿Ese punto está en la cara de dentro de una pulsera rígida?"""
    v = values(r)
    x, z, c = abs(p[0]), abs(p[2]), v["centro"]
    d = math.hypot(x, z + c) - v["radio_frente"] if z + c >= x else math.hypot(x - c, z) - v["radio_lado"]
    return d < 0.1 * v["grueso"]


def around(r: dict) -> float:
    """mm de contorno por dentro de una pulsera rígida."""
    return r["size"] + 2 * math.pi * r["body"]["ease"]


def pitch(r: dict) -> float:
    """Lo que alarga cada eslabón."""
    return r["body"]["l"] - 2 * r["body"]["wire"]


def fixed(r: dict) -> float:
    """Lo que ocupan el cierre y la placa."""
    b = r["body"]
    return r["fit"]["clasp"] + (b["pl"] - 2 * edge(r) - b["wire"] if r["base"] == "plate" else 0.0)


def edge(r: dict) -> float:
    """Del borde de la placa al centro de su agujero."""
    return 1.5 * r["body"]["wire"] + 1.0


def count(r: dict) -> int:
    """Cuántos eslabones salen para esa muñeca."""
    n = round((r["size"] + r["body"]["ease"] - fixed(r)) / pitch(r))
    return n - n % 2 if r["base"] == "plate" else n            # con placa, los mismos a cada lado


def closed(r: dict) -> float:
    """mm de la pulsera de eslabones ya cerrada."""
    return count(r) * pitch(r) + fixed(r)


def many(r: dict) -> int:
    """Cuántas piezas principales lleva la joya."""
    return count(r) if r["base"] == "links" else 2 if r["kind"] == "earrings" and r["fit"]["pair"] == "mirror" else 1


def title(r: dict) -> str:
    b = r["base"]
    if r["kind"] == "pendant":
        return {"bezel": "Colgante de chatón", "prongs": "Colgante de garras", "medal": "Medalla", "bar": "Colgante de barra", "drop": "Colgante de gota", "blank": "Colgante liso"}[b]
    if r["kind"] == "earrings":
        what = {"stud": "de botón", "hook": "colgantes", "hoop": "de aro", "long": "largos", "blank": "lisos"}[b]
        return f"Pendientes {what}" if r["fit"]["pair"] == "mirror" else "Pendiente " + {"colgantes": "colgante", "largos": "largo", "lisos": "liso"}.get(what, what)
    return {"open": "Pulsera abierta", "closed": "Pulsera cerrada", "links": "Pulsera de eslabones", "plate": "Pulsera con placa", "blank": "Pulsera lisa"}[b]


# ------------------------------------------------------------------ medidas con nombre
def _put(params: dict, items: dict) -> None:
    params.update({k: {"expr": v} if isinstance(v, str) else {"value": float(v)} for k, v in items.items()})


def measure(r: dict, cast: dict | None) -> dict:
    """Las medidas de la pieza principal, con el nombre que llevan en FORMS."""
    p, b, f, base = {}, r["body"], r["fit"], r["base"]
    _put(p, {"pulido": cast["out"] if cast else 0.0})
    if r["stone"]:
        st, n = r["setting"], H.Names(p)
        _put(p, {"radio": 0.0, "grueso": 0.0})
        H.measures(n, r["stone"], st, cast, 0.0)
        _put(p, {"base": 0.0, "alto": "aire+culata+filetin/2"})          # de pie sobre un plano, no sobre un aro
        up = "largo" if r["stone"]["cut"] == "oval" and not st["across"] else "piedra"
        _put(p, {"arriba": f"{up}/2+pared" if st["type"] == "bezel" else f"{up}/2+garra", "medio": "(base+borde)/2" if st["type"] == "bezel" else "0.4*alto"})
    if base in ("medal", "blank") and r["kind"] != "bracelet":
        w, h = (b["d"], b["d"]) if base == "medal" else (b["w"], b["h"])
        _put(p, {"ancho": w, "largo_pieza": h, "fondo": b["t"], "arriba": "largo_pieza/2", "medio": "fondo/2", "canto": "min(0.2*fondo, 0.4)" if base == "medal" else "0.25*fondo"})
    elif base == "bar":
        _put(p, {"ancho": b["w"], "largo_pieza": b["h"], "fondo": b["t"], "arriba": "largo_pieza/2", "medio": "fondo/2", "canto": "min(0.15*fondo, 0.4)"})
    elif base == "drop":
        _put(p, {"hilo": b["wire"], "fondo": b["t"], "largo_pieza": b["h"], "abajo_r": "piedra/2+pared-0.25", "arriba_r": "max(0.6, 0.12*abajo_r)",
                 "cima": "largo_pieza-abajo_r-hilo-hilo-arriba_r", "arriba": "cima+arriba_r+hilo", "medio": "fondo/2"})
    elif base == "long":
        _put(p, {"ancho": b["w"], "largo_pieza": b["h"], "fondo": b["t"], "engaste": "arriba", "cima": "engaste-0.25+largo_pieza"})
    elif base == "hoop":
        _put(p, {"diametro": b["d"], "hilo": b["wire"], "aguja": f["wire"], "abertura_grados": 40.0})
    elif r["kind"] == "bracelet" and base in RIGID:
        big, small = radii(1.0)
        _put(p, {"muneca": r["size"], "holgura": b["ease"], "ancho": b["width"], "grueso": b["thick"], "radio_frente": f"muneca*{big!r}+holgura", "radio_lado": f"muneca*{small!r}+holgura",
                 "centro": "(radio_frente-radio_lado)*sqrt(0.5)",
                 "canto": "max(0.3*grueso, grueso-0.45*ancho)", "alto_lomo": "grueso-canto+pulido", "medio_lomo": "ancho/2+pulido", "curva": "(alto_lomo**2+medio_lomo**2)/(2*alto_lomo)"})
        if base == "open":
            _put(p, {"abertura": b["gap"]})
    elif base == "links":
        _put(p, _link(r))
    elif base == "plate":
        _put(p, {"placa_largo": b["pl"], "placa_ancho": b["pw"], "fondo": b["t"], "agujero": b["wire"] + 2 * PLAY + 0.3, "borde": edge(r), "esquina": "min(0.25*placa_ancho, 2)"})
    if r["kind"] == "pendant":
        _put(p, {"asa_grueso": f["t"], "asa_alto": f["h"], "asa_z": f["z"]})
        if f["type"] == "drop":
            _put(p, {"anilla_hilo": max(0.8, f["t"]), "anilla": f"{ring_in(r)!r}"})
        else:
            _put(p, {"hueco": "asa_alto-2*asa_grueso"})
    elif r["kind"] == "earrings" and base != "hoop":
        if f["type"] == "hook":
            _put(p, {"anilla_hilo": 0.8, "anilla": 2.0})
        else:
            _put(p, {"palillo": f["wire"], "palillo_largo": f["long"]})
    return p


def ring_in(r: dict) -> float:
    """El hueco de la anilla de un colgante: que quepan el asa y algo de juego."""
    return round(max(2.0, 0.6 * r["fit"]["w"] + 2 * r["fit"]["t"] * 0.5 + 2 * PLAY), 3)


def _link(r: dict) -> dict:
    b = r["body"]
    return {"eslabon_largo": b["l"], "eslabon_ancho": b["w"], "hilo": b["wire"], "giro_r": "(eslabon_ancho-hilo)/2", "recto": "eslabon_largo-eslabon_ancho"}


@functools.lru_cache(512)
def _values(key: str) -> dict:
    r, cast = json.loads(key)
    return PA.resolve(measure(r, cast))


def values(r: dict, cast: dict | None = None) -> dict[str, float]:
    bare = lambda s: s and {k: v for k, v in s.items() if k != "gem"}  # noqa: E731
    return dict(_values(json.dumps([{**{k: r[k] for k in ("kind", "base", "size", "setting", "body", "fit")}, "stone": bare(r["stone"])}, cast], sort_keys=True)))


# ------------------------------------------------------------------ dibujar con las operaciones de FORMS
class Pen:
    """Una pieza de FORMS que se va dibujando. Cada trozo empieza un cuerpo (`body` = "") o se suma a uno."""

    def __init__(self, name: str, material: str, params: dict, kind: str = ""):
        self.kind = kind
        self.part = D.new_part(name)
        self.part["material"] = material
        self.part["params"] = params
        self.vals = D.values(self.part)

    def _op(self, body: str, cut: bool = False) -> dict:
        return {"op": "cut" if cut else "add", "body": body} if body else {"op": "new"}

    def spin(self, name, plane, pts, a, b, body="", cut=False, offset=None, **kw) -> str:
        """Un contorno de rectas girado alrededor de la línea `a`–`b` de su plano."""
        d = H.Draw(self.vals)
        d.path([d.pt(*p) for p in pts])
        axis = SK.add_line(d.sk, d.pt(*a, construction=True), d.pt(*b, construction=True), construction=True)
        return H.revolve(self.part, name, plane, d, axis, offset=offset, **self._op(body, cut), **kw)

    def rod(self, name, plane, a, b, r, body="", cut=False, offset=None) -> str:
        """Una varilla recta de `a` a `b`, que van a lo largo de un eje del plano."""
        flat = a[1] == b[1]
        q = [(p[0], f"({p[1]})+{r}") if flat else (f"({p[0]})+{r}", p[1]) for p in (b, a)]
        return self.spin(name, plane, [a, b, *q], a, b, body, cut, offset)

    def wire(self, name, plane, c, r_big, r, along, body="", cut=False, offset=None, angle=None, flip=False) -> str:
        """Un hilo redondo que da la vuelta (o parte) alrededor de un eje del plano que pasa por `c`: `along` = «x» o «y»."""
        d = H.Draw(self.vals)
        at = (c[0], f"({c[1]})+{r_big}") if along == "x" else (f"({c[0]})+{r_big}", c[1])
        k = SK.add_circle(d.sk, d.pt(*at, construction=True), d.value(r))
        SK.add_dim(d.sk, "diameter", [k], value={"expr": f"2*({r})"}, driving=True)
        far = (f"({c[0]})+5", c[1]) if along == "x" else (c[0], f"({c[1]})+5")
        ends = [d.pt(*c, construction=True), d.pt(*far, construction=True)]
        axis = SK.add_line(d.sk, *(ends[::-1] if flip else ends), construction=True)
        return H.revolve(self.part, name, plane, d, axis, offset=offset, **self._op(body, cut), **({} if angle is None else {"angle": angle}))

    def slab(self, name, plane, draw, offset, distance, body="", cut=False) -> str:
        """Un dibujo con grosor. `draw(d)` lo dibuja."""
        d = H.Draw(self.vals)
        draw(d)
        return D.add(self.part, "extrude", sketch=D.add(self.part, "sketch", plane=plane, sketch=d.sk, name=name, offset=offset), distance=distance, name=name, **self._op(body, cut))

    def join(self, body, tools, name) -> str:
        D.add(self.part, "combine", op="union", target=body, tools=tools, name=name)
        return body


def drop_shape(d: H.Draw, u: int, c1: tuple, r1: str, c2: tuple, r2: str, axis: str) -> None:
    """El contorno que envuelve dos círculos (uno grande `c1` y uno pequeño `c2`): una gota. `axis` = por qué eje del plano van sus centros; `u` = ±1, hacia dónde
    queda el pequeño."""
    k = "x" if axis == "x" else "y"
    s = f"(({r1})-({r2}))/abs(({c2[k == 'y']})-({c1[k == 'y']}))"
    co = f"sqrt(1-({s})**2)"

    def at(c, r, side):
        along, across = f"+({r})*({u})*({s})", f"+({side})*({r})*{co}"
        return d.pt(f"({c[0]}){along if k == 'x' else across}", f"({c[1]}){across if k == 'x' else along}")
    a1, b1, a2, b2 = at(c1, r1, 1), at(c1, r1, -1), at(c2, r2, 1), at(c2, r2, -1)
    # el arco del grande va por el lado contrario al pequeño
    ccw = (u < 0) == (k == "x")
    SK.add_arc(d.sk, d.pt(*c1, construction=True), b1, a1, ccw=ccw)
    SK.add_line(d.sk, a1, a2)
    SK.add_arc(d.sk, d.pt(*c2, construction=True), a2, b2, ccw=ccw)
    SK.add_line(d.sk, b2, b1)


BRIDGE = {"r": 0.45, "z": 0.0}                                 # la barrita de detrás, que sujeta el palillo


def base(r: dict, name: str = "", cast: dict | None = None) -> dict:
    """La pieza principal como pieza de FORMS."""
    p = Pen(name or title(r), ME.get(r["metal"])["name"], measure(r, cast), r["kind"])
    b, kind, st = r["base"], r["kind"], r["setting"]
    body = ""
    if r["stone"]:
        seat = cast["seat"] if cast else ""
        body = H.head(p.part, p.vals, H.Names(p.part["params"]), st, bool(cast), seat=seat)
    if kind == "bracelet":
        return _bracelet(p, r, cast)
    if b in ("medal", "blank"):
        body = _pad(p, b == "blank")
    elif b == "bar":
        body = p.slab("Barra", "XY", _corners("ancho/2+pulido", "-largo_pieza/2-pulido", "largo_pieza/2+pulido", "min(0.25*ancho, 1)"), "-pulido", "fondo+2*pulido")
        _soft(p, body)
    elif b == "drop":
        c = (("0", "0"), "0", "cima")
        q = p.slab("Gota", "XY", lambda d: drop_shape(d, 1, c[0], "abajo_r+hilo+pulido", ("0", c[2]), "arriba_r+hilo+pulido", "y"), "-pulido", "fondo+2*pulido")
        p.slab("Hueco de la gota", "XY", lambda d: drop_shape(d, 1, c[0], "abajo_r-pulido", ("0", c[2]), "arriba_r-pulido", "y"), "-pulido-1", "fondo+2*pulido+2", q, True)
        p.join(body, [q], "Unir la gota")
    elif b == "long":
        q = p.slab("Barra", "XY", _corners("ancho/2+pulido", "engaste-0.25", "cima+pulido", "0.3*ancho", True), "-pulido", "fondo+2*pulido")
        p.join(body, [q], "Unir la barra")
    elif b == "hoop":
        return _hoop(p)
    tools = []
    if st["type"] == "prongs" and (kind == "pendant" or r["fit"]["type"] == "hook"):       # entre las garras no hay de dónde coger: una varilla desde la galería
        tools.append(p.rod("Soporte de la anilla", "YZ", ("0.3*piedra", _rail_z(p.vals)), ("arriba+0.3", _rail_z(p.vals)), "(0.5*garra+pulido)"))
        p.part["params"]["medio"] = {"expr": _rail_z(p.vals)}
        p.vals = D.values(p.part)
    if kind == "pendant":
        tools += _bail_on(p, r)
    elif r["fit"]["type"] == "hook":
        tools.append(_loop(p))
    else:
        tools += _post(p, r)
    p.join(body, tools, "Unir")
    if r["stone"] and not ("across" in st and st["type"] == "bezel"):       # el chatón oval ya trae su sitio
        H.seat(p.part, p.vals, H.Names(p.part["params"]), st["type"], cast["seat"] if cast else "", across=st.get("across"))
    return p.part


def _rail_z(v: dict) -> str:
    return "0.55*alto" if v["alto"] > 2.2 * v["garra"] + v["filetin"] else "0"


def _corners(half: str, lo: str, hi: str, r: str, top_only: bool = False):
    """Un rectángulo de pie con las esquinas redondas (con `top_only`, solo las de arriba)."""
    def draw(d):
        arc = lambda c, a, b: SK.add_arc(d.sk, d.pt(*c, construction=True), a, b)  # noqa: E731
        a, b = d.pt(half, f"({hi})-{r}"), d.pt(f"({half})-{r}", hi)
        c, e = d.pt(f"{r}-({half})", hi), d.pt(f"-({half})", f"({hi})-{r}")
        arc((f"({half})-{r}", f"({hi})-{r}"), a, b)
        SK.add_line(d.sk, b, c)
        arc((f"{r}-({half})", f"({hi})-{r}"), c, e)
        if top_only:
            f, g = d.pt(f"-({half})", lo), d.pt(half, lo)
            SK.add_line(d.sk, e, f)
            SK.add_line(d.sk, f, g)
            SK.add_line(d.sk, g, a)
            return
        f, g = d.pt(f"-({half})", f"({lo})+{r}"), d.pt(f"{r}-({half})", lo)
        h, i = d.pt(f"({half})-{r}", lo), d.pt(half, f"({lo})+{r}")
        SK.add_line(d.sk, e, f)
        arc((f"{r}-({half})", f"({lo})+{r}"), f, g)
        SK.add_line(d.sk, g, h)
        arc((f"({half})-{r}", f"({lo})+{r}"), h, i)
        SK.add_line(d.sk, i, a)
    return draw


def _soft(p: Pen, body: str) -> None:
    """Mata los dos cantos de una chapa: el de delante y el de atrás."""
    sk = next(f for f in p.part["features"] if f["id"] == D.get(p.part, body)["sketch"])["sketch"]
    e = next(x["id"] for x in sk["entities"] if x["type"] == "line")                       # con uno basta: los demás siguen tangentes
    D.add(p.part, "chamfer", distance="canto", edges=[{"a": {"names": [f"{body}/side/{e}"]}, "b": {"names": [f"{body}/{k}"]}} for k in ("start", "end")], body=body, name="Matar los cantos")


def _pad(p: Pen, soft: bool) -> str:
    """La medalla, redonda, o la base lisa: una pastilla de esquinas muy redondas para seguirla en FORMS o en SCULPT."""
    if soft:
        b = p.slab("Base lisa", "XY", _corners("ancho/2+pulido", "-largo_pieza/2-pulido", "largo_pieza/2+pulido", "0.45*min(ancho, largo_pieza)"), "-pulido", "fondo+2*pulido")
        _soft(p, b)
        return b
    w = "ancho/2+pulido"
    return p.spin("Medalla", "YZ", [("0", "-pulido"), (f"{w}-canto", "-pulido"), (w, "canto-pulido"), (w, "fondo+pulido-canto"), (f"{w}-canto", "fondo+pulido"), ("0", "fondo+pulido")], ("0", "0"), ("0", "1"))


LEVEL = {"pendant": "medio+asa_z"}                               # a qué altura del grosor va la anilla


def ring_y() -> str:
    """Dónde va el centro de la anilla de arriba."""
    return f"arriba+anilla/2+anilla_hilo*{0.5 - SINK}"


def _loop(p: Pen) -> str:
    return p.wire("Anilla", "YZ", (ring_y(), LEVEL.get(p.kind, "medio")), "(anilla+anilla_hilo)/2", "anilla_hilo/2+pulido", "y")


def _bail_on(p: Pen, r: dict) -> list[str]:
    """Lo del asa que va en la pieza: su anilla, o el asa entera si es fija o escondida."""
    if r["fit"]["type"] == "drop":
        return [_loop(p)]
    y, z = bail_at(r)
    return [p.wire("Asa", "XY", ("0", y), "(hueco+asa_grueso)/2", "asa_grueso/2+pulido", "x", offset=z)]


def bail_at(r: dict) -> tuple[str, str]:
    """El centro del hueco del asa de esta joya: (y, z)."""
    if r["fit"]["type"] == "drop":
        return f"{ring_y()}+anilla/2-{PLAY}+asa_bajo_r+asa_centro", LEVEL["pendant"]
    if r["fit"]["type"] == "fixed":
        return f"arriba+hueco/2+asa_grueso*{1 - SINK}", "medio+asa_z"
    edge = {"bezel": "pared/2", "prongs": "garra+0.5*piedra-pie_x"}.get(r["setting"]["type"], "max(asa_grueso, 0.12*largo_pieza)")
    if r["base"] == "drop":
        edge = "hilo/2"
    if "across" in r["setting"] and r["setting"]["type"] == "prongs":
        edge = "garra+par1_piedra/2-par1_pie_x"
    return f"arriba-{edge}", f"asa_grueso*{SINK}-(hueco+asa_grueso)/2-asa_grueso/2"


def _post(p: Pen, r: dict) -> list[str]:
    """El palillo de la oreja, por detrás y donde pesa: en el centro del engaste, con una barrita que lo sujeta, o arriba."""
    out, y, z = [], post_y(r), "0"
    if r["stone"] and r["base"] != "long":
        far = f"{'largo' if r['setting'].get('across') else 'piedra'}/2+pared/2" if r["setting"]["type"] == "bezel" else "0.42*piedra"
        out.append(p.rod("Barrita de detrás", "XY", (f"-({far})", "0"), (far, "0"), f"({BRIDGE['r']}+pulido)", offset=BRIDGE["z"]))
    return [*out, p.rod("Palillo", "YZ", (y, "0.3" if not r["stone"] or r["base"] == "long" else z), (y, "-palillo_largo"), "(palillo/2+pulido)")]


def post_y(r: dict) -> str:
    return "0" if r["stone"] and r["base"] != "long" else "cima-1.5*ancho" if r["base"] == "long" else "0.25*largo_pieza"


def _hoop(p: Pen) -> dict:
    """El aro de la oreja, abierto por arriba, con un agujero en cada punta: en uno se suelda la aguja y en el otro entra."""
    g = p.wire("Aro", "YZ", ("0", "0"), "(diametro-hilo)/2", "hilo/2+pulido", "y", angle="360-abertura_grados")
    D.add(p.part, "rotate", turns=[{"axis": "Z", "angle": "abertura_grados/2"}], about=[0, 0, 0], body=g, name="La abertura, arriba")
    D.add(p.part, "combine", op="subtract", target=g, tools=[_needle(p, f"{PLAY / 2}-pulido", "+1")], name="Agujeros de la aguja")
    return p.part


def _needle(p: Pen, more: str, deep: str = "") -> str:
    """La aguja que cierra el aro, curva como él y metida `METIDA` mm en cada punta."""
    ang = f"abertura_grados+({METIDA}{deep})*360/(pi*(diametro-hilo))*2"
    n = p.wire("Aguja", "YZ", ("0", "0"), "(diametro-hilo)/2", f"(aguja/2+{more})", "y", angle=ang)
    D.add(p.part, "rotate", turns=[{"axis": "Z", "angle": f"-({ang})/2"}], about=[0, 0, 0], body=n, name="La aguja, en su sitio")
    return n


# ------------------------------------------------------------------ pulseras
def _bracelet(p: Pen, r: dict, cast: dict | None) -> dict:
    b = r["base"]
    if b == "links":
        return _link_part(p)
    if b == "plate":
        d = lambda q: _plate(q)  # noqa: E731
        body = p.slab("Placa", "XY", d, "-pulido", "fondo+2*pulido")
        for s in ("1", "-1"):
            x = f"({s})*(placa_largo/2-borde)"
            p.rod("Agujero", "XZ", (x, "-1-pulido"), (x, "fondo+1+pulido"), "(agujero/2-pulido)", body, True)
        return p.part
    front = _side(p, r["body"]["type"], "Por delante", "radio_frente", "YZ", 1)
    rest = [_side(p, r["body"]["type"], t, rad, pl, s) for t, rad, pl, s in (("Por un lado", "radio_lado", "XY", 1), ("Por detrás", "radio_frente", "YZ", -1), ("Por el otro lado", "radio_lado", "XY", -1))]
    body = p.join(front, rest, "Unir el aro")
    if b == "open":
        x = "(abertura/2-pulido)"
        p.slab("Abertura", "XZ", lambda q: q.path([q.pt(f"-{x}", "-2*radio_frente-9"), q.pt(x, "-2*radio_frente-9"), q.pt(x, "0"), q.pt(f"-{x}", "0")]), "-ancho/2-pulido-1", "ancho+2*pulido+2", body, True)
    for g in r["groups"]:
        fid = next(f["id"] for f in p.part["features"] if f["id"] == body)
        edge_ = next(e["id"] for e in p.part["features"][0]["sketch"]["entities"] if e["type"] == ("arc" if r["body"]["type"] == "half_round" else "line")
                     and (r["body"]["type"] == "half_round" or _top_line(p.part["features"][0]["sketch"], e)))
        at = _spread(r, cast)
        m = {"make": {"polish": cast["out"], "extra": cast["extra"], "seat": cast["seat"]}} if cast else {}
        one = at[0]
        D.add(p.part, "gems", face={"names": [f"{fid}/side/{edge_}"]}, start=[float(one["p"][0]), 0.0, float(one["p"][1])], d=[float(one["d"][0]), 0.0, float(one["d"][1])], count=g["count"],
              w=g["stone"]["w"], gap=g["gap"], hold="beads", gem=g["stone"].get("gem", "diamond"), stone={k: g["stone"][k] for k in ("table", "crown", "pavilion", "girdle")}, name="Hilera", **m)
    return p.part


def _side(p: Pen, kind: str, name: str, rad: str, plane: str, s: int) -> str:
    """Un cuarto del óvalo, girado alrededor de su centro. `plane` YZ = delante o detrás; XY = los lados; `s` = hacia qué lado."""
    d, w, x = H.Draw(p.vals), "(ancho/2+pulido)", plane == "XY"
    c = f"({-s if not x else s})*centro"                       # dónde está su centro, en Z o en X
    at = lambda y, far: d.pt(*((f"{c}+({s})*({far})", y) if x else (y, f"{c}+({s})*({far})")))  # noqa: E731
    lo, hi = f"{rad}-pulido", f"{rad}+grueso+pulido"
    if kind == "flat":
        d.path([at(f"-{w}", lo), at(w, lo), at(w, hi), at(f"-{w}", hi)])
    else:
        g, h, e, f = at(f"-{w}", lo), at(w, lo), at(w, f"{rad}+canto"), at(f"-{w}", f"{rad}+canto")
        for i, j in ((f, g), (g, h), (h, e)):
            SK.add_line(d.sk, i, j)
        o = (f"{c}+({s})*({hi}-curva)", "0") if x else ("0", f"{c}+({s})*({hi}-curva)")
        SK.add_arc(d.sk, d.pt(*o, construction=True), e, f, ccw=(s > 0) != x)
    ends = [(c, "0"), (c, "1")] if x else [("0", c), ("1", c)]
    axis = SK.add_line(d.sk, *(d.pt(*q, construction=True) for q in ends), construction=True)
    b = H.revolve(p.part, name, plane, d, axis, op="new", angle=90)
    D.add(p.part, "rotate", turns=[{"axis": "Y", "angle": -45}], about=[{"expr": c}, 0, 0] if x else [0, 0, {"expr": c}], body=b, name=name + ", en su sitio")
    return b


def _top_line(sk: dict, e: dict) -> bool:
    pts = {x["id"]: x["p"] for x in sk["entities"] if x["type"] == "point"}
    top = max(q[1] for q in pts.values())
    return all(abs(pts[e[k]][1] - top) < 1e-9 for k in ("a", "b"))


def _plate(d: H.Draw) -> None:
    h, w, r = "(placa_largo/2+pulido)", "(placa_ancho/2+pulido)", "esquina"
    _corners(h, f"-{w}", w, r)(d)


def _link_part(p: Pen) -> dict:
    """Un eslabón: dos rectas y dos medias vueltas del mismo hilo, tumbado a lo largo de X."""
    r = "hilo/2+pulido"
    a = p.rod("Hilo", "XY", ("-recto/2", "giro_r"), ("recto/2", "giro_r"), f"({r})")
    p.rod("Hilo", "XY", ("-recto/2", "-giro_r"), ("recto/2", "-giro_r"), f"({r})", a)
    p.wire("Media vuelta", "YZ", ("0", "0"), "giro_r", r, "y", a, offset="recto/2", angle=180, flip=True)
    p.wire("Media vuelta", "YZ", ("0", "0"), "giro_r", r, "y", a, offset="-recto/2", angle=180)
    return p.part


def _spread(r: dict, cast: dict | None = None) -> list[dict] | None:
    """Los sitios de la hilera de una pulsera, de izquierda a derecha por delante: {"p" = (x, z), "n", "d"}. None si no caben en el arco de delante."""
    g, v = r["groups"][0], values(r, cast)
    rad, c = v["radio_frente"] + v["grueso"] + v["pulido"], -v["centro"]
    step = 2 * math.asin(min(1.0, (g["stone"]["w"] + g["gap"]) / 2 / rad))
    if step * g["count"] / 2 > math.radians(42):
        return None
    out = []
    for i in range(g["count"]):
        t = (i - (g["count"] - 1) / 2) * step
        n = np.array([math.sin(t), math.cos(t)])
        out.append({"p": rad * n + [0, c], "n": n, "d": np.array([n[1], -n[0]])})
    return out


# ------------------------------------------------------------------ las piezas sueltas
def others(r: dict, cast: dict | None = None) -> list[dict]:
    """Las que no van con la principal: [{"id", "name", "part"}]. Lo comprado (la cadena, la mariposa, el cierre) no está: ni se dibuja como pieza ni se funde."""
    metal, f, out = ME.get(r["metal"])["name"], r["fit"], []
    pol = cast["out"] if cast else 0.0
    if r["kind"] == "pendant" and f["type"] == "drop":
        p = Pen("Asa", metal, _bail_measure(r, pol))
        z = "-asa_ancho/2-pulido"
        b = p.slab("Asa", "YZ", lambda d: drop_shape(d, -1, ("0", "0"), "hueco/2+asa_grueso+pulido", ("-asa_centro", "0"), "asa_bajo_r+asa_grueso+pulido", "x"), z, "asa_ancho+2*pulido")
        p.slab("Hueco del asa", "YZ", lambda d: drop_shape(d, -1, ("0", "0"), "hueco/2-pulido", ("-asa_centro", "0"), "asa_bajo_r-pulido", "x"), f"{z}-1", "asa_ancho+2*pulido+2", b, True)
        for s in ("1", "-1"):                                  # más estrecha por abajo, donde entra en la anilla
            p.slab("Estrechar", "XY", lambda d, s=s: d.path([d.pt(f"({s})*(asa_ancho/2+pulido)", "hueco/2"), d.pt(f"({s})*(asa_ancho+3)", "hueco/2"), d.pt(f"({s})*(asa_ancho+3)", "-asa_centro-hueco"),
                                                             d.pt(f"({s})*(asa_ancho_bajo/2+pulido)", "-asa_centro-hueco")]), "-hueco-3", "2*hueco+6", b, True)
        out.append({"id": "asa", "name": "Asa", "part": p.part})
    elif r["kind"] == "earrings" and f["type"] == "hook":
        p = Pen("Gancho", metal, _hook_measure(r, pol))
        w = "hilo/2+pulido"
        b = p.wire("Ojo", "XY", ("0", "0"), "ojo_r", w, "x")
        p.rod("Hilo", "YZ", (f"ojo_r-hilo*{0.5 - SINK}", "0"), ("sube", "0"), f"({w})", b)
        p.wire("Vuelta", "XZ", ("0", "-vuelta_r"), "vuelta_r", w, "x", b, offset="-sube", angle=180, flip=True)
        p.rod("Hilo de detrás", "YZ", ("sube-baja", "-2*vuelta_r"), ("sube", "-2*vuelta_r"), f"({w})", b)
        out.append({"id": "gancho", "name": "Gancho", "part": p.part})
    elif r["base"] == "hoop":
        out.append({"id": "aguja", "name": "Aguja", "part": _needle_part(r, metal, pol)})
    elif r["base"] == "plate":
        q = {**r, "base": "links"}
        out.append({"id": "eslabon", "name": "Eslabón", "part": _link_part(Pen("Eslabón", metal, {**_params(_link(q)), "pulido": {"value": pol}}))})
    return out


def _params(items: dict) -> dict:
    out: dict = {}
    _put(out, items)
    return out


def _bail_measure(r: dict, pol: float) -> dict:
    f = r["fit"]
    return _params({"pulido": pol, "asa_alto": f["h"], "asa_ancho": f["w"], "asa_grueso": f["t"], "asa_ancho_bajo": "0.6*asa_ancho", "hueco": "0.42*asa_alto", **_bail_low(r)})


def _bail_low(r: dict) -> dict:
    wire = max(0.8, r["fit"]["t"])
    return {"asa_bajo_r": wire / 2 + PLAY, "asa_centro": "asa_alto-2*asa_grueso-hueco/2-asa_bajo_r"}


def _hook_measure(r: dict, pol: float) -> dict:
    f = r["fit"]
    return _params({"pulido": pol, "hilo": f["wire"], "alto_gancho": f["h"], "ojo_r": 0.4 + PLAY + f["wire"] / 2, "vuelta_r": "0.22*alto_gancho", "sube": "alto_gancho-ojo_r-hilo-vuelta_r", "baja": "0.8*sube"})


def _needle_part(r: dict, metal: str, pol: float) -> dict:
    p = Pen("Aguja", metal, {**measure(r, None), "pulido": {"value": pol}})
    _needle(p, "pulido")
    return p.part


# ------------------------------------------------------------------ dónde va cada una
VIEW = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])      # de estos ejes a los del anillo, que son los que esperan el visor, las fotos y los avisos (`puntos @ VIEW`)


def part_values(o: dict) -> dict[str, float]:
    """Las medidas de una pieza suelta, en números."""
    return D.values(o["part"])


def layout(r: dict, cast: dict | None = None) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """Cada pieza en su sitio, con la joya montada: [(cuál, giro, dónde)], `puntos @ giro + dónde`, en los ejes del anillo. "" = la principal."""
    v, loose, one = values(r, cast), {o["id"]: part_values(o) for o in others(r, cast)}, np.eye(3)
    num = lambda e, k="": PA.number(e, {**v, **loose.get(k, {})})  # noqa: E731
    out = [("", one, np.zeros(3))]
    if "asa" in loose:
        y, z = bail_at(r)
        out.append(("asa", one, np.array([0, num(y, "asa"), num(z, "asa")])))
    elif "gancho" in loose:
        out.append(("gancho", one, np.array([0, num(ring_y()) + (v["anilla"] + v["anilla_hilo"]) / 2 + PLAY, num("medio")])))
    elif "aguja" in loose:
        out.append(("aguja", one, np.zeros(3)))
    elif r["kind"] == "bracelet" and r["base"] not in RIGID:
        out = _chain(r)
    if r["kind"] == "earrings" and r["fit"]["pair"] == "mirror":
        far = width(r) / 2 + 4.0
        flip = np.diag([-1.0, 1, 1])
        out = [(k, m, at - [far, 0, 0]) for k, m, at in out] + [(k, m @ flip, at * [-1, 1, 1] + [far, 0, 0]) for k, m, at in out]
        out.sort(key=lambda x: x[0] != "")
    return [(k, m @ VIEW, at @ VIEW) for k, m, at in out]


def width(r: dict) -> float:
    """Lo ancha que es la pieza principal de un pendiente, a ojo de sus medidas."""
    b = r["body"]
    return max([b.get("d", 0.0), b.get("w", 0.0)] + ([2 * H.reach(r["stone"], r["setting"])] if r["stone"] else []))


def _walk(size: float):
    """Un óvalo de muñeca de ese contorno que se recorre en mm desde el centro de delante: f(s) → (x, z, giro alrededor de Y)."""
    big, small = radii(size)
    d = (big - small) * math.sqrt(0.5)
    q = math.pi / 4

    def at(s: float):
        s = (s + size / 2) % size - size / 2
        side, s = (1 if s >= 0 else -1), abs(s)
        if s <= big * q:
            t, c, rad = s / big, (0.0, -d), big
        elif s <= big * q + small * 2 * q:
            t, c, rad = q + (s - big * q) / small, (d, 0.0), small
        else:
            t, c, rad = 3 * q + (s - big * q - small * 2 * q) / big, (0.0, d), big
        return side * (c[0] + rad * math.sin(t)), c[1] + rad * math.cos(t), side * t
    return at


def _chain(r: dict) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """Los eslabones uno detrás de otro alrededor de la muñeca, cada uno girado sobre el anterior; el hueco del cierre queda detrás."""
    at, n, p, out = _walk(closed(r)), count(r), pitch(r), []

    def put(k, s, roll):
        x, z, t = at(s)
        c, q, a, b = math.cos(roll), math.sin(roll), math.cos(t), math.sin(t)
        out.append((k, np.array([[1.0, 0, 0], [0, c, q], [0, -q, c]]) @ np.array([[a, 0, -b], [0, 1, 0], [b, 0, a]]), np.array([x, 0.0, z])))
    if r["base"] == "plate":
        out.append(("", np.eye(3), np.array([0, 0, at(0.0)[1] - r["body"]["t"] / 2])))
        half = r["body"]["pl"] / 2 - edge(r) - r["body"]["wire"] / 2
        for i in range(n // 2):
            for side in (1, -1):
                put("eslabon", side * (half + (i + 0.5) * p), math.radians(90 if i % 2 == 0 else 0))
        return out
    for i in range(n):
        put("", (i - (n - 1) / 2) * p, math.radians(45 if i % 2 else -45))
    return out


def turned(m: np.ndarray, at: np.ndarray, pos, tri, nrm=None):
    """Una malla en su sitio; si es la del espejo, con sus caras dadas la vuelta."""
    tri = np.asarray(tri)[:, ::-1] if np.linalg.det(m) < 0 else tri
    return (pos @ m + at, tri) if nrm is None else (pos @ m + at, tri, nrm @ m)


# ------------------------------------------------------------------ las piedras
def stones(r: dict) -> list[dict]:
    """Las gemas de la pieza principal, en sus propios ejes, como las da `rings.stones_at`."""
    from . import gems as G
    v, out = values(r), []
    if r["stone"]:
        out.append({"id": "", "stone": r["stone"], "setting": r["setting"], "angle": 0.0, "z": v["alto"], "m": G.lay(np.eye(3), r["setting"]), "at": np.array([0, 0, v["alto"]])})
    for g in r["groups"]:
        mid = GM.shape("beads", g["stone"]["w"], g["stone"])["mid"]
        for q in _spread(r):
            n, x = np.array([q["n"][0], 0, q["n"][1]]), np.array([q["d"][0], 0, q["d"][1]])
            out.append({"id": g["id"], "stone": g["stone"], "setting": {"type": "beads"}, "angle": 0.0, "z": 0.0, "m": np.stack([x, np.cross(n, x), n]), "at": np.array([q["p"][0], 0, q["p"][1]]) + mid * n})
    for g in r.get("extra") or ():
        n, x = np.array(g["n"]), np.array(g["x"])
        out.append({"id": g["id"], "stone": g["stone"], "setting": {"type": g["hold"]}, "angle": 0.0, "z": 0.0, "m": np.stack([x, np.cross(n, x), n]), "at": np.array(g["o"])})
    return out


def stones_at(r: dict) -> list[dict]:
    """Todas, en la joya montada y en los ejes del anillo."""
    mine, out = stones(r), []
    for k, m, at in layout(r) if mine else ():
        if not k:
            own = np.diag([np.linalg.det(m), 1, 1])            # la piedra del espejo es igual por los dos lados: se gira, no se da la vuelta
            out += [{**p, "m": own @ p["m"] @ m, "at": p["at"] @ m + at} for p in mine]
    return out


def resized(r: dict, size: float) -> dict:
    """La misma joya con otra cadena o para otra muñeca."""
    from . import hand as HD
    return HD.moved(r, clean({**copy.deepcopy(r), "size": size}))


def fields(r: dict) -> dict[str, tuple]:
    """Las medidas de FORMS que vuelven a los mandos de aquí."""
    b, one = r["base"], {"diametro": "d", "ancho": "w", "largo_pieza": "h", "fondo": "t", "hilo": "wire"}
    if r["kind"] == "bracelet":
        one = {"ancho": "width", "grueso": "thick", "holgura": "ease", "abertura": "gap"} if b in RIGID else {"eslabon_largo": "l", "eslabon_ancho": "w", "hilo": "wire", "placa_largo": "pl", "placa_ancho": "pw", "fondo": "t"}
    out = {k: ("body", x) for k, x in one.items() if x in r["body"]}
    if b == "medal":
        out["ancho"] = out["largo_pieza"] = ("body", "d")
    if r["kind"] == "bracelet" and b in RIGID:
        out["muneca"] = ("size",)
    elif r["kind"] == "pendant":
        out.update({"asa_alto": ("fit", "h"), "asa_grueso": ("fit", "t"), "asa_z": ("fit", "z")})
    elif r["kind"] == "earrings":
        out.update({"palillo": ("fit", "wire"), "aguja": ("fit", "wire"), "palillo_largo": ("fit", "long")})
    return out


def counts(r: dict) -> dict[str, int]:
    """Cuántas hay que fundir de cada pieza: {"": 1, "asa": 1}."""
    out: dict[str, int] = {}
    for k, _m, _at in layout(r):
        out[k] = out.get(k, 0) + 1
    return out


def called(r: dict, k: str) -> str:
    """Cómo se llama esa pieza en la ficha y en el archivo."""
    return {"": {"pendant": "Colgante", "earrings": "Pendiente", "bracelet": {"links": "Eslabón", "plate": "Placa"}.get(r["base"], "Pulsera")}[r["kind"]], "asa": "Asa", "gancho": "Gancho",
            "aguja": "Aguja", "eslabon": "Eslabón"}[k]


def kept(r: dict, v: dict, p: np.ndarray, soft: float) -> np.ndarray:
    """Cuánto está bloqueado cada punto de la pieza principal al esculpirla (1 = no se toca), sin contar las gemas: por donde se sujeta y lo que toca la piel."""
    near = lambda d: np.clip(1 - d / soft, 0, 1)  # noqa: E731
    if r["kind"] == "bracelet":
        if r["base"] == "links":
            return np.zeros(len(p))
        if r["base"] == "plate":
            x = v["placa_largo"] / 2 - v["borde"]
            return near(np.minimum(np.hypot(p[:, 0] - x, p[:, 1]), np.hypot(p[:, 0] + x, p[:, 1])) - v["agujero"] / 2 - 0.4)
        a, z, c = np.abs(p[:, 0]), np.abs(p[:, 2]), v["centro"]
        side = a - c > z                                       # en qué arco del óvalo cae
        return near(np.where(side, np.hypot(a - c, z) - v["radio_lado"], np.hypot(a, z + c) - v["radio_frente"]) - 0.02)
    if r["base"] == "hoop":
        return near((np.abs(np.arctan2(p[:, 0], p[:, 1])) - math.radians(v["abertura_grados"] / 2)) * (v["diametro"] - v["hilo"]) / 2 - METIDA - 0.5)
    if r["kind"] == "earrings" and r["fit"]["type"] == "post":
        out = near(np.maximum(np.hypot(p[:, 0], p[:, 1] - PA.number(post_y(r), v)) - v["palillo"] / 2 - 0.4, p[:, 2] - 0.3))
        return np.maximum(out, near(p[:, 2] + 0.05))
    return np.clip((p[:, 1] - v["arriba"]) / soft + 1, 0, 1)


def under(r: dict) -> float:
    """mm de metal debajo de la punta de las gemas de la hilera."""
    s = r["groups"][0]["stone"]
    return r["body"]["thick"] + GM.shape("beads", s["w"], s)["mid"] + ST.heights(s)["culet"]


def ranges(r: dict) -> dict[tuple, tuple]:
    """{(parte, medida): (de partida, de, a, cómo se dice)} de lo que se puede mover en esta joya."""
    out = {("body", k): v for k, v in DIMS.get((r["kind"], r["base"]), {}).items()}
    return {**out, **{("fit", k): v for k, v in FIT[r["kind"]].items()}, **({} if r["kind"] == "earrings" else {("", "size"): SIZE[r["kind"]]})}


def told(r: dict) -> list[tuple[str, str]]:
    """Lo que hace falta saber de sus medidas, en palabras: [(qué, cuánto)]. Para la ficha."""
    b, f, kind, base = r["body"], r["fit"], r["kind"], r["base"]
    n = lambda v: f"{coma(v):g}"  # noqa: E731
    out = [("Base", BASES[kind][base])]
    if base == "medal":
        out.append(("Medalla", f"Ø {n(b['d'])} × {n(b['t'])} mm de grosor"))
    elif base in ("bar", "blank", "long") and kind != "bracelet":
        out.append(("Pieza" if base == "blank" else "Barra", f"{n(b['w'])} × {n(b['h'])} mm, {n(b['t'])} de grosor"))
    elif base == "drop":
        out.append(("Gota", f"{n(b['h'])} mm de alto, hilo de {n(b['wire'])}, {n(b['t'])} de fondo"))
    elif base == "hoop":
        out.append(("Aro", f"Ø {n(b['d'])} mm, hilo de {n(b['wire'])}"))
    elif kind == "bracelet" and base in RIGID:
        big, thick = (2 * v for v in wrist(r["size"]))
        out += [("Muñeca", f"{n(r['size'])} mm de contorno, unos {big:.0f} × {thick:.0f} de canto · {n(round(b['ease'], 2))} de holgura todo alrededor"),
                ("Por dentro", f"{coma(around(r)):.1f} mm de contorno"), ("Aro", f"{BANDS[b['type']]}, {n(b['width'])} × {n(b['thick'])} mm" + (f", abertura de {n(b['gap'])}" if base == "open" else ""))]
    elif kind == "bracelet":
        out += [("Muñeca", f"{n(r['size'])} mm de contorno"), ("Eslabones", f"{count(r)}, de {n(b['l'])} × {n(b['w'])} mm, hilo de {n(b['wire'])}. Se funden sueltos, se unen y se sueldan")]
        if base == "plate":
            out.append(("Placa", f"{n(b['pl'])} × {n(b['pw'])} mm, {n(b['t'])} de grosor"))
        out += [("Cierre", f"Comprado, {n(f['clasp'])} mm con sus anillas. No se funde"), ("Cerrada mide", f"{coma(closed(r)):.1f} mm")]
    if kind == "pendant":
        out += [("Asa", f"{BAILS[f['type']]} · {n(f['h'])} mm de alto, {n(f['t'])} de grosor"), ("Hueco del asa", f"{coma(hole(r)):.2f} mm"), ("Cadena", f"{n(r['size'] / 10)} cm" + (f", de {n(f['chain'])} mm" if f["chain"] else "") + ". No va en el archivo")]
    elif kind == "earrings":
        out += [("Cómo se pone", f"{FITS[f['type']]}, {n(f['wire'])} mm" + (f", {n(f['long'])} de largo. La mariposa se compra" if f["type"] == "post" else "")), ("Cuántos", "Un par, uno en espejo del otro" if f["pair"] == "mirror" else "Solo uno")]
    many_ = counts(r)
    if sum(many_.values()) > 1:
        out.append(("Piezas que se funden", " + ".join(f"{k} × {called(r, i).lower()}" for i, k in many_.items())))
    return out


def bought(r: dict) -> str:
    """Lo que se compra hecho y va en la joya, en palabras; vacío si nada. Ni se dibuja como pieza ni se funde."""
    if r["kind"] == "bracelet":
        return "" if r["base"] in RIGID else "Cierre y anillas"
    return ("Mariposas" if r["fit"]["pair"] == "mirror" else "Mariposa") if r["fit"]["type"] == "post" else ""


def simply(r: dict) -> list[tuple[str, str]]:
    """Las medidas que le importan a quien la lleva."""
    from . import quick_pieces as QP
    if r["kind"] == "bracelet":
        rows = [("Para una muñeca de", f"{coma(r['size'] / 10):.1f} cm")]
        return rows + [("Ancho", f"{coma(r['body']['width'] if r['base'] in RIGID else r['body']['pw'] if r['base'] == 'plate' else r['body']['w']):g} mm")]
    out = [("Alto", f"{coma(QP.tall(r)):.0f} mm" + (" con el asa" if r["kind"] == "pendant" else " con el gancho" if r["fit"]["type"] == "hook" else ""))]
    if r["kind"] == "pendant":
        return [*out, ("Cadena", f"De {coma(r['size'] / 10):g} cm. No va incluida si no se dice")]
    return [*out, ("Cómo se pone", FITS[r["fit"]["type"]]), ("Cuántos", "Un par" if r["fit"]["pair"] == "mirror" else "Uno")]


def sized(r: dict) -> str:
    """Su talla, en palabras: lo que va arriba a la derecha y en el nombre de las versiones."""
    if r["kind"] == "earrings":
        return "Un par" if r["fit"]["pair"] == "mirror" else "Uno solo"
    return f"Cadena de {coma(r['size'] / 10):g} cm" if r["kind"] == "pendant" else f"Muñeca de {coma(r['size'] / 10):g} cm"


def form(r: dict) -> dict:
    """Lo que cambia la forma, aparte de sus piedras: ni tu cadena, ni tu tope, ni si son un par."""
    out = {"kind": r["kind"], "base": r["base"], "body": r["body"], "fit": {k: v for k, v in r["fit"].items() if k not in KNOWN[r["kind"]]}}
    return {**out, "size": r["size"]} if r["kind"] == "bracelet" else out

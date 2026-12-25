"""El anillo como receta de FORMS (sin Qt ni OCCT): unas pocas elecciones → una pieza con medidas con nombre que se abre y se retoca en FORMS.

    {"size": 54.0, "metal": "gold750y",
     "band": {"type": "half_round" | "flat" | "comfort", "width": 2.2, "thick": 1.7},
     "setting": {"type": "none" | "prongs" | "bezel", …},
     "stone": {"cut": "brilliant", "gem": "diamond", "w": 6.5} | None,
     "groups": [las demás gemas (`gems`)],
     "hand": lo hecho a mano, "extra": las gemas engastadas en FORMS}      # `hand`, solo si los hay

Es la **joya terminada**: la garra ya está doblada sobre la piedra y el asiento, cortado. Ejes: el dedo va a lo largo de Y, la piedra mira hacia +Z y el
centro del aro es el origen. Lo que se da de partida (`START`) es un dibujo nuestro para empezar, **no un mínimo de taller**.

Las medidas que se cambian (talla, ancho, piedra, garra…) son parámetros; las demás son cuentas sobre ellas: al cambiar una en FORMS, el anillo se rehace.
Aquí está solo lo del aro; los engastes son de `heads` y las demás gemas, de `gems`: valen para cualquier joya.
Con "kind" (colgante, pendientes, pulsera) la receta es de `pieces`, y se pide por aquí igual que la del anillo.
"""
from __future__ import annotations

import copy
import functools
import json
import math

import numpy as np

from forms import doc as D
from forms import params as PA
from sketch2d import model as SK

from . import gems as G
from . import hand as HD
from . import heads as H
from . import metals as ME
from . import pieces as PC
from . import sizes as SZ
from . import stones as ST
from .heads import SETTINGS, prong_for  # noqa: F401 — se piden también por aquí

BANDS = {"half_round": "Media caña", "flat": "Plano", "comfort": "Cómodo, curvo por dentro y por fuera"}
START = {"band": {"type": "half_round", "width": 2.2, "thick": 1.7}, **H.START}
SINKS = (0.1, 0.2, 0.0, 0.3, 0.15, 0.05, 0.25)
RANGES = {"width": (1.0, 15.0, "El ancho del aro"), "thick": (0.6, 5.0, "El grosor del aro"), **H.RANGES}


def clean(r: dict) -> dict:
    """Las elecciones completas. `ValueError` con lo que no vale; no toca lo que recibe."""
    if PC.ours(r):
        return PC.clean(r)
    band, setting, stone = r.get("band") or {}, r.get("setting") or {}, r.get("stone")
    metal = r.get("metal", "silver925")
    try:
        ME.get(metal)
    except KeyError:
        raise ValueError(f"No conozco el metal «{metal}»") from None
    bt, kind = band.get("type", "half_round"), setting.get("type", "prongs" if stone else "none")
    if bt not in BANDS:
        raise ValueError(f"No conozco el aro «{bt}»")
    if kind not in SETTINGS:
        raise ValueError(f"No conozco el engaste «{kind}»")
    if (kind == "none") != (not stone):
        raise ValueError("Un engaste necesita su piedra" if not stone else "Falta elegir cómo se sujeta la piedra")
    out = {"size": SZ.check(r.get("size", 54.0)), "metal": metal,
           "band": {"type": bt, **{k: H.number(band, k, START["band"][k], RANGES) for k in ("width", "thick")}}, "setting": {"type": kind}, "stone": None, "groups": []}
    if kind != "none":
        s = out["stone"] = ST.clean(stone)
        if s["cut"] not in ("brilliant", "oval"):
            raise ValueError(f"El engaste para la talla {ST.CUTS[s['cut']]['name'].lower()} aún no está: de momento, brillante redondo y oval")
        out["setting"] = H.clean(kind, setting, s)
        if H.reach(s, out["setting"]) > 0.8 * (SZ.diameter(out["size"]) / 2 + out["band"]["thick"]):
            raise ValueError("La piedra es demasiado grande para este aro")
    out["groups"] = G.clean(r.get("groups"), out)
    if r.get("hand") and (hand := HD.clean(r["hand"])):
        out["hand"] = hand
    if r.get("extra") and (extra := HD.clean_extra(r["extra"])):
        out["extra"] = extra
    return out


# ---------------------------------------------------------------------------------------------- medidas
def _measure(params: dict, r: dict, c: dict, cast: dict | None, sink: float) -> None:
    b = r["band"]

    def put(items):
        params.update({k: {"expr": v} if isinstance(v, str) else {"value": float(v)} for k, v in items.items()})
    put({"talla": r["size"], "ancho": b["width"], "grueso": b["thick"], "radio": "talla/(2*pi)", "pulido": c["out"], "pulido_dentro": c["in"],
         "aro_dentro": "radio-pulido_dentro", "aro_fuera": "radio+grueso+pulido", "aro_ancho": "ancho+2*pulido", "aro_grueso": "aro_fuera-aro_dentro"})
    if b["type"] == "half_round":                              # sin filo: un canto recto pequeño a cada lado
        # si el aro es más alto que medio ancho, el canto crece: si no, el lomo daría la vuelta
        put({"canto": "max(min(0.3, aro_grueso/4), aro_grueso-0.95*aro_ancho/2)", "curva": "((aro_grueso-canto)**2+(aro_ancho/2)**2)/(2*(aro_grueso-canto))"})
    elif b["type"] == "comfort":
        put({"lomo": "min(0.25*aro_grueso, 0.15*aro_ancho)", "curva": "(lomo**2+(aro_ancho/2)**2)/(2*lomo)"})
    if r["stone"]:
        H.measures(H.Names(params), r["stone"], r["setting"], cast, sink)
    G.measures(params, r, cast, sink)


@functools.lru_cache(512)
def _values(key: str) -> dict:
    r, cast, sink = json.loads(key)
    params: dict = {}
    _measure(params, r, cast or {"out": 0.0, "in": 0.0}, cast, sink)
    return PA.resolve(params)


def values(ring: dict, cast: dict | None = None, sink: float = SINKS[0]) -> dict[str, float]:
    """Todas las medidas de un anillo ya limpio, en números, sin dibujarlo."""
    if PC.ours(ring):
        return PC.values(ring, cast)
    r = {**ring, "stone": ring["stone"] and {k: v for k, v in ring["stone"].items() if k != "gem"}}
    return dict(_values(json.dumps([r, cast, sink], sort_keys=True)))


def _band(part: dict, kind: str, vals: dict) -> str:
    """El perfil en el plano YZ (a lo ancho, hacia fuera), girado alrededor del dedo."""
    dr = H.Draw(vals)
    if kind == "flat":
        dr.path([dr.pt("-aro_ancho/2", "aro_dentro"), dr.pt("aro_ancho/2", "aro_dentro"), dr.pt("aro_ancho/2", "aro_fuera"), dr.pt("-aro_ancho/2", "aro_fuera")])
    elif kind == "half_round":
        a, b = dr.pt("-aro_ancho/2", "aro_dentro+canto"), dr.pt("aro_ancho/2", "aro_dentro+canto")
        c, d = dr.pt("-aro_ancho/2", "aro_dentro"), dr.pt("aro_ancho/2", "aro_dentro")
        for p, q in ((c, d), (d, b), (a, c)):
            SK.add_line(dr.sk, p, q)
        SK.add_arc(dr.sk, dr.pt("0", "aro_fuera-curva", construction=True), b, a)
    else:
        a, b = dr.pt("-aro_ancho/2", "aro_fuera-lomo"), dr.pt("aro_ancho/2", "aro_fuera-lomo")
        c, d = dr.pt("-aro_ancho/2", "aro_dentro+lomo"), dr.pt("aro_ancho/2", "aro_dentro+lomo")
        SK.add_line(dr.sk, d, b)
        SK.add_line(dr.sk, a, c)
        SK.add_arc(dr.sk, dr.pt("0", "aro_fuera-curva", construction=True), b, a)
        SK.add_arc(dr.sk, dr.pt("0", "aro_dentro+curva", construction=True), c, d)
    return H.revolve(part, "Aro", "YZ", dr, "X", op="new")


def build(ring: dict, name: str = "", cast: dict | None = None, sink: float = SINKS[0]) -> dict:
    """La receta de la joya, con lo que se le haya añadido en FORMS (`hand`). El relieve de SCULPT no es receta: se pone sobre la malla (`make`)."""
    r = clean(ring)
    if cast and HD.bent(r):                                    # nuestras operaciones ya no son las nuestras: la fundida es la terminada, engordada
        part = base(r, name, None, sink)
        part["params"].update(pulido={"value": cast["out"]}, **({} if PC.ours(r) else {"pulido_dentro": {"value": cast["in"]}}))
        return HD.apply(part, r, cast)
    return HD.apply(base(r, name, cast, sink), r, cast)


def base(ring: dict, name: str = "", cast: dict | None = None, sink: float = SINKS[0]) -> dict:
    """La pieza de FORMS (`forms.doc.new_part`). Su material lleva solo el nombre: la densidad la pone quien la sepa (`metals.weight`).

    Sin `cast`, la joya terminada. Con él, la **pieza fundida** (`jewelry.versions`): {"out", "in"} = mm que se irán por fuera y por dentro, "extra" = mm de
    más en la garra o en el borde del chatón, que salen rectos y sin doblar, y "seat" = «cut» (con su asiento) o «leave» (lo corta quien engasta).
    `sink` = cuánto se hunde el pie del engaste en el aro (mm): si el motor no sabe unirlos con uno, `make` prueba el siguiente de `SINKS`."""
    r = clean(ring)
    if PC.ours(r):
        return PC.base(r, name, cast)
    part = D.new_part(name or title(r))
    part["material"] = ME.get(r["metal"])["name"]
    _measure(part["params"], r, cast or {"out": 0.0, "in": 0.0}, cast, sink)
    vals, how = D.values(part), cast["seat"] if cast else ""
    body, n = _band(part, r["band"]["type"], vals), H.Names(part["params"])
    early = "across" in r["setting"] and r["setting"]["type"] == "bezel"      # el chatón oval ya trae su sitio: falta el del aro
    if early and vals["alto"] - vals["filetin"] / 2 - vals["culata"] < vals["aro_fuera"] - 0.02:
        H.seat(part, vals, n, "bezel", how, across=r["setting"]["across"])
    if r["stone"]:
        D.add(part, "combine", op="union", target=body, tools=[H.head(part, vals, n, r["setting"], bool(cast), seat=how)], name="Unir el engaste")
    G.heads(part, vals, r, cast, body)
    if r["stone"] and not early:
        H.seat(part, vals, n, r["setting"]["type"], how, across=r["setting"].get("across"))
    G.seats(part, vals, r, cast)
    _finger(part, r, vals)
    return part


def _finger(part: dict, r: dict, vals: dict) -> None:
    """Si algún engaste asoma por dentro del aro, se quita: ahí va el dedo."""
    low = [v["base"] - (v["garra"] / 2 + v["pulido"] if "garra" in v else 0) for p in G.placed(r, vals) if "base" in (v := p["v"])]
    if min(low, default=math.inf) >= vals["aro_dentro"] - 1e-6:
        return
    dr, wide = H.Draw(vals), "ancho+" + "+".join(k for k in vals if k.split("_")[-1] == "piedra")
    dr.path([dr.pt(f"-({wide})", "0"), dr.pt(wide, "0"), dr.pt(wide, "aro_dentro"), dr.pt(f"-({wide})", "aro_dentro")])
    H.revolve(part, "Hueco del dedo", "YZ", dr, "X", op="cut")


def prong_gap(ring: dict, cast: dict | None = None, gid: str = "") -> float | None:
    """mm libres entre dos garras vecinas abajo, donde más se acercan; negativo si se montan. None si no hay garras. `gid` = de qué grupo."""
    r = clean(ring)
    st = G.group(r, gid).get("setting") if gid else r["setting"]
    if not st or st["type"] != "prongs":
        return None
    v = values(r, cast) if PC.ours(r) else H.Names({}, G.prefixes(r)[gid]).local(values(r, cast))
    return H.foot_gap(v, st) - 2 * v["pulido"]


def resized(ring: dict, size: float | None = None, thick: float | None = None) -> dict:
    """El mismo diseño en otra talla (o con otro grosor): solo cambia el aro. Piedras, garras y ancho se quedan, y cada grupo guarda su distancia al de al lado."""
    r = clean(ring)
    if PC.ours(r):
        return PC.resized(r, r["size"] if size is None else size)
    out = {**copy.deepcopy(r), "size": r["size"] if size is None else SZ.check(size)}
    if thick is not None:
        out["band"]["thick"] = thick
        out = {**clean({**out, "groups": []}), "groups": out["groups"]}
    return HD.moved(r, clean(G.tidy(out, keep=G.rooms(r)) if r["groups"] else out))


def title(ring: dict) -> str:
    r = clean(ring)
    if PC.ours(r):
        return PC.title(r)
    what = {"none": "Media alianza" if r["groups"] else "Alianza", "prongs": "Solitario", "bezel": "Solitario de chatón"}[r["setting"]["type"]]
    kinds = [g["kind"] for g in r["groups"]]
    if r["stone"] and [k for k in kinds if k != "halo"]:
        what = "Tresillo" if kinds == ["sides"] else "Anillo de varias piedras"
    if r["stone"] and r["stone"]["cut"] == "oval":
        what += " oval" if what.startswith("Solitario") else ", oval"
    if "halo" in kinds:
        what += " con halo"
    return f"{what} · talla {SZ.label(r['size'], 'es')}"


def document(ring: dict, name: str = "", sink: float = SINKS[0]) -> dict:
    """Un documento de FORMS con el anillo dentro."""
    p = build(ring, name, sink=sink)
    p["gems"] = HD.marks(clean(ring))
    return D.new_form(p["name"], p)


def stone_at(ring: dict) -> dict | None:
    """Dónde va la piedra central en los ejes del anillo: {"stone", "z" = alto del centro del filetín}."""
    r = clean(ring)
    return None if not r["stone"] else {"stone": r["stone"], "z": values(r)["alto"]}


def stones_at(ring: dict) -> list[dict]:
    """Todas las gemas en su sitio, también las engastadas en FORMS: lo de `gems.placed` y "m", "at" (`puntos @ m + at` las pone)."""
    r = clean(ring)
    if PC.ours(r):
        return PC.stones_at(r)
    v = values(r)
    out = [{**p, "m": G.lay(m := G.turn(p["angle"]), p["setting"]), "at": np.array([0, 0, p["z"]]) @ m} for p in G.placed(r, v)] + G.halo_stones(r, v)
    for g in r.get("extra") or ():
        n, x = np.array(g["n"]), np.array(g["x"])
        out.append({"id": g["id"], "stone": g["stone"], "setting": {"type": g["hold"]}, "angle": math.degrees(math.atan2(g["o"][0], g["o"][2])), "z": math.hypot(g["o"][0], g["o"][2]),
                    "m": np.stack([x, np.cross(n, x), n]), "at": np.array(g["o"])})
    return out

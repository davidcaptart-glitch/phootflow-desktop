"""Lo que hace cada acción de IMPRESIÓN 3D del registro (`actions/print3d.py`) sobre la ventana abierta, también para la IA (D-381).

Un dato propuesto lleva quién lo dio; si no es la persona, su página. Nada se guarda aquí: queda sin guardar en la ficha, señalado.
"""
from __future__ import annotations

import copy
import json
import math

from actions import bind as AB

from . import cards as K
from . import job as J

E = "ws:print3d"


def _lib(v, what: str) -> K.Library:
    return v.printers if what == "printer" else v.materials


def _card(v, what: str, cid: str) -> dict:
    m = _lib(v, what).get(cid)
    if m is None:
        raise ValueError("no hay ninguna ficha con ese id")
    return m


def _now(v, what: str) -> dict:
    return v.printer() if what == "printer" else v.material()


def rows(v, what: str) -> dict:
    now = _now(v, what).get("id")
    return {what + "s": [{"id": m["id"], "name": m["name"], "kind": m["kind"], "in_use": m["id"] == now, "missing": K.missing(m)} for m in _lib(v, what).all()]}


def read(v, what: str, card: str) -> dict:
    m = _card(v, what, card)
    ranges = K.PRINTER if what == "printer" else K.MATERIAL
    more = ("mirror",) if what == "printer" else ("per",)
    return {"id": m["id"], "name": m["name"], "kind": m["kind"], "values": {k: m[k] for k in (*ranges, *more) if m.get(k) is not None},
            **({"this_tray": dict(v.this_tray(m))} if what == "material" else {}),
            "said_by": {n: K.WHO[m["said"][g]] for g, n, _k in K.GROUPS[what] if g in m["said"]}, "source": m["source"], "missing": K.missing(m)}


def propose(v, what: str, card: str = "", name: str = "", kind: str = "", who: str = "", source: str = "", **values) -> dict:
    """Escribe en la ficha, sin guardar. No pisa lo que la persona tenga a medias."""
    source, pg, lib = source.strip(), v.cards, _lib(v, what)
    if who == "maker" and not source.startswith("https://") or who == "table" and not source:
        raise ValueError("di de dónde salen esos datos, con su página https://, o déjalos en blanco")
    base = _card(v, what, card) if card else {"id": "new:" + what, "name": ""}
    pg.keep()
    old = pg.drafts.get(base["id"])
    if old is not None and (not old.get("proposed") or old.get("touched")):
        raise ValueError("la persona tiene cambios sin guardar en esa ficha: espera a que los guarde")
    base = dict(old or base)
    kind = kind or base.get("kind")
    if kind not in K.KINDS:
        raise ValueError("di si es de resina o de filamento")
    values = {k: x for k, x in values.items() if x not in (None, "")}
    if not values and not name and kind == base.get("kind"):
        raise ValueError("no hay ningún dato que proponer")
    said = dict(base.get("said") or {})
    for g, _n, keys in K.GROUPS[what]:
        if any(k in values for k in keys):
            said[g] = who
    d = {**base, **values, "kind": kind, "name": name.strip() or base.get("name") or "", "said": said, "source": source or base.get("source") or "",
         "proposed": sorted({*base.get("proposed", ()), *values})}
    pg.drafts[d["id"]] = d
    pg.card = {}                                               # que no se vuelva a guardar encima lo que había en pantalla
    v.edit_card(what, d)
    return {"proposed": {k: d[k] for k in d["proposed"]}, "missing": K.missing(lib.clean(d)), "saved": False, "note": "Lo guarda la persona, después de mirarlo."}


def use(v, what: str, card: str) -> None:
    m = _card(v, what, card)
    if v.doc is None:
        raise ValueError("no hay ningún trabajo abierto")
    if what == "material" and v.printer() and m["kind"] != v.printer().get("kind"):
        raise ValueError("ese material es para otro tipo de impresora")
    v.use_card(what, m)


# ---------------------------------------------------------------- resultado
def _tray(v) -> list:
    d = v.doc
    if d is None or v.tray >= len(d["trays"]) or not d["trays"][v.tray]:
        raise ValueError("aún no hay piezas colocadas en la bandeja")
    return d["trays"][v.tray]


def result(v) -> dict:
    items, d, pr = _tray(v), v.doc, v.printer()
    found, bill = v.found_of(v.tray), J.bill(d, v.tray, pr, v.material(), {x["id"]: v.plastic_of(x) for x in d["pieces"]})
    out = {"tray": v.tray + 1, "trays": len(d["trays"]), "pieces": len(items), "kind": pr.get("kind"), "ready": found is not None and not bill["waiting"],
           "missing": list(dict.fromkeys(K.missing(pr) + list(bill["lack"]))) if pr else ["la impresora"]}
    if found is not None and pr:
        out["stops"] = J.stops(d, v.tray, pr, v.review_of, found)
    if not bill["waiting"]:
        told = bill["told"]
        high = bill.get("height") or 0.0
        got = {"cm3": bill.get("cm3"), "height_mm": high, "cost_eur": bill.get("total"), "cost_complete": not bill["lack"],
               "layers": math.ceil(high / pr["layer_mm"] - 1e-6) if pr.get("layer_mm") else None, "hours": bill["seconds"] / 3600 if pr.get("kind") == "resin" and bill.get("seconds") else None}
        out["calculated"] = {k: round(x, 3) if isinstance(x, float) else x for k, x in got.items() if x is not None}
        if told:
            out["said_by_program"] = {k: told[k] for k in ("hours", "grams") if told[k]}
    out["note"] = "Calculado, sin soportes." if out["ready"] else "Aún se está calculando: vuelve a leerlo en un momento."
    return out


def show_tray(v, tray: int) -> None:
    if v.doc is None or tray > len(v.doc["trays"]):
        raise ValueError("no hay ninguna bandeja con ese número")
    v.tray = tray - 1
    v.frame.go("result")
    v.refresh()


def show_layer(v, layer: int) -> dict:
    _tray(v)
    if v.printer().get("kind") != "resin":
        raise ValueError("las capas se ven con una impresora de resina: con filamento las corta el programa de la persona")
    v.frame.go("result")
    got = v.result.got
    if got is None:
        raise ValueError("las capas se están preparando: vuelve a pedirlo en un momento" if v.run.busy("layers") else "no se pueden ver las capas: " + (v.result.bad or "faltan datos de la impresora"))
    if layer > got.count:
        raise ValueError(f"esta bandeja tiene {got.count} capas")
    v.result.stop()
    v.result.slider.setValue(layer - 1)
    return {"layer": layer, "of": got.count, "height_mm": round(layer * got.st.layer, 3)}


def tell(v, hours: float = 0, grams: float = 0) -> dict:
    """Las casillas de Resultado, escritas y sin guardar."""
    _tray(v)
    if v.printer().get("kind") != "filament":
        raise ValueError("esto es para impresoras de filamento: con resina, el tiempo se calcula")
    if not hours and not grams:
        raise ValueError("di las horas o los gramos que ha leído la persona en su programa")
    v.frame.go("result")
    v.result.propose(hours, grams)
    return {"proposed": {k: x for k, x in (("hours", hours), ("grams", grams)) if x}, "saved": False, "note": "Lo guarda la persona, después de mirarlo."}


def _open_result(v) -> None:
    if v.doc and v.doc["pieces"]:
        v.frame.go("result")


def _save_layers(v) -> None:
    """Como el botón de Resultado: solo si allí se puede pulsar."""
    from .raster import missing
    d, pr = v.doc, v.printer()
    if d is None or v.tray >= len(d["trays"]) or not d["trays"][v.tray]:
        return v._info("Antes, coloca las piezas en la bandeja.")
    if pr.get("kind") != "resin":
        return v._info("Las capas en imágenes son para impresoras de resina.")
    found = v.found_of(v.tray)
    why = ["Aún se está mirando si las piezas se tocan. Vuelve a probar en un momento."] if found is None else J.stops(d, v.tray, pr, v.review_of, found)
    lack = missing(pr)
    if why or lack or v.run.busy("export"):
        return v._info("\n".join(why[:3]) or ("Falta en la ficha: " + ", ".join(lack) if lack else "Ya se está guardando algo."))
    v.save_layers()


class RecipeHistory:
    """El trabajo abierto, para las recetas y para «Deshacer lo de la IA»: volver es un paso más del historial."""

    def __init__(self, v):
        self.v = v

    def token(self):
        d = self.v.doc
        return None if d is None else (d["id"], json.dumps(d, sort_keys=True, ensure_ascii=False, default=str))

    def rollback(self, tok) -> bool:
        v = self.v
        if v.doc is None or not tok or v.doc["id"] != tok[0]:
            return False
        v.doc = J.normalize(copy.deepcopy(json.loads(tok[1])))
        v.saving.reset()
        v.commit("Deshacer la receta")
        return True

    def describe(self) -> str:
        return self.v.doc["name"] if self.v.doc else ""


def handlers(v) -> dict:
    return {"print3d.printer.open": lambda: v.edit_card("printer", v.printer() or None), "print3d.printer.list": lambda: rows(v, "printer"),
            "print3d.printer.read": lambda card: read(v, "printer", card), "print3d.printer.known": lambda: {"printers": [dict(m) for m in K.KNOWN]},
            "print3d.printer.propose": lambda **kw: propose(v, "printer", **kw), "print3d.printer.use": lambda card: use(v, "printer", card),
            "print3d.material.open": lambda: v.edit_card("material", v.material() or None), "print3d.material.list": lambda: rows(v, "material"),
            "print3d.material.read": lambda card: read(v, "material", card),
            "print3d.material.starters": lambda: {"materials": [{k: m[k] for k in ("name", "kind", "density", "source")} for m in K.starters()]},
            "print3d.material.propose": lambda **kw: propose(v, "material", **kw), "print3d.material.use": lambda card: use(v, "material", card),
            "print3d.result.open": lambda: _open_result(v), "print3d.result.read": lambda: result(v), "print3d.result.tray": lambda tray: show_tray(v, tray),
            "print3d.result.layer": lambda layer: show_layer(v, layer), "print3d.result.propose": lambda **kw: tell(v, **kw), "print3d.result.save_layers": lambda: _save_layers(v)}


def attach(v) -> None:
    AB.bind(E, handlers(v), history=RecipeHistory(v))

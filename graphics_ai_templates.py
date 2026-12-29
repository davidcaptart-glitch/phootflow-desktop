"""Plantillas para la IA de GRAPHICS, con interruptor (29-12-2026). Sin Qt.

Apagado (lo de siempre): `graphics.templates.list` da las 56 plantillas de `graphics_templates` y la lista entera de
medidas; `templates.slots` y `doc.new` solo conocen esas.

Encendido (`PHOOTFLOW_IA_PLANTILLAS=1`, o `ON = True` en pruebas):
- también las del catálogo de «Mis plantillas» (`graphics_mytemplates.catalog`, las de `template_kit`: 197), con su
  medida deducida del tamaño del diseño (`preset_of`);
- `templates.list` pide la medida (`size`) y, si se quiere, de qué va (`query`): da solo las de esa medida, como
  mucho `LIST_MAX`, ordenadas así: primero las que más palabras de `query` tienen en su nombre, grupo y etiquetas;
  a igualdad, las que no tienen marcos de foto; luego por nombre. Cada una dice cuántos marcos de foto lleva
  (`photos`). Sin la lista de medidas: la medida ya la dice el encargo y `doc.new` la comprueba.

La regla que sigue el profesor (y que el modelo puede ver): la primera de la lista sin marcos de foto.
"""
from __future__ import annotations

import copy
import functools
import os
import unicodedata


class _Engine:
    """`graphics_engine` (y con él OpenCV) solo cuando hace falta: leer el registro de acciones pasa por aquí
    (`actions.graphics._templates_list` pregunta por el interruptor) y no debe cargar el motor de imagen."""

    def __getattr__(self, name):
        import graphics_engine
        return getattr(graphics_engine, name)


G = _Engine()

ON = os.environ.get("PHOOTFLOW_IA_PLANTILLAS", "") == "1"
LIST_MAX = 10


def on() -> bool:
    return bool(ON)


def set_on(value: bool) -> None:
    """Encender o apagar con el programa en marcha: también vuelve a registrar `graphics.templates.list`, porque las
    herramientas de la IA se leen del registro de acciones (lo normal es la variable de entorno al arrancar)."""
    global ON
    ON = bool(value)
    import actions.graphics as AGR
    AGR.sync_templates_list()


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (text or "").lower()) if unicodedata.category(c) != "Mn")


def preset_of(w: float, h: float) -> str:
    """La medida con nombre de un diseño de w × h px: la del mismo tamaño (±2 %) o, si no, la de la misma forma."""
    same = ""
    for _g, name, pw, ph, pu in G.PRESETS:
        nd = G.new_design(pw, ph, pu)
        if abs(nd["w"] - w) <= 0.02 * w and abs(nd["h"] - h) <= 0.02 * h:
            return name
        if not same and abs(nd["w"] / nd["h"] - w / h) <= 0.01 * (w / h):
            same = name
    return same


@functools.lru_cache(maxsize=1)
def catalog() -> dict:
    """{nombre: plantilla del catálogo}. Un nombre repetido, o igual al de una de siempre, lleva su oficio detrás."""
    import graphics_mytemplates as MT
    out: dict = {}
    for t in MT.catalog():
        name = t["name"]
        if name in G.TEMPLATES or name in out:
            name = f"{t['name']} ({t.get('trade') or 'catálogo'})"
        base, n = name, 2
        while name in G.TEMPLATES or name in out:
            name, n = f"{base} {n}", n + 1
        out[name] = t
    return out


def names() -> list[str]:
    return list(G.TEMPLATES) + (list(catalog()) if on() else [])


def known(name: str) -> bool:
    return name in G.TEMPLATES or (on() and name in catalog())


def size(name: str) -> str:
    if name in G.TEMPLATES:
        return G.TEMPLATE_SIZE.get(name, "")
    d = catalog()[name]["design"]
    return preset_of(d["w"], d["h"])


def group(name: str) -> str:
    if name in G.TEMPLATES:
        return G.TEMPLATE_GROUP.get(name, "")
    t = catalog()[name]
    return t.get("use_name") or t.get("trade") or ""


def words(name: str) -> str:
    """Lo que se mira al buscar: nombre, grupo, oficio y etiquetas, sin tildes."""
    if name in G.TEMPLATES:
        return fold(f"{name} {group(name)}")
    t = catalog()[name]
    return fold(" ".join([name, group(name), t.get("trade", "")] + list(t.get("tags") or [])))


def apply(d: dict, name: str) -> None:
    """Pone la plantilla en la página activa de d, adaptada a su tamaño (como `G.apply_template`)."""
    if name in G.TEMPLATES:
        G.apply_template(d, name)
        return
    src = copy.deepcopy(catalog()[name]["design"])
    G.ensure_pages(src)
    G.reflow(src, d["w"], d["h"])
    G.ensure_pages(d)
    pages = []
    for pg in src["pages"]:
        els = [dict(e, id=G.new_id()) for e in pg["elements"]]
        pages.append({"bg": pg.get("bg", src.get("bg", "#FFFFFF")), "elements": els})
    i = d.get("page", 0)
    d["pages"][i] = pages[0]
    d["pages"][i + 1:i + 1] = pages[1:]
    d["elements"], d["bg"] = pages[0]["elements"], pages[0]["bg"]
    G.sync_page(d)


def rank(candidates: list[str], query: str, photos) -> list[str]:
    """El orden de `templates.list` encendido (ver arriba). `photos(nombre)` = cuántos marcos de foto lleva."""
    q = [w for w in fold(query).replace(",", " ").split() if len(w) >= 3]

    def key(n):
        text = words(n)
        return (-sum(1 for w in q if w in text), photos(n) > 0, fold(n))
    return sorted(candidates, key=key)

"""VECTOR · capa técnica (D-216, sin Qt): una capa cuyo contenido es un croquis exacto de `sketch2d`.

**Dónde vive el dato.** Una capa técnica es una capa normal con:
- `layer["technical"]` = {"v": 1, "units": "mm"} (lo que la marca);
- `layer["sketch_meta"]` = lo que no es un nodo (origen en el mundo, restricciones, cotas, puntos sueltos;
  `sketch2d.vector_bridge.to_vector`);
- cada nodo con su entidad exacta en `node["sketch"]` (con la huella del dibujo que la generó).

Así copiar, pegar, duplicar la capa, deshacer y guardar no necesitan nada aparte: todo va en los dicts de siempre.
El croquis se lee con `sketch_of` (que usa la huella: si alguien cambió el dibujo, manda lo que se ve y la entidad
exacta queda propuesta, `report["stale"]`).

**Unidades y origen.** El croquis va en mm, a escala 1:1 (96 px = 25,4 mm). El cero es la esquina de abajo a la
izquierda de la mesa de trabajo donde se crea, con la y hacia arriba (como en un plano).

**Tinta.** Los nodos guardan un trazo negro fino normal (`INK`): la tinta azul es solo de pantalla (pieza 2) y nunca
se exporta ni se imprime.

**Versiones anteriores del programa.** No se cambia `VERSION` del documento: una versión anterior abre el archivo y
ve una capa normal con líneas negras; guarda el dict tal cual, así que las claves de la capa técnica sobreviven. Si
allí se mueve algo, al volver la huella ya no coincide: manda lo que se ve y la entidad exacta queda propuesta con
su error (lo dice `sketch_of`). Nada se pierde en silencio.

Operaciones (todas con una transacción de `vector_history`, un paso de deshacer cada una): `new_layer`,
`make_technical` («Hacer técnica»: lo que es geometría pasa a entidades exactas y lo demás se queda como está, fuera
del croquis), `make_normal` (vuelve a capa normal: el dibujo no cambia; se dice lo que se pierde).
"""
from __future__ import annotations

import copy
import functools

import vector_model as VM
from sketch2d import tol as STOL
from sketch2d import vector_bridge as VB

KEY = "technical"
VERSION = 1
UNITS = "mm"
INK_MM = 0.25
THEME_FIXED = ("INK",)                    # va al documento: igual de noche y de día
INK = {"fill": None, "stroke": "#05070F", "stroke_w": INK_MM * STOL.PX_PER_MM, "cap": "round", "join": "round",
       "dash": [], "fill_rule": "nonzero"}
GEOMETRY = ("line", "path", "ellipse", "rect", "polygon")   # lo que «Hacer técnica» convierte
PX_PER_MM = STOL.PX_PER_MM


def badge_text() -> str:
    """Etiqueta del lienzo y de Capas."""
    return "Capa técnica · mm · 1:1"


def screen_ink() -> str:
    """Color de la tinta de pantalla (token `theme.TECH`): nunca se guarda en el documento."""
    import theme as T
    return T.TECH


@functools.lru_cache(maxsize=256)
def ink_over(bg: str | None) -> str:
    """La tinta que mejor se lee sobre ese papel: el azul de día o el de noche, sea cual sea el tema del programa."""
    import theme as T
    from brand_core.color import contrast
    paper = bg if isinstance(bg, str) and len(bg) >= 7 and not (len(bg) == 9 and int(bg[7:], 16) < 128) else T.WHITE       # sin fondo: como el papel
    return max((T.load_theme(t)["colors"].get("TECH") or T.TECH for t in ("dia", T.NIGHT)), key=lambda c: contrast(c, paper[:7]))


def paper_ink(doc: dict | None) -> str:
    """La tinta de lo que se está dibujando: la de la primera mesa, de donde sale el cero de la capa."""
    ab = ((doc or {}).get("artboards") or [None])[0]
    return ink_over(ab.get("bg")) if ab else screen_ink()


def active_technical(doc: dict | None, layer_id: str | None) -> dict | None:
    """La capa activa si es técnica."""
    if doc is None or not layer_id:
        return None
    lay = VM.find(doc, layer_id)[0]
    return lay if is_technical(lay) else None


def is_technical(node: dict | None) -> bool:
    return bool(node) and isinstance(node.get(KEY), dict)


def technical_layers(doc: dict) -> list[dict]:
    return [L for L in VM.layers(doc) if is_technical(L)]


def layer_matrix(doc: dict, layer: dict) -> list:
    """Matriz del mundo del padre de los nodos de la capa (raíz × capa)."""
    return VB.mul(doc["root"].get("transform", VM.IDENTITY), layer.get("transform", VM.IDENTITY))


def default_origin(doc: dict) -> list[float]:
    """Esquina de abajo a la izquierda de la primera mesa (en px del mundo); sin mesas, (0, 0)."""
    ab = (doc.get("artboards") or [None])[0]
    if not ab:
        return [0.0, 0.0]
    return [float(ab["x"]), float(ab["y"] + ab["h"])]


def ink() -> dict:
    return VM.style(**copy.deepcopy(INK))


def _empty_meta(origin) -> dict:
    return {"v": 1, "units": UNITS, "origin": [float(origin[0]), float(origin[1])], "constraints": [], "dims": [],
            "points": []}


# ------------------------------------------------------------------ leer

def sketch_of(doc: dict, layer: dict) -> tuple[dict, dict]:
    """El croquis de una capa técnica (en mm) y el informe de `from_vector` (exact, changed, stale…)."""
    return VB.from_vector(layer, parent_matrix=doc["root"].get("transform", VM.IDENTITY))


def normalize(doc: dict) -> dict:
    """Arregla lo que falte en las capas técnicas de un archivo (lo llama `vector_model.normalize`)."""
    for L in VM.layers(doc):
        t = L.get(KEY)
        if t is None:
            continue
        if not isinstance(t, dict):
            L.pop(KEY, None)
            continue
        t.setdefault("v", VERSION)
        if t.get("units") not in STOL.UNITS:
            t["units"] = UNITS
        meta = L.get("sketch_meta")
        if not isinstance(meta, dict):
            L["sketch_meta"] = _empty_meta(default_origin(doc))
        else:
            base = _empty_meta(meta.get("origin") or default_origin(doc))
            for k, v in base.items():
                meta.setdefault(k, v)
            meta["units"] = t["units"]
    return doc


# ------------------------------------------------------------------ cambiar

def new_layer(tx, doc: dict, above_id: str | None = None, name: str | None = None, origin=None) -> str:
    """«＋ Capa técnica»: capa vacía marcada como técnica, encima de `above_id` (o arriba del todo)."""
    names = [x["name"] for x in VM.layers(doc)]
    lay = VM.group(name=name or VM.unique_name(names, "Capa técnica"), layer=True)
    lay[KEY] = {"v": VERSION, "units": UNITS}
    lay["sketch_meta"] = _empty_meta(origin if origin is not None else default_origin(doc))
    ls = VM.layers(doc)
    idx = len(ls)
    if above_id:
        n, par, i = VM.find(doc, above_id)
        if par is doc["root"]:
            idx = i + 1
    tx.insert(ls, idx, lay)
    return lay["id"]


def _plan(layer: dict) -> tuple[list[dict], list[dict]]:
    """(hojas que se convierten, hojas que se quedan como están). Lo oculto se queda; los grupos se miran dentro."""
    convert, keep = [], []

    def rec(node, visible):
        for ch in node.get("children", []):
            vis = visible and ch.get("visible", True)
            if ch.get("type") == "group":
                rec(ch, vis)
            elif vis and ch.get("type") in GEOMETRY and VB.node_entities(ch):
                convert.append(ch)
            else:
                keep.append(ch)
    rec(layer, True)
    return convert, keep


def make_technical(tx, doc: dict, layer_id: str, origin=None) -> dict:
    """«Hacer técnica»: la geometría visible de la capa (líneas, trazados, elipses, rectángulos, polígonos) pasa a
    entidades exactas con la tinta técnica; textos, imágenes, pinturas y lo oculto se quedan como están (fuera del
    croquis). Devuelve el informe: cuántas entidades, qué se queda fuera, qué perdió el relleno y lo que parece un
    círculo (`suggestions`, para proponerlo, nunca cambiarlo solo)."""
    layer, par, _ = VM.find(doc, layer_id)
    if layer is None or par is not doc["root"]:
        raise ValueError("No es una capa")
    if is_technical(layer):
        return {"entities": 0, "kept": [], "unfilled": 0, "suggestions": [], "already": True}
    origin = origin if origin is not None else default_origin(doc)
    convert, keep = _plan(layer)
    # los nodos convertidos pueden estar dentro de grupos con su matriz: se leen desde la capa entera
    probe = copy.deepcopy(layer)
    conv_ids = {n["id"] for n in convert}

    def prune(node):
        node["children"] = [c for c in node.get("children", [])
                            if c.get("type") == "group" or c["id"] in conv_ids]
        for c in node["children"]:
            if c.get("type") == "group":
                prune(c)
    prune(probe)
    probe["sketch_meta"] = _empty_meta(origin)
    for n, _, _ in VM.walk(probe):
        n.pop("sketch", None)                   # lo dibujado manda al hacerla técnica
    sk, rep = VB.from_vector(probe, parent_matrix=doc["root"].get("transform", VM.IDENTITY))
    unfilled = sum(1 for n in convert if (n.get("style") or {}).get("fill"))
    g = VB.to_vector(sk, origin=origin, parent_matrix=layer_matrix(doc, layer), st=ink())
    # fuera lo convertido (y los grupos que quedan vacíos), dentro las entidades exactas
    for n in convert:
        _, p, _ = VM.find(doc, n["id"])
        tx.remove(p["children"], n)

    def drop_empty(node):
        for c in list(node.get("children", [])):
            if c.get("type") == "group":
                drop_empty(c)
                if not c.get("children"):
                    tx.remove(node["children"], c)
    drop_empty(layer)
    for n in g["children"]:
        tx.append(layer["children"], n)
    tx.set(layer, "sketch_meta", g["sketch_meta"])
    tx.set(layer, KEY, {"v": VERSION, "units": UNITS})
    return {"entities": len(g["children"]), "kept": [n["id"] for n in keep], "unfilled": unfilled,
            "suggestions": rep["suggestions"], "already": False}


def make_normal(tx, doc: dict, layer_id: str) -> dict:
    """Vuelve a capa normal. El dibujo no cambia (los nodos son los de siempre); se pierden las entidades exactas,
    las restricciones, las cotas y los puntos sueltos, y el informe dice cuántos."""
    layer, par, _ = VM.find(doc, layer_id)
    if layer is None or par is not doc["root"]:
        raise ValueError("No es una capa")
    if not is_technical(layer):
        return {"exact": 0, "constraints": 0, "dims": 0, "points": 0, "already": True}
    meta = layer.get("sketch_meta") or {}
    exact = 0
    for n, _, _ in VM.walk(layer):
        if n is not layer and "sketch" in n:
            tx.unset(n, "sketch")
            exact += 1
    rep = {"exact": exact, "constraints": len(meta.get("constraints", [])), "dims": len(meta.get("dims", [])),
           "points": len(meta.get("points", [])), "already": False}
    tx.unset(layer, "sketch_meta")
    tx.unset(layer, KEY)
    return rep


def describe_normal(rep: dict) -> str:
    """Lo que se pierde al volver a capa normal, en palabras."""
    parts = []
    if rep.get("dims"):
        parts.append(f"{rep['dims']} cotas")
    if rep.get("constraints"):
        parts.append(f"{rep['constraints']} restricciones")
    if rep.get("points"):
        parts.append(f"{rep['points']} puntos sueltos")
    lost = (", ".join(parts[:-1]) + " y " + parts[-1]) if len(parts) > 1 else (parts[0] if parts else "")
    out = "El dibujo se queda igual, pero las líneas dejan de ser exactas"
    return out + (f" y se pierden {lost}." if lost else ".")


def describe_technical(rep: dict) -> str:
    """Lo que ha hecho «Hacer técnica», en palabras."""
    if rep.get("already"):
        return "La capa ya es técnica."
    out = [f"{rep['entities']} elementos exactos en mm."]
    if rep.get("kept"):
        out.append(f"{len(rep['kept'])} se quedan como dibujo, fuera del plano (textos, imágenes, pinturas u "
                   "ocultos).")
    if rep.get("unfilled"):
        out.append(f"{rep['unfilled']} tenían relleno: en el plano solo cuenta su contorno.")
    if rep.get("suggestions"):
        out.append(f"{len(rep['suggestions'])} parecen círculos: se pueden convertir uno a uno.")
    return " ".join(out)


def sketch_units(layer: dict) -> str:
    return (layer.get(KEY) or {}).get("units", UNITS)


def entity_count(layer: dict) -> int:
    return sum(1 for n, _, _ in VM.walk(layer) if n is not layer and "sketch" in n)


__all__ = ["KEY", "INK", "is_technical", "technical_layers", "sketch_of", "normalize", "new_layer",
           "make_technical", "make_normal", "describe_normal", "describe_technical", "default_origin", "ink"]

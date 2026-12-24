"""El personaje y su guía en un dibujo de VECTOR normal (sin ventanas): una capa por paso, de abajo arriba.

    Fondo (`BACK`)      los puntos o el color del cómic, con candado; al exportar, solo si se pide (`with_back`)
    Personaje (`ROLE`)  las piezas; la postura, las medidas, la cara y los colores la rehacen
    Guía (`guide.ROLE`) el maniquí, con candado; nunca sale al exportar
    Boceto · Color · Sombras (recortada a Color) · Tinta: lo que pinta la persona. **Aquí no se toca nunca.**

`update` rehace Personaje y Guía. Si la persona ha retocado las piezas a mano en el lienzo, lo suyo no se pierde: pasa a otra
capa, oculta, y se dice."""
from __future__ import annotations

import hashlib
import json

import vector_model as VM
from illustration import anatomy as AN
from illustration import figure as FG
from illustration import guide as GD
from illustration.ink import box

ROLE = "ilu_figure"
BACK = "ilu_back"
MODEL = "ilu_model"
SIDE = 2400.0                 # el papel, cuadrado, en px
HEIGHT = 1650.0               # el personaje, sin sombrero
FLOOR = 2230.0
PAPER = "#F6F3EB"
LAYERS = ("Boceto", "Color", "Sombras", "Tinta")
HELP = (ROLE, GD.ROLE, BACK, MODEL)          # lo que hace el programa; lo demás es de la persona
KEPT = "Personaje retocado a mano"


def signature(layer: dict) -> str:
    """Huella de las piezas, sin los ids: dice si alguien las ha cambiado en el lienzo."""
    def bare(n):
        if isinstance(n, dict):
            return {k: bare(v) for k, v in n.items() if k != "id" and v not in (None, [], {}, False)}
        if isinstance(n, (list, tuple)):
            return [bare(v) for v in n]
        return round(float(n), 3) if isinstance(n, (int, float)) and not isinstance(n, bool) else n
    return hashlib.sha256(json.dumps(bare(layer.get("children", [])), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def _index(vd: dict, role: str) -> int:
    return next((i for i, n in enumerate(vd["root"]["children"]) if n.get("pf_role") == role), -1)


def layer_of(vd: dict, role: str) -> dict | None:
    i = _index(vd, role)
    return vd["root"]["children"][i] if i >= 0 else None


def _figure_layer(char: dict) -> dict:
    lay = VM.group([FG.draw(char, HEIGHT, SIDE / 2, FLOOR)], "Personaje", layer=True)
    lay["pf_role"] = ROLE
    return lay


def back_layer(char: dict) -> dict | None:
    """El fondo del cómic, o None."""
    b = char.get("back") or {}
    if char.get("style") != "comic" or b.get("kind", "nada") == "nada":
        return None
    from illustration import comic
    kids = [box(0, 0, SIDE, SIDE, 0, b["colors"][0], name="Color")]
    if b["kind"] == "puntos":
        kids.append(comic.dots(0, 0, SIDE, SIDE, b["colors"][1], SIDE / 48))
    lay = VM.group(kids, "Fondo", layer=True)
    lay.update(pf_role=BACK, locked=True)
    return lay


def with_back(vd: dict) -> dict:
    """El mismo dibujo, para guardarlo con su fondo."""
    ch = [{k: v for k, v in n.items() if k != "pf_role"} if n.get("pf_role") == BACK else n for n in vd["root"]["children"]]
    return dict(vd, root=dict(vd["root"], children=ch))


def _seal(vd: dict) -> dict:
    """Completa el documento y apunta la huella de las piezas tal como quedan guardadas."""
    vd = VM.normalize(vd)
    lay = layer_of(vd, ROLE)
    if lay is not None:
        lay["ilu_sig"] = signature(lay)
    return vd


def build(name: str, char: dict | None, figure: bool = True, guide: bool = True, opacity: float = .35) -> dict:
    """El dibujo nuevo. Sin `char`, la hoja en blanco: solo las capas para pintar."""
    vd = VM.new_document(SIDE, SIDE, name)
    vd["artboards"][0].update(name="Papel", bg=PAPER)
    back = back_layer(char) if char else None
    kids = [back] if back else []
    if char and figure:
        kids.append(_figure_layer(char))
    if char:
        kids.append(GD.layer(char, HEIGHT, SIDE / 2, FLOOR, SIDE * .08, SIDE * .92, opacity, guide))
    kids += [VM.group(name=n, layer=True) for n in LAYERS]
    kids[-2]["clip"] = True                                        # Sombras, dentro de Color
    if char:
        kids[-4]["opacity"] = .35                                  # el boceto, suave, para pasar a tinta encima
    vd["root"]["children"] = kids
    vd["view"]["rulers"] = False
    vd["swatches"] = [c for _k, _n, c in FG.colors(char["look"])] if char else ["#1B1E2B"]
    return _seal(vd)


def update(vd: dict, char: dict, figure: bool = True, guide: bool = True, opacity: float = .35) -> dict:
    """Rehace el personaje y la guía en `vd`. Devuelve {"kept": nombre de la capa con lo retocado a mano, o ""}."""
    kids, kept = vd["root"]["children"], ""
    b, i = back_layer(char), _index(vd, BACK)
    if i >= 0:
        was = kids.pop(i)
        if b:
            b.update(id=was["id"], visible=was["visible"], opacity=was["opacity"])
    if b:
        kids.insert(0, b)
    i = _index(vd, ROLE)
    old = kids[i] if i >= 0 else None
    if old is not None and old.get("ilu_sig") and signature(old) != old["ilu_sig"]:
        old.pop("pf_role"), old.pop("ilu_sig")
        kept = VM.unique_name([n["name"] for n in kids if n is not old], KEPT)
        old.update(name=kept, visible=False)
        old = None
        i += 1
    if figure:
        new = _figure_layer(char)
        if old is not None:
            new.update({k: old[k] for k in ("id", "name", "visible", "locked", "opacity", "transform", "blend", "mask") if k in old})
            kids[i] = new
        else:
            kids.insert(max(0, i), new)
    elif old is not None:
        kids.pop(i)
    g = GD.layer(char, HEIGHT, SIDE / 2, FLOOR, SIDE * .08, SIDE * .92, opacity, guide)
    j = _index(vd, GD.ROLE)
    if j >= 0:
        g["id"] = kids[j]["id"]
        kids[j] = g
    else:
        kids.insert(_index(vd, ROLE) + 1, g)
    _seal(vd)
    return {"kept": kept}


def put_model(vd: dict, href: str, sig: str, opacity: float, visible: bool = True) -> None:
    """El modelo 3D, en su capa con candado debajo de lo que se dibuja. Con `href` vacío, se quita."""
    kids, i = vd["root"]["children"], _index(vd, MODEL)
    old = kids.pop(i) if i >= 0 else None
    if not href:
        return
    lay = VM.group([VM.image(href, 0, 0, SIDE, SIDE, "Modelo")], "Modelo 3D", layer=True)
    lay.update(pf_role=MODEL, locked=True, opacity=opacity, visible=visible, ilu_sig=sig)
    if old is not None:
        lay["id"] = old["id"]
    kids.insert(i if i >= 0 else max(_index(vd, r) for r in (BACK, ROLE, GD.ROLE)) + 1, lay)


def painted(vd: dict) -> list[str]:
    """Capas con algo hecho a mano. No se mueve solo al cambiar la postura."""
    return [n["name"] for n in VM.layers(vd) if n.get("pf_role") not in HELP and n.get("children")]


def skeleton(char: dict) -> dict:
    """Los puntos del muñeco en el papel."""
    return AN.skeleton(char["body"], char["pose"], HEIGHT, SIDE / 2, FLOOR)


def picture(vd: dict, scale: float, only: str = "", transparent: bool = True):
    """El dibujo como QImage. `only`: «figure» = solo el personaje, «paint» = solo lo hecho a mano."""
    import vector_render as VR
    if only:
        keep = (lambda n: n.get("pf_role") == ROLE) if only == "figure" else (lambda n: n.get("pf_role") not in HELP)
        vd = dict(vd, root=dict(vd["root"], children=[n for n in vd["root"]["children"] if keep(n)]))
    return VR.render_image(vd, 0, scale, transparent)

"""Cómo llega una pieza o un ensamblaje a otro módulo (D-293): la escena con sus materiales puestos, sin Qt.

    sc, notes = scene(cfg, doc, engine, carpeta, malla)            # RENDER: cada material con su textura
    sc, notes = scene(…, flat=True)                                # SCULPT: cada material, de su color

Un objeto por cuerpo («body-<id>») o por copia («copy-<id>», con todos sus cuerpos dentro). Donde hay material manda el material; donde no, los
colores de trabajo (`forms.colors`), cada uno como un material para poder cambiarlo allí. La pieza de FORMS no cambia.
"""
from __future__ import annotations

import numpy as np

from . import colors as CO
from . import doc as D
from . import gestures as G
from . import kinds as K
from . import mass as MA
from . import materials as FMT


class _Wear:
    """Los materiales de la escena, cada uno una vez."""

    def __init__(self, sc: dict, cfg: str, flat: bool):
        from render3d import materials as MT
        self.sc, self.lib, self.flat, self.made = sc, MT.Library(cfg), flat, {}

    def material(self, part: dict, name: str) -> str | None:
        """El de la biblioteca; None si no se sabe cómo se ve."""
        from render3d import scene as SC
        if name not in self.made:
            got = FMT.skin(self.lib, part, name)
            if got is None:
                return None                                   # otra pieza puede traer a qué se parece
            m, texs = got
            maps = {} if self.flat else {k: SC.add_texture(self.sc, t["data"], t["mime"], t["name"], t["wrap"]) for k, t in texs.items()}
            m = {**m, "name": name, "maps": maps}
            if self.flat:
                m = {**m, "color": _mean(m["color"], texs.get("base")), "tex": {}}
            self.made[name] = SC.add_material(self.sc, SC.material(**m))
        return self.made[name]

    def color(self, c: str) -> str:
        from render3d import scene as SC
        if ("color", c) not in self.made:
            name = "Material de la pieza" if CO.name(c) == c else f"Color {CO.name(c)}"
            self.made["color", c] = SC.add_material(self.sc, SC.material(name=name, color=c, roughness=0.45))
        return self.made["color", c]


def _mean(color: str, tex: dict | None) -> str:
    """El color medio que se ve con su textura."""
    k = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    if tex:
        import cv2
        im = cv2.imdecode(np.frombuffer(tex["data"], np.uint8), cv2.IMREAD_COLOR)
        if im is not None:
            k = [a * b / 255 for a, b in zip(k, im.reshape(-1, 3).mean(axis=0)[::-1])]
    return "#%02X%02X%02X" % tuple(round(v) for v in k)


def one_skin(q: dict, faces: list[dict]) -> dict:
    """Los trozos de una misma forma libre pasan a ser una sola cara: RENDER dibuja la raya entre caras distintas, y ahí no hay canto."""
    first, to = {}, []
    for i, f in enumerate(faces):
        n = next((n for n in f.get("names") or () if "/skin/q" in n), None)
        to.append(first.setdefault(n.rpartition("/")[0], i) if n else i)
    return {**{k: v for k, v in q.items() if k != "drawn"}, "face": np.array(to, q["face"].dtype)[q["face"]]} if first else q


def _prims(shown: G.Shown, part: dict, mix: dict, piece: str, wear: _Wear, missing: set) -> dict[str, list]:
    """{cuerpo: [mallas, cada una con su material]}. `mix` = de quién es el material (la pieza, o el puesto en el ensamblaje)."""
    cols, out = [c for c, _ in shown.colors(part, piece)], {}
    for n in (sc := shown.scene(piece, apart=True)[0])["nodes"]:
        body = str(n["id"]).removeprefix("body-")
        q = {k: v for k, v in sc["meshes"][n["mesh"]]["prims"][0].items() if k != "lines"}
        name = MA.body_material(mix, body)
        mat = wear.material(mix, name) if name else None
        if name and mat is None:
            missing.add(name)
        out[body] = [{**one_skin(q, shown.faces), "mat": mat}] if mat else [{**one_skin(x, shown.faces), "mat": wear.color(c)} for c, x in G.by_color(q, cols)]
    if D.skins(part):                                          # una superficie abierta se ve también por dentro
        for q in (q for ps in out.values() for q in ps):
            wear.sc["materials"][q["mat"]]["double_sided"] = True
    return out


def _say(missing: set) -> list[str]:
    return [f"No sé cómo se ve «{n}»: va con el color que tiene en FORMS" for n in sorted(missing)]


def scene(cfg: str, doc: dict, engine, folder: str, mesh: dict, flat: bool = False, progress=None) -> tuple[dict, list[str]]:
    from render3d import scene as SC
    sc, missing, notes = SC.new_scene(), set(), []
    wear = _Wear(sc, cfg, flat)

    def put(name, prims, m, oid):
        mid = SC.new_id()
        sc["meshes"][mid] = {"name": name, "prims": prims}
        SC.add_node(sc, mid, name, m, oid=oid)
    if K.of(doc) != "assembly":
        from . import weld as WE
        from .export import HELIX_SECONDS, helices
        part = D.first(doc)
        r = engine.call("rebuild", {**D.plan(part, common=doc["params"], files=folder), "topology": True, "mesh": mesh},
                        HELIX_SECONDS if helices(part) else None, progress=lambda f, *_a: progress(f) if progress else None)
        if not r["body"]:
            raise ValueError(f"«{doc['name']}» no tiene volumen: ábrela en FORMS")
        names = {**(WE.names(part["weld"]) if part.get("weld") else {}), **{f["id"]: f["name"] for f in part["features"] if f.get("name")}, **D.half_names(part, doc["name"])}
        got = _prims(G.Shown(r), part, part, part.get("color") or D.COLOR, wear, missing)
        for k, (body, prims) in enumerate(got.items(), 1):
            put(names.get(body) or (f"Cuerpo {k}" if len(got) > 1 else "Pieza"), prims, G.ZUP, f"body-{body}")
        return sc, [f"«{doc['name']}»: {f['message']}" for f in r["failed"]] + _say(missing)
    from . import assembly as A
    a, made = A.Assembly(engine, cfg, doc, mesh), {}
    names = A.copy_names(doc)
    for i, p in enumerate(doc["parts"]):
        if progress:
            progress(i / max(len(doc["parts"]), 1))
        try:
            own = A.recipe(doc, folder, p["id"])["part"]
            shown = G.Shown(a.info(p["id"]))
        except (ValueError, OSError) as e:
            notes.append(f"«{p['name']}» no se ha podido traer: {e}")
            continue
        mix = p if p.get("own_material") and not own.get("weld") else own
        made[p["id"]] = [q for prims in _prims(shown, own, mix, p["color"], wear, missing).values() for q in prims]
    for c in doc["copies"]:
        if c["part"] in made:
            put(names[c["id"]], made[c["part"]], G.ZUP @ np.vstack([np.array(c["m"], float).reshape(3, 4), [0, 0, 0, 1]]), f"copy-{c['id']}")
    if not sc["nodes"]:
        raise ValueError(f"«{doc['name']}» no tiene nada que se pueda llevar")
    return sc, notes + _say(missing)

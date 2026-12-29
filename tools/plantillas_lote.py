"""Taquigrafía para escribir un lote de plantillas: se dice el post de 4:5 y las demás medidas salen con reglas, retocables una a una.
Escribe `composiciones_<lote>.json`, `estilos_<lote>.json` y `recetas_<lote>.json`, que son los que mandan.

    from plantillas_lote import Lot
    b = Lot("retrato1", "Retrato", "portrait")
    t = b.new("retrato-sesion-arco", "Sesión en estudio", "sesion_fotos", "arco-con-foto", "Foto en arco", colors, fonts, "sesión foto")
    t.photo("foto", "Foto", 90, 90, 900, 800, "ejemplos/retrato1.jpg")
    t.text("titulo", "Título", "display", "ink", 90, 900, 900, 120, "Una hora\\npara ti", field="title", lines=2)
    b.save()

Reglas (en unidades de 1080 de ancho): en la historia todo baja 255; en el cuadrado, altos y letras encogen; en el A3, se estiran un poco.
`bleed`: "full" = toda la página, "t" / "b" = llega hasta el borde de arriba / abajo. `an` = a qué lado se agarra un dibujo al encoger.
`sq`, `st`, `a3` = lo que cambia en esa medida (False = esa medida no lo lleva).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import template_kit as K  # noqa: E402

H = {"post": 1350, "square": 1080, "story": 1920, "a3": K.tall("a3")}
KY = {"post": 1.0, "square": .775, "story": 1.0, "a3": H["a3"] / 1350}
OFF = {"post": 0, "square": 14, "story": 255, "a3": 0}
KT = {"post": 1.0, "square": .80, "story": 1.0, "a3": 1.05}


def _r(v):
    return round(v, 1)


class Template:
    def __init__(self, lot, comp, recipe):
        self.lot, self.c, self.r = lot, comp, recipe

    def _add(self, p, post, how, sq, st, a3):
        p["post"] = post
        for z, more in (("square", sq), ("story", st), ("a3", a3)):
            if more is False:
                p[z] = False
                continue
            b, k = {}, KY[z]
            b["y"] = post["y"] * k + OFF[z]
            if how == "text":
                b["size"] = post["size"] * KT[z]
            elif how == "stretch":                                                           # el hueco se estira a lo alto
                b["h"] = post["h"] * k
            else:                                                                            # un dibujo conserva su forma
                q = min(k, 1.07)
                b["w"], b["h"] = post["w"] * q, post["h"] * q
                b["x"] = post["x"] + (post["w"] - b["w"]) * {"l": 0, "c": .5, "r": 1}[how]
                b["y"] += post["h"] * (k - q) / 2
            b.update(more or {})
            bleed = p.get("_bleed", "")
            if bleed == "full":
                b = {"x": 0, "y": 0, "w": 1080, "h": H[z]}
            elif bleed == "b":
                b["h"] = H[z] - b["y"]
            elif bleed == "t":
                b["h"], b["y"] = b["y"] + b.get("h", post.get("h", 0)), 0
            p[z] = {x: _r(v) if isinstance(v, float) else v for x, v in b.items()}
        p.pop("_bleed", None)
        if p["post"] is False:
            p.pop("post")
        self.c["parts"].append(p)
        return self

    def text(self, id, name, font, color, x, y, w, size, words, field="info", role=None, lines=1, align="left", sq=None, st=None, a3=None, at=None, fill=False, rot=0, **kw):
        post = {"x": x, "y": y, "w": w, "size": size}
        for k, v in (("lines", lines if lines > 1 else 0), ("at", at), ("fill", fill), ("rot", rot)):
            if v:
                post[k] = v
        p = {"id": id, "name": name, "kind": "text", "font": font, "color": color, "role": role or ("title" if field == "title" else "free" if not field else "info"), **kw}
        if field:
            p["field"] = field
        if align != "left":
            p["align"] = align
        self.r["texts"][id] = words
        return self._add(p, post, "text", sq, st, a3)

    def art(self, id, name, art, x, y, w, h, args=None, an="c", bleed="", sq=None, st=None, a3=None, **kw):
        return self._add({"id": id, "name": name, "kind": "art", "art": art, "args": args or {}, "_bleed": bleed, **kw}, {"x": x, "y": y, "w": w, "h": h},
                         "stretch" if an == "s" else an, sq, st, a3)

    def box(self, id, name, x, y, w, h, fill, bleed="", an="s", sq=None, st=None, a3=None, **kw):
        return self._add({"id": id, "name": name, "kind": "shape", "fill": fill, "_bleed": bleed, **kw}, {"x": x, "y": y, "w": w, "h": h}, "stretch" if an == "s" else an, sq, st, a3)

    def photo(self, id, name, x, y, w, h, file, field="photo", an="s", bleed="", sq=None, st=None, a3=None, **kw):
        if field == "photo" and "photo" not in self.r:
            self.r["photo"] = file
        else:
            self.r.setdefault("logos", {})[field] = file
        return self._add({"id": id, "name": name, "kind": "photo", "field": field, "role": kw.pop("role", "person"), "_bleed": bleed, **kw}, {"x": x, "y": y, "w": w, "h": h},
                         "stretch" if an == "s" else an, sq, st, a3)

    def qr(self, id, name, x, y, w, link, color="ink", back="light", an="c", **kw):
        self.r["texts"][id] = link
        z = {k: kw.pop(k, None) for k in ("sq", "st", "a3")}
        return self._add({"id": id, "name": name, "kind": "qr", "field": "qr", "color": color, "back": back, **kw}, {"x": x, "y": y, "w": w, "h": w}, an, z["sq"], z["st"], z["a3"])


class Lot:
    def __init__(self, name, trade, space):
        self.name, self.trade, self.space, self.items = name, trade, space, []

    def new(self, id, name, use, comp, comp_name, colors, fonts, tags, about="", trade="", space="", bg="bg"):
        c = {"id": comp, "name": comp_name, "bg": bg, "parts": []}
        f = {k: {"family": v[0], "line": v[1], **(v[2] if len(v) > 2 else {})} for k, v in zip(("display", "title", "text"), fonts)}
        s = {"id": comp, "name": comp_name, "about": about or comp_name, "colors": colors, "fonts": f}
        r = {"id": id, "name": name, "trade": trade or self.trade, "space": space or self.space, "use": use, "composition": comp, "style": comp, "tags": tags.split(), "texts": {}}
        self.items.append((c, s, r))
        return Template(self, c, r)

    def save(self):
        for i, n in enumerate(("composiciones", "estilos", "recetas")):
            with open(os.path.join(K.KIT, f"{n}_{self.name}.json"), "w", encoding="utf-8", newline="\n") as f:
                json.dump({"version": 1, "items": [x[i] for x in self.items]}, f, ensure_ascii=False)

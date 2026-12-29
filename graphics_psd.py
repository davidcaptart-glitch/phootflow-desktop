"""PSD de Photoshop → diseño nuevo de GRAPHICS (D-431). Sin ventanas; con su informe (`interchange.report`).

El PSD lo lee y lo compone EDITS (`edits_psd.import_psd`, en una carpeta temporal) y aquí cada capa pasa a ser un elemento:
imagen en su sitio, texto editable, grupos, opacidad y capas ocultas. GRAPHICS no tiene modos de fusión, ni ajustes sobre lo
de debajo, ni máscaras pintadas: una capa con máscara, recorte o sombra llega ya con ella aplicada; y todo lo que queda por
debajo de la última fusión o ajuste se une en una sola imagen, para que se vea igual. El informe lo dice.

`import_psd(ruta, carpeta de diseños)` → (diseño sin guardar, informe). Las imágenes van a `<diseños>/psd/<id>/`.
"""
from __future__ import annotations

import os
import shutil

import cv2
import numpy as np

import edits_engine as EE
import edits_psd as EP
import graphics_engine as G
from edits_psd import Cancelled  # noqa: F401 - lo usa la ventana
from interchange.report import Report

PRINT_FROM = 150.0                # ppp desde los que el PSD es para imprimir: el diseño va en mm
NOT_HERE = {"Modos de fusión", "Capas de ajuste", "Máscaras", "Capas recortadas a la de abajo", "Grupos", "Opacidad",
            "Textos editables", "Capas de píxeles", "Fondo"}       # lo que aquí se cuenta de nuevo
FIT = EP.TEXT_FIT


def _simple(lay: dict) -> bool:
    """La imagen de la capa vale tal cual."""
    return lay["kind"] == "image" and not lay.get("mask") and not EE.fx_of(lay) and lay.get("cut", "none") == "none" \
        and not lay.get("harmonize") and not lay.get("quad") and not lay.get("rot") and not lay.get("angle")


def _needs_below(lay: dict) -> bool:
    """¿Depende de lo que tiene debajo?"""
    if not lay.get("visible", True) or lay.get("clip"):
        return False
    if lay["kind"] == "group":
        return lay.get("blend", "normal") != "normal"
    return lay["kind"] not in EE.CLIP_BASES or lay.get("blend", "normal") != "normal" or "glow" in EE.fx_of(lay)


class _Maker:
    def __init__(self, folder: str, canvas: str, doc: dict, out: str, rep: Report, cancelled):
        self.folder, self.canvas, self.doc, self.out, self.rep = folder, canvas, doc, out, rep
        self.cancelled = cancelled
        im = EE.load_original(canvas)
        self.H, self.W = im.shape[:2]
        self.k = 0
        self.tell(None, 1)
        self.els: list = []

    def tell(self, progress, total: int):
        self.progress, self.total, self.done = progress, max(1, total), 0

    def step(self, name: str):
        self.check()
        self.done += 1
        if self.progress:
            self.progress(min(self.done, self.total), self.total, name)

    def check(self):
        if self.cancelled and self.cancelled():
            raise Cancelled

    def file(self) -> str:
        self.k += 1
        return os.path.join(self.out, f"capa {self.k:03d}.png")

    def shot(self, layers: list, empty: bool = True):
        """Esas capas compuestas por EDITS (sin nada debajo si `empty`) → (ruta, caja) o None si no se ve nada."""
        self.check()
        layers = [dict(l) for l in layers]
        if empty and not EE.is_empty(layers):
            layers.insert(0, EE.new_layer("background", mode="empty"))
        img, a = EE.render_final(self.folder, self.canvas, dict(self.doc, layers=layers))
        if a is None:
            a, box = None, (0, 0, self.W, self.H)
        else:
            on = a > 0.002
            if not on.any():
                return None
            ys, xs = np.flatnonzero(on.any(1)), np.flatnonzero(on.any(0))
            box = (int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1)
        x0, y0, x1, y1 = box
        rgb = EP._u8(img[y0:y1, x0:x1])[..., ::-1]
        px = rgb if a is None else np.dstack([rgb, EP._u8(a[y0:y1, x0:x1])])
        path = self.file()
        ok, data = cv2.imencode(".png", px, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok:
            raise OSError("no se ha podido guardar una capa")
        with open(path, "wb") as f:
            f.write(data.tobytes())
        return path, box

    def image(self, got, name: str, opacity=100.0, hidden=False, group=None, **kw):
        if got is None:
            return None
        path, (x0, y0, x1, y1) = got
        el = G.base_el("image", x0, y0, x1 - x0, y1 - y0, path=path, zoom=1.0, fx=0.5, fy=0.5, radius=0.0, bw=False)
        el.update(name=name, opacity=round(opacity / 100, 4), hidden=hidden, **kw)
        if group:
            el["group"] = group
        self.els.append(el)
        return el

    def layer(self, lay: dict, clipped: list, group=None, hidden=False):
        """Una capa de imagen con lo recortado a ella."""
        self.step(lay["name"])
        hid = hidden or not lay.get("visible", True)
        plain = dict(lay, opacity=100, visible=True, blend="normal", parent=None)
        if _simple(lay) and not clipped:
            self.check()
            w, h = _png_size(lay["path"])
            ww = lay["width"] / 100 * self.W
            path = self.file()
            shutil.copyfile(lay["path"], path)
            x0, y0 = lay["x"] * self.W, lay["y"] * self.H
            got = path, (x0, y0, x0 + ww, y0 + ww * h / w)
        else:
            got = self.shot([plain] + [dict(c, parent=None) for c in clipped])
            if got:
                self.rep.changed("Máscaras, recortes y sombras", "ya aplicados a la imagen de su capa", where=lay["name"])
        if self.image(got, lay["name"], float(lay.get("opacity", 100)), hid, group) and not hid:
            self.rep.kept("Capas de imagen")
        if got and hid and lay["name"] != EP.MERGED:
            self.rep.kept("Capas ocultas")

    def run(self, layers: list, group=None, hidden=False):
        """Capas de un mismo nivel, de abajo arriba (los grupos, con lo suyo dentro)."""
        i = 0
        while i < len(layers):
            node = layers[i]
            i += 1
            if isinstance(node, tuple):
                self.group(node[0], node[1], hidden)
                continue
            clipped = []
            while node["kind"] in EE.CLIP_BASES and i < len(layers) and not isinstance(layers[i], tuple) and layers[i].get("clip"):
                clipped.append(layers[i])
                i += 1
            if node["kind"] in EE.CLIP_BASES:
                self.layer(node, clipped, group, hidden)
            else:                                                # un ajuste oculto: aquí no hay dónde ponerlo
                self.rep.failed("Ajustes ocultos", "GRAPHICS no tiene capas de ajuste", where=node["name"])

    def group(self, grp: dict, kids: list, hidden=False):
        hid = hidden or not grp.get("visible", True)
        flat = [l for k in kids for l in ([k] if not isinstance(k, tuple) else [k[0]] + list(k[1]))]
        op = float(grp.get("opacity", 100))
        if not hid and (op < 100 or grp.get("mask")):
            g = dict(grp, opacity=100)
            self.image(self.shot(flat + [g]), grp["name"], op)
            self.rep.changed("Grupos", "como una sola imagen: el grupo tiene su propia opacidad o máscara", where=grp["name"])
            return
        if hid and any(_needs_below(l) for l in flat):
            self.rep.failed("Grupos ocultos con fusiones o ajustes", "solo se conservan al abrirlo en EDITS", where=grp["name"])
            return
        n = len(self.els)
        self.run(kids, G.new_id(), hid)
        if len(self.els) - n > 1:
            self.rep.kept("Grupos")

    def text(self, lay: dict):
        hid = not lay.get("visible", True)
        el = _text_el(lay, self.W, self.H) if not lay.get("fx") else None
        if el is None and not hid:
            self.image(self._overlay(lay), lay["name"], float(lay.get("opacity", 100)))
            self.rep.changed("Textos", "como imagen: con nuestras letras no ocupa lo mismo", where=lay["name"])
            el = _text_el(lay, self.W, self.H, fit=False)
            hid = True
        elif el is None:
            el = _text_el(lay, self.W, self.H, fit=False)
        elif not hid:
            self.rep.kept("Textos editables")
        if el:
            el.update(name=lay["name"], hidden=hid, opacity=round(float(lay.get("opacity", 100)) / 100, 4))
            self.els.append(el)

    def _overlay(self, lay):
        a = EE.overlay_rgba((self.H, self.W), dict(lay, opacity=100))
        box = _ink(a[0][..., 3]) if a else None
        if box is None:
            return None
        x0, y0, x1, y1 = box
        path = self.file()
        ok, data = cv2.imencode(".png", cv2.cvtColor(EP._u8(a[0][y0:y1, x0:x1]), cv2.COLOR_RGBA2BGRA))
        with open(path, "wb") as f:
            f.write(data.tobytes())
        return path, box


def _png_size(path: str) -> tuple[int, int]:
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def _ink(a):
    on = a > 0.02
    ys, xs = np.flatnonzero(on.any(1)), np.flatnonzero(on.any(0))
    return (int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1) if len(xs) else None


def _text_el(lay: dict, W: int, H: int, fit: bool = True) -> dict | None:
    """El texto de EDITS como elemento, con la tinta en el mismo sitio. None si `fit` y no ocupa lo mismo."""
    box = EE.ink_box((H, W), dict(lay, visible=True, opacity=100))
    if box is None:
        return None
    size = float(lay["size"]) / 100 * H
    el = G.base_el("text", 0, 0, W * 4.0, 10, text=lay["text"], font=lay.get("font", "Arial"), size=round(size, 2),
                   bold=bool(lay.get("bold")), italic=bool(lay.get("italic")), color=lay.get("color", "#000000"),
                   align=lay.get("align") or "left", line=1.0, spacing=0.0, upper=False)
    runs = [dict(x) for x in lay.get("runs") or []]
    if runs and "".join(x.get("t", "") for x in runs) == lay["text"]:
        for key, flag in (("bold", "b"), ("italic", "i")):       # lo que es de todo el texto, fuera de los tramos
            if all(x.get(flag) for x in runs if x["t"].strip()):
                el[key] = True
                for x in runs:
                    x.pop(flag, None)
        if any(len(x) > 1 for x in runs):
            el["runs"] = runs
    want_w, want_h = box[2] - box[0], box[3] - box[1]

    def ink():
        b = G.text_outline(el).boundingRect()
        return b.x(), b.y(), b.width(), b.height()

    if "\n" in lay["text"]:                                      # el interlineado que da el mismo alto
        h1 = ink()[3]
        el["line"] = 2.0
        h2 = ink()[3]
        el["line"] = round(min(4.0, max(0.4, 1 + (want_h - h1) / (h2 - h1))), 4) if h2 > h1 else 1.15
    x, y, w, h = ink()
    if fit and (w <= 0 or h <= 0 or abs(w / want_w - 1) > FIT or abs(h / want_h - 1) > FIT):
        return None
    pad = size * 0.25                                            # la caja, justa: con aire para que no salte de línea
    side = {"center": (el["w"] - w) / 2 - pad, "right": el["w"] - w - 2 * pad}.get(el["align"], 0.0)
    el["w"] = round(w + 2 * pad + (x if el["align"] == "left" else 0), 2)
    if side > 0:
        x = ink()[0]
    el["x"], el["y"] = round(box[0] - x, 2), round(box[1] - y, 2)
    el["h"] = round(G.text_height(el), 2)
    return el


def _tree(layers: list) -> list:
    """Lo de EDITS (los hijos, sueltos debajo de su grupo) → [capa | (grupo, [capas])], con lo oculto incluido."""
    out: list = []
    kids: dict = {}
    for l in layers:
        if l.get("parent"):
            kids.setdefault(l["parent"], []).append(l)
        elif l["kind"] == "group":
            out.append((l, kids.pop(l["id"], [])))
        else:
            out.append(l)
    for rest in kids.values():                                   # sin su grupo: a la vista
        out += [dict(l, parent=None) for l in rest]
    return out


def import_psd(path: str, designs: str, progress=None, cancelled=None) -> tuple[dict, Report]:
    """El PSD como diseño nuevo, sin guardar. `UnsafeFile` si no se puede abrir; `Cancelled` si se cancela."""
    import temporales
    tmp = temporales.carpeta("phootflow-psd")             # se borra al acabar, también si falla o se cae
    out = ""
    try:
        canvas, doc, got = EP.import_psd(path, tmp, progress, cancelled)
        rep = Report(path, got.fmt)
        for e in got.entries():
            if e.kind == "kept" and e.what in NOT_HERE:
                continue
            for n, where in enumerate(e.where or [""]):
                rep._add(e.kind, e.what, e.how.replace("EDITS", "GRAPHICS"), e.count - len(e.where or [""]) + 1 if not n else 1, where)
        name = os.path.splitext(os.path.basename(path))[0]
        dpi = got.dpi
        d = G.new_design(10, 10, "px", name)
        out = os.path.join(designs, "psd", d["id"])
        os.makedirs(out)
        m = _Maker(tmp, canvas, doc, out, rep, cancelled)
        pix = [l for l in doc["layers"] if l["kind"] not in EE.OVERLAY]
        empty = EE.is_empty(pix)
        tree = _tree([l for l in pix if not (l["kind"] == "background" and l.get("mode") == "empty")])
        cut = 0                                                  # hasta aquí se une todo
        for i, node in enumerate(tree):
            grp, kids = node if isinstance(node, tuple) else (node, [])
            if _needs_below(grp) or (grp.get("visible", True) and any(_needs_below(k) for k in kids)):
                cut = i + 1
                while cut < len(tree) and not isinstance(tree[cut], tuple) and tree[cut].get("clip"):
                    cut += 1
        flat = [l for n in tree[:cut] for l in ((list(n[1]) + [n[0]]) if isinstance(n, tuple) else [n])]
        seen = [l["name"] for l in flat if l.get("visible", True) and l["kind"] != "group"]
        back = m.shot(flat, empty=empty)
        if cut:
            m.image(back, "Fondo y capas unidas", locked=not empty)
            for nm in seen:
                rep.changed("Capas con fusiones o ajustes, y las de debajo", "unidas en una imagen: GRAPHICS no tiene modos de "
                            "fusión ni ajustes sobre lo de debajo. En EDITS se abren sueltas", where=nm)
            if len(seen) < sum(1 for l in flat if l["kind"] != "group"):
                rep.failed("Capas ocultas que quedaban debajo", "no llegan; en EDITS sí")
        elif not empty:
            m.image(back, "Fondo", locked=True)
            rep.kept("Fondo")
        texts = [l for l in doc["layers"] if l["kind"] == "text"]
        m.tell(progress, sum(1 + (len(n[1]) if isinstance(n, tuple) else 0) for n in tree[cut:]) + len(texts))
        m.run(tree[cut:])
        for l in texts:
            m.step(l["name"])
            m.text(l)
        k = G.PRINT_DPI / dpi if dpi >= PRINT_FROM else 1.0
        d.update(w=round(m.W * k, 2), h=round(m.H * k, 2), bg="#FFFFFF00" if empty else "#FFFFFF")
        if k != 1.0 or dpi >= PRINT_FROM:
            d.update(unit="mm", dpi=G.PRINT_DPI)
            for e in m.els:
                for key in ("x", "y", "w", "h", "size"):
                    if key in e:
                        e[key] = round(e[key] * k, 3)
        d["elements"] = m.els
        d["pages"] = [{"bg": d["bg"], "elements": m.els}]
        for n in got.notes:
            rep.note(n)
        return d, rep
    except BaseException:
        if out:
            shutil.rmtree(out, ignore_errors=True)               # creada aquí, solo con lo nuestro
        raise
    finally:
        temporales.quitar(tmp)

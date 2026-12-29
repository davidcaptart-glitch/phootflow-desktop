"""PSD de Photoshop ⇄ documento de EDITS (D-431). Sin ventanas; con su informe (`interchange.report`).

`import_psd(ruta, carpeta)` crea un lienzo **nuevo** en `<carpeta>/.phootflow/edits/lienzos/` con las capas del PSD, cada
una en su sitio: píxeles, objetos inteligentes y formas (imagen), grupos, opacidad, fusión, máscaras, recorte a la de
abajo, los ajustes que EDITS también tiene y el texto. El PSD no se toca ni se enlaza.

Lo que EDITS no puede dar igual va como imagen fiel de esa capa y, si dentro había algo editable, se guarda también
oculto (texto, contenido del grupo). Encima queda oculta la imagen que guardó Photoshop, para comparar; `likeness`
mide la diferencia.

`export_psd(…)` guarda el PSD: ver más abajo.
"""
from __future__ import annotations

import os

import cv2
import numpy as np

import edits_engine as EE
from interchange.psd_read import BLUR, DRAWN, FX_NAMES, Node, Psd, match_font, open_psd, read_text
from interchange.report import Report

UNTESTED = ("Probado con los 681 archivos de prueba de psd-tools: la mitad salen iguales; «cortar a través», el mezclador "
            "de canales y la corrección selectiva aún no. Compáralo con la capa oculta «Como lo guardó Photoshop».")
TEXT_FIT = 0.08                   # diferencia de tamaño admitida entre su texto y el nuestro
MERGED = "Como lo guardó Photoshop"
ALIKE = 6.0                       # diferencia media (0–255) a partir de la que se avisa


class Cancelled(Exception):
    pass


class _Builder:
    def __init__(self, psd: Psd, folder: str, name: str, report: Report, progress, cancelled):
        self.psd, self.folder, self.rep = psd, folder, report
        self.dir = os.path.join(EE.edits_dir(folder), "capas")
        os.makedirs(self.dir, exist_ok=True)
        self.stem = "".join(ch for ch in name if ch not in '\\/:*?"<>|').strip(" .")[:60] or "PSD"
        self.layers: list = []
        self.files: list = []
        self.count: dict = {}
        self.progress, self.cancelled = progress, cancelled
        self.total = sum(1 for n in psd.nodes for _ in n.walk()) or 1
        self.done = 0
        self.empty = False

    # ------------------------------------------------------------ archivos
    def write(self, arr: np.ndarray, what: str) -> str:
        k = self.count.get(what, 1)
        while True:
            p = os.path.join(self.dir, f"{self.stem} {what} {k:03d}.png")
            if not os.path.exists(p):
                break
            k += 1
        self.count[what] = k + 1
        if arr.ndim == 3:
            arr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGRA if arr.shape[2] == 4 else cv2.COLOR_RGB2BGR)
        ok, data = cv2.imencode(".png", arr, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok:
            raise OSError("no se ha podido escribir la capa")
        self.files.append(p)
        with open(p, "wb") as f:
            f.write(data.tobytes())
        return p

    def step(self, node: Node):
        self.done += 1
        if self.cancelled and self.cancelled():
            raise Cancelled
        if self.progress:
            self.progress(self.done, self.total, node.name)

    # ------------------------------------------------------------ capas
    def put(self, lay: dict, node: Node, parent: dict | None, own=True, mask=True) -> dict:
        """Lo común: nombre, visibilidad, opacidad, fusión, recorte, máscara y sitio en la pila."""
        lay.update(name=node.name, visible=node.visible, opacity=node.opacity if node.opacity % 1 else int(node.opacity))
        if own:
            blend = "normal" if node.blend == "pass" else node.blend
            lay["blend"] = blend
            if node.blend_raw:
                self.rep.changed(f"Modo de fusión «{node.blend_raw}»", "pasa a Normal", where=node.name)
            elif blend != "normal":
                self.rep.kept("Modos de fusión")
        if node.opacity < 100:
            self.rep.kept("Opacidad")
        if node.clip and lay["kind"] in EE.CLIPPABLE:
            lay["clip"] = True
            self.rep.kept("Capas recortadas a la de abajo")
        if parent is not None:
            lay["parent"] = parent["id"]
        if mask:
            m = node.mask()
            if m is not None:
                lay["mask"] = self.mask(m)
                self.rep.kept("Máscaras")
            elif node.mask_off:
                self.rep.failed("Máscara desactivada", "EDITS no guarda máscaras apagadas; la capa se ve entera, como estaba",
                                where=node.name)
        self.layers.append(lay)
        return lay

    def mask(self, m) -> dict:
        h, w = m.a.shape
        W, H = self.psd.w, self.psd.h
        return {"shapes": [{"type": "bitmap", "op": "add", "path": self.write(m.a, "máscara"), "out": m.outside / 255,
                            "box": [m.x / W, m.y / H, (m.x + w) / W, (m.y + h) / H]}], "feather": 0.0}

    def image(self, node: Node, got, parent, own=True, mask=True, **over) -> dict | None:
        """Capa de imagen con los píxeles `got` = (RGBA, x, y), a tamaño real."""
        arr, x, y = got
        W, H = self.psd.w, self.psd.h
        h, w = arr.shape[:2]
        if w * h > 2 * W * H and w * h > 50_000_000:            # casi todo queda fuera del lienzo
            x0, y0, x1, y1 = max(0, -x), max(0, -y), min(w, W - x), min(h, H - y)
            if x1 > x0 and y1 > y0:
                arr, x, y = arr[y0:y1, x0:x1], x + x0, y + y0
                self.rep.changed("Capas mucho mayores que el lienzo", "solo se trae lo que cabe en él", where=node.name)
        h, w = arr.shape[:2]
        if w < 4:                                               # EDITS no pinta imágenes de menos de 4 px de ancho
            arr = np.pad(arr, ((0, 0), (0, 4 - w), (0, 0)))
            w = 4
        lay = EE.new_layer("image", path=self.write(np.ascontiguousarray(arr), "capa"), width=w / W * 100, x=x / W, y=y / H,
                           anchor="lt")
        if max(w, h) > EE.SRC_MAX:
            lay["full"] = True
        self.put(lay, node, parent, own, mask)
        lay.update(over)
        return lay

    def add(self, nodes: list, parent: dict | None):
        dead = False                                             # lo que va recortado a una capa sin nada no se ve
        for n in nodes:
            if n.clip and dead:
                n.visible = n.clip = False
                self.rep.changed("Capas recortadas a una vacía", "van ocultas: en Photoshop tampoco se veían", where=n.name)
            self.step(n)
            k = len(self.layers)
            getattr(self, "_" + {"image": "pixels", "shape": "pixels", "smart": "pixels", "fill": "pixels"}.get(n.kind, n.kind))(n, parent)
            if not n.clip:
                dead = n.clipped and len(self.layers) == k

    # ---- píxeles, formas, rellenos y objetos inteligentes
    def _pixels(self, n: Node, parent):
        what = {"image": "Capas de píxeles", "shape": "Formas", "smart": "Objetos inteligentes",
                "fill": "Rellenos de degradado o motivo"}[n.kind]
        fx, bake, lost = self.effects(n)
        got = None
        if n.kind in ("shape", "fill") or n.vector_mask or bake or n.fill_split:
            got = self.flat(n)
            if got is not None:
                if n.kind in ("shape", "fill"):
                    self.rep.changed(what, "como imagen", where=n.name)
                elif n.kind == "smart":
                    self.rep.changed(what, "como imagen, tal como se veían", where=n.name)
                if n.vector_mask:
                    self.rep.changed("Máscaras de trazado", "aplicadas a la imagen de la capa", where=n.name)
                for f in bake:
                    if (f, n.name) in n.lost:
                        continue                                 # ya dicho
                    self.rep.changed(f, "integrado en la imagen de la capa", where=n.name)
                lay = self.image(n, got, parent, mask=False)
            else:
                lost = lost + bake
                if n.vector_mask:
                    self.rep.failed("Máscaras de trazado", "la capa se ve sin recortar", where=n.name)
        if got is None:
            got = n.pixels()
            if got is None:
                if n.kind == "image":
                    self.rep.kept("Capas vacías", how="no se crean: no tienen nada dentro")
                else:
                    self.rep.failed(what, "no llevaban su imagen dentro del archivo", where=n.name)
                return None
            if n.kind == "image":
                self.rep.kept(what)
            else:
                self.rep.changed(what, "como imagen", where=n.name)
            lay = self.image(n, got, parent)
        for f in lost:
            self.rep.failed(f, "la capa llega sin ese efecto", where=n.name)
        if fx:
            lay["fx"] = fx
        return lay

    def flat(self, n: Node):
        """`n.flat()`, y al informe lo que no se haya podido pintar dentro."""
        got = n.flat()
        own = {FX_NAMES.get(f[0], f[0]) for f in n.fx if f[0] not in DRAWN}
        for what, name in n.lost if got is not None else []:
            if name == n.name and what in own and n.kind != "group":
                continue                                         # lo suyo lo cuenta quien llama
            self.rep.failed(what, "no se ha podido pintar en la imagen", where=name)
        return got

    def effects(self, n: Node):
        """({efectos editables de EDITS}, [los que hay que integrar en la imagen], [los que no se pueden])."""
        side = max(self.psd.w, self.psd.h)
        fx, bake, lost = {}, [], []
        names = [f[0] for f in n.fx]
        editable = set(names) <= {"DropShadow", "OuterGlow"} and len(set(names)) == len(names) and not n.fill_split \
            and not n.vector_mask and n.kind != "shape"
        for name, d in n.fx:
            nice = FX_NAMES.get(name, name)
            if name not in DRAWN:
                lost.append(nice)
            elif editable and not d.get("bad") and d["choke"] < 1 and (
                    (name == "DropShadow" and (d["blend"] in ("normal", "linear_burn", "multiply")))
                    or (name == "OuterGlow" and d["blend"] == "screen")):
                f = {"on": True, "color": d["color"], "opacity": round(d["opacity"]), "size": round(d["size"] * BLUR / side * 100, 4)}
                if name == "DropShadow":
                    f.update(angle=d["angle"], distance=round(d["distance"] / side * 100, 4))
                fx["shadow" if name == "DropShadow" else "glow"] = f
                self.rep.changed(nice, "se puede editar; el desenfoque es parecido, no idéntico", where=n.name)
            else:
                bake.append(nice)
        if bake and fx:                                          # o todos editables o todos en la imagen
            bake += [FX_NAMES["DropShadow"]] * ("shadow" in fx) + [FX_NAMES["OuterGlow"]] * ("glow" in fx)
            fx = {}
        return fx, bake, lost

    # ---- relleno de un color y ajustes
    def _solid(self, n: Node, parent):
        fx, bake, lost = self.effects(n)
        if n.clipped or self.empty or bake or fx:                # hace falta con píxeles propios
            arr = np.empty((self.psd.h, self.psd.w, 4), np.uint8)
            arr[:] = [int(n.p["color"][i:i + 2], 16) for i in (1, 3, 5)] + [255]
            self.image(n, (arr, 0, 0), parent)
            self.rep.changed("Rellenos de un color", "como imagen", where=n.name)
            lost = lost + bake + ([FX_NAMES["DropShadow"]] if "shadow" in fx else []) + ([FX_NAMES["OuterGlow"]] if "glow" in fx else [])
        else:
            self.put(EE.new_layer("adjust", adj="solid", p={"color": n.p["color"]}), n, parent)
            self.rep.kept("Rellenos de un color")
        for f in lost:
            self.rep.failed(f, "la capa llega sin ese efecto", where=n.name)

    def _adjust(self, n: Node, parent):
        if not n.adj:
            self.rep.failed(f"Ajuste «{n.adj_name}»", "EDITS no tiene uno igual" if self.psd.mode in ("RGB", "GRAYSCALE")
                            else "sus valores son de tintas CMYK", where=n.name)
            return
        self.put(EE.new_layer("adjust", adj=n.adj, p=n.p), n, parent)
        if n.adj_note:
            self.rep.changed(f"Ajuste «{n.adj_name}»", n.adj_note, where=n.name)
        else:
            self.rep.kept("Capas de ajuste")

    # ---- texto
    def _text(self, n: Node, parent):
        t = read_text(n)
        lay, why = (None, "") if t is None else self.text_layer(n, t)
        if t is None:
            why = "no se ha podido leer"
        missing = lay is not None and lay.pop("_missing", "")
        # en EDITS el texto va siempre encima de todo: solo puede verse editable si en el PSD también lo estaba
        if not why and not (parent is None and n in self.tops):
            why = "está debajo de otras capas o dentro de un grupo, y en EDITS el texto va siempre encima"
        if not why and (n.mask() is not None or n.vector_mask or n.clip or n.clipped or n.fx):
            why = "lleva máscara, efectos o va recortado"
        got = n.pixels()
        if why or got is None:
            if got is not None:
                fx, bake, lost = self.effects(n)
                flat = self.flat(n) if bake or n.vector_mask or n.fill_split else None
                img = self.image(n, flat or got, parent, mask=flat is None)
                if fx:
                    img["fx"] = fx
                for f in lost + ([] if flat else bake):
                    self.rep.failed(f, "la capa llega sin ese efecto", where=n.name)
                self.rep.changed("Textos", f"como imagen: {why}" + (". El texto editable va también, oculto" if lay else ""),
                                 where=n.name)
            if lay is None:
                if got is None:
                    self.rep.failed("Textos", "no se han podido leer ni llevaban su imagen", where=n.name)
                return
            lay.update(name=f"{n.name} (texto)", visible=got is None and n.visible, opacity=n.opacity)
            if got is None:
                self.rep.changed("Textos", "sin su imagen de Photoshop: pueden verse distintos", where=n.name)
            self.texts.append(lay)
            return
        lay.update(name=n.name, visible=n.visible, opacity=n.opacity, blend=n.blend)
        if missing:
            self.rep.changed("Fuentes que faltan", f"«{missing}» no está en este equipo: se ve con Arial. La imagen original "
                             "del texto va también, oculta", where=n.name)
            img = self.image(n, got, parent)
            img.update(name=f"{n.name} (imagen original)", visible=False)
        else:
            self.rep.kept("Textos editables")
        self.texts.append(lay)

    def text_layer(self, n: Node, t: dict):
        """(capa de texto, motivo por el que no puede sustituir a su imagen)."""
        W, H = self.psd.w, self.psd.h
        got = match_font(t["font"], EE.list_fonts())
        fam, b, i = got or ("Arial", False, False)
        x0, y0, x1, y1 = n.box
        ax = {"left": ("lt", x0), "center": ("mt", (x0 + x1) / 2), "right": ("rt", x1)}[t["align"]]
        kw = dict(text=t["text"], font=fam, size=t["size"] / H * 100, color=t["color"], anchor=ax[0], x=ax[1] / W, y=y0 / H,
                  shadow=False, align=t["align"])
        runs = []
        for r in t["runs"]:
            f = {"t": r["t"]}
            rb, ri = (got[1], got[2]) if got else ("bold" in t["font"].lower(), "italic" in t["font"].lower())
            f.update({k: True for k, on in (("b", rb or r["b"]), ("i", ri or r["i"]), ("u", r["u"]), ("s", r["s"])) if on})
            if r["color"] != t["color"]:
                f["color"] = r["color"]
            if abs(r["size"] / t["size"] - 1) > 0.01:
                f["k"] = round(r["size"] / t["size"], 3)
            elif t["align"] != "left" and "\n" in t["text"]:
                f["k"] = 1.0                                     # varias líneas sin alinear a la izquierda: con `edits_text`
            runs.append(f)
        if any(len(r) > 1 for r in runs) or "\n" in t["text"]:
            kw["runs"] = runs
        lay = EE.new_layer("text", **kw)
        if not got:
            lay["_missing"] = t["font"] or "sin nombre"
        if t["odd"]:
            return lay, "está " + " y ".join(t["odd"]) if t["odd"] != ["con varias fuentes"] else "lleva varias fuentes"
        if got and x1 > x0 and y1 > y0:                          # ¿ocupa lo mismo que en Photoshop?
            r = self.ink(lay)
            if r is None:
                return lay, "no se ha podido pintar"
            w, h = r[2] - r[0], r[3] - r[1]
            if abs(w / (x1 - x0) - 1) > TEXT_FIT or abs(h / (y1 - y0) - 1) > TEXT_FIT:
                return lay, "con nuestras letras no ocupa lo mismo"
            lay["x"] += (x0 - r[0]) / W                          # la tinta, justo donde estaba
            lay["y"] += (y0 - r[1]) / H
        return lay, ""

    def ink(self, lay):
        """Caja de la tinta del texto en píxeles del lienzo."""
        return EE.ink_box((self.psd.h, self.psd.w), lay)

    # ---- grupos
    def _group(self, n: Node, parent):
        why = self.group_why(n)
        if parent is not None and not why:                       # un grupo dentro de otro: EDITS solo tiene un nivel
            plain = n.opacity >= 100 and n.mask() is None and not n.mask_off and not n.vector_mask
            if not plain:
                why = "está dentro de otro grupo y tiene su propia opacidad o máscara"
            else:
                self.rep.changed("Grupos dentro de otro grupo", "sus capas pasan al grupo de fuera", where=n.name)
                if not n.visible:
                    for c in n.children:
                        c.visible = False
                self.add(n.children, parent)
                return
        if why:
            got = self.flat(n)
            if got is not None:
                self.image(n, got, parent, mask=False)
                self.rep.changed("Grupos", f"como imagen: {why}. Sus capas van también, en un grupo oculto", where=n.name)
            else:
                self.rep.failed("Grupos", f"{why}, y no se ha podido pintar; sus capas van en un grupo oculto", where=n.name)
            self.hidden.append(n)
            self.done += sum(1 for c in n.children for _ in c.walk())
            return
        grp = EE.new_layer("group", collapsed=len(n.children) > 8)
        self.add(n.children, grp)
        self.put(grp, n, parent)
        self.rep.kept("Grupos")

    def group_why(self, n: Node) -> str:
        """Por qué un grupo no se vería igual como grupo de EDITS ("" si sí)."""
        if n.clip or n.clipped:
            return "va recortado a otra capa" if n.clip else "otras capas van recortadas a él"
        if n.fx:
            return "tiene efectos"
        if n.vector_mask:
            return "tiene una máscara de trazado"
        if n.blend not in ("pass", "normal"):
            return "su modo de fusión se aplica a todo el grupo"
        if n.blend == "normal":                                  # aislado: lo de dentro no ve lo de debajo
            for c in n.walk():
                if c is not n and c.visible and not c.clip and (c.blend not in ("normal", "pass") or c.kind == "adjust"):
                    return "lo de dentro solo se mezcla entre sí"
        return ""

    # ------------------------------------------------------------ documento
    def canvas(self) -> tuple[np.ndarray, list]:
        """(imagen del lienzo, capas que quedan). Si la de abajo del todo es un fondo opaco, el lienzo es ella."""
        W, H = self.psd.w, self.psd.h
        nodes = list(self.psd.nodes)
        if nodes:
            n = nodes[0]
            whole = n.box[0] <= 0 and n.box[1] <= 0 and n.box[2] >= W and n.box[3] >= H
            if n.visible and n.opacity >= 100 and n.blend == "normal" and not n.fx and not n.clipped and not n.vector_mask \
                    and not n.raw.has_mask():
                if n.kind == "solid":
                    self.step(n)
                    self.rep.kept("Fondo")
                    arr = np.empty((H, W, 3), np.uint8)
                    arr[:] = [int(n.p["color"][i:i + 2], 16) for i in (1, 3, 5)]
                    return arr, nodes[1:]
                if n.kind == "image" and whole:
                    got = n.pixels()
                    if got is not None:
                        a = got[0][-got[2]:-got[2] + H, -got[1]:-got[1] + W]
                        if a.shape[:2] == (H, W) and a[..., 3].min() == 255:
                            self.step(n)
                            self.rep.kept("Fondo", how="es la imagen del lienzo")
                            return np.ascontiguousarray(a[..., :3]), nodes[1:]
        if not nodes:
            m = self.psd.merged()
            if m is not None:
                self.rep.kept("Imagen", how="el archivo no tenía capas")
                return m, []
        self.empty = True
        return np.full((H, W, 3), 255, np.uint8), nodes

    def build(self) -> tuple[np.ndarray, dict]:
        base, nodes = self.canvas()
        self.texts, self.hidden = [], []
        self.tops = []                                           # los textos que en el PSD están encima de todo
        for n in reversed(nodes):
            if n.kind != "text":
                if n.visible:
                    break
                continue
            self.tops.append(n)
        doc = EE.new_doc(dict(EE.ORIGINAL))
        if self.empty:
            self.layers.append(dict(EE.new_layer("background", mode="empty"), name="Lienzo transparente"))
        self.add(nodes, None)
        quiet, self.rep = self.rep, Report()                     # lo de los grupos ocultos ya está contado
        while self.hidden:                                       # crece si dentro hay otro que tampoco se puede dar igual
            n = self.hidden.pop(0)
            grp = EE.new_layer("group", collapsed=True)
            self.add(n.children, grp)
            grp.update(name=f"{n.name} (capas)", visible=False)
            self.layers.append(grp)
        self.rep = quiet
        m = self.psd.merged() if self.psd.nodes else None
        if m is not None:
            H, W = m.shape[:2]
            lay = EE.new_layer("image", path=self.write(m, "acoplada"), width=100.0, x=0.0, y=0.0, anchor="lt")
            lay.update(name=MERGED, visible=False)
            if max(W, H) > EE.SRC_MAX:
                lay["full"] = True
            self.layers.append(lay)
        doc["layers"] = self.layers + self.texts
        return base, EE.normalize(doc)


def import_psd(path: str, folder: str, progress=None, cancelled=None) -> tuple[str, dict, Report]:
    """Abre un PSD o PSB como un lienzo nuevo de EDITS en `folder`. Devuelve (ruta del lienzo, documento ya guardado,
    informe). `UnsafeFile` si no se puede abrir; `Cancelled` si se cancela (no queda nada a medias)."""
    if progress:
        progress(0, 0, "Leyendo el archivo")
    psd = open_psd(path)
    if cancelled and cancelled():
        raise Cancelled
    name = os.path.splitext(os.path.basename(path))[0]
    rep = Report(path, "PSB" if psd.big else "PSD")
    rep.dpi = psd.dpi
    b = _Builder(psd, folder, name, rep, progress, cancelled)
    canvas = ""
    try:
        base, doc = b.build()
        if psd.mode not in ("RGB", "INDEXED"):
            rep.changed("Color", {"CMYK": "de CMYK a RGB: EDITS trabaja en RGB", "GRAYSCALE": "de grises a RGB, sin cambiar "
                                  "cómo se ve"}.get(psd.mode, "a RGB"))
        elif psd.icc:
            rep.kept("Color", how="con el perfil del archivo aplicado")
        if psd.depth > 8:
            rep.changed(f"Capas de {psd.depth} bits", "a 8 bits por color")
        canvas = _canvas_path(folder, name)
        ok, data = cv2.imencode(".png", cv2.cvtColor(base, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok:
            raise OSError("no se ha podido crear el lienzo")
        with open(canvas, "wb") as f:
            f.write(data.tobytes())
        n, k = sum(l["kind"] == "image" for l in doc["layers"]) or 1, [0]

        def tick(_lay):
            k[0] += 1
            if cancelled and cancelled():
                raise Cancelled
            if progress:
                progress(min(k[0], n), n, "Comparándolo con cómo lo guardó Photoshop")
        d = likeness(canvas, doc, tick=tick)
        if d is not None:
            rep.note(f"Comparado con la imagen que guardó Photoshop en el archivo: diferencia media de {d:.1f} sobre 255"
                     .replace(".", ",") + (", así que hay algo que se ve distinto." if d > ALIKE else "."))
        rep.note(UNTESTED)
        EE.save(folder, canvas, doc)
    except BaseException:
        for p in b.files + ([canvas] if canvas else []):        # solo lo que se ha creado aquí
            try:
                os.remove(p)
            except OSError:
                pass
        raise
    return canvas, doc, rep


def _canvas_path(folder: str, name: str) -> str:
    d = EE.canvases_dir(folder)
    os.makedirs(d, exist_ok=True)
    base = "".join(ch for ch in name if ch not in '\\/:*?"<>|').strip(" .") or "PSD"
    p, k = os.path.join(d, base + ".png"), 2
    while os.path.exists(p) or os.path.exists(EE.doc_path(folder, p)):
        p, k = os.path.join(d, f"{base} {k}.png"), k + 1
    return p


def likeness(canvas: str, doc: dict, side: int = 1024, tick=None) -> float | None:
    """Diferencia media (0–255) entre lo que pinta EDITS y la imagen acoplada que traía el PSD, las dos sobre blanco."""
    m = next((l for l in doc["layers"] if l.get("name") == MERGED), None)
    if m is None:
        return None
    base = EE.load_original(canvas, side)
    img, alpha = EE.compose(base, doc, [0.0, 0.0, 1.0, 1.0], canvas + "#psd", tick)
    if alpha is not None:
        img = img * alpha[..., None] + (1 - alpha[..., None])
    ref = EE.load_original(m["path"])
    ref = cv2.resize(ref, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
    return float(np.abs(img - ref).mean() * 255)


# ------------------------------------------------------------------ guardar

SAVE_NOTE = "Textos, ajustes y retoques salen como imagen: en Photoshop no se podrán editar como tales."


def _u8(a) -> np.ndarray:
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


class _Saver:
    """Recorre las capas como `Compositor._run` y escribe cada una; `img`/`alpha` = lo compuesto hasta ahora."""

    def __init__(self, w, doc: dict, base: np.ndarray, box, key: str, rep: Report, progress, cancelled):
        self.w, self.doc, self.key, self.rep = w, doc, key, rep
        self.frame = EE._frame(base.shape, box)
        self.shape = base.shape[:2]
        self.progress, self.cancelled = progress, cancelled
        self.k = 0
        self.total = len(doc["layers"]) + 1
        self.over = EE.is_empty(doc["layers"])
        self.made: list = []

    def step(self, name):
        self.k += 1
        if self.cancelled and self.cancelled():
            raise Cancelled
        if self.progress:
            self.progress(self.k, self.total, name)

    def crop(self, a: np.ndarray) -> np.ndarray:
        """Del tamaño de la foto entera al del encuadre."""
        x, y, w, h = self.frame
        return a[y:y + h, x:x + w]

    def mask(self, lay: dict, img):
        if not lay.get("mask"):
            return None
        self.rep.kept("Máscaras")
        return _u8(self.crop(EE.selection_mask(img.shape, lay["mask"], img, self.key))), 0, 0, 0

    def write(self, rgba, name, x, y, lay=None, parent=None, mask=None, **over):
        lay = lay or {}
        kw = dict(opacity=lay.get("opacity", 100), blend=lay.get("blend", "normal"), visible=lay.get("visible", True),
                  clip=bool(lay.get("clip")), mask=mask, parent=parent)
        kw.update(over)
        l = self.w.image(rgba, name, x, y, **kw)
        self.made.append(l)
        if kw["blend"] not in ("normal", "pass"):
            self.rep.kept("Modos de fusión")
        if kw["opacity"] < 100:
            self.rep.kept("Opacidad")
        return l

    def run(self, nodes, img, alpha, parent):
        i = 0
        while i < len(nodes):
            node = nodes[i]
            if isinstance(node, tuple):
                i += 1
                img, alpha = self.group(node[0], node[1], img, alpha)
                continue
            j = i + 1
            if node["kind"] in EE.CLIP_BASES:
                while j < len(nodes) and not isinstance(nodes[j], tuple) and nodes[j].get("clip") \
                        and nodes[j]["kind"] in EE.CLIPPABLE:
                    j += 1
            clipped, i = nodes[i + 1:j], j
            if node["kind"] in EE.CLIP_BASES:
                img, alpha = self.pixels(node, clipped, img, alpha, parent)
            else:
                img, alpha = self.effect(node, img, alpha, parent)
        return img, alpha

    # ---- imagen o pintura, con sus efectos y lo recortado a ella
    def pixels(self, lay, clipped, img, alpha, parent):
        self.step(lay["name"])
        show = EE._layer_active(lay)
        pb = EE.layer_patch(img.shape, lay, self.frame) if lay.get("path") or lay.get("strokes") else None
        if pb is None:
            self.rep.failed("Capas sin nada que guardar", "su imagen falta o queda fuera de la foto", where=lay["name"])
            for c in clipped:
                self.step(c["name"])
            return img, alpha
        rgba, x0, y0, _ = pb
        side = max(img.shape[:2])
        fx = EE.fx_of(lay)
        if fx:
            m = EE._fx_margin(fx, side)
            H, W = img.shape[:2]
            nx0, ny0 = max(0, x0 - m), max(0, y0 - m)
            nx1, ny1 = min(W, x0 + rgba.shape[1] + m), min(H, y0 + rgba.shape[0] + m)
            rgba = EE._embed(rgba, x0, y0, nx0, ny0, ny1 - ny0, nx1 - nx0)
            x0, y0 = nx0, ny0
        h, w = rgba.shape[:2]
        sl = (slice(y0, y0 + h), slice(x0, x0 + w))
        rgb, a = np.ascontiguousarray(rgba[..., :3]), rgba[..., 3]
        if float(lay.get("harmonize", 0)) > 0:
            rgb = EE.harmonize(rgb, a, img, (x0, y0, w, h), float(lay["harmonize"]))
            self.rep.changed("Armonizar", "ya aplicado a la imagen de la capa", where=lay["name"])
        fx0, fy0 = self.frame[:2]
        soft = "blur" in fx or "motion" in fx
        rgb_out, a_out = EE._fx_blur(rgb, a, fx, side) if soft and not clipped else (rgb, a)
        if soft:
            if clipped:
                self.rep.failed("Desenfoque o movimiento de la capa", "tiene capas recortadas a ella", where=lay["name"])
            else:
                self.rep.changed("Desenfoque o movimiento de la capa", "ya aplicado a la imagen", where=lay["name"])
        self.under(lay, fx, a_out, x0, y0, side, parent)
        self.write(_u8(np.dstack([rgb_out, a_out])), lay["name"], x0 - fx0, y0 - fy0, lay, parent, self.mask(lay, img), clip=False)
        self.rep.kept({"image": "Capas de imagen", "paint": "Capas de pintura"}[lay["kind"]])
        for c in clipped:                                        # como `apply_image_group`: sobre los píxeles de la base
            self.step(c["name"])
            if c["kind"] == "adjust":
                import edits_adjust as A
                if not c.get("visible", True):
                    self.rep.failed("Ajustes y retoques ocultos", "no tienen imagen propia que guardar", where=c["name"])
                    continue
                out = A.apply(rgb, c.get("adj", "curves"), c.get("p") or {})
                cx, cy, top = x0, y0, np.dstack([out, np.ones((h, w), np.float32)])
                self.rep.changed("Ajustes", "como imagen", where=c["name"])
            else:
                rc = EE.layer_patch(img.shape, c, self.frame)
                if rc is None:
                    continue
                top, cx, cy = rc[0], rc[1], rc[2]
                self.rep.kept("Capas recortadas a la de abajo")
            self.write(_u8(top), c["name"], cx - fx0, cy - fy0, c, parent, self.mask(c, img), clip=True)
            if c["kind"] == "adjust" and EE._layer_active(c):    # el siguiente ajuste recortado parte de este
                full = EE.apply_image_group(np.zeros_like(img), dict(lay, opacity=100, blend="normal", mask=None, fx=None, harmonize=0),
                                            clipped[:clipped.index(c) + 1], self.frame, self.key)[0][sl]
                rgb = np.where(a[..., None] > 0.01, full / np.maximum(a[..., None], 0.01), rgb).clip(0, 1).astype(np.float32)
        if not show:
            return img, alpha
        was = img
        img, pa = EE.apply_image_group(img, lay, clipped, self.frame, self.key, alpha)
        if pa is not None and alpha is not None:
            k, s = pa
            if self.over:
                img[s] = EE._over(was[s], alpha[s], img[s], k)
            alpha = alpha.copy()
            alpha[s] = alpha[s] + k * (1 - alpha[s])
        return img, alpha

    def under(self, lay, fx, a, x0, y0, side, parent):
        """La sombra y el resplandor, cada uno en su capa, debajo."""
        for name, k, blend in (("Sombra", "shadow", "normal"), ("Resplandor", "glow", "screen")):
            if k not in fx:
                continue
            f = {k: dict(fx[k], color="#ffffff")}
            g = EE._fx_under(np.zeros(a.shape + (3,), np.float32), a, f, side, 1.0)[..., 0]     # en blanco sobre negro = su alfa
            col = np.broadcast_to(EE._hex(fx[k]["color"]), a.shape + (3,))
            self.write(_u8(np.dstack([col, g])), f"{name} de {lay['name']}", x0 - self.frame[0], y0 - self.frame[1], None, parent,
                       opacity=lay.get("opacity", 100), visible=lay.get("visible", True), blend=blend)
            self.rep.changed({"shadow": "Sombra paralela", "glow": "Resplandor exterior"}[k], "en una capa aparte, debajo",
                             where=lay["name"])

    # ---- ajustes, retoque, piel, fondo…: el resultado, como imagen
    def effect(self, lay, img, alpha, parent):
        self.step(lay["name"])
        if lay["kind"] == "background" and lay.get("mode") == "empty" and lay.get("visible", True):
            return EE.apply_pixel_layer(img, lay, self.key, self.frame)
        if not EE._layer_active(lay):
            if not lay.get("visible", True):
                self.rep.failed("Ajustes y retoques ocultos", "no tienen imagen propia que guardar", where=lay["name"])
            return img, alpha
        raw, a = EE.apply_pixel_layer(img, dict(lay, opacity=100, blend="normal", mask=None), self.key, self.frame)
        out, oa = EE.apply_pixel_layer(img, lay, self.key, self.frame)
        new = oa if alpha is None else (alpha if oa is None else alpha * oa)
        what = "Ajustes" if lay["kind"] == "adjust" else f"Capa «{EE.KINDS[lay['kind']]}»"
        if a is not None:                                        # quita el fondo: lo de debajo ya no se tiene que ver
            for l in self.made:
                l.visible = False
            self.write(_u8(np.dstack([self.crop(out), self.crop(new)])), lay["name"], 0, 0, None, parent)
            self.rep.changed(what, "como imagen ya sin fondo; las capas de debajo quedan ocultas", where=lay["name"])
            return out, new
        full = np.ones(self.shape, np.float32) if alpha is None else alpha
        self.write(_u8(np.dstack([self.crop(raw), self.crop(full)])), lay["name"], 0, 0, lay, parent, self.mask(lay, img), clip=False)
        self.rep.changed(what, "como imagen", where=lay["name"])
        return out, new

    def group(self, grp, kids, img, alpha):
        self.step(grp["name"])
        blend = grp.get("blend", "normal")
        g = self.w.group(grp["name"], grp.get("opacity", 100), "pass", grp.get("visible", True) and blend == "normal",
                         self.mask(grp, img))
        self.made.append(g)
        res, ra = self.run(kids, img, alpha, g)
        self.rep.kept("Grupos")
        if not EE._layer_active(grp):
            return img, alpha
        out, oa = EE._mix_group(img, alpha, res, ra, grp, self.key, self.over)
        if blend != "normal":
            k = np.ones(self.shape, np.float32) if oa is None else oa
            self.write(_u8(np.dstack([self.crop(out), self.crop(k)])), grp["name"] + " (resultado)", 0, 0)
            self.rep.changed("Fusión de un grupo", "como imagen; sus capas van en el grupo, oculto", where=grp["name"])
        return out, oa


def export_psd(folder: str, photo_path: str, doc: dict, out_path: str, dpi: float = 300.0, progress=None, cancelled=None) -> Report:
    """Guarda la foto con sus capas en `out_path` (.psd o .psb). Devuelve el informe. La imagen acoplada
    del archivo es exactamente lo que se ve en EDITS."""
    from interchange.psd_write import PsdWriter
    big = out_path.lower().endswith(".psb")
    rep = Report(out_path, "PSB" if big else "PSD", "save")
    s = EE.base_settings(folder, photo_path, doc)
    key = photo_path + "#full"
    base = EE.render_base(photo_path, s, full=True, key=key)
    box = EE.crop_box(s)
    fx, fy, fw, fh = EE._frame(base.shape, box)
    w = PsdWriter(fw, fh, dpi, big)
    sv = _Saver(w, doc, base, box, key, rep, progress, cancelled)
    pix = [l for l in doc["layers"] if l["kind"] not in EE.OVERLAY and l.get("name") != MERGED]
    sv.step("Fondo")
    if not sv.over:
        sv.write(_u8(sv.crop(base)), "Fondo", 0, 0)
        rep.kept("Fondo")
    img, alpha = sv.run(EE._nodes(pix), base, None, None)
    for lay in doc["layers"]:
        if lay["kind"] not in EE.OVERLAY:
            continue
        sv.step(lay["name"])
        r = EE.overlay_rgba((fh, fw), lay)
        a = r[0][..., 3] > 0 if r else None
        if a is None or not a.any():
            continue
        ys, xs = np.flatnonzero(a.any(1)), np.flatnonzero(a.any(0))
        x0, y0, x1, y1 = xs[0], ys[0], xs[-1] + 1, ys[-1] + 1
        sv.write(_u8(r[0][y0:y1, x0:x1]), lay["name"], x0, y0, lay)
        rep.changed("Textos" if lay["kind"] == "text" else "Logotipos", "como imagen", where=lay["name"])
    final, fa = EE.finish(img, alpha, doc, box)
    if fa is not None:
        final = final * fa[..., None] + (1 - fa[..., None])
    final = _u8(final)
    del img, alpha, base
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    w.save(out_path, final)
    rep.note(SAVE_NOTE)
    rep.note("Comprobado volviéndolo a abrir en PhootFlow; falta comprobarlo en Photoshop.")
    return rep

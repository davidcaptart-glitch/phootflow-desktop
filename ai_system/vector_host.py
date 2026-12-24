"""El dibujo de VECTOR de un encargo de la IA, sin ventana (E1 de D-380/D-381): logo, ilustración sencilla, tatuaje
de línea o el dibujo para estampar en una camiseta.

Como `graphics_host.Host` (del que hereda el historial del encargo, el diario en disco y deshacer), pero sobre un
documento `.pfvector` y con **las mismas operaciones que la ventana de VECTOR**: `vector_ai_core.apply(tool, doc, ctx,
**params)`, que usa `vector_ops`, `vector_bool`, `vector_symmetry` y `vector_textpath`. No hay un segundo camino.

- `vector.doc.new` es de aquí: el dibujo vive en el encargo hasta «Me lo quedo».
- Lo que ve el modelo (`layout_png`) es el dibujo tal cual: la IA no pone fotos en VECTOR.
- «Me lo quedo» guarda un `.pfvector` nuevo en los dibujos de VECTOR (`vectores\\`), nunca encima de otro, y su PDF.
- TATTOO e ILUSTRACIÓN abren esos dibujos como cualquier otro: nada cambia para ellos.
"""
from __future__ import annotations

import copy
import os

import vector_ai_core as VC
import vector_model as VM
from ai_system import graphics_host as GH

NO_DOC = ("vector.pieces.list",)                 # se puede mirar antes de crear el dibujo
OWN = ("vector.doc.new",)


class Host(GH.Host):
    module = "vector"
    core = VC

    def __init__(self, cfg_dir: str, d: dict | None = None, brand: dict | None = None, uploads: str = "",
                 real_cache=None, photo=None, fonts=None, journal: str = ""):
        super().__init__(cfg_dir, None, brand, uploads, real_cache, photo, fonts, journal)
        g = self.ctx
        self.ctx = VC.Ctx(**{k: getattr(g, k) for k in g.__dataclass_fields__})
        if d is not None:
            if self.order and self.snaps.get(self.order[-1][0]) == GH._canon(self._prep(copy.deepcopy(d))):
                self.d = self._prep(d)
            else:
                self.load_design(d)

    # ------------------------------------------------------------------ ganchos del módulo
    def _prep(self, d: dict) -> dict:
        VM.normalize(d)
        d.setdefault("unit", "px")
        d.setdefault("id", "vx" + VM.new_id("")[:12])
        return d

    def _sync(self) -> None:
        pass

    def size_label(self) -> str:
        d = self.d
        if not d or not d.get("artboards"):
            return ""
        ab = d["artboards"][0]
        w, h = VC.out(d, ab["w"]), VC.out(d, ab["h"])
        u = VC.unit(d)
        return (f"{w:g} × {h:g} {u}".replace(".", ",") if u == "mm" else f"{round(w)} × {round(h)} px")

    def pages(self) -> int:
        return len((self.d or {}).get("artboards") or [])

    def export_pdf(self, path: str) -> None:
        import free_export as FE
        why = FE.blocked_path(self.module, path)     # versión gratuita: el PDF es de imprenta o vectorial
        if why:
            raise PermissionError(why)
        import vector_pdf as VPDF
        VPDF.export_pdf(self.snapshot(), path)

    def handlers(self) -> dict:
        out = {t: None for t in VC.TOOLS}
        out.update({t: None for t in OWN})
        return out

    def call(self, action_id: str, params: dict | None = None):
        import actions as A
        from actions import bind as AB
        from actions import params as P
        if action_id not in self.handlers():
            return AB.Result(False, "unbound")
        a = A.get(action_id)
        schema = (a.params if a is not None else None) or {}
        bad = P.check(schema, params or {})
        if bad:
            return AB.Result(False, "invalid_params", problems=tuple(bad))
        args = P.fill(schema, params) or {}
        name = a.name if a is not None else action_id
        if action_id == "vector.doc.new":
            self.load_design(VC.new_document(self.ctx, **args), name)
            return AB.Result(True, "done", VC.read(self.d, self.ctx))
        if self.d is None and action_id not in NO_DOC:
            raise VC.ToolError("Aún no hay dibujo: créalo con vector.doc.new.")
        value = VC.apply(action_id, self.d, self.ctx, **args)
        if action_id not in VC.READ:
            self.commit(name)
        return AB.Result(True, "done", value)

    # ------------------------------------------------------------------ para juzgar el resultado (battery)
    def judge_view(self) -> dict:
        """El dibujo con la forma que mira `battery.judge` (como un diseño de una página): textos, formas y medida."""
        d = self.d or {}
        if not d.get("artboards"):
            return {}
        ab = d["artboards"][0]
        els = []
        for lay in VM.out_layers(d):
            if not lay.get("visible", True):
                continue
            for n, _p, _dep in VM.walk(lay):
                if n is lay or not n.get("visible", True) or n.get("type") == "group":
                    continue
                st = n.get("style") or {}
                e = {"type": "text" if n.get("type") == "text" else "shape", "id": n["id"],
                     "fill": st.get("fill") if isinstance(st.get("fill"), str) else "",
                     "color": st.get("stroke") if isinstance(st.get("stroke"), str) else ""}
                if n.get("type") == "text":
                    e["text"] = n.get("text", "")
                    e["font"] = n.get("family", "")
                els.append(e)
        return {"w": VC.out(d, ab["w"]), "h": VC.out(d, ab["h"]), "unit": VC.unit(d),
                "pages": [{"elements": els, "bg": ab.get("bg") or ""}], "vector": d}

    # ------------------------------------------------------------------ imágenes y guardar
    def _png(self, d: dict, cache, page: int, side: int) -> bytes:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        import vector_render as VR
        if not d.get("artboards"):
            return b""
        page = max(0, min(page if page >= 0 else 0, len(d["artboards"]) - 1))
        ab = d["artboards"][page]
        img = VR.render_image(d, page, max(0.01, float(side) / max(ab["w"], ab["h"], 1.0)))
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        return bytes(ba)

    def private_names(self) -> list[tuple[str, str]]:
        for n, _p, _d in VM.walk((self.d or {}).get("root") or {"children": []}):
            if n.get("type") == "image" and n.get("href") and not str(n["href"]).startswith("data:"):
                self.names.alias(n["href"])
        return self.names.pairs()

    def outgoing(self) -> dict:
        def strip(v):
            if isinstance(v, dict):
                return {k: strip(x) for k, x in v.items() if k != "href"}
            if isinstance(v, list):
                return [strip(x) for x in v]
            return v
        return strip(self.snapshot())

    def save_to(self, ddir: str = "", base: str = "", replace: str = "", expect: str = "") -> str:
        """Un `.pfvector` en los dibujos de VECTOR. Nuevo por defecto (nunca pisa); con `replace`, solo si ese archivo
        sigue como se escribió (`expect`)."""
        d = self.snapshot()
        if replace and os.path.isfile(replace) and expect and GH.file_sig(replace) == expect:
            return VM.save(d, replace)
        folder = VM.docs_dir(self.cfg_dir)
        stem = base or "".join(c for c in (d.get("name") or "dibujo") if c not in '<>:"/\\|?*').strip() or "dibujo"
        path = os.path.join(folder, stem + VM.EXT)
        n = 2
        while os.path.exists(path):
            path = os.path.join(folder, f"{stem}-{n}{VM.EXT}")
            n += 1
        return VM.save(d, path)

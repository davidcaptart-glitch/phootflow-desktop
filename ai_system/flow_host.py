"""El documento de Flow de un encargo de la IA, sin ventana: álbum, catálogo, cartel, revista…

Como `graphics_host.Host` (del que hereda el historial del encargo, el diario en disco y las fotos en gris de lo que
sale), pero sobre un documento `.pfflow` y con **las mismas funciones que la ventana de Flow**:
`flow_ai_core.apply(tool, doc, ctx, **params)`. No hay un segundo camino.

- `flow.doc.new` es de aquí (`flow_ai_core.new_document`): el documento vive en el encargo hasta «Me lo quedo».
- `flow.data.merge` y `flow.signage.campaign` dan documentos **nuevos** (uno combinado; una medida por producto).
  No cambian el del encargo: se apartan en `<encargo>/otros/` y se guardan en la biblioteca de Flow solo cuando la
  persona se lo queda (`save_outputs`), cada uno en su archivo, nunca encima de otro. Al modelo le vuelve solo su
  resumen (ids, nombres, medidas), nunca el documento.
- La página activa (`Ctx.page`) sigue a la última tocada, como en segundo plano dice `flow_ai_core.Ctx`.
- «Me lo quedo» guarda en `flow\\documentos` (`flow_store.save`), con su PDF de imprenta del perfil del documento.
"""
from __future__ import annotations

import copy
import json
import os

import flow_ai_core as FC
import flow_model as FM
from ai_system import graphics_host as GH

NO_DOC = ("flow.templates.list", "flow.signage.products")          # se pueden mirar antes de crear el documento
OWN = ("flow.doc.new",)
NEW = tuple(FC.NEW)                                                 # dan un documento nuevo: flow.data.merge


class Host(GH.Host):
    module = "flow"
    core = FC

    def __init__(self, cfg_dir: str, d: dict | None = None, brand: dict | None = None, uploads: str = "",
                 real_cache=None, photo=None, fonts=None, journal: str = ""):
        super().__init__(cfg_dir, None, brand, uploads, real_cache, photo, fonts, journal)
        g = self.ctx
        self.ctx = FC.Ctx(**{k: getattr(g, k) for k in g.__dataclass_fields__})
        self.ctx.cfg_dir = cfg_dir
        self.made_dir = os.path.join(os.path.dirname(journal), "otros") if journal else ""
        self.made: list[dict] = self._load_made()
        if d is not None:
            if self.order and self.snaps.get(self.order[-1][0]) == GH._canon(self._prep(copy.deepcopy(d))):
                self.d = self._prep(d)
            else:
                self.load_design(d)

    # ------------------------------------------------------------------ ganchos del módulo
    def _prep(self, d: dict) -> dict:
        FM.normalize(d)
        return d

    def _sync(self) -> None:
        pass

    def size_label(self) -> str:
        d = self.d
        if not d or not d.get("pages"):
            return ""
        import production as PR
        prod = PR.spec(d).get("product", "")
        from graphics_ai_core import out_len
        w, h = (round(out_len(d, v), 2) for v in FM.page_size(d, d["pages"][0]))   # en el documento van en px
        unit = d.get("unit", "px")
        size = f"{round(w)} × {round(h)} {unit}" if unit == "px" else f"{w:g} × {h:g} {unit}".replace(".", ",")
        return f"{prod} · {size}" if prod else size

    def pages(self) -> int:
        return len((self.d or {}).get("pages") or [])

    def export_pdf(self, path: str) -> None:
        import free_export as FE
        why = FE.blocked_path(self.module, path)     # versión gratuita: el PDF es de imprenta o vectorial
        if why:
            raise PermissionError(why)
        import production as PR
        d = self.snapshot()
        PR.export_print_pdf(d, path, self.real_cache, FC._profile(d, self.ctx))

    def handlers(self) -> dict:
        out = {t: None for t in FC.TOOLS}
        out.update({t: None for t in OWN + NEW})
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
        if action_id == "flow.doc.new":
            self.ctx.page = 0
            self.load_design(FC.new_document(self.ctx, **args), name)
            return AB.Result(True, "done", {"document": FC.new_info(self.d)})
        if self.d is None and action_id not in NO_DOC:
            raise FC.ToolError("Aún no hay documento: créalo con flow.doc.new.")
        if action_id in NEW:                                  # combinar: otro documento, el del encargo no cambia
            value = FC.NEW[action_id](copy.deepcopy(self.d), self.ctx, **args)
            doc = value.pop("document")
            value.update(self._keep_made(doc, "merge"))
            return AB.Result(True, "done", value)
        value = FC.apply(action_id, self.d, self.ctx, **args)
        if isinstance(value, dict):
            for d, _path in value.pop("made", None) or ():   # campaña: una medida por producto
                self._keep_made(d, "campaign")
            if isinstance(value.get("page"), int) and 0 <= value["page"] < self.pages():
                self.ctx.page = value["page"]
        if action_id not in FC.READ:
            self.commit(name)
        return AB.Result(True, "done", value)

    # ------------------------------------------------------------------ documentos nuevos (combinar, campaña)
    def _load_made(self) -> list[dict]:
        out = []
        if self.made_dir and os.path.isdir(self.made_dir):
            for n in sorted(os.listdir(self.made_dir)):
                if n.endswith(".json"):
                    try:
                        with open(os.path.join(self.made_dir, n), encoding="utf-8") as f:
                            out.append(json.load(f))
                    except (OSError, ValueError):
                        continue
        return out

    def _keep_made(self, doc: dict, kind: str) -> dict:
        rec = {"kind": kind, "doc": doc}
        self.made = [m for m in self.made if m["doc"].get("id") != doc.get("id")] + [rec]
        if self.made_dir:
            os.makedirs(self.made_dir, exist_ok=True)
            GH.write_json(os.path.join(self.made_dir, f"{doc.get('id')}.json"), rec)
        return {"new_document": {"id": doc.get("id"), "name": doc.get("name", ""), "pages": len(doc.get("pages") or [])},
                "note": "Documento nuevo aparte: se guarda si la persona se queda el encargo."}

    def extra_outputs(self) -> list:
        return [m["doc"] for m in self.made]

    def save_outputs(self) -> list:
        import flow_store as FS
        out = []
        for m in self.made:
            d = copy.deepcopy(m["doc"])
            path = FS.doc_path(self.cfg_dir, d["id"])
            if os.path.exists(path):                          # nunca encima de otro
                d["id"] = FM.new_id()
                path = FS.doc_path(self.cfg_dir, d["id"])
            out.append(FS.save(self.cfg_dir, d, path, version=False))
        return out

    # ------------------------------------------------------------------ imágenes y guardar
    def _png(self, d: dict, cache, page: int, side: int) -> bytes:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        import flow_render as FR
        n = len(d.get("pages") or [])
        if not n:
            return b""
        page = max(0, min(page if page >= 0 else self.ctx.page, n - 1))
        img = FR.thumbnail(d, page, cache, side)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        return bytes(ba)

    def save_to(self, ddir: str = "", base: str = "", replace: str = "", expect: str = "") -> str:
        """Guarda el documento en la biblioteca de Flow. Nuevo por defecto (nunca pisa); con `replace`, solo si ese
        archivo sigue como se escribió (`expect`)."""
        import flow_store as FS
        d = self.snapshot()
        if replace and os.path.isfile(replace) and expect and GH.file_sig(replace) == expect:
            return FS.save(self.cfg_dir, d, replace, version=False)
        path = FS.doc_path(self.cfg_dir, d["id"])
        n = 2
        while os.path.exists(path):
            path = os.path.join(FS.docs_dir(self.cfg_dir), f"{d['id']}-{n}{FM.EXT}")
            n += 1
        return FS.save(self.cfg_dir, d, path, version=False)

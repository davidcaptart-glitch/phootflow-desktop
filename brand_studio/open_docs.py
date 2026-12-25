"""BRAND STUDIO cambia un diseño o un documento que quizá está abierto en GRAPHICS o en FLOW: antes se guarda lo que haya ahí
sin guardar, y después se vuelve a leer. Sin esto, el módulo abierto pisaría lo que acaba de poner la marca."""
from __future__ import annotations

import os


def _same(a: str, b: str) -> bool:
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class OpenDocs:
    """`with OpenDocs(shell, [rutas], "Marca puesta al día"): …escribir los archivos…`"""

    def __init__(self, host, paths, why: str):
        import graphics_engine as G
        self.paths, self.why = [p for p in paths if p], why
        self.views = G.open_views_for(self.paths)
        fl = getattr(host, "flow", None)
        path = getattr(fl, "path", "") if getattr(fl, "doc", None) else ""
        self.flow = fl if any(_same(path, p) for p in self.paths) else None

    def __enter__(self):
        for v in self.views:
            v.save_now()
        if self.flow is not None:
            if self.flow.hist is None or self.flow.hist.dirty():
                self.flow.save_now()
            self.stamp = os.stat(self.flow.path).st_mtime_ns
        return self

    def __exit__(self, *_exc):
        for v in self.views:
            v.reload_from_disk(self.why)
        if self.flow is not None and os.stat(self.flow.path).st_mtime_ns != self.stamp:
            import flow_store as FS
            page = self.flow.page
            self.flow.load_doc(FS.read(self.flow.path), self.flow.path)
            if 0 <= page < len(self.flow.doc["pages"]):
                self.flow.set_page(page)
        return False

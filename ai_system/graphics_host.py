"""Graphics sin ventana para los encargos de la IA (D-250/D-251, opción B acordada con la sesión de Flow).

La IA trabaja en segundo plano sobre **su propio documento**, nunca sobre el que la persona tiene abierto, con las
**mismas** herramientas que la ventana (`graphics_ai.Tools`): `Host` imita la parte pequeña de `GraphicsView` que
esas herramientas usan (lista en `VIEW_API`; una prueba comprueba que `Tools` no pide nada más). Así no hay dos
caminos para la misma acción.

- `commit` guarda una instantánea (JSON) del diseño: es el historial del encargo (`History`) con el que el motor de
  herramientas pone sus puntos de control y deshace (`token`/`rollback`). Nada de esto toca el historial por
  acciones de la persona ni el registro global de `actions.bind`.
- `call(id, params)` = `actions.bind.call` sobre los manejadores de este documento (mismos parámetros comprobados con
  el esquema del registro, mismo `fill`), sin `_exec` global: el historial de la persona no apunta nada.
- Fotos: la caché que ven las herramientas es `LayoutCache`: tamaños reales, pero **píxeles grises**. Lo que pinta
  `graphics.page.thumbnail` (lo que sale al proveedor) es la composición sin una sola foto: nunca caras, menores ni
  nada privado. La vista previa de la persona (`preview_png`) usa la caché real y no sale del equipo.
- Seguro en un hilo de trabajo: solo `QImage`/`QPainter` (nada de `QPixmap` ni widgets).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os

import graphics_engine as G

VIEW_API = ("d", "rebuild", "commit", "goto_page", "selected", "uploads_dir", "cfg_dir", "brand", "load_design",
            "apply_palette", "canvas", "refresh_pages", "_aspect", "_dark_bg", "_upload_links", "size_lbl",
            "top_size", "strip")
GRAY = "#9AA0A6"
MAX_UNDO = 300


class _Label:
    """Lo que la ventana tiene como QLabel: aquí solo guarda el texto."""

    def __init__(self):
        self.text = ""

    def setText(self, t):
        self.text = str(t)

    def __getattr__(self, name):                     # cualquier otro método de widget: no hace nada
        return lambda *a, **k: None


class LayoutCache:
    """Caché para las herramientas y para lo que sale: tamaño real de cada foto, píxeles de un gris liso."""

    def __init__(self, real: "G.ImageCache"):
        self.real = real
        self._gray = {}

    def full_size(self, path):
        return self.real.full_size(path)

    def loading(self, path) -> bool:
        return False

    def _img(self, path, max_side):
        from PySide6.QtGui import QColor, QImage
        w, h = self.full_size(path)
        if not w or not h:
            w, h = 3, 2
        s = max(1.0, max_side) / max(w, h)
        key = (max(1, round(w * s)), max(1, round(h * s)))
        img = self._gray.get(key)
        if img is None:
            img = QImage(key[0], key[1], QImage.Format_RGB32)
            img.fill(QColor(GRAY))
            self._gray[key] = img
        return img

    def get(self, path, max_side, *a, **k):
        return self._img(path, max_side)

    def nearest(self, path, *a, **k):
        return self._img(path, 256)

    def forget(self, path):
        pass

    def __getattr__(self, name):
        return getattr(self.real, name)


class _Canvas:
    def __init__(self, cache):
        self.cache = cache

    def set_page(self):
        pass

    def resetCachedContent(self):
        pass

    def fit(self):
        pass


def _canon(d: dict) -> str:
    return json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


class History:
    """El historial del encargo con la forma que espera el motor (`token`/`rollback`/`describe`)."""

    def __init__(self, host: "Host"):
        self.host = host

    def token(self):
        return self.host.token()

    def rollback(self, token) -> bool:
        return self.host.restore(token)

    def describe(self) -> str:
        return self.host.d.get("name", "Diseño del encargo") if self.host.d else ""


class Host:
    """Un diseño de Graphics del encargo, sin ventana. `d`: el diseño (o None hasta `graphics.doc.new`)."""

    def __init__(self, cfg_dir: str, d: dict | None = None, brand: dict | None = None, uploads: str = "",
                 real_cache: "G.ImageCache | None" = None):
        self.cfg_dir = cfg_dir
        self.real_cache = real_cache or G.ImageCache()
        self.canvas = _Canvas(LayoutCache(self.real_cache))
        self.brand = brand if brand is not None else self._brand()
        self._uploads = uploads
        self.size_lbl, self.top_size, self.strip = _Label(), _Label(), _Label()
        self.sel: list[str] = []
        self.snaps: dict[str, str] = {}               # token → JSON del diseño
        self.order: list[str] = []
        self.d = None
        self.changes: list[dict] = []                 # lo que va cambiando, para el aviso por paso
        if d is not None:
            self.load_design(d)

    # ------------------------------------------------------------------ lo que usa `graphics_ai.Tools`
    def _brand(self) -> dict:
        try:
            import brand_core.kit as BK
            return BK.active(self.cfg_dir) or {}
        except Exception:  # noqa: BLE001
            return {}

    def load_design(self, d: dict) -> None:
        self.d = G.ensure_pages(d)
        self.sel = []
        self.commit()

    def rebuild(self, select=None) -> None:
        if select is not None:
            self.sel = [str(i) for i in select]

    def refresh_pages(self) -> None:
        pass

    def goto_page(self, page: int, recenter: bool = True) -> None:
        if self.d is None:
            return
        if 0 <= page < len(self.d.get("pages", [])):
            G.set_page(self.d, page)

    def selected(self) -> list[dict]:
        if self.d is None:
            return []
        by = {e.get("id"): e for e in self.d.get("elements", [])}
        return [by[i] for i in self.sel if i in by]

    def uploads_dir(self) -> str:
        return self._uploads

    def _upload_links(self) -> list:
        return []

    def _dark_bg(self) -> bool:
        return G.qcolor(self.d.get("bg", "#FFFFFF")).lightness() < 110

    def _aspect(self, path) -> float:
        w, h = self.real_cache.full_size(path)
        return w / h if w and h else 1.5

    def apply_palette(self, i) -> None:
        import graphics_magic as M
        pals = (self.brand or {}).get("palettes", [])
        if i is None or i >= len(pals):
            return
        pal = pals[i]
        G.sync_page(self.d)
        M.restyle(self.d, M.style_from_palette(pal.get("name", ""), pal.get("colors", []),
                                               self.brand.get("title_font", ""), self.brand.get("body_font", "")))
        self.commit()

    def commit(self) -> None:
        if self.d is None:
            return
        G.sync_page(self.d)
        js = _canon(self.d)
        tok = hashlib.sha256(js.encode("utf-8")).hexdigest()[:24]
        if not self.order or self.order[-1] != tok:
            self.snaps[tok] = js
            self.order.append(tok)
            while len(self.order) > MAX_UNDO:
                old = self.order.pop(0)
                if old not in self.order:
                    self.snaps.pop(old, None)

    # ------------------------------------------------------------------ historial del encargo
    def token(self):
        if self.d is None:
            return None
        G.sync_page(self.d)
        return hashlib.sha256(_canon(self.d).encode("utf-8")).hexdigest()[:24]

    def restore(self, token) -> bool:
        if token is None:                              # antes de crear el documento: ya no hay documento
            self.d = None
            self.sel = []
            return True
        js = self.snaps.get(token)
        if js is None:
            return False
        self.d = G.ensure_pages(json.loads(js))
        self.sel = []
        self.commit()
        return True

    def history(self) -> History:
        return History(self)

    # ------------------------------------------------------------------ llamar
    def handlers(self) -> dict:
        import graphics_ai as GA
        return GA.handlers(self)

    def call(self, action_id: str, params: dict | None = None):
        """Como `actions.bind.call`, pero sobre este documento: devuelve `bind.Result`."""
        import actions as A
        from actions import bind as AB
        from actions import params as P
        fn = self.handlers().get(action_id)
        if fn is None:
            return AB.Result(False, "unbound")
        a = A.get(action_id)
        schema = (a.params if a is not None else None) or {}
        bad = P.check(schema, params or {})
        if bad:
            return AB.Result(False, "invalid_params", problems=tuple(bad))
        args = P.fill(schema, params)
        return AB.Result(True, "done", fn(**args) if args else fn())

    # ------------------------------------------------------------------ imágenes
    def _png(self, cache, page: int, side: int) -> bytes:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        views = G.page_views(self.d)
        page = max(0, min(page if page >= 0 else self.d.get("page", 0), len(views) - 1))
        img = G.thumbnail(views[page], cache, side)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        return bytes(ba)

    def layout_png(self, page: int = -1, side: int = 768) -> bytes:
        """Lo que puede salir del equipo: la página con las fotos en gris."""
        return self._png(self.canvas.cache, page, side)

    def preview_png(self, page: int = -1, side: int = 768) -> bytes:
        """La vista previa de la persona, con las fotos de verdad. Nunca se envía."""
        return self._png(self.real_cache, page, side)

    def snapshot(self) -> dict:
        """Copia del diseño para guardarlo (pausa, validar) sin compartir objetos."""
        return copy.deepcopy(self.d) if self.d is not None else {}

    def save_to(self, ddir: str) -> str:
        """Guarda el diseño como uno más de Graphics, en un archivo nuevo (nunca pisa): para abrirlo al validar."""
        os.makedirs(ddir, exist_ok=True)
        d = self.snapshot()
        G.sync_page(d)
        base = d.get("id") or "ia"
        path = os.path.join(ddir, f"{base}.json")
        n = 2
        while os.path.exists(path):
            path = os.path.join(ddir, f"{base}-{n}.json")
            n += 1
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, path)
        return path

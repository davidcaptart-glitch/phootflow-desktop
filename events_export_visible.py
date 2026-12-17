"""Exportador de EVENTS para «Exportar lo que ves» (`export_visible`): la foto del panel tal como sale de Events.

Sin Qt; recibe la ventana de Events (`app.Main`) solo para leer la sesión: `photos`, `cur`, `settings()` y
`out_dir()`. El panel exporta su foto (`pane["doc"]` = ruta) o, sin documento, la foto elegida.

- JPG con la foto ya exportada: se copia su JPG de entrega (`Entrega/Color/<foto>.jpg`), lo que recibe el cliente.
- Si no, se revela como `engine.export` (revelado de la sesión, «Mejorar con IA», retoque de retratos, desenfoque
  de fondo) y se recorta al formato sugerido; JPG, PNG, TIFF (16 bits) o WebP con `export_formats.save_raster`.

Nunca pisa nada (lo asegura `export_visible`) ni escribe en la carpeta de la sesión.
"""
from __future__ import annotations

import os
import shutil

FORMATS = ("jpg", "png", "tif", "webp")


class EventsExporter:
    def __init__(self, main):
        self.main = main

    def _photo(self, doc):
        photos = list(getattr(self.main, "photos", None) or [])
        if doc:
            key = os.path.normcase(os.path.abspath(doc))
            for ph in photos:
                if os.path.normcase(os.path.abspath(ph.path)) == key:
                    return ph
            return None
        return getattr(self.main, "cur", None)

    def describe(self, pane: dict, opts: dict):
        if not getattr(self.main, "photos", None):
            return "Sin sesión abierta en EVENTS"
        ph = self._photo(pane.get("doc"))
        if ph is None:
            return "Ninguna foto elegida" if not pane.get("doc") else "La foto no es de la sesión abierta"
        if getattr(ph, "error", ""):
            return f"No se puede revelar: {ph.error}"
        fmt = str((opts or {}).get("format") or "jpg").lower().lstrip(".")
        fmt = {"jpeg": "jpg", "tiff": "tif"}.get(fmt, fmt)
        if fmt not in FORMATS:
            return f"EVENTS no exporta .{fmt}"
        return {"format": fmt, "name": ph.name, "label": f"EVENTS · {ph.name}.{fmt}", "photo": ph.path}

    def delivered(self, ph) -> str | None:
        """El JPG de entrega en color de la foto, si ya se exportó."""
        import engine as E
        st = self.main.settings()
        p = E.delivery_path(self.main.out_dir(), ph.name, E.delivery_size(st.sizes), False, st.sizes)
        return p if os.path.isfile(p) else None

    def render(self, ph, progress=None):
        """La foto revelada como en `engine.export`, recortada al formato sugerido. RGB 0..1."""
        import engine as E
        st = self.main.settings()
        img = E.develop(ph, st)
        if progress:
            progress(0.6)
        if ph.enhance:
            img = E.enhance_photo(img, ph.enhance)
        img = E.blur_fx(E.portrait_fx(img, ph, st), ph, st)
        H, W = img.shape[:2]
        x0, y0, x1, y1 = ph.crops.get(ph.best, (0, 0, 1, 1)) if ph.crops else (0, 0, 1, 1)
        return img[int(round(y0 * H)):int(round(y1 * H)), int(round(x0 * W)):int(round(x1 * W))]

    def export(self, task, progress, cancelled) -> list[str]:
        import numpy as np
        import export_formats as EF
        ph = self._photo(task.doc or task.extra.get("photo"))
        if ph is None:
            raise RuntimeError("La foto ya no está en la sesión")
        if task.format == "jpg":
            got = self.delivered(ph)
            if got:
                shutil.copy2(got, task.path)
                return [task.path]
        progress(0.05)
        img = self.render(ph, progress)
        if cancelled():
            return []
        bits16 = task.format == "tif"
        data = (np.clip(img, 0, 1) * (65535 if bits16 else 255) + 0.5).astype(np.uint16 if bits16 else np.uint8)
        EF.save_raster(data, task.path, quality=95, bits16=bits16)
        return [task.path]


def exporter(main) -> EventsExporter:
    """Lo que la ventana común registra para «events»: `{"events": exporter(shell.events)}`."""
    return EventsExporter(main)

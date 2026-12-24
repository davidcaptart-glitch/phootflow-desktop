"""La imagen de una rama para proponerla al cliente (H4): cada módulo la saca de su estado guardado en el historial,
sin abrir nada en pantalla. `render(fila del archivo, rama, estado, ruta)` → la ruta del JPG escrito.

- Studio: la foto (de la clave del historial, «studio:<ruta>#<copia>») revelada con los ajustes de la rama, 2048 px.
- Graphics: el diseño pintado (`graphics_engine.render_image`), lado largo `SIDE`.
- Vector: la primera mesa (`vector_render.render_image`), lado largo `SIDE`.
- Los demás: `CannotRender` («este módulo aún no puede»); la pantalla no los ofrece (`supported`).
"""
from __future__ import annotations

import os

from collab.proposals import CannotRender

SIDE = 2048
MODULES = ("studio", "graphics", "vector")


def supported(module: str) -> bool:
    return module in MODULES


def photo_of(key: str) -> str:
    """La foto de Studio de una clave del historial («studio:<ruta>#<copia>»)."""
    if not key.startswith("studio:"):
        return ""
    return key[len("studio:"):].rsplit("#", 1)[0]


def photos_in(frow: dict, state) -> list[str] | None:
    """Las fotos que salen en el estado de una rama, para comprobar quién sale (`Proposals.check`). [] = se sabe que
    no lleva ninguna; None = no se ha podido saber (se comprobará con todas y se avisa)."""
    module = frow.get("module", "")
    if module == "studio":
        src = photo_of(frow.get("key", ""))
        return [src] if src else None
    if not isinstance(state, dict):
        return None
    out: list[str] = []
    embedded = []                    # una imagen metida en el documento: no se sabe quién sale
    if module == "graphics":
        pages = state.get("pages") or [{"elements": state.get("elements") or []}]

        def walk_g(els):
            for el in els or []:
                if el.get("type") == "image" and el.get("path"):
                    out.append(el["path"])
                walk_g(el.get("children"))
        for pg in pages:
            walk_g(pg.get("elements"))
        return list(dict.fromkeys(out))
    if module == "signage":                      # las láminas de una propuesta de rotulación (`signage.client.state`)
        for d in (state.get("sheets") or {}).values():
            out += photos_in({"module": "graphics"}, d) or []
        return list(dict.fromkeys(out))
    if module == "vector":
        def walk_v(n):
            if not isinstance(n, dict):
                return
            href = n.get("href") or ""
            if n.get("type") == "image" and href:
                (embedded if href.startswith("data:") else out).append(href)
            for c in n.get("children") or []:
                walk_v(c)
        walk_v(state.get("root") or {})
        for c in state.get("children") or []:
            walk_v(c)
        return None if embedded else list(dict.fromkeys(out))
    return None


def render(frow: dict, branch: dict, state, out: str) -> str:
    """La imagen fija de una rama; en la versión gratuita del módulo, como mucho a 2048 px (D-274, D-289)."""
    path = _render(frow, branch, state, out)
    import free_export as FE
    FE.finish(frow.get("module", ""), [path if isinstance(path, str) and path else out])
    return path


def _render(frow: dict, branch: dict, state, out: str) -> str:
    module = frow.get("module", "")
    if module == "studio":
        import studio_engine as SE
        src = photo_of(frow.get("key", ""))
        if not src or not os.path.isfile(src):
            raise CannotRender("No se encuentra la foto de esta rama.")
        if not isinstance(state, dict):
            raise CannotRender("Los ajustes de esta rama no se pueden leer.")
        return SE.export(src, state, out, quality=92, long_side=SIDE)
    if module == "graphics":
        import graphics_engine as G
        if not isinstance(state, dict) or not state.get("w") or not state.get("h"):
            raise CannotRender("El diseño de esta rama no se puede leer.")
        img = G.render_image(state, G.ImageCache(), scale=SIDE / max(state["w"], state["h"]), opaque=True)
        if not img.save(out, "JPG", 92):
            raise CannotRender("No se ha podido guardar la imagen.")
        return out
    if module == "vector":
        import vector_render as VR
        if not isinstance(state, dict) or not state.get("artboards"):
            raise CannotRender("El dibujo de esta rama no tiene mesas.")
        ab = state["artboards"][0]
        img = VR.render_image(state, 0, scale=SIDE / max(ab["w"], ab["h"], 1))
        from PySide6.QtGui import QColor, QImage, QPainter
        flat = QImage(img.size(), QImage.Format_RGB32)
        flat.fill(QColor("white"))
        p = QPainter(flat)
        p.drawImage(0, 0, img)
        p.end()
        if not flat.save(out, "JPG", 92):
            raise CannotRender("No se ha podido guardar la imagen.")
        return out
    raise CannotRender("Este módulo aún no puede enseñar alternativas al cliente.")

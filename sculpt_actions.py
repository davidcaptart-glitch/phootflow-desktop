"""SCULPT: qué hace cada acción del registro común (`actions/sculpt.py`) y el historial para la tira «Historial».

Una malla no cabe en un paso de texto: el historial por acciones apunta la figura **cuando se guarda sola** (sus mallas ya están
en el disco, con su huella) y volver a ese punto las lee de ahí. Trazo a trazo, Ctrl+Z.
"""
from __future__ import annotations

import json

from PySide6.QtWidgets import QMessageBox

from actions import bind as AB
from actions import registry as R
from render3d import nav as NV


def handlers(v) -> dict:
    from actions import sculpt as AS
    from render_actions import nav_handlers
    ui, vw = v.ui, v.viewer
    h = {
        "file.new": v.new_doc, "file.open": v.open_dialog, "file.rename": v.rename, "file.save_version": lambda: v.save_now(True),
        "file.duplicate": v.duplicate, "file.vector": v.bring_drawing, "file.refresh": v.refresh_drawing, "file.export": v.export_dialog,
        "file.to_render": v.to_render, "file.to_print": v.to_print, "edit.undo": v.undo, "edit.redo": v.redo, "part.depth": lambda: v.set_step(True),
        "part.propose": lambda: v.part and v.propose_part(), "part.unsculpt": lambda: v.part and v.unsculpt(v.sel),
        "mask.clear": lambda: v.set_mask("clear"), "mask.invert": lambda: v.set_mask("invert"),
        "mask.split": lambda: v.split_zone(), "mask.peel": v.peel_zone, "part.join": v.join_start,
        "mesh.subdivide": lambda: v.press("subdivide"), "mesh.reduce": lambda: v.press("reduce"), "mesh.remesh": lambda: v.press("remesh"),
        "file.model": v.bring_model, "file.ai": lambda: v.create.start(), "color.clear": v.clear_paint, "color.edges": v.edges_start, "file.lathe": lambda: v.press("lathe"), "file.ribbon": lambda: v.press("ribbon"),
        "brush.symmetry": lambda: v.press("symmetry"), "brush.bigger": lambda: ui.set_size(round(vw.px * 1.15) + 1),
        "brush.smaller": lambda: ui.set_size(round(vw.px / 1.15) - 1), "window.help": lambda: show_help(v),
        "part.duplicate": v.copy_part, "part.mirror": lambda: v.copy_part(True),
        "brush.texture_photo": lambda: (v.kind == "texture" or v.press("texture"), ui.tex.bring()),
        "view.isolate": lambda: v.sel and v.alone(v.sel), "line.apart": v.line_apart,
    }
    for kind, (aid, *_rest) in {**AS.BRUSHES, **AS.COLOURS, **AS.LINES, **AS.WARPS}.items():
        h[aid] = lambda k=kind: v.kind == k or v.press(k)        # la tecla elige; no suelta el que ya está
    for k, *_r in AS.SHAPES:
        h["shape." + k] = lambda k=k: v.add_basic(k)
    for k, _n in AS.STYLES:
        h["view.style_" + k] = lambda k=k: ui.set_style(k)
    def need(fn, part: bool):                                       # sin nada delante, se dice qué falta en vez de callar
        def go():
            if not v.model.doc["parts"]:
                return ui.say("Aún no hay figura: trae un dibujo, una imagen o un modelo 3D")
            if part and not v.sel:
                return ui.say("Elige antes una parte")
            return fn()
        return go
    for k in ("brush.texture_photo", "part.depth", "file.refresh", "file.duplicate", "file.save_version"):
        h[k] = need(h[k], False)
    for k in ("part.propose", "part.unsculpt", "mask.clear", "mask.invert", "mask.split", "mask.peel", "part.join", "mesh.subdivide", "mesh.reduce", "mesh.remesh", "color.clear", "color.edges", "view.isolate", "line.apart", "part.duplicate", "part.mirror"):
        h[k] = need(h[k], True)
    h = {"sculpt." + k: f for k, f in h.items()}
    nav = nav_handlers("sculpt", vw, v.set_tool, ui._views, ui.fit, ui.say)
    h.update({k: f for k, f in nav.items() if k.removeprefix("sculpt.") in AS.COMMON})
    return h


def show_help(v) -> None:
    rows = "".join(f"<tr><td style='padding:3px 18px 3px 0'><b>{k}</b></td><td>{n}</td></tr>" for n, k in AB.help_rows(["sculpt"]))
    text = ("<p>Con un pincel, arrastra sobre la figura. Mayús suaviza y Ctrl hace lo contrario "
                    "(hundir, abrir). Fuera de la figura, el izquierdo y el lápiz giran la vista. Alt + rueda cambia el "
                    "tamaño del pincel. Con un lápiz, la presión es la fuerza.</p><p>" + NV.HELP + f"</p><table>{rows}</table>")
    import sculpt_windows as SW
    if SW.fits(v):
        SW.shortcuts(v, text)
        return
    QMessageBox(QMessageBox.NoIcon, "Atajos de SCULPT", text, QMessageBox.Ok, v).open()


def _entries(menu, ids) -> list:
    out = []
    for aid in ids:
        if not aid:
            out.append(menu.addSeparator())
            continue
        keys = AB.display_keys(AB.keys_for("sculpt." + aid)[:1])
        out.append(menu.addAction(R.get("sculpt." + aid).name + (f"\t{keys}" if keys else ""), lambda aid=aid: AB.run("sculpt." + aid, external=False)))
    return out


FILE = ("file.new", "file.open", "file.rename", "file.save_version", "file.duplicate", None, "file.vector", "file.ai", "file.model", "file.lathe", "file.ribbon",
        "file.refresh", "file.export", "file.to_render", "file.to_print", None, "edit.undo", "edit.redo")


def fill_photo_menu(_v, menu, _shell=None) -> list:
    """Menú del Shell en SCULPT: la figura, lo que se trae y lo que se saca."""
    return _entries(menu, FILE)


def fill_window_menu(_v, menu) -> list:
    return _entries(menu, ("part.depth", "views.grid4", "view.isolate", None, "mesh.subdivide", "mesh.reduce", "mesh.remesh", None, "view.style_matte", "view.style_clay", "view.style_wire",
                           "view.style_xray", "view.style_shape", None, "window.help"))


class RecipeHistory:
    """El historial para `actions.bind` y `history.live`: la figura como quedó guardada la última vez."""

    def __init__(self, view):
        self.view = view

    def token(self):
        d = self.view.saved
        return (d["id"], json.dumps(d, sort_keys=True, separators=(",", ":"), default=str)) if d else None

    def rollback(self, token) -> bool:
        if not token or token[0] != self.view.model.doc["id"]:
            return False
        return token == self.token() or self.view.put_saved(json.loads(token[1]))

    def describe(self) -> str:
        return f"la figura «{self.view.model.doc['name']}»"

    def hist_restore(self, state) -> bool:
        v = self.view
        return isinstance(state, dict) and state.get("id") == v.model.doc["id"] and v.put_saved(json.loads(json.dumps(state)))

    def thumbnail(self):
        from history import thumbs as HT
        w = self.view.viewer
        if not w.isVisible() or w.width() < 8 or self.view.busy or not self.view.model.doc["parts"]:
            return None
        try:
            return HT.png(w.grab_image(HT.SIDE / max(w.width(), w.height())))
        except Exception:  # noqa: BLE001 — sin miniatura, el paso se guarda igual
            return None


def attach(view) -> None:
    R.load_builtin()
    AB.bind("sculpt", handlers(view), history=RecipeHistory(view))
    view.shortcuts = AB.install_shortcuts(view, "sculpt") + NV.install(view.viewer, "sculpt")
    from actions import sculpt as AS
    of = {k: aid for k, (aid, *_r) in {**AS.BRUSHES, **AS.COLOURS}.items()} | {"symmetry": "brush.symmetry", "puff": "file.vector", "remesh": "mesh.remesh",
                                                               "subdivide": "mesh.subdivide", "move": "edit.move", "rotate": "edit.rotate", "scale": "edit.scale", "copy": "part.duplicate"}
    view.ui.keys({k: AB.display_keys(AB.keys_for("sculpt." + a)[:1]) for k, a in of.items()})

"""RENDER: qué hace cada acción del registro común (`actions/render.py`) y el historial para las recetas de Academy y la tira
«Historial»."""
from __future__ import annotations

import json

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QMessageBox

import settings_link as SL
from actions import bind as AB
from actions import nav3d
from actions import registry as R
from render3d import nav as NV


def nav_handlers(env: str, viewer, tool, changed, fit, say=lambda _t: None) -> dict:
    """Las comunes de los módulos 3D sobre el visor común. `tool(nombre)` elige herramienta; `changed()` pone al día lo de
    alrededor; `fit()` encaja."""
    v = viewer

    def nav(how):
        def go():
            tool("select")
            v.set_nav(how)
        return go

    def look(name):
        def go():
            if name != "normal":
                v.set_view(name)
            elif not NV.look_straight(v):
                return say(SL.tr("Toca antes una cara, o pon el cursor encima de ella"))
            changed()
        return go

    def flip(fn):
        def go():
            fn()
            changed()
        return go
    return {f"{env}.{k}": f for k, f in {
        **{k: flip(lambda f=f: f(v)) for k, f in NV.MOVES.items()}, **{k: look(name) for k, name in nav3d.VIEW_OF.items()},
        "views.menu": lambda: NV.views_menu(v, lambda name: look(name)()),
        "nav.orbit": nav("orbit"), "nav.pan": nav("pan"), "nav.zoom": nav("zoom"), "nav.fit": fit,
        "views.grid4": flip(lambda: v.set_mode("single" if v.layout3d.mode == "quad" else "quad")),
        "edit.select": lambda: tool("select"), "edit.move": lambda: tool("move"), "edit.rotate": lambda: tool("rotate"),
        "edit.scale": lambda: tool("scale"), "measure.tape": lambda: tool("measure"),
        "view.grid": flip(lambda: v.set_option("grid", not v.r.opts["grid"])),
        "view.magnet": flip(lambda: setattr(v, "magnet", not v.magnet)),
    }.items()}


def handlers(v) -> dict:
    ui = v.ui

    def out(kind):
        def go():
            v.output["kind"] = kind          # lo de la barra pasa a ser esto y se hace
            v.set_output(kind=kind)
            v.render()
        return go

    def look():
        v.viewer.touch()
        v.changed.emit()

    def magnet_say():
        ui.say(SL.tr("Imán encendido") if v.viewer.magnet else SL.tr("Imán apagado"), 1800)

    def quality():
        v.set_output(quality="normal" if v.output["quality"] == "draft" else "draft")

    def save_version():
        if v.fresh:
            return ui.say(SL.tr("Aún no hay nada que guardar: trae antes un modelo"))
        v.save_now(version=True)
        if not v.hist.dirty():                                      # si ha fallado, ya se ha dicho por qué
            ui.say(SL.tr("Versión guardada"), 1800)

    def chosen(fn, kinds, text):
        return lambda: fn() if v.item[0] in kinds else ui.say(SL.tr(text))
    h = {
        "file.new": v.new_scene, "file.open": v.open_scene, "file.rename": v.rename, "file.duplicate": v.duplicate,
        "file.save_version": save_version,
        "file.import": v.import_dialog, "file.garment": v.bring_garment, "file.vehicle": v.bring_vehicle,
        "file.piece": v.bring_piece, "file.figure": v.bring_figure,
        "edit.undo": v.undo, "edit.redo": v.redo, "edit.floor": chosen(v.to_floor, ("node",), "Elige antes el objeto que quieres apoyar en el suelo"),
        "edit.duplicate": chosen(v.duplicate_item, ("light", "shot"), "Se duplican las luces y las cámaras: elige antes una en el árbol"),
        "edit.delete": chosen(v.delete_item, ("light", "shot", "node"), "Elige antes en el árbol qué quieres quitar"),
        "scene.camera": v.add_camera, "scene.gobo": v.gobo_dialog, "scene.hdri": v.photo_dialog, "scene.plate": v.plate_dialog, "scene.backdrop": v.add_backdrop, "scene.gradient": v.toggle_gradient,
        "material.library": lambda: ui.show_tab("materials"), "material.photos": v.photo_material, "material.apply": lambda: v.set_tool("paint"),
        "material.dropper": lambda: v.set_tool("dropper"),
        "view.live": lambda: ui.set_live(not v.viewer.live), "view.camera": lambda: v.look_through(not v.through),
        "view.focus": lambda: v.set_tool("focus"), "view.shine": lambda: v.set_tool("shine"), "view.compare": ui.toggle_compare, "view.isolate": lambda: v.isolate() if v.viewer.isolated or v.item[0] == "node" else ui.say(SL.tr("Elige antes el objeto que quieres ver solo")),
        "camera.explode": lambda: v.edit_apart(amount=0 if (v.shot() or {}).get("apart") else 100),
        "camera.cut": lambda: v.edit_cut(at=0 if (v.shot() or {}).get("cut") else 50),
        "materials.finish": v.save_finish,
        "output.finishes": lambda: v.render(all_finishes=True), "output.web": lambda: (v.set_output(kind="turntable", photos=-36), v.render()),
        "output.region": lambda: v.set_tool("region"), "output.region_off": lambda: v.set_region(None),
        "output.image": out("image"), "output.turntable": out("turntable"), "output.video": out("path"),
        "output.layers": lambda: (v.set_output(kind="image", format="psd"), v.render()),
        "output.all": lambda: (v.output.update(kind="image"), v.render(all_shots=True)), "output.quality": quality,
        "window.help": lambda: show_help(v),
    }
    for k in ("sun", "spot", "area", "point"):
        h["scene." + k] = lambda k=k: v.add_light(k)
    for k in ("scene", "light", "materials", "camera", "result"):
        h["window." + k] = lambda k=k: ui.show_tab(k)
    h = {"render." + k: f for k, f in h.items()}
    h.update(nav_handlers("render", v.viewer, v.set_tool, look, v.fit_camera, ui.say))
    mag = h["render.view.magnet"]
    h["render.view.magnet"] = lambda: (mag(), magnet_say())
    return h


def help_text() -> str:
    rows = "".join(f"<tr><td style='padding:3px 18px 3px 0'><b>{k}</b></td><td>{n}</td></tr>" for n, k in AB.help_rows(["render"]))
    return ("<p>" + NV.HELP + "</p><p>Con una flecha o un aro en la mano, escribe la medida y pulsa "
            f"Intro.</p><table>{rows}</table>")


def show_help(v) -> None:
    b = QMessageBox(QMessageBox.NoIcon, "Atajos de RENDER", help_text(), QMessageBox.Ok, v)
    b.open()


def _entries(v, menu, ids) -> list:
    return [v.ui.entry(menu, "render." + a, AB) if a else menu.addSeparator() for a in ids]


def fill_photo_menu(v, menu, shell=None) -> list:
    """Menú Foto del Shell en RENDER: la escena, lo que se trae y lo que se saca."""
    return _entries(v, menu, ("file.new", "file.open", "file.rename", "file.save_version", None, "file.import", "file.garment", "file.vehicle", "file.piece", "file.figure",
                              None, "edit.undo", "edit.redo", None, "output.image", "output.layers", "output.turntable", "output.video"))


def fill_window_menu(v, menu) -> list:
    return _entries(v, menu, ("window.scene", "window.light", "window.materials", "window.camera", "window.result", None, "view.live", "window.help"))


class RecipeHistory:
    """Historial de RENDER para `actions.bind` y `history.live` (el mismo trato que FASHION)."""

    def __init__(self, view):
        self.view = view

    def token(self):
        d = self.view.doc
        return d["id"], json.dumps(d, sort_keys=True, separators=(",", ":"), default=str)

    def rollback(self, token) -> bool:
        v = self.view
        if not token or token[0] != v.doc["id"]:
            return False
        if token != self.token():
            v._restore(json.loads(token[1]))
            v.commit("Deshacer la receta")
        return True

    def describe(self) -> str:
        return f"la escena «{self.view.doc['name']}»"

    def hist_before(self):
        h = self.view.hist
        return json.loads(h.undo_stack[-1][1]) if h.undo_stack else None

    def hist_restore(self, state) -> bool:
        v = self.view
        if not isinstance(state, dict) or state.get("id") != v.doc["id"]:
            return False
        old = v.hist
        v._restore(json.loads(json.dumps(state)))
        v.hist = type(old)(v.doc)
        v.hist.saved = old.saved
        return True

    def thumbnail(self):
        from history import thumbs as HT
        w = self.view.viewer
        if not w.isVisible() or w.width() < 8 or self.view.empty:
            return None
        try:
            return HT.png(w.grab_image(HT.SIDE / max(w.width(), w.height())))
        except Exception:  # noqa: BLE001 — sin miniatura, el paso se guarda igual
            return None


class Typing(QObject):
    """Con el cursor en una casilla, las letras y Supr son del texto, no atajos."""

    def eventFilter(self, _o, e) -> bool:
        if e.type() == QEvent.ShortcutOverride:
            w = QApplication.focusWidget()
            if isinstance(w, (QLineEdit, QAbstractSpinBox)) and not QKeySequence(e.keyCombination()).toString().startswith(("Ctrl", "F1")):
                e.accept()
        return False


def attach(view) -> None:
    R.load_builtin()
    AB.bind("render", handlers(view), history=RecipeHistory(view))
    view.shortcuts = AB.install_shortcuts(view, "render") + NV.install(view.viewer, "render")
    view.typing = Typing(view)
    for w in view.findChildren(QAbstractSpinBox):
        w.installEventFilter(view.typing)
        w.lineEdit().installEventFilter(view.typing)

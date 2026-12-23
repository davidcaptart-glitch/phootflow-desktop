"""FORMS: qué hace cada acción del registro común (`actions/forms.py`) y el historial para la tira «Historial» y las recetas de
Academy. Sin motor (`view.why`), ninguna hace nada en la pieza: la ventana enseña por qué."""
from __future__ import annotations

import json

from PySide6.QtWidgets import QMessageBox

from actions import bind as AB
from actions import registry as R


def handlers(v) -> dict:
    from actions import forms as AF
    from render_actions import nav_handlers
    ui = v.ui
    h = {
        "file.new": v.new_doc, "file.open": v.open_dialog, "file.rename": v.rename, "file.save_version": lambda: v.save_now(True),
        "file.import": v.import_dialog, "file.vector": v.bring_vector, "file.export": v.export_dialog, "file.to_render": v.to_render,
        "edit.undo": v.undo, "edit.redo": v.redo, "edit.delete": lambda: v.delete(v.sel), "piece.color": v.paint,
    }
    for tool, (aid, *_rest) in AF.TOOLS.items():
        h[aid] = lambda t=tool: ui._press(t)
    for k, _n in AF.STYLES:
        h["view.style_" + k] = lambda k=k: ui.set_style(k)
    h = {"forms." + k: f for k, f in h.items()}
    nav = nav_handlers("forms", v.v, v.set_tool, ui._views, ui.fit)
    h.update({k: f for k, f in nav.items() if k.removeprefix("forms.") in AF.COMMON})
    h["forms.view.magnet"] = ui.flip_magnet

    def able(fn):
        return lambda: None if v.why else fn()          # sin motor, la pantalla ya lo dice
    h = {k: able(f) for k, f in h.items()}
    h["forms.window.help"] = lambda: show_help(v)
    return h


def show_help(v) -> None:
    rows = "".join(f"<tr><td style='padding:3px 18px 3px 0'><b>{k}</b></td><td>{n}</td></tr>" for n, k in AB.help_rows(["forms"]))
    b = QMessageBox(QMessageBox.NoIcon, "Atajos de FORMS", "<p>Mientras dibujas o empujas, escribe la medida y pulsa Intro. Arrastrar con el "
                    f"botón derecho gira la vista y la rueda acerca.</p><table>{rows}</table>", QMessageBox.Ok, v)
    b.open()


def _entries(menu, ids) -> list:
    out = []
    for aid in ids:
        if not aid:
            out.append(menu.addSeparator())
            continue
        keys = AB.display_keys(AB.keys_for("forms." + aid)[:1])
        out.append(menu.addAction(R.get("forms." + aid).name + (f"\t{keys}" if keys else ""), lambda aid=aid: AB.run("forms." + aid, external=False)))
    return out


FILE = ("file.new", "file.open", "file.rename", "file.save_version", None, "file.import", "file.vector", "file.export", "file.to_render", None, "edit.undo", "edit.redo")


def fill_photo_menu(v, menu, shell=None) -> list:
    """Menú del Shell en FORMS: la pieza, lo que se trae y lo que se saca. Sin motor no hay nada que ofrecer."""
    return [] if v.why else _entries(menu, FILE)


def fill_window_menu(v, menu) -> list:
    return _entries(menu, ("window.help",) if v.why else
                    ("views.grid4", None, "view.style_tech", "view.style_shaded", "view.style_wire", "view.style_xray", None, "window.help"))


class RecipeHistory:
    """El historial de FORMS para `actions.bind` y `history.live`: la receta entera. Volver a un estado cambia la receta al
    momento y rehace el sólido en su hilo."""

    def __init__(self, view):
        self.view = view

    def token(self):
        if self.view.fresh:
            return None                                       # una pieza sin tocar no deja rastro
        d = self.view.s.doc
        return d["id"], json.dumps(d, sort_keys=True, separators=(",", ":"), default=str)

    def rollback(self, token) -> bool:
        v = self.view
        if not token or token[0] != v.s.doc["id"]:
            return False
        return token == self.token() or v.put_doc(json.loads(token[1]), "Deshacer la receta")

    def describe(self) -> str:
        return f"la pieza «{self.view.s.doc['name']}»"

    def hist_before(self):
        u = self.view.s._undo
        return json.loads(json.dumps(u[-1][1])) if u else None

    def hist_restore(self, state) -> bool:
        v = self.view
        if not isinstance(state, dict) or state.get("id") != v.s.doc["id"]:
            return False
        return v.put_doc(json.loads(json.dumps(state)), "")

    def thumbnail(self):
        from history import thumbs as HT
        w = self.view.v
        if not w.isVisible() or w.width() < 8 or self.view.busy or self.view.s.shown is None:
            return None
        try:
            return HT.png(w.grab_image(HT.SIDE / max(w.width(), w.height())))
        except Exception:  # noqa: BLE001 — sin miniatura, el paso se guarda igual
            return None


def attach(view) -> None:
    R.load_builtin()
    AB.bind("forms", handlers(view), history=RecipeHistory(view))
    view.shortcuts = AB.install_shortcuts(view, "forms")
